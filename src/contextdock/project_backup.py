"""Authenticated, portable project snapshots. Never restore executable schema or leases."""

import hashlib
import json
import os
import re
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from . import backup_crypto, project_memory, transfer
from .store import _CLAIMS, _TASK_REQUESTS, KINDS, _files, name

_MAGIC = b"CDPJENC\x01"
_FORMAT = "contextdock.project.backup.v2"
_LEGACY = "contextdock.project.backup.v1"
_LINE_LIMIT = 1024 * 1024
_INVALID = "Invalid or incomplete ContextDock project backup."
_SEQUENCES = ("notes", "tasks", "project_memories")
# Read and write only these named columns, in dependency order. In particular,
# carry past claim identities for replay protection but never their worker tokens.
_COLUMNS = {
    "notes": "id,agent,kind,body,files,to_agent,created_at,request_id",
    "tasks": "id,title,status,owner,created_by,summary,updated_at,revision,files,"
    "to_agent,handoff_id,request_id,task_version",
    "task_requests": "task_id,creation",
    "task_claims": "task_id,agent,revision,repeated",
    "transfer_origins": "local_id,source_project,source_id,digest",
    "project_memories": "id,revision,created_by,created_at",
    "project_memory_versions": "memory_id,revision,body,kind,source_note,valid_until,"
    "archived,editor,updated_at",
    "project_memory_requests": "key,memory_id",
    "project_memory_ids": "origin,memory_id",
    "project_memory_events": "note_id,memory_id,revision",
}
_BLOBS = {"transfer_origins": 3, "project_memory_requests": 0}
_INTEGER = {
    "id",
    "task_id",
    "creation",
    "revision",
    "handoff_id",
    "task_version",
    "source_note",
    "memory_id",
    "local_id",
    "source_id",
    "note_id",
}


def _file(store, path, passphrase, *, restoring):
    if store is not None:
        project_memory._project(store)
    if not isinstance(passphrase, str) or len(passphrase.strip()) < 12:
        raise ValueError("Use a project backup passphrase of at least 12 characters.")
    path = Path(path).expanduser().absolute()
    if not path.name or path.name in (".", "..") or path.is_symlink():
        raise ValueError("Choose a regular project backup file.")
    path = path.parent.resolve() / path.name
    if store is not None and (
        path == store.path
        or any(path == Path(str(store.path) + suffix) for suffix in ("-wal", "-shm", "-journal"))
    ):
        raise ValueError("Use a file separate from the project journal.")
    if restoring:
        if not path.is_file():
            raise ValueError("No regular project backup file found.")
    elif os.path.lexists(path):
        raise ValueError("Destination already exists.")
    return path


def _checked(table, row):
    columns = _COLUMNS[table].split(",")
    if type(row) is not list or len(row) != len(columns):
        raise ValueError(_INVALID)
    for key, item in zip(columns, row, strict=True):
        if item is None:
            # The receiving schema additionally enforces its NOT NULL declarations.
            if key in ("id", "task_id", "local_id", "note_id", "task_version"):
                raise ValueError(_INVALID)
        elif key in _INTEGER:
            if type(item) is not int or not 0 < item < 2**63:
                raise ValueError(_INVALID)
        elif key in ("archived", "repeated"):
            if type(item) is not int or item not in (0, 1):
                raise ValueError(_INVALID)
        elif not isinstance(item, str) or "\0" in item:
            raise ValueError(_INVALID)
        elif key in ("created_at", "updated_at"):
            transfer._timestamp(item)
        elif key == "source_project":
            transfer._project(item)
        elif key in ("agent", "owner", "created_by", "editor", "to_agent"):
            if name(item) != item:
                raise ValueError(_INVALID)
        elif key == "files":
            paths = json.loads(item)
            if not isinstance(paths, list):
                raise ValueError(_INVALID)
            _files(paths)
        elif (
            key == "kind"
            and item not in (KINDS if table == "notes" else project_memory.KINDS)
            or key in ("key", "digest", "origin")
            and not re.fullmatch("[0-9a-f]{64}", item)
            or key == "valid_until"
            and project_memory._deadline(item) != item
        ):
            raise ValueError(_INVALID)
    if table == "tasks":
        task = dict(zip(columns, row, strict=True))
        if task["status"] not in ("open", "claimed", "done") or (
            (task["status"] == "open") != (task["owner"] is None)
        ):
            raise ValueError(_INVALID)
    return row


def _write(stream, record):
    data = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    if len(data) > _LINE_LIMIT:
        raise ValueError("A project record is too large to back up.")
    stream.write(data)


def _read(stream):
    line = stream.readline(_LINE_LIMIT + 1)
    if len(line) > _LINE_LIMIT or not line.endswith(b"\n"):
        raise ValueError(_INVALID)
    return json.loads(line.decode("utf-8"))


