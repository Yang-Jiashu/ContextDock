"""Portable project memory. No personal tables, request hashes or active claims."""

import re
from itertools import groupby

from . import project_memory as pm
from .store import CredentialError, name
from .transfer import (
    MAX_BYTES,
    MAX_ISSUES,
    _encode,
    _guard_location,
    _timestamp,
    _UnsafeNote,
)

FORMAT = "contextdock.project.v2"
_LIMIT = 10_000
_ID = re.compile("[0-9a-f]{64}")
_POINTER = re.compile(
    r"Project memory #([1-9][0-9]{0,18}) · v([1-9][0-9]{0,18}) · "
    r"(published|corrected|archived|restored)"
)
_HEAD = {"origin", "created_by", "created_at", "revision", "versions"}
_VERSION = {
    "revision",
    "body",
    "kind",
    "source_note",
    "valid_until",
    "archived",
    "editor",
    "updated_at",
    "event_note",
}


def _table(db, table):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        is not None
    )


def _pointer(note):
    if note["kind"] == "progress" and not note["files"] and not note["to_agent"]:
        return _POINTER.fullmatch(note["body"])
    return None


def _reference(value, notes):
    if value is None:
        return None
    if not isinstance(value, str) or value not in notes:
        raise ValueError("Invalid memory note reference")
    return notes[value]


def _check(item, notes, pointers):
    if not isinstance(item, dict) or item.keys() != _HEAD:
        raise ValueError("Invalid project memory fields")
    origin, versions = item["origin"], item["versions"]
    if not isinstance(origin, str) or not _ID.fullmatch(origin):
        raise ValueError("Invalid project memory identity")
    if not isinstance(versions, list) or len(versions) != pm._number(item["revision"]):
        raise ValueError("Missing memory revisions")
    _timestamp(item["created_at"])
    if name(item["created_by"]) != item["created_by"]:
        raise ValueError("Invalid memory author")
    for i, row in enumerate(versions, start=1):
        if not isinstance(row, dict) or row.keys() != _VERSION or pm._number(row["revision"]) != i:
            raise ValueError("Invalid memory revision sequence")
        if type(row["archived"]) is not bool or row["kind"] not in pm.KINDS:
            raise ValueError("Invalid memory type or archive flag")
        if name(row["editor"]) != row["editor"]:
            raise ValueError("Invalid memory editor")
        if i == 1:
            if (
                row["archived"]
                or item["created_at"] != row["updated_at"]
                or item["created_by"] != row["editor"]
            ):
                raise ValueError("Invalid memory creation")
        elif row["kind"] != versions[0]["kind"] or row["source_note"] != versions[0]["source_note"]:
            raise ValueError("Invalid revision metadata")
        _timestamp(row["updated_at"])
        if row["valid_until"] is not None:
            _timestamp(row["valid_until"])
        _reference(row["source_note"], notes)
        event = _reference(row["event_note"], notes)
        if event:
            marker = _pointer(event)
            if (
                not marker
                or int(marker[2]) != i
                or event["agent"] != row["editor"]
                or (marker[3] == "published") != (i == 1)
                or (
                    marker[3] == "archived" and (not row["archived"] or versions[i - 2]["archived"])
                )
                or (marker[3] == "restored" and row["archived"])
                or (marker[3] == "corrected" and versions[i - 2]["archived"] != row["archived"])
                or row["event_note"] in pointers
            ):
                raise ValueError("Invalid memory journal event")
            pointers.add(row["event_note"])
        body = row["body"]
        if not isinstance(body, str) or not body:
            raise ValueError("Invalid memory text")
        if pm._checked(body, "memory", 1000) != body:
            raise ValueError("Invalid memory text")
        _guard_location(body)


def validate(memories, notes):
    """Check every revision, including hidden and expired text, before opening a write transaction."""
    if not isinstance(memories, list) or len(memories) > _LIMIT:
        raise ValueError("Invalid project memory list")
    origins = set()
    pointers = set()
    count = 0
    for item in memories:
        _check(item, notes, pointers)
        count += item["revision"]
        if count > _LIMIT or item["origin"] in origins:
            raise ValueError("Too many revisions or duplicate memory identity")
        origins.add(item["origin"])


def _identities(db, store):
    # Legacy heads predate portable IDs. Derive the same key for a preview,
    # an initial export and a returning import without writing on a dry run.
    mapping = {}
    if _table(db, "project_memory_ids"):
        mapping = dict(db.execute("SELECT origin,memory_id FROM project_memory_ids"))
    bound = set(mapping.values())
    for head in db.execute("SELECT * FROM project_memories"):
        if head["id"] not in bound:
            key = pm._native_id(store, head)
            if key in mapping:
                raise ValueError("Ambiguous project memory identity")
            mapping[key] = head["id"]
    return mapping


def _pointers(db, keys, notes, imported):
    """Index native events and unambiguous v2.0.0 pointers in a read-only snapshot."""
    index = {}
    first = None
    if _table(db, "project_memory_events"):
        for row in db.execute("SELECT * FROM project_memory_events ORDER BY note_id"):
            first = first or row["note_id"]
            if row["revision"] is not None:
                index[row["memory_id"], row["revision"]] = keys.get(row["note_id"])
    for local, digest in keys.items():
        if (first and local >= first) or local in imported:
            continue
        marker = _pointer(notes[digest])
        if marker:
            key = int(marker[1]), int(marker[2])
            index[key] = digest if key not in index else None
    return index


