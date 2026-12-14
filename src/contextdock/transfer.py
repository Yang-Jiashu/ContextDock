"""Portable, bounded journal snapshots. Only the CLI should have filesystem access."""

import hashlib
import hmac
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from .store import KINDS, CredentialError, Store, _files, _note, clean, name

MAX_BYTES = 10 * 1024 * 1024
MAX_NOTES = 10_000
MAX_ISSUES = 50
_SOURCE_INDEX = (
    "CREATE INDEX IF NOT EXISTS transfer_source ON transfer_origins(source_project,source_id)"
)
_ORIGINS = """
CREATE TABLE IF NOT EXISTS transfer_origins (
    local_id INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
    source_project TEXT NOT NULL, source_id INTEGER NOT NULL, digest BLOB UNIQUE NOT NULL
)
"""
FORMAT = "contextdock.notes.v1"
_FIELDS = {"origin", "agent", "kind", "body", "files", "to_agent", "created_at"}
# Also catch common local paths pasted into prose. Review text before sharing.
_LOCAL_PATH = re.compile(
    r"(?<![A-Za-z0-9._/-])(?:[A-Z]:[\\/]|file://|\\\\[^\\\s]+\\|~/|"
    r"/(?:home|Users|root|tmp|workspace|private|var|mnt)/)",
    re.IGNORECASE,
)


def _has_origins(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transfer_origins'"
        ).fetchone()
        is not None
    )


def annotate_origins(db: sqlite3.Connection, notes: list[dict]) -> None:
    """Expose provenance on imported notes without changing the existing notes schema."""
    if not notes or not _has_origins(db):
        return
    by_id = {n["id"]: n for n in notes}
    ids = list(by_id)
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        params = ",".join("?" for _ in chunk)
        for local_id, project, original in db.execute(
            "SELECT local_id,source_project,source_id FROM transfer_origins "
            f"WHERE local_id IN ({params})",
            chunk,
        ):
            by_id[local_id]["origin"] = {"project": project, "id": original}


def _project(label: str) -> str:
    if clean(label, "project", 255) != label:
        raise ValueError("Invalid source project name")
    # isprintable() rejects normal Unicode spaces and the joiners used in
    # emoji and scripts such as Persian. Keep their exact spelling in the
    # origin and digest, but check the visible text for unsafe labels too.
    visible = label.replace("\u200c", "").replace("\u200d", "")
    if (
        any(not c.isprintable() and unicodedata.category(c) != "Zs" for c in visible)
        or re.search(r"[/\\]", visible)
        or clean(visible, "project", 255) in (".", "..")
    ):
        raise ValueError("Invalid source project name")
    return label


