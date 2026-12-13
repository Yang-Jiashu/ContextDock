"""Private, explicitly approved imports. DocThinker owns its format and runtime.

The optional Python adapter only sees a snapshot. The standalone distribution
can consume a research memory export without importing any DocThinker code.
"""

import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

from . import personal

_DB_LIMIT = 128 * 1024 * 1024
_JSON_LIMIT = 2 * 1024 * 1024
_BATCH = 100
_KINDS = {
    "user_preference": "preference",
    "feedback_rule": "preference",
    "project_state": "note",
    "reference_pointer": "note",
    "reasoning_trace": "experience",
    "insight": "finding",
}


def register(commands):
    bridge = commands.add_parser("docthinker", help="Review and import private DocThinker memories")
    sub = bridge.add_subparsers(dest="action", required=True)
    for action in ("preview", "import"):
        op = sub.add_parser(action)
        op.add_argument("source", type=Path, help="Long-horizon SQLite database or research JSON")
        op.add_argument(
            "--scope", required=True, choices=["user", "project", "session", "research"]
        )
        op.add_argument("--session", help="Exact session ID for session or research scope")
        op.add_argument("--query", help="DocThinker recall query or research text filter")
        op.add_argument(
            "--cognitions", action="store_true", help="Select evidence-backed DocThinker inferences"
        )
        op.add_argument("--limit", type=int, default=20, help="Number of candidates (1–100)")
        op.add_argument("--offset", type=int, default=0, help="Skip earlier candidates")
        op.add_argument(
            "--id", action="append", dest="ids", help="Select by source ID (repeatable)"
        )
        op.add_argument("--vault", action="store_true", help="Target your existing encrypted space")
        if action == "import":
            op.add_argument("--confirm", required=True, metavar="DIGEST", help="From preview")


def _hash(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _text(value, label, size):
    value = personal._checked(value, label, size)
    if any(not c.isprintable() and c not in "\r\n\t\u200d" for c in value):
        raise ValueError(f"Unsafe character in {label}")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError(f"Invalid Unicode in {label}") from None
    return value


def _identifier(value, label="source ID"):
    if _text(value, label, 128) != value or not value.isprintable():
        raise ValueError(f"Invalid {label}.")
    return value


def _snapshot(path, copy):
    # Opening even a read-only WAL database may create shared-memory files
    # next to it. Copy the closed database and its WAL first. Never follow
    # a sibling link or allow third-party migrations on the original.
    wal = Path(str(path) + "-wal")

    def signature():
        if os.path.lexists(str(path) + "-journal"):
            raise ValueError("Close the source before reading the database.")
        files = [path]
        if os.path.lexists(wal):
            files.append(wal)
        result = {}
        for p in files:
            if p.is_symlink() or not p.is_file():
                raise ValueError("Use a trusted regular SQLite database.")
            st = p.stat()
            result[p] = (st.st_ino, st.st_size, st.st_mtime_ns)
        if sum(v[1] for v in result.values()) > _DB_LIMIT:
            raise ValueError("Database and WAL exceed 128 MiB.")
        return result

    start = signature()
    for p in start:
        dst = copy if p == path else Path(str(copy) + "-wal")
        shutil.copyfile(p, dst)
    if signature() != start:
        raise ValueError("DocThinker changed during snapshot. Stop it and retry.")
    with closing(sqlite3.connect(copy)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        if not db.execute(
            "SELECT 1 FROM sqlite_schema WHERE name='long_horizon_memories' AND type='table'"
        ).fetchone():
            raise ValueError("Expected a DocThinker long-horizon database.")


def _long_horizon(path, args):
    try:
        # Optional local installation only, excluded from frozen distributions.
        backend = import_module("docthinker.memory_core").SQLiteLongHorizonBackend
    except (ImportError, AttributeError):
        raise ValueError(
            "Install DocThinker separately in the same Python environment for SQLite imports. Research JSON needs no optional dependency."
        ) from None
    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp) / "source.db"
        _snapshot(path, snapshot)
        # Some versions create WAL files and record migrations in __init__.
        # Release cursors before TemporaryDirectory cleanup on Windows.
        try:
            client = backend(snapshot)
            count = args.offset + args.limit + 1
            if args.query or args.cognitions:
                # retrieve_cognitions also excludes retired evidence.
                retrieve = client.retrieve_cognitions if args.cognitions else client.retrieve
                rows = retrieve(
                    args.session,
                    args.query or "",
                    scopes=[args.scope],
                    top_k=count,
                    min_confidence=0.0,
                )
            else:
                rows = client.list_insights(args.session, scope=args.scope, limit=count)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            sqlite3.Error,
            OverflowError,
            RuntimeError,
        ):
            raise ValueError(
                "DocThinker could not read this source. Check the version and database."
            ) from None
        finally:
            import gc

            gc.collect()
    for row in rows:
        if (
            not isinstance(row, dict)
            or row.get("scope") != args.scope
            or row.get("status") != "active"
            or (row.get("layer") == "cognition") != args.cognitions
        ):
            raise ValueError("DocThinker returned an inactive or out-of-scope record.")
    return rows, False


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Repeated key in research export.")
    return data