def _stats(db, counts):
    if (
        counts["project_memories"]
        and db.execute(
            "SELECT 1 FROM project_memories m LEFT JOIN project_memory_versions v "
            "ON m.id=v.memory_id GROUP BY m.id HAVING count(v.revision)<>m.revision "
            "OR min(v.revision)<>1 OR max(v.revision)<>m.revision LIMIT 1"
        ).fetchone()
    ):
        raise ValueError(_INVALID)
    if (
        db.execute("PRAGMA foreign_key_check").fetchone()
        or db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"
    ):
        raise ValueError(_INVALID)
    return {
        "notes": counts["notes"],
        "tasks": counts["tasks"],
        "memories": counts["project_memories"],
        "revisions": counts["project_memory_versions"],
        "reopened": db.execute("SELECT count(*) FROM tasks WHERE status='claimed'").fetchone()[0],
    }


def _scope(store):
    # Distinguish even two empty, identically named source journals. Do not
    # disclose the path, local workspace ID, or presence of private records.
    meta = store.path.stat()
    identity = f"project-v2/{store.workspace_id}/{meta.st_dev}/{meta.st_ino}"
    return hashlib.sha256(identity.encode()).hexdigest()


def _dump(store, stream):
    with store._transaction() as db:
        db.execute("PRAGMA trusted_schema=OFF")
        counts = _records(db, stream, store.origin_project, _scope(store))
        return _stats(db, counts)


def _fingerprint(db, origin, scope):
    # Hash the exact shared archive, excluding worker leases, temporary
    # indexes and all private tables. Never write those rows into its companion.
    digest = hashlib.sha256()

    class Sink:
        write = staticmethod(digest.update)

    _records(db, Sink, origin, scope)
    return digest.hexdigest()


def _records(db, stream, origin, scope):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # The original project label participates in note deduplication and
    # pre-v2.1 memory identities even when the new checkout has another name.
    _write(stream, [_FORMAT, transfer._project(origin), scope])
    counts = {}
    for table, columns in _COLUMNS.items():
        count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0
        _write(stream, [table, count])
        counts[table] = count
        if not count:
            continue
        # Stable order binds the private companion to the exported rows, even
        # if the source and destination have different physical row order.
        order = "1,2" if table in ("task_claims", "project_memory_versions") else "1"
        for record in db.execute(f"SELECT {columns} FROM {table} ORDER BY {order}"):
            row = list(record)
            if table in _BLOBS:
                index = _BLOBS[table]
                if not isinstance(row[index], bytes):
                    raise ValueError(_INVALID)
                row[index] = row[index].hex()
            _write(stream, _checked(table, row))
    sequences = dict(db.execute("SELECT name,seq FROM sqlite_sequence"))
    _write(stream, [sequences.get(t, 0) for t in _SEQUENCES])
    return counts


def save(store, path, passphrase):
    """Encrypt a single consistent read, publishing atomically without overwrites."""
    path = _file(store, path, passphrase, restoring=False)
    try:
        with (
            TemporaryDirectory(dir=store.path.parent) as scratch,
            TemporaryDirectory(dir=path.parent) as stage,
        ):
            plain = Path(scratch) / "data"
            with open(plain, "xb", opener=backup_crypto._private) as stream:
                counts = _dump(store, stream)
            sealed = Path(stage) / "encrypted"
            backup_crypto.seal(plain, sealed, passphrase, magic=_MAGIC)
            os.link(sealed, path)
    except FileExistsError:
        raise ValueError("Destination already exists.") from None
    except (sqlite3.Error, UnicodeError, RecursionError):
        raise ValueError("Cannot verify the project journal.") from None
    return {"path": str(path), **counts}


def _prepare(db, origin):
    db.execute("PRAGMA trusted_schema=OFF")
    # Require a newly initialized project. Even deleted rows, a worker session,
    # or an existing private library disqualify it as a restore target.
    core = {"notes", "tasks", "dispatches", "sqlite_sequence"}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    extra_schema = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='view' OR "
        "(type='trigger' AND name<>'task_version_changed') LIMIT 1"
    ).fetchone()
    if (
        extra_schema
        or tables != core
        or any(db.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in core)
    ):
        raise ValueError("Restore requires an empty project. Select a new project or data home.")
    for ddl in (
        _TASK_REQUESTS,
        _CLAIMS,
        transfer._ORIGINS,
        transfer._SOURCE_INDEX,
        project_memory._HEADS,
        project_memory._VERSIONS,
        project_memory._KEYS,
        project_memory._IDS,
        project_memory._EVENTS,
    ):
        db.execute(ddl)
    db.execute(
        "CREATE TABLE project_journal_origin (slot INTEGER PRIMARY KEY CHECK(slot=1), "
        "origin TEXT NOT NULL, source_scope TEXT, source_digest TEXT, installed_digest TEXT)"
    )
    db.execute("INSERT INTO project_journal_origin(slot,origin) VALUES(1,?)", (origin,))


