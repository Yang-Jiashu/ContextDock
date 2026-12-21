"""A separately encrypted private companion to a matching project migration."""

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import backup, backup_crypto, project_backup, project_identity
from .store import Store, project_paths

_MAGIC = b"CDATENC\x01"
_V1 = "contextdock.attached.backup.v1"
_V2 = "contextdock.attached.backup.v2"
_INVALID = "Invalid or incomplete attached assistant backup."
_MISMATCH = "Restore the matching project backup first. Keep the project unchanged until both restores finish."
# Only the private subset of the local personal schema. The shared journal
# supplies task IDs for conversation turns. No grants or worker leases travel.
_TABLES = {
    table: ddl
    for table, ddl in backup._DATA.items()
    if table.startswith("personal_") or table == "conversation_turns"
}
# Archives are a strict sequence of sections, including absent tables.
# Keep the v2.3.0 layout readable and writable until a watch is first saved.
_LEGACY_TABLES = {name: ddl for name, ddl in _TABLES.items() if name != "personal_watches"}


def _file(store, path, passphrase, restoring):
    if store.isolated or store.vault is not None or store.agent != "phone":
        raise ValueError("Choose the private assistant attached to a project.")
    path = project_backup._file(store, path, passphrase, restoring=restoring)
    if path.suffix.lower() == ".cdvault" or backup._sidecars(path):
        raise ValueError("Use a separate, single .cdenc file for the attached assistant.")
    return path


def _private_tables(db):
    tables = {
        name
        for (name,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND "
            "(lower(name) GLOB 'personal_*' OR lower(name) GLOB 'conversation_*')"
        )
    }
    tables.discard("personal_tool_grants")
    if not tables <= _TABLES.keys():
        raise ValueError("Unknown attached assistant data. Update ContextDock before migrating.")
    return tables


def _check(db, tables):
    if not tables:
        raise ValueError("No attached assistant records found in this project.")
    backup._validate_private(db, tables)
    if (
        "personal_step_runs" in tables
        and not {"conversation_turns", "personal_goal_steps"} <= tables
    ) or ("personal_goal_steps" in tables and "personal_todos" not in tables):
        raise ValueError(_INVALID)
    if (
        "conversation_turns" in tables
        and db.execute(
            "SELECT 1 FROM conversation_turns c JOIN tasks t ON t.id=c.task_id "
            "LEFT JOIN conversation_turns root ON root.task_id=c.thread_id "
            "WHERE t.created_by!='phone' OR root.task_id IS NULL OR root.thread_id!=root.task_id LIMIT 1"
        ).fetchone()
    ):
        raise ValueError(_INVALID)
    if (
        db.execute("PRAGMA foreign_key_check").fetchone()
        or db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"
    ):
        raise ValueError(_INVALID)
    counts = {
        key: db.execute(f"SELECT count(*) FROM {table} {condition}").fetchone()[0]
        if table in tables
        else 0
        for key, table, condition in (
            ("memories", "personal_memories", ""),
            ("todos", "personal_todos", "WHERE title IS NOT NULL"),
            ("goals", "personal_goals", ""),
            ("turns", "conversation_turns", ""),
        )
    }
    return {**counts, **backup._watch_counts(db, tables)}


def _layout(db, table):
    return [tuple(row) for row in db.execute(f"PRAGMA table_xinfo({table})")]


def _record(fields, row, *, reading):
    if not isinstance(row, list) or len(row) != len(fields):
        raise ValueError(_INVALID)
    for index, (field, value) in enumerate(zip(fields, row, strict=True)):
        _, column, kind, required, _, primary, _ = field
        if value is None:
            if required or primary:
                raise ValueError(_INVALID)
        elif kind == "BLOB":
            if reading and isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value):
                row[index] = bytes.fromhex(value)
            elif not reading and isinstance(value, bytes) and len(value) == 32:
                row[index] = value.hex()
            else:
                raise ValueError(_INVALID)
        elif kind == "INTEGER":
            if (
                type(value) is not int
                or not 0 <= value < 2**63
                or (column in ("done", "archived") and value > 1)
                or (column in ("id", "source", "target") or column.endswith("_id"))
                and not value
            ):
                raise ValueError(_INVALID)
        elif kind != "TEXT" or not isinstance(value, str) or "\x00" in value:
            raise ValueError(_INVALID)
    return row


def _dump(store, stream):
    with store._transaction() as db, closing(sqlite3.connect(":memory:")) as schema:
        db.execute("PRAGMA trusted_schema=OFF")
        tables = _private_tables(db)
        counts = _check(db, tables)
        digest = project_backup._fingerprint(db, store.origin_project, project_backup._scope(store))
        high = db.execute(
            "SELECT seq FROM sqlite_sequence WHERE name='personal_memories'"
        ).fetchone()
        version = _V2 if "personal_watches" in tables else _V1
        layout = _TABLES if version == _V2 else _LEGACY_TABLES
        project_backup._write(stream, [version, digest, high[0] if high else 0])
        for table, definitions in layout.items():
            if table not in tables:
                project_backup._write(stream, [table, None])
                continue
            for sql in definitions:
                schema.execute(sql)
            fields = _layout(schema, table)
            if _layout(db, table) != fields:
                raise ValueError("Unsupported attached assistant schema.")
            count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            project_backup._write(stream, [table, count])
            for row in db.execute(f"SELECT * FROM {table}"):
                project_backup._write(stream, _record(fields, list(row), reading=False))
        return counts