def _timestamp(value):
    if type(value) not in (int, float) or not 0 <= value <= 253402300799:
        raise ValueError("Invalid memory timestamp.")
    return value


def _research(path, args):
    with path.open("rb") as f:
        blob = f.read(_JSON_LIMIT + 1)
    if len(blob) > _JSON_LIMIT:
        raise ValueError("Research export exceeds 2 MiB. Export one page at a time.")
    try:
        data = json.loads(blob.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Expected a DocThinker research JSON export.") from None
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 2
        or data.get("session_id") != args.session
        or not isinstance(data.get("memories"), list)
        or len(data["memories"]) > _BATCH
    ):
        raise ValueError("Expected a DocThinker research memory page (schema 2) for this session.")
    now = time.time()
    eligible = []
    for row in data["memories"]:
        if not isinstance(row, dict) or row.get("session_id") != args.session:
            raise ValueError("Invalid research memory or mismatched session.")
        if (
            row.get("status") != "active"
            or row.get("confirmed_by_user") is not True
            or row.get("archived")
            or row.get("historical")
            or row.get("redacted")
            or row.get("recorded_until") is not None
            or _timestamp(row.get("valid_from", 0)) > now
            or (row.get("valid_until") is not None and _timestamp(row["valid_until"]) <= now)
        ):
            continue
        if row.get("kind") not in ("preference", "decision", "finding") or not isinstance(
            row.get("text"), str
        ):
            raise ValueError("Invalid research memory kind or text.")
        if "memory_id" in row and row["memory_id"] != row.get("id"):
            raise ValueError("Inconsistent source IDs.")
        if not args.query or args.query.casefold() in row["text"].casefold():
            eligible.append(row)
    return eligible, bool(data.get("next_cursor"))


def _inference(row):
    evidence = row.get("evidence")
    conditions = row.get("conditions")
    if (
        not isinstance(evidence, list)
        or not evidence
        or any(not isinstance(e, dict) or e.get("memory_status") != "active" for e in evidence)
        or not isinstance(conditions, list)
    ):
        raise ValueError("Cognition needs active evidence and valid conditions.")
    body = "DocThinker · Inference / 推断\n" + _text(row.get("statement"), "statement", 500)
    if conditions:
        body += "\nConditions / 条件\n" + "\n".join(
            "• " + _text(value, "condition", 500) for value in conditions
        )
    return {
        "body": _text(body, "memory", 500),
        "kind": "finding",
        "evidence_ids": [_identifier(e.get("memory_id")) for e in evidence],
    }


def _candidate(row, scope):
    research = scope == "research"
    version = row.get("revision" if research else "version")
    if type(version) is not int or not 1 <= version < 2**63:
        raise ValueError("Invalid source revision.")
    until = None
    if research and row.get("valid_until") is not None:
        try:
            until = datetime.fromtimestamp(row["valid_until"], UTC).isoformat()
        except (OSError, OverflowError, ValueError):
            raise ValueError("Invalid memory expiry.") from None
    result = {
        "id": _identifier(row.get("id")),
        "version": version,
        "valid_until": until,
    }
    if not research and row.get("layer") == "cognition":
        result.update(_inference(row))
    else:
        result["body"] = _text(row.get("text" if research else "summary"), "memory", 500)
        result["kind"] = row["kind"] if research else _KINDS.get(row.get("kind"), "note")
    if row.get("recall_origin") in ("direct", "graph"):
        result["match"] = row["recall_origin"]
    return result


def _target(args, source):
    from . import backup, vault

    plain = backup._personal(args.home)
    if not args.vault and vault.exists(args.home):
        raise ValueError(
            "An encrypted space exists. Use --vault to avoid creating a plaintext copy."
        )
    target = plain.with_suffix(".cdvault") if args.vault else plain
    suffixes = ("", ".lock") if args.vault else ("", "-wal", "-journal", "-shm")
    for suffix in suffixes:
        p = Path(str(target) + suffix)
        if os.path.lexists(p) and (
            p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 or p.samefile(source)
        ):
            raise ValueError("Use a separate, unlinked private destination.")
    return target