class _UnsafeNote(ValueError):
    """Only shareability failures may be skipped. Malformed notes abort the operation."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason.replace("_", " "))


def _guard_location(body: str):
    if _LOCAL_PATH.search(body):
        raise _UnsafeNote("local_file_path")


def _timestamp(value):
    stamp = clean(value, "timestamp", 40)
    try:
        canonical = datetime.fromisoformat(stamp).isoformat(timespec="milliseconds")
    except ValueError:
        raise ValueError("Invalid UTC timestamp") from None
    if canonical != value or not stamp.endswith("+00:00"):
        raise ValueError("Invalid UTC timestamp")


def _validate(note: dict) -> None:
    if not isinstance(note, dict) or note.keys() != _FIELDS:
        raise ValueError("Invalid note fields")
    origin = note["origin"]
    if not isinstance(origin, dict) or origin.keys() != {"project", "id"}:
        raise ValueError("Invalid note origin")
    _project(origin["project"])
    if type(origin["id"]) is not int or not 1 <= origin["id"] < 2**63:
        raise ValueError("Invalid note ID")
    if name(note["agent"]) != note["agent"] or note["kind"] not in KINDS:
        raise ValueError("Invalid note author or kind")
    target = note["to_agent"]
    if target is not None and name(target) != target:
        raise ValueError("Invalid note recipient")
    body = note["body"]
    paths = note["files"]
    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
        raise ValueError("Invalid project-relative file references")
    if not isinstance(body, str) or not body:
        raise ValueError("Invalid note text")
    if clean(body, "body", 4000) != body:
        raise ValueError("Invalid note text")
    _guard_location(body)
    if len(paths) > 20 or any(not p.isprintable() or p != p.strip() for p in paths):
        raise ValueError("Invalid project-relative file references")
    # Old bundles can contain ./ segments, repeated separators and aliases.
    # Normalize before computing the record digest, never before checking for
    # credentials or traversals. _files rejects unsafe paths in either form.
    try:
        note["files"] = _files(paths)
    except CredentialError:
        raise
    except ValueError as exc:
        raise _UnsafeNote("non_portable_reference") from exc
    _timestamp(note["created_at"])


def _encode(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def export_bundle(
    store: Store,
    path: Path,
    *,
    dry_run: bool = False,
    skip_unsafe: bool = False,
    notes_only: bool = False,
) -> dict:
    """Preview or export one snapshot. Omit flagged notes only on explicit request.

    This low-level API writes plaintext including project memory history
    unless dry_run or notes_only is set. Prompt for scope at the CLI boundary.
    Preview counts and digest describe the portable subset. No note data is
    printed, including when a credential is detected. A normal export still
    refuses to create any file if it encounters a flagged entry.
    """
    from . import project_memory, transfer_memory

    project_memory._project(store)
    project = _project(store.project)
    original = _project(store.origin_project)
    data = {"format": FORMAT, "project": project, "notes": []}
    size = flagged = 0
    issues = []
    keys, notes, imported = {}, {}, set()
    memories_skipped = 0
    with store._transaction() as db:
        with_memory = (
            not notes_only
            and project_memory._exists(db)
            and bool(db.execute("SELECT 1 FROM project_memories LIMIT 1").fetchone())
        )
        # Apply the limit after filtering. A SQL LIMIT could silently truncate
        # the snapshot if an unsafe note appeared before its last safe entry.
        cursor = db.execute("SELECT * FROM notes ORDER BY id")
        while rows := cursor.fetchmany(100):
            batch = [_note(row) for row in rows]
            annotate_origins(db, batch)
            for note in batch:
                local_id = note.pop("id")
                if "origin" in note:
                    imported.add(local_id)
                note.setdefault("origin", {"project": original, "id": local_id})
                try:
                    _validate(note)
                except (_UnsafeNote, CredentialError) as error:
                    if not (dry_run or skip_unsafe):
                        raise ValueError(
                            f"Cannot export note #{local_id} ({error}). "
                            "Review with --dry-run or omit flagged notes with --skip-unsafe."
                        ) from None
                    flagged += 1
                    if len(issues) < MAX_ISSUES:
                        issues.append({"id": local_id, "reason": error.reason})
                    continue
                raw = _encode(note)
                size += len(raw)
                if with_memory:
                    keys[local_id] = key = hashlib.sha256(raw).hexdigest()
                    notes[key] = note
                if size > MAX_BYTES or len(data["notes"]) >= MAX_NOTES:
                    raise ValueError("Journal exceeds the bundle size or note limit")
                data["notes"].append(note)
        if with_memory:
            data["format"] = transfer_memory.FORMAT
            data["memories"], memories_skipped = transfer_memory.collect(
                db, store, keys, notes, imported, allow_skip=dry_run or skip_unsafe, issues=issues
            )
    encoded = _encode(data) + b"\n"
    if len(encoded) > MAX_BYTES:
        raise ValueError("Bundle too large")
    result = {
        "project": project,
        "notes": len(data["notes"]),
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
    }
    if with_memory:
        result.update(
            format=data["format"],
            memories=len(data["memories"]),
            revisions=sum(m["revision"] for m in data["memories"]),
            memories_skipped=memories_skipped,
        )
    if dry_run or skip_unsafe:
        result.update(
            dry_run=dry_run,
            blocked=bool((flagged or memories_skipped) and not skip_unsafe),
            scanned=len(data["notes"]) + flagged,
            flagged=flagged + memories_skipped,
            skipped=flagged if skip_unsafe else 0,
            issues=issues,
            issues_truncated=len(issues) < flagged + memories_skipped,
            kinds=dict(Counter(n["kind"] for n in data["notes"])),
        )
    if dry_run:
        return result

    # Hard-link the completed file. Unlike replace(), this cannot overwrite an
    # existing file even if another writer publishes the same destination first.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return result


def _unique_pairs(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return result


def _load(path: Path, confirm=None) -> tuple[dict, str]:
    from . import transfer_memory

    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose a regular JSON file")
    with path.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Bundle too large")
    digest = hashlib.sha256(raw).hexdigest()
    if confirm is not None and (
        not isinstance(confirm, str)
        or not re.fullmatch("[0-9a-f]{64}", confirm)
        or not hmac.compare_digest(confirm, digest)
    ):
        raise ValueError("Bundle digest changed. Review with --dry-run before importing.")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (RecursionError, UnicodeError, json.JSONDecodeError):
        raise ValueError("Invalid UTF-8 JSON bundle") from None
    if not isinstance(data, dict) or data.get("format") not in (FORMAT, transfer_memory.FORMAT):
        raise ValueError("Unsupported context bundle")
    v2 = data["format"] == transfer_memory.FORMAT
    fields = {"format", "project", "notes"}
    if v2:
        fields.add("memories")
    if data.keys() != fields:
        raise ValueError("Invalid context bundle fields")
    _project(data["project"])
    if not isinstance(data["notes"], list) or len(data["notes"]) > MAX_NOTES:
        raise ValueError("Invalid note list or too many notes")
    for note in data["notes"]:
        _validate(note)
    if v2:
        notes = {hashlib.sha256(_encode(n)).hexdigest(): n for n in data["notes"]}
        transfer_memory.validate(data["memories"], notes)
    return data, digest


def inspect_bundle(path: Path) -> dict:
    """Validate the actual bytes and return only counts and the approved source name."""
    data, digest = _load(path)
    return _summary(data, digest)


def _summary(data, digest):
    memories = data.get("memories", [])
    return {
        "format": data["format"],
        "source": data["project"],
        "notes": len(data["notes"]),
        "sha256": digest,
        "memories": len(memories),
        "revisions": sum(m["revision"] for m in memories),
    }


def _existing_id(db, project, note, digest, has_origins):
    if has_origins:
        prior_id = db.execute(
            "SELECT local_id FROM transfer_origins WHERE digest=?", (digest,)
        ).fetchone()
        if prior_id:
            return prior_id[0]
    origin = note["origin"]
    if has_origins and note["files"]:
        # v0.2 hashed the literal spellings of relative paths. Its stored digest
        # can differ even when the canonical note is identical. Never trust a
        # matching project name and ID alone, or rewrite old hashes on a preview.
        matches = db.execute(
            "SELECT n.* FROM transfer_origins o JOIN notes n ON n.id=o.local_id "
            "WHERE o.source_project=? AND o.source_id=?",
            (origin["project"], origin["id"]),
        )
        for row in matches:
            prior = _note(row)
            prior.pop("id")
            if {**prior, "origin": origin} == note:
                return row["id"]
    # A note may have been exported from here and brought back via a different
    # project. Compare the original content, since names and IDs can collide.
    if origin["project"] != project:
        return None
    row = db.execute("SELECT * FROM notes WHERE id=?", (origin["id"],)).fetchone()
    if not row:
        return None
    local = _note(row)
    annotate_origins(db, [local])
    local.pop("id")
    local.setdefault("origin", origin)
    return row["id"] if local == note else None


def import_bundle(
    store: Store,
    path: Path,
    *,
    dry_run: bool = False,
    confirm: str | None = None,
    include_digest: bool = False,
) -> dict:
    """Merge one validated snapshot. Never execute or claim transferred tasks."""
    from . import project_memory, transfer_memory

    project_memory._project(store)
    data, checksum = _load(path, confirm)
    imported = 0
    ids = {}
    written = set()
    extra = {"sha256": checksum} if include_digest else {}
    with store._transaction(write=not dry_run) as db:
        has_origins = _has_origins(db)
        if has_origins and not dry_run:
            db.execute(_SOURCE_INDEX)
        for note in data["notes"]:
            digest = hashlib.sha256(_encode(note)).digest()
            key = digest.hex()
            if key in ids:
                continue
            existing = _existing_id(db, store.origin_project, note, digest, has_origins)
            if existing is not None:
                ids[key] = existing
                continue
            imported += 1
            if dry_run:
                ids[key] = -1
                continue
            if not has_origins:
                db.execute(_ORIGINS)
                db.execute(_SOURCE_INDEX)
                has_origins = True
            new_id = db.execute(
                "INSERT INTO notes(agent,kind,body,files,to_agent,created_at) VALUES(?,?,?,?,?,?)",
                (
                    note["agent"],
                    note["kind"],
                    note["body"],
                    json.dumps(note["files"], ensure_ascii=False),
                    note["to_agent"],
                    note["created_at"],
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO transfer_origins(local_id,source_project,source_id,digest) VALUES(?,?,?,?)",
                (new_id, note["origin"]["project"], note["origin"]["id"], digest),
            )
            ids[key] = new_id
            written.add(key)
        if "memories" in data:
            extra = _summary(data, checksum)
            extra.update(
                transfer_memory.merge(db, store, data["memories"], ids, written, dry_run=dry_run)
            )
            if not dry_run and not imported and extra["revisions_imported"]:
                # An earlier notes-only import may already own every journal
                # pointer. Advance the event cursor even for memory-only deltas.
                store._add(db, "Imported project memory revisions", "progress", [])
    return {
        **extra,
        "project": store.project,
        "source": data["project"],
        "notes": len(data["notes"]),
        "imported": imported,
        "skipped": len(data["notes"]) - imported,
        "dry_run": dry_run,
    }
