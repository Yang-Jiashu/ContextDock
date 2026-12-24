"""Personal snapshots with optional authenticated encryption. Restore only your own trusted files."""

import os
import sqlite3
import time
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory

from . import (
    assistant,
    attention,
    backup_crypto,
    conversations,
    goals,
    memory_lifecycle,
    memory_links,
    personal,
    reminders,
    secretary,
    store,
)

# Keep backups distinct from ordinary project and personal databases.
_APPLICATION = int.from_bytes(b"CDPB", "big")
_FORMAT = 10001
_SIDECARS = ("-wal", "-shm", "-journal")
# Foreign keys require this order. Only local schema definitions reach the new file.
_DATA = {
    "notes": (),
    "tasks": (),
    "task_requests": (store._TASK_REQUESTS,),
    "personal_memories": (
        personal._MEMORY,
        "CREATE INDEX memory_by_body ON personal_memories(body)",
    ),
    "personal_memory_versions": (memory_lifecycle._VERSIONS,),
    "personal_memory_links": (memory_links._LINKS, memory_links._INDEX),
    "personal_docthinker_sources": (personal._DOCTHINKER,),
    "personal_memory_requests": (personal._RETRIES,),
    "personal_todos": (
        reminders._SCHEMA,
        "CREATE INDEX personal_todos_due ON personal_todos(done,due_at)",
    ),
    "personal_goals": (goals._GOALS,),
    "personal_goal_steps": (goals._STEPS, goals._TRACK),
    "conversation_turns": (
        conversations._SCHEMA,
        "CREATE INDEX turns_by_thread ON conversation_turns(thread_id,task_id)",
    ),
    "personal_memory_sources": (personal._SOURCES, personal._SOURCE_INDEX),
    "personal_memory_uses": (conversations._MEMORY_USES, conversations._MEMORY_USE_INDEX),
    "personal_memory_seen": (memory_lifecycle._SEEN, memory_lifecycle._SEEN_INDEX),
    "personal_turn_parents": (memory_lifecycle._PARENTS, memory_lifecycle._PARENT_INDEX),
    "personal_step_runs": (
        conversations._RUN_SCHEMA,
        "CREATE INDEX step_tasks ON personal_step_runs(item_id,task_id)",
    ),
    "personal_watches": (attention._SCHEMA, attention._INDEX),
    **secretary.TABLES,
}
_CORE = {"notes", "tasks", "dispatches", "sqlite_sequence"}
_LEASES = {"worker_leases", "worker_ollama", "personal_tool_grants", "task_claims"}


def _personal(home):
    root = Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
    folder = root.expanduser().resolve() / "personal"
    if folder.is_symlink() or folder.resolve() != folder:
        raise ValueError("The personal folder must not be a link.")
    return folder / "assistant.sqlite3"


def _sidecars(path):
    return any(os.path.lexists(str(path) + suffix) for suffix in _SIDECARS)