def save(store, path, passphrase):
    """Publish a private encrypted snapshot without overwriting existing files."""
    path = _file(store, path, passphrase, False)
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
        raise ValueError("Cannot verify the attached assistant.") from None
    return {"path": str(path), **counts}


def _require_destination(db, digest):
    if (
        _private_tables(db)
        or db.execute("SELECT 1 FROM sqlite_sequence WHERE name='personal_memories'").fetchone()
    ):
        raise ValueError(
            "This project already has an attached assistant. Restore into a fresh project."
        )
    columns = {field[1] for field in _layout(db, "project_journal_origin")}
    if not {"source_scope", "source_digest", "installed_digest"} <= columns:
        raise ValueError(_MISMATCH)
    receipt = db.execute(
        "SELECT origin,source_scope,source_digest,installed_digest FROM project_journal_origin WHERE slot=1"
    ).fetchone()
    if not receipt or digest != receipt["source_digest"]:
        raise ValueError(_MISMATCH)
    actual = project_backup._fingerprint(db, receipt["origin"], receipt["source_scope"])
    if actual != receipt["installed_digest"]:
        raise ValueError(_MISMATCH)
    if (
        db.execute("SELECT 1 FROM dispatches LIMIT 1").fetchone()
        or db.execute(
            "SELECT 1 FROM sqlite_master WHERE name IN ('worker_leases','personal_tool_grants')"
        ).fetchone()
    ):
        raise ValueError("Restore private records before starting agents in the new project.")


def _load(db, stream):
    db.execute("PRAGMA trusted_schema=OFF")
    header = project_backup._read(stream)
    if (
        not isinstance(header, list)
        or len(header) != 3
        or header[0] not in (_V1, _V2)
        or not isinstance(header[1], str)
        or not re.fullmatch("[0-9a-f]{64}", header[1])
        or type(header[2]) is not int
        or not 0 <= header[2] < 2**63 - 1
    ):
        raise ValueError(_INVALID)
    _require_destination(db, header[1])
    layout = _TABLES if header[0] == _V2 else _LEGACY_TABLES
    for table, definitions in layout.items():
        section = project_backup._read(stream)
        if not isinstance(section, list) or len(section) != 2 or section[0] != table:
            raise ValueError(_INVALID)
        count = section[1]
        if count is None and table != "personal_watches":
            continue
        if type(count) is not int or not 0 <= count < 2**63:
            raise ValueError(_INVALID)
        for sql in definitions:
            db.execute(sql)
        fields = _layout(db, table)
        values = ",".join("?" for _ in fields)
        for _ in range(count):
            row = _record(fields, project_backup._read(stream), reading=True)
            db.execute(f"INSERT INTO {table} VALUES ({values})", row)
    if stream.read(1):
        raise ValueError(_INVALID)
    tables = _private_tables(db)
    # Preserve tombstones and never allow a forgotten ID to identify new data.
    if "personal_memories" in tables:
        last = db.execute("SELECT coalesce(max(id),0) FROM personal_memories").fetchone()[0]
        if "personal_memory_seen" in tables:
            seen = db.execute(
                "SELECT coalesce(max(memory_id),0) FROM personal_memory_seen"
            ).fetchone()[0]
            last = max(last, seen)
        if header[2] < last:
            raise ValueError(_INVALID)
        db.execute("DELETE FROM sqlite_sequence WHERE name='personal_memories'")
        db.execute("INSERT INTO sqlite_sequence VALUES('personal_memories',?)", (header[2],))
    elif header[2]:
        raise ValueError(_INVALID)
    return _check(db, tables)


def restore(store, path, passphrase, *, dry_run=False):
    """Authenticate before parsing and apply the private rows in one transaction."""
    path = _file(store, path, passphrase, True)
    try:
        with TemporaryDirectory(dir=store.path.parent) as scratch:
            plain = Path(scratch) / "data"
            backup_crypto.unseal(path, plain, passphrase, magic=_MAGIC)
            with plain.open("rb") as stream, store._transaction(write=True) as db:
                counts = _load(db, stream)
                if dry_run:
                    db.rollback()
    except (sqlite3.Error, UnicodeError, RecursionError, TypeError, OverflowError):
        raise ValueError(_INVALID) from None
    return {"path": str(path), "dry_run": dry_run, **counts}


def command(args, passphrase):
    """Do not register a missing project when looking for its private companion."""
    root = Path(args.home or os.environ.get("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
    _, identity = project_paths(args.project)
    dry_run = getattr(args, "dry_run", False)
    with TemporaryDirectory() as temp:
        scratch = Path(temp).resolve()
        source, _ = project_identity.resolve_journal(
            identity, root.expanduser().resolve(), preview=scratch
        )
        if source.parent == scratch:
            raise ValueError(_MISMATCH)
        store = Store(
            args.project, "phone", home=root, project_preview=scratch if dry_run else None
        )
        if args.command == "backup":
            return save(store, args.path, passphrase)
        return restore(store, args.path, passphrase, dry_run=dry_run)