def _load(store, db, stream):
    header = _read(stream)
    if not isinstance(header, list) or not header:
        raise ValueError(_INVALID)
    if len(header) == 2 and header[0] == _LEGACY:
        scope = None
    elif (
        len(header) == 3
        and header[0] == _FORMAT
        and isinstance(header[2], str)
        and re.fullmatch("[0-9a-f]{64}", header[2])
    ):
        scope = header[2]
    else:
        raise ValueError(_INVALID)
    origin = transfer._project(header[1])
    _prepare(db, origin)
    counts = {}
    for table, columns in _COLUMNS.items():
        section = _read(stream)
        if (
            not isinstance(section, list)
            or len(section) != 2
            or section[0] != table
            or type(section[1]) is not int
            or not 0 <= section[1] < 2**63
        ):
            raise ValueError(_INVALID)
        counts[table] = section[1]
        values = ",".join("?" for _ in columns.split(","))
        for _ in range(counts[table]):
            row = _checked(table, _read(stream))
            if table in _BLOBS:
                index = _BLOBS[table]
                row[index] = bytes.fromhex(row[index])
            db.execute(f"INSERT INTO {table} ({columns}) VALUES ({values})", row)
    seq = _read(stream)
    if not isinstance(seq, list) or len(seq) != len(_SEQUENCES) or stream.read(1):
        raise ValueError(_INVALID)
    db.execute("DELETE FROM sqlite_sequence")
    for table, high in zip(_SEQUENCES, seq, strict=True):
        last = db.execute(f"SELECT coalesce(max(id),0) FROM {table}").fetchone()[0]
        if type(high) is not int or not last <= high < 2**63 - 1:
            raise ValueError(_INVALID)
        db.execute("INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (table, high))
    counts = _stats(db, counts)
    if scope:
        original = _fingerprint(db, origin, scope)
    from .project_search import rebuild

    rebuild(db)
    # Record an explicit new event for each interrupted task. The task-version
    # trigger invalidates old observations. A former owner must use a fresh token.
    for task in db.execute(
        "SELECT id,owner,revision,files FROM tasks WHERE status='claimed'"
    ).fetchall():
        ident = task["id"]
        db.execute(
            "INSERT OR REPLACE INTO task_claims(task_id,agent,revision,repeated) VALUES(?,?,?,1)",
            (ident, task["owner"], task["revision"]),
        )
        note = store._add(
            db,
            f"Task #{ident} reopened after project restore. Verify prior work.",
            "blocker",
            json.loads(task["files"]),
        )
        db.execute(
            "UPDATE tasks SET status='open', owner=NULL, updated_at=?,revision=? WHERE id=?",
            (note["created_at"], note["id"], ident),
        )
    if scope:
        # Interrupted tasks gain recovery notes and a new revision on this
        # computer. Keep the pre/post identities so that only this transition
        # is allowed between the two restores.
        installed = _fingerprint(db, origin, scope) if counts["reopened"] else original
        db.execute(
            "UPDATE project_journal_origin SET source_scope=?,source_digest=?,installed_digest=? WHERE slot=1",
            (scope, original, installed),
        )
    return origin, counts


def restore(store, path, passphrase, *, dry_run=False):
    """Authenticate before parsing. A failed or previewed restore leaves no project rows."""
    path = _file(store, path, passphrase, restoring=True)
    return restore_into(lambda: store, path, passphrase, dry_run=dry_run, staging=store.path.parent)


def restore_into(open_store, path, passphrase, *, dry_run=False, staging=None):
    """Authenticate before a CLI restore can register the destination."""
    path = _file(None, path, passphrase, restoring=True)
    try:
        with TemporaryDirectory(dir=staging) as scratch:
            plain = Path(scratch) / "data"
            backup_crypto.unseal(path, plain, passphrase, magic=_MAGIC)
            store = open_store()
            project_memory._project(store)
            with plain.open("rb") as stream, store._transaction(write=True) as db:
                original, counts = _load(store, db, stream)
                if dry_run:
                    db.rollback()
    except (
        sqlite3.Error,
        UnicodeError,
        json.JSONDecodeError,
        TypeError,
        RecursionError,
        OverflowError,
    ):
        raise ValueError(_INVALID) from None
    if not dry_run:
        store.origin_project = original
    return {"path": str(path), "dry_run": dry_run, **counts}