def _identity(db, restoring):
    expected = (_APPLICATION, _FORMAT) if restoring else (0, 1)
    if (
        db.execute("PRAGMA application_id").fetchone()[0],
        db.execute("PRAGMA user_version").fetchone()[0],
    ) != expected:
        raise ValueError(
            "Expected a ContextDock personal backup."
            if restoring
            else "Unsupported personal database."
        )
    tables = set()
    for kind, name, sql in db.execute("SELECT type,name,sql FROM sqlite_master"):
        if kind == "index" or (kind == "trigger" and name == "personal_goal_step_changed"):
            continue
        if (
            kind == "trigger"
            and name == "task_version_changed"
            and sql == store._VERSION_TRIGGER.strip().replace(" IF NOT EXISTS", "")
        ):
            continue
        if kind != "table" or not sql or not sql.upper().startswith("CREATE TABLE "):
            raise ValueError("Unexpected object in personal database.")
        tables.add(name)
    allowed = _CORE.union(_DATA)
    if not restoring:
        from .stream import TABLES

        allowed.update(TABLES)
        allowed.update(_LEASES)
    if not _CORE <= tables <= allowed:
        raise ValueError("Unexpected or missing personal tables.")
    _validate_private(db, tables)
    if restoring and db.execute("SELECT 1 FROM dispatches LIMIT 1").fetchone():
        raise ValueError("Unexpected active dispatches in backup.")
    if (
        db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Personal database failed integrity checks.")
    return tables


def _validate_private(db, tables):
    """Check private references for both isolated and project-attached assistants."""
    for required in (
        {"personal_memories", "personal_memory_requests"},
        {"personal_goals", "personal_goal_steps"},
    ):
        if tables & required and not required <= tables:
            raise ValueError("Incomplete personal data.")
    if (
        tables
        & {
            "personal_memory_versions",
            "personal_memory_links",
            "personal_docthinker_sources",
            "personal_memory_seen",
        }
        and "personal_memories" not in tables
    ):
        raise ValueError("Incomplete memory database.")
    if (
        tables & {"personal_memory_seen", "personal_turn_parents"}
        and "conversation_turns" not in tables
    ):
        raise ValueError("Missing conversations for memory dependencies.")
    if tables.intersection(secretary.TABLES):
        from .secretary_backup import validate

        validate(db, tables)
    if "personal_memory_versions" in tables:
        memory_lifecycle.validate_versions(db)
    if "personal_watches" in tables:
        attention.validate(db)
        _validate_watch_links(db, tables)
    if "personal_memory_uses" in tables and (
        not {"personal_memories", "conversation_turns"} <= tables
        or db.execute(
            "SELECT 1 FROM personal_memory_uses u JOIN tasks t ON t.id=u.task_id "
            "WHERE t.created_by!='phone' LIMIT 1"
        ).fetchone()
    ):
        raise ValueError("Invalid memory use in personal database.")
    if "personal_memory_sources" in tables and (
        not {"personal_memories", "conversation_turns"} <= tables
        or db.execute(
            "SELECT 1 FROM personal_memory_sources s LEFT JOIN ("
            + personal._REPLY
            + ") r ON s.source_task_id=r.task_id WHERE r.task_id IS NULL LIMIT 1"
        ).fetchone()
    ):
        raise ValueError("Invalid memory source in personal database.")


def _validate_watch_links(db, tables):
    # A deleted step leaves a tombstone. Preserve links to it and to archived
    # goals, but never let a future goal acquire a missing step's identity.
    if db.execute(
        "SELECT 1 FROM personal_watches WHERE item_id IS NOT NULL LIMIT 1"
    ).fetchone() and (
        "personal_goal_steps" not in tables
        or db.execute(
            "SELECT 1 FROM personal_watches w LEFT JOIN personal_goal_steps s "
            "ON w.goal_id=s.goal_id AND w.item_id=s.item_id "
            "WHERE w.item_id IS NOT NULL AND s.item_id IS NULL LIMIT 1"
        ).fetchone()
    ):
        raise ValueError("Invalid goal step in personal watch.")
    # Forgotten memories disappear completely. Their previous IDs must still
    # fall within the restored high-water mark to prevent accidental rebinding.
    high = db.execute("SELECT max(memory_id) FROM personal_watches").fetchone()[0]
    if high is None:
        return
    marks = db.execute("SELECT seq FROM sqlite_sequence WHERE name='personal_memories'").fetchall()
    if (
        "personal_memories" not in tables
        or len(marks) != 1
        or type(marks[0][0]) is not int
        or marks[0][0] < high
    ):
        raise ValueError("Invalid memory ID in personal watch.")
    revision = (
        "coalesce((SELECT max(revision) FROM personal_memory_versions v WHERE v.memory_id=m.id),1)"
        if "personal_memory_versions" in tables
        else "1"
    )
    if db.execute(
        "SELECT 1 FROM personal_watches w JOIN personal_memories m ON m.id=w.memory_id "
        f"WHERE w.memory_revision>{revision} LIMIT 1"
    ).fetchone():
        raise ValueError("Invalid memory revision in personal watch.")


def _watch_counts(db, tables):
    if "personal_watches" not in tables:
        return {}
    count = db.execute("SELECT count(*) FROM personal_watches WHERE state!='deleted'").fetchone()
    return {"watches": count[0]}


def _copy_rows(db, tables, target, restoring):
    with target._transaction(write=True) as out:
        for table, definitions in _DATA.items():
            if table not in tables:
                continue
            for sql in definitions:
                out.execute(sql)
            # All table names come from the fixed list above. Never import DDL,
            # deleted pages, worker tokens, model leases or device authorizations.
            query = f"PRAGMA table_xinfo({table})"
            columns = list(db.execute(query))
            target_columns = [tuple(row) for row in out.execute(query)]
            # A v2.0 personal database or backup has exactly the same task
            # layout minus the final version counter. Baseline these rows at 1
            # without guessing a version from the unrelated project cursor.
            if (
                table == "tasks"
                and target_columns[-1][1] == "task_version"
                and columns == target_columns[:-1]
            ):
                selection = "*, 1"
            elif columns == target_columns:
                selection = "*"
            else:
                raise ValueError("Incompatible personal data layout.")
            placeholders = ",".join("?" for _ in target_columns)
            out.executemany(
                f"INSERT INTO {table} VALUES ({placeholders})",
                db.execute(f"SELECT {selection} FROM {table}"),
            )
        # A local work block depends on a device-only grant and live calendar.
        # Retain row IDs, never migrate its alarm or private plan to another device.
        if not restoring and "autonomy_grants" in tables:
            out.executemany(
                "UPDATE personal_todos SET title=NULL,due_at=NULL,done=1 WHERE id=?",
                db.execute("SELECT todo_id FROM autonomy_grants WHERE todo_id IS NOT NULL"),
            )
        if not restoring and "quiet_todos" in tables:
            out.executemany(
                "UPDATE personal_todos SET title=NULL,due_at=NULL,done=1 WHERE id=?",
                db.execute("SELECT todo_id FROM quiet_todos"),
            )
        # Preserve high water marks after forgotten memories and other deletions.
        out.execute("DELETE FROM sqlite_sequence")
        out.executemany(
            "INSERT INTO sqlite_sequence(name,seq) VALUES (?,?)",
            db.execute(
                "SELECT name,seq FROM sqlite_sequence WHERE name IN "
                "('notes','tasks','personal_memories','secretary_intents','secretary_reviews','secretary_choices')"
            ),
        )
        # No worker on the destination owns an in-flight task. Without a dispatch
        # these turn into expired chat turns and cannot run automatically.
        out.execute("UPDATE tasks SET status='open',owner=NULL WHERE status='claimed'")
        if not restoring:
            out.execute(f"PRAGMA application_id={_APPLICATION}")
            out.execute(f"PRAGMA user_version={_FORMAT}")
        return {
            **_watch_counts(out, tables),
            **(
                {"intentions": out.execute("SELECT count(*) FROM secretary_intents").fetchone()[0]}
                if "secretary_intents" in tables
                else {}
            ),
            "notes": out.execute("SELECT count(*) FROM notes").fetchone()[0],
            "tasks": out.execute("SELECT count(*) FROM tasks").fetchone()[0],
            "todos": out.execute(
                "SELECT count(*) FROM personal_todos WHERE title IS NOT NULL"
            ).fetchone()[0]
            if "personal_todos" in tables
            else 0,
            "memories": out.execute("SELECT count(*) FROM personal_memories").fetchone()[0]
            if "personal_memories" in tables
            else 0,
        }


def _snapshot(source, db, restoring):
    # A private temporary SQLite file takes an online, consistent snapshot, including
    # committed WAL records. Stop retrying an indefinitely locked source.
    deadline = time.monotonic() + 10

    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() >= deadline:
            raise ValueError("Database is busy. Stop the service and try again.")

    uri = source.as_uri() + "?mode=ro" + ("&immutable=1" if restoring else "")
    with closing(sqlite3.connect(uri, uri=True)) as live:
        live.execute("PRAGMA trusted_schema=OFF")
        live.backup(db, progress=progress, sleep=0.1)


def _transfer(home, path, *, restoring, passphrase):
    if passphrase is not None:
        if not isinstance(passphrase, str) or not passphrase.strip():
            raise ValueError("A backup passphrase is required.")
        if not restoring and len(passphrase.strip()) < 12:
            raise ValueError("Use a backup passphrase of at least 12 characters.")
    private = _personal(home)
    path = Path(path).expanduser().absolute()
    if not restoring and path.suffix.lower() == ".cdvault":
        raise ValueError("Use backup --vault for a .cdvault file.")
    if not restoring and passphrase is None and path.suffix.lower() == ".cdenc":
        raise ValueError("Use backup --encrypt to create a .cdenc file.")
    if not path.name or path.name in (".", "..") or path.is_symlink():
        raise ValueError("Use a regular backup file, not a link.")
    path = path.parent.resolve() / path.name
    if path == private or path in (Path(str(private) + suffix) for suffix in _SIDECARS):
        raise ValueError("Choose a backup file separate from the personal database.")
    source, dest = (path, private) if restoring else (private, path)
    if source.is_symlink() or not source.is_file():
        raise ValueError(
            "No regular backup file found." if restoring else "No personal database found."
        )
    if restoring and _sidecars(source):
        raise ValueError("Use a closed, single-file backup.")
    if os.path.lexists(dest) or _sidecars(dest):
        raise ValueError("Destination already exists. Choose a new file or a fresh data directory.")
    try:
        with ExitStack() as files, closing(sqlite3.connect("")) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if restoring and passphrase is None and backup_crypto.encrypted(source):
                raise ValueError(
                    "Encrypted backup. Use restore --encrypt and enter its passphrase."
                )
            if restoring and passphrase is not None:
                private.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                folder = files.enter_context(TemporaryDirectory(dir=private.parent))
                payload = Path(folder) / "snapshot"
                backup_crypto.unseal(source, payload, passphrase)
                source = payload
            _snapshot(source, db, restoring)
            tables = _identity(db, restoring)
            if restoring and passphrase is None:
                dest.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            staging = Path(files.enter_context(TemporaryDirectory(dir=dest.parent)))
            # Keep plaintext out of the export folder, even during encryption.
            sealing = not restoring and passphrase is not None
            scratch = (
                Path(files.enter_context(TemporaryDirectory(dir=private.parent)))
                if sealing
                else staging
            )
            target = assistant.workspace(None, scratch)
            counts = _copy_rows(db, tables, target, restoring)
            ready = target.path
            if sealing:
                ready = staging / "sealed"
                backup_crypto.seal(target.path, ready, passphrase)
            # Atomic publication without replacing a concurrently created file.
            # Do not fall back to rename on filesystems without hard links.
            if _sidecars(dest):
                raise ValueError("Destination is in use.")
            os.link(ready, dest)
    except FileExistsError:
        raise ValueError("Destination already exists.") from None
    except sqlite3.Error:
        raise ValueError("Cannot read or verify the personal database or backup.") from None
    except OSError:
        raise ValueError(
            "Cannot create file. Check permissions, free space and hard link support."
        ) from None
    return {"path": str(dest), **counts}


def create(home, path, *, passphrase: str | None = None) -> dict:
    """Write a new personal backup file without touching the live workspace."""
    return _transfer(home, path, restoring=False, passphrase=passphrase)


def restore(home, path, *, passphrase: str | None = None) -> dict:
    """Install a trusted backup only where there is no personal database."""
    return _transfer(home, path, restoring=True, passphrase=passphrase)