def collect(db, store, keys, notes, imported, *, allow_skip, issues):
    """Project memory is omitted as a whole if any version or its source is unsafe."""
    ids = {ident: key for key, ident in _identities(db, store).items() if ident is not None}
    events = _pointers(db, keys, notes, imported)
    rows = db.execute(
        "SELECT m.id,m.created_by,m.created_at,m.revision AS head,v.* "
        "FROM project_memories m LEFT JOIN project_memory_versions v ON m.id=v.memory_id "
        "ORDER BY m.id,v.revision"
    )
    output = []
    pointers = set()
    skipped = count = size = 0
    for ident, group in groupby(rows, key=lambda r: r["id"]):
        versions = []
        missing = False
        for raw in group:
            count += 1
            if count > _LIMIT:
                raise ValueError("Too many memory revisions for one bundle")
            if raw["archived"] not in (0, 1):
                raise ValueError("Invalid memory version in local storage")
            record = {k: raw[k] for k in _VERSION if k != "event_note"}
            record["archived"] = bool(raw["archived"])
            source = raw["source_note"]
            if source is not None:
                record["source_note"] = keys.get(source)
                missing |= source not in keys
            record["event_note"] = events.get((ident, raw["revision"]))
            versions.append(record)
            size += len(_encode(record))
            if size > MAX_BYTES:
                raise ValueError("Project memory exceeds bundle size limit")
        item = {
            "origin": ids[ident],
            "created_by": raw["created_by"],
            "created_at": raw["created_at"],
            "revision": raw["head"],
            "versions": versions,
        }
        try:
            if missing:
                raise _UnsafeNote("source_note_excluded")
            _check(item, notes, pointers)
        except (_UnsafeNote, CredentialError) as error:
            if not allow_skip:
                raise ValueError(
                    f"Cannot export project memory #{ident} ({error}). "
                    "Review with --dry-run or omit flagged memories with --skip-unsafe."
                ) from None
            skipped += 1
            if len(issues) < MAX_ISSUES:
                issues.append({"memory_id": ident, "reason": error.reason})
            continue
        output.append(item)
    return output, skipped


def _version(row, note_ids):
    return (
        row["revision"],
        row["body"],
        row["kind"],
        note_ids[row["source_note"]] if row["source_note"] else None,
        row["valid_until"],
        int(row["archived"]),
        row["editor"],
        row["updated_at"],
    )


def _prefix(db, ident, item, ids):
    """An incoming snapshot may extend, but cannot rewrite, the local revision chain."""
    head = pm._current(db, ident)
    if head["created_at"] != item["created_at"] or head["created_by"] != item["created_by"]:
        return False
    common = min(head["revision"], item["revision"])
    cursor = db.execute(
        "SELECT revision,body,kind,source_note,valid_until,archived,editor,updated_at "
        "FROM project_memory_versions WHERE memory_id=? AND revision<=? ORDER BY revision",
        (ident, common),
    )
    return all(
        tuple(r) == _version(v, ids) for r, v in zip(cursor, item["versions"][:common], strict=True)
    )


def _write(db, ident, item, start, ids, imported):
    for sql in (pm._HEADS, pm._VERSIONS, pm._KEYS, pm._EVENTS, pm._IDS):
        db.execute(sql)
    if ident is None:
        ident = db.execute(
            "INSERT INTO project_memories(revision,created_by,created_at) VALUES (?,?,?)",
            (item["revision"], item["created_by"], item["created_at"]),
        ).lastrowid
    else:
        db.execute("UPDATE project_memories SET revision=? WHERE id=?", (item["revision"], ident))
    db.execute("INSERT OR IGNORE INTO project_memory_ids VALUES(?,?)", (item["origin"], ident))
    for row in item["versions"][start:]:
        db.execute(
            "INSERT INTO project_memory_versions VALUES(?,?,?,?,?,?,?,?,?)",
            (ident, *_version(row, ids)),
        )
        event = row["event_note"]
        if event and (
            event in imported
            or (
                _table(db, "transfer_origins")
                and db.execute(
                    "SELECT 1 FROM transfer_origins WHERE local_id=? AND digest=?",
                    (ids[event], bytes.fromhex(event)),
                ).fetchone()
            )
        ):
            # Include a previously imported v1 event with the same digest, but
            # never a local lookalike or an event already attached elsewhere.
            db.execute(
                "INSERT OR IGNORE INTO project_memory_events VALUES(?,?,?)",
                (ids[event], ident, row["revision"]),
            )

    from .project_search import refresh

    refresh(db, ident)


def merge(db, store, memories, ids, imported, *, dry_run):
    existing = _identities(db, store) if pm._exists(db) else {}
    additions = updates = revisions = skipped = clashes = 0
    conflicts = []
    for item in memories:
        key = item["origin"]
        ident = existing.get(key)
        start = 0
        if key in existing:
            if ident is None or not _prefix(db, ident, item, ids):
                clashes += 1
                if len(conflicts) < MAX_ISSUES:
                    conflicts.append(
                        {
                            "origin": key,
                            "local_id": ident,
                            "reason": "forgotten" if ident is None else "diverged",
                        }
                    )
                continue
            start = pm._current(db, ident)["revision"]
            if item["revision"] <= start:
                skipped += 1
                continue
            updates += 1
        else:
            additions += 1
        revisions += item["revision"] - start
        if not dry_run:
            _write(db, ident, item, start, ids, imported)
    if clashes and not dry_run:
        raise ValueError(
            f"{clashes} project memory conflict(s). No changes imported. "
            "Review with --dry-run before retrying."
        )
    return {
        "memories_imported": additions,
        "memories_updated": updates,
        "revisions_imported": revisions,
        "memories_skipped": skipped,
        "conflicts": clashes,
        "conflict_details": conflicts,
        "blocked": bool(clashes),
    }