def _review(args):

    if getattr(args, "explicit_project", False):
        raise ValueError("DocThinker imports target your private space. Omit --project.")
    if not 1 <= args.limit <= _BATCH:
        raise ValueError("Use --limit 1..100.")
    if not 0 <= args.offset < 2**31:
        raise ValueError("Use a nonnegative --offset below 2^31.")
    if args.scope == "research" and args.cognitions:
        raise ValueError("Cognitions require a long-horizon database.")
    if args.scope in {"session", "research"}:
        args.session = _identifier(args.session, "--session")
    elif args.session is not None:
        raise ValueError("--session only applies to session and research scope.")
    if args.query is not None:
        args.query = _text(args.query, "query", 500)
    source = args.source.expanduser()
    if source.is_symlink() or not source.is_file():
        raise ValueError("Select a regular local DocThinker source file.")
    source = source.resolve()
    target = _target(args, source)
    rows, more = (_research if args.scope == "research" else _long_horizon)(source, args)
    ids = set(args.ids or [])
    if len(ids) != len(args.ids or []):
        raise ValueError("Duplicate --id.")
    page = rows[args.offset : args.offset + args.limit]
    chosen = [
        _candidate(row, args.scope) for row in page if not ids or _identifier(row.get("id")) in ids
    ]
    found = {item["id"] for item in chosen}
    if len(found) != len(chosen) or (ids and ids != found):
        raise ValueError("Missing or duplicate active source ID. Check scope, query and limit.")
    review = {
        "scope": args.scope,
        "session": args.session,
        "target": "vault" if args.vault else "personal",
        "items": chosen,
        "more": more or len(rows) > args.offset + args.limit,
    }
    binding = [str(source), str(target), review]
    return {**review, "digest": _hash(binding)}


def _item_digest(item):
    valid = item["valid_until"]
    expiry = datetime.fromisoformat(valid).timestamp() if valid else None
    return _hash([item["body"], item["kind"], expiry])


def _commit(store, review):
    from . import memory_lifecycle

    if not store.isolated:
        raise ValueError("A private workspace is required.")
    imported = []
    with personal._private(store, write=True) as db:
        db.execute(personal._MEMORY)
        db.execute(personal._DOCTHINKER)
        batch = {
            _hash([review["scope"], review["session"], item["id"]]): item
            for item in review["items"]
        }
        sources = db.execute(
            "SELECT * FROM personal_docthinker_sources WHERE origin IN ("
            + ",".join("?" for _ in batch)
            + ")",
            tuple(batch),
        )
        previous = {row["origin"]: row for row in sources}
        ids = [row["memory_id"] for row in previous.values()]
        current = {m["id"]: m for m in memory_lifecycle.library_db(db, ids)}
        for origin, item in batch.items():
            row = previous.get(origin)
            payload = {key: item[key] for key in ("body", "kind", "valid_until")}
            digest = _item_digest(item)
            if (
                payload["valid_until"]
                and datetime.fromisoformat(payload["valid_until"]).timestamp() <= time.time()
            ):
                raise ValueError("Source expired. Preview again.")
            if row:
                old = current[row["memory_id"]]
                if (
                    old["status"] != "active"
                    or _item_digest(old) != row["digest"]
                    or item["version"] < row["source_version"]
                    or (item["version"] == row["source_version"] and digest != row["digest"])
                ):
                    raise ValueError(
                        "Local edit, inactive memory or conflicting source revision. No changes made."
                    )
                mid = old["id"]
                action = "unchanged"
                if digest != row["digest"]:
                    memory_lifecycle.revise_db(
                        db, memory_id=mid, expected_revision=old["revision"], **payload
                    )
                    action = "revised"
                db.execute(
                    "UPDATE personal_docthinker_sources SET source_version=?,digest=? WHERE memory_id=?",
                    (item["version"], digest, mid),
                )
            else:
                saved = personal._remember(
                    db, request_id="docthinker-" + origin, imported=True, **payload
                )
                mid = saved["id"]
                db.execute(
                    "INSERT INTO personal_docthinker_sources(memory_id,origin,scope,source_id,source_version,digest) VALUES(?,?,?,?,?,?)",
                    (mid, origin, review["scope"], item["id"], item["version"], digest),
                )
                action = "created"
            imported.append({"source_id": item["id"], "memory_id": mid, "action": action})
    return {"target": review["target"], "items": imported}


def run(args):
    from . import assistant, vault

    if args.vault and args.action == "import":
        from .cli import _passphrase

        # Re-read the approved source *after* waiting for the user.
        passphrase = _passphrase(args.lang, confirm=False, vault=True)
    review = _review(args)
    if args.action == "preview":
        return review
    if not args.confirm.isascii() or not hmac.compare_digest(args.confirm, review["digest"]):
        raise ValueError("Source or destination changed. Preview again before importing.")
    if not review["items"]:
        raise ValueError("No matching active memories to import.")
    _target(args, args.source.expanduser().resolve())
    store = (
        vault.open_workspace(args.home, passphrase)
        if args.vault
        else assistant.workspace(None, args.home)
    )
    try:
        return _commit(store, review)
    finally:
        store.close()
