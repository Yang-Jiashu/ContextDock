"""One private SQLite journal per project. A task change and its note commit together."""

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
import unicodedata
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Literal

Kind = Literal["decision", "progress", "handoff", "blocker", "note"]
KINDS = ("decision", "progress", "handoff", "blocker", "note")
SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
    files TEXT NOT NULL, to_agent TEXT, created_at TEXT NOT NULL,
    request_id TEXT, UNIQUE(agent, request_id)
);
CREATE INDEX IF NOT EXISTS notes_by_kind ON notes(kind, id);
CREATE INDEX IF NOT EXISTS notes_by_recipient ON notes(to_agent, id);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('open','claimed','done')),
    owner TEXT, created_by TEXT NOT NULL, summary TEXT,
    updated_at TEXT NOT NULL, revision INTEGER NOT NULL REFERENCES notes(id)
);
CREATE INDEX IF NOT EXISTS tasks_by_status ON tasks(status, revision);
"""
# Keep revision as the journal cursor and pre-2.1 claim token. A separate,
# task-local counter starts at 1 for existing rows. An AFTER trigger also covers
# dispatch, recovery, and writes from older clients sharing the same database.
_VERSION_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS task_version_changed
AFTER UPDATE OF revision, status, owner, to_agent, title, files, summary, handoff_id ON tasks
WHEN NEW.revision IS NOT OLD.revision OR NEW.status IS NOT OLD.status
  OR NEW.owner IS NOT OLD.owner OR NEW.to_agent IS NOT OLD.to_agent
  OR NEW.title IS NOT OLD.title OR NEW.files IS NOT OLD.files
  OR NEW.summary IS NOT OLD.summary OR NEW.handoff_id IS NOT OLD.handoff_id
BEGIN
    UPDATE tasks SET task_version=OLD.task_version+1 WHERE id=NEW.id;
END
"""
# Store the immutable creation event separately from the current assignment.
# This leaves the tasks table and existing backup format unchanged.
_TASK_REQUESTS = """
CREATE TABLE IF NOT EXISTS task_requests (
    task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
    creation INTEGER NOT NULL REFERENCES notes(id)
)
"""
# This metadata is local to a working database. Never export lease tokens.
_CLAIMS = """
CREATE TABLE IF NOT EXISTS task_claims (
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    agent TEXT NOT NULL,
    revision INTEGER NOT NULL REFERENCES notes(id),
    repeated INTEGER NOT NULL DEFAULT 0,
    token TEXT,
    PRIMARY KEY(task_id,agent)
)
"""
# Shared by all text entry points, including project notes, personal memory,
# worker answers and plaintext transfers. Only normalize the string we scan.
# Keep ASCII token boundaries so a key pasted next to Chinese text is detected.
_SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|"
    r"(?<![A-Za-z0-9_])(?:sk-|gh[pousr]_|github_pat_|xox[a-z]-|xapp-)[A-Za-z0-9_-]{20,}|"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{35}|"
    r"(?<![A-Za-z0-9_])eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{2,}\.[A-Za-z0-9_-]{4,}|"
    r"(?i:bearer\s+\S{12,}|(?:password|passwd|api[_ -]?key|(?:access|refresh|api)[_ -]?token|"
    r"secret[_ -]?(?:access[_ -]?)?key|client[_ -]?secret|密码|密钥|令牌)"
    # Allow the complete validation phrases only after natural-language
    # verbs. An explicit assignment (e.g. password=required) is still unsafe.
    r"[\x22\x27]?\s*(?:[:=]|是(?!否|[ \t]*必填(?:项|字段)?[。.]?(?=\s|$))|"
    r"\bis\b(?![ \t]+required\.?(?=\s|$)))\s*\S+)"
)


class CredentialError(ValueError):
    """Distinguish unsafe legacy records from malformed data. Never echo the value."""

    reason = "credential"


class JournalBusyError(sqlite3.OperationalError):
    """Transient SQLite contention. The transaction did not commit."""


def clean(text: str, field: str, maximum: int) -> str:
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        raise ValueError(f"{field} must be nonempty text")
    value = text.strip()
    if len(value) > maximum:
        raise ValueError(f"{field} exceeds {maximum} characters (received {len(value)})")
    if _SECRET.search(unicodedata.normalize("NFKC", value)):
        raise CredentialError(f"Possible credential in {field}. Remove it and try again.")
    return value


def name(text: str) -> str:
    value = clean(text, "agent", 64)
    if not re.fullmatch(r"[\w.@-]+", value):
        raise ValueError("Use letters, numbers, underscores, dots, @ or hyphens for agent names")
    return value


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _git(directory: Path, flag: str) -> Path | None:
    try:
        # Inherited hook environment variables must not select an unrelated repo.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        result = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--path-format=absolute", flag],
            capture_output=True,
            timeout=4,
            env=env,
            check=True,
        )
        return Path(os.fsdecode(result.stdout).rstrip("\r\n")).resolve()
    except (OSError, subprocess.SubprocessError):
        return None


def project_paths(directory: Path) -> tuple[Path, Path]:
    """Resolve project boundaries before sharing a checkout with linked worktrees."""
    directory = directory.expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Project must be a directory")
    root = _git(directory, "--show-toplevel")
    if root is None:
        return directory, directory
    # A standalone project can be moved under another checkout. Keep its
    # nearest marker as a boundary, even for clients starting in a subfolder.
    # resolve_journal still verifies the marker, directory and local binding.
    if directory.is_relative_to(root):
        candidate = directory
        while candidate != root:
            try:
                (candidate / ".contextdock-id").lstat()
            except FileNotFoundError:
                candidate = candidate.parent
            else:
                return candidate, candidate
    common = _git(root, "--git-common-dir")
    if common and common.name == ".git":
        return root, common.parent
    return root, common or root


def _note(row: sqlite3.Row) -> dict:
    item = dict(row)
    item.pop("request_id", None)
    item["files"] = _legacy_files(json.loads(item["files"]))
    return item


def _task(row: sqlite3.Row) -> dict:
    item = dict(row)
    item.pop("request_id", None)
    item["files"] = json.loads(item["files"])
    return item


def _files(paths: list[str] | None) -> list[str]:
    if paths is None:
        return []
    if not isinstance(paths, list) or len(paths) > 20:
        raise ValueError("Use at most 20 relative file paths")
    result = []
    for path in paths:
        path = clean(path, "path", 300).replace("\\", "/")
        if path.startswith("/") or re.match("^[a-zA-Z]:", path) or ".." in path.split("/"):
            raise ValueError("Only project-relative file references are allowed")
        path = str(PurePosixPath(path))
        if (
            path == "."
            or not path.isprintable()
            or path.lower().startswith(("~", "file:"))
            or ":/" in path
            or re.match("^[a-zA-Z]:", path)
        ):
            raise ValueError("Invalid project-relative file reference")
        if path not in result:
            result.append(path)
    return result


def _legacy_files(paths: list[str]) -> list[str]:
    """Normalize earlier relative references without masking invalid legacy data."""
    try:
        return _files(paths)
    except ValueError:
        return paths


class TaskVersionConflict(ValueError):
    """A stale update rejected before mutating the task or its journal."""

    def __init__(self, row: sqlite3.Row):
        self.task_id = row["id"]
        self.task_version = row["task_version"]
        self.revision = row["revision"]
        super().__init__(
            f"Task changed. Task #{self.task_id} now has task_version={self.task_version}, "
            f"revision={self.revision}. Refresh and check its latest state."
        )


_BUSY_SECONDS = 5
_TASK_COLUMNS = {
    "files": "TEXT NOT NULL DEFAULT '[]'",
    "to_agent": "TEXT",
    "handoff_id": "INTEGER REFERENCES notes(id)",
    "request_id": "TEXT",
    "task_version": "INTEGER NOT NULL DEFAULT 1 "
    "CHECK(typeof(task_version)='integer' AND task_version > 0)",
}


def _ready(db):
    # Checking the user_version alone would miss additive 1.x/2.x migrations.
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        return False
    if version != 1:
        raise ValueError("Unknown schema version. Upgrade ContextDock.")
    objects = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
    return {
        "notes_by_recipient",
        "task_retries",
        "task_handoffs",
        "dispatches",
        "task_version_changed",
    } <= objects and _TASK_COLUMNS.keys() <= {
        row["name"] for row in db.execute("PRAGMA table_info(tasks)")
    }


def _journal_mode(path):
    # SQLite WAL needs local shared memory. A mapped drive may look like
    # an ordinary directory. Administrators can retain rollback journaling.
    default = "delete" if str(path).startswith("//") or path.drive.startswith("\\") else "wal"
    mode = os.getenv("CONTEXTDOCK_JOURNAL_MODE", default).lower()
    if mode not in ("wal", "delete"):
        raise ValueError("CONTEXTDOCK_JOURNAL_MODE must be wal or delete.")
    return mode


def _busy(exc):
    return getattr(exc, "sqlite_errorcode", 0) & 255 in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def _set_journal_mode(db, mode):
    if db.execute("PRAGMA journal_mode").fetchone()[0] == mode:
        return
    # Mode changes need an exclusive lock. If another client is currently
    # active, defer this optimization to a later write. Never double the
    # normal busy timeout or retry a partially executed application write.
    db.execute("PRAGMA busy_timeout=0")
    try:
        db.execute(
            "PRAGMA journal_mode=WAL" if mode == "wal" else "PRAGMA journal_mode=DELETE"
        ).fetchone()
    except sqlite3.OperationalError as exc:
        if not _busy(exc):
            raise
    finally:
        db.execute(f"PRAGMA busy_timeout={int(_BUSY_SECONDS * 1000)}")


def _preview_journal(source, target):
    deadline = time.monotonic() + _BUSY_SECONDS

    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() >= deadline:
            raise sqlite3.OperationalError("Project journal busy. Retry the preview later.")

    # mode=ro can leave -wal/-shm files beside a previously closed database.
    # Use a query-only connection that can release SQLite's shared state on
    # close. mode=rw still forbids creating a missing source.
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=rw", uri=True, timeout=0)) as db,
        closing(sqlite3.connect(target)) as copy,
    ):
        db.execute("PRAGMA query_only=ON")
        db.backup(copy, progress=progress, sleep=0.05)


class Store:
    def __init__(
        self,
        project: Path,
        agent: str,
        *,
        home: Path | None = None,
        isolated: bool = False,
        vault=None,
        project_preview: Path | None = None,
        link_from: Path | None = None,
        separate: bool = False,
    ):
        self.agent = name(agent)
        self.isolated = isolated
        if isolated:
            self.root = identity = project.expanduser().resolve(strict=True)
        else:
            self.root, identity = project_paths(project)
        self.project = identity.name or str(identity)
        home = (
            home
            or Path(os.environ.get("CONTEXTDOCK_HOME") or Path.home() / ".contextdock").expanduser()
        )
        home = home.expanduser().resolve()
        self._mode = None if isolated or project_preview is not None else _journal_mode(home)
        if project_preview is None:
            home.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.origin_project = self.project
        if (isolated or vault is not None or project_preview) and (link_from or separate):
            raise ValueError("Only a writable project can be registered.")
        if link_from is not None and separate:
            raise ValueError("Choose either a linked or a separate project.")
        self.vault = vault
        if vault is not None:
            if not isolated or home != vault.path.parent or self.root != home:
                raise ValueError("The vault is restricted to its personal workspace.")
            self.path = vault.path
        elif isolated:
            self.path = home / "assistant.sqlite3"
            if not self.path.exists():
                self.path.touch(mode=0o600, exist_ok=True)
        else:
            from .project_identity import resolve_journal

            self.path, self.origin_project = resolve_journal(
                identity, home, link_from=link_from, separate=separate, preview=project_preview
            )
            if project_preview is not None and self.path.parent != project_preview:
                # Opening a legacy journal may require additive schema changes.
                # A review must run those only against a disposable consistent snapshot.
                scratch = project_preview / self.path.name
                _preview_journal(self.path, scratch)
                self.path = scratch
        with self._transaction() as db:
            if _ready(db):
                self._load_origin(db)
                return
        # First use or upgrade only. Recheck after acquiring the writer lock
        # because a concurrent process may already have finished migrating.
        with self._transaction(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for sql in SCHEMA.split(";"):
                    if sql.strip():
                        db.execute(sql)
                db.execute("PRAGMA user_version=1")
            elif version == 1:
                db.execute("CREATE INDEX IF NOT EXISTS notes_by_recipient ON notes(to_agent, id)")
            else:
                raise ValueError("Unknown schema version. Upgrade ContextDock.")
            # This additive migration keeps older readers and their explicit INSERTs usable.
            columns = {r["name"] for r in db.execute("PRAGMA table_info(tasks)")}
            for column, definition in _TASK_COLUMNS.items():
                if column not in columns:
                    db.execute(f"ALTER TABLE tasks ADD COLUMN {column} {definition}")
            db.execute(_VERSION_TRIGGER)
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS task_retries ON tasks(created_by,request_id)"
            )
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS task_handoffs ON tasks(handoff_id)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS dispatches (task_id INTEGER PRIMARY KEY REFERENCES tasks(id), "
                "revision INTEGER NOT NULL, device TEXT NOT NULL, expires REAL NOT NULL)"
            )
            self._load_origin(db)

    def _load_origin(self, db):
        # Restored journals retain their source label for note deduplication
        # and memory identity, even after restarting under a different name.
        if (
            not self.isolated
            and db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_journal_origin'"
            ).fetchone()
        ):
            from .transfer import _project

            try:
                origins = db.execute(
                    "SELECT slot, origin FROM project_journal_origin LIMIT 2"
                ).fetchall()
            except sqlite3.OperationalError as exc:
                raise ValueError("Invalid project journal origin.") from exc
            if len(origins) != 1 or origins[0]["slot"] != 1:
                raise ValueError("Invalid project journal origin.")
            self.origin_project = _project(origins[0]["origin"])

    @property
    def workspace_id(self) -> str:
        """A stable namespace for cursors and reminders, never an authorization key."""
        identity = os.fsencode(os.path.normcase(str(self.path)))
        return hashlib.sha256(identity).hexdigest()[:32]

    def close(self):
        """Lock this workspace and any attached workers after the service stops."""
        if self.vault is not None:
            self.vault.close()

    @contextmanager
    def _transaction(self, *, write=False):
        if self.vault is not None:
            with self.vault.transaction(write=write) as db:
                yield db
            return
        # sqlite3 installs busy_timeout in milliseconds from the timeout in seconds.
        db = sqlite3.connect(self.path, isolation_level=None, timeout=_BUSY_SECONDS)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if not write:
                db.execute("PRAGMA query_only=ON")
            elif self._mode:
                _set_journal_mode(db, self._mode)
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except sqlite3.OperationalError as exc:
            if _busy(exc):
                raise JournalBusyError(
                    "Journal busy. Check other writers and retry the operation."
                ) from exc
            raise
        finally:
            # sqlite3 rolls back unfinished transactions on close.
            db.close()

    def _add(self, db, body, kind, paths, to_agent=None, request_id=None):
        cursor = db.execute(
            "INSERT INTO notes(agent,kind,body,files,to_agent,created_at,request_id) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                self.agent,
                kind,
                body,
                json.dumps(paths, ensure_ascii=False),
                to_agent,
                _now(),
                request_id,
            ),
        )
        return _note(db.execute("SELECT * FROM notes WHERE id=?", (cursor.lastrowid,)).fetchone())

    def write(
        self,
        body: str,
        kind: Kind = "note",
        files: list[str] | None = None,
        to_agent: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        if kind not in KINDS:
            raise ValueError(f"Unknown kind. Choose one of {KINDS}")
        body = clean(body, "body", 4000)
        files = _files(files)
        if to_agent is not None:
            to_agent = name(to_agent)
        if request_id is not None:
            request_id = clean(request_id, "request_id", 128)
        with self._transaction(write=True) as db:
            if request_id is not None:
                old = db.execute(
                    "SELECT * FROM notes WHERE agent=? AND request_id=?", (self.agent, request_id)
                ).fetchone()
                if old:
                    previous = _note(old)
                    if (
                        previous["body"],
                        previous["kind"],
                        previous["files"],
                        previous["to_agent"],
                    ) != (body, kind, files, to_agent):
                        raise ValueError("request_id has already been used with different content")
                    return previous
            return self._add(db, body, kind, files, to_agent, request_id)

    def _tasks(self, db, limit):
        rows = db.execute(
            "SELECT * FROM tasks ORDER BY status='done',"
            "CASE WHEN owner=? THEN 0 WHEN owner IS NULL AND to_agent=? THEN 1 ELSE 2 END, "
            "revision DESC LIMIT ?",
            (self.agent, self.agent, limit),
        )
        return [_task(row) for row in rows]

    def revision(self) -> int:
        """Check for changes without materializing task and note records."""
        with self._transaction() as db:
            return db.execute("SELECT COALESCE(MAX(id),0) FROM notes").fetchone()[0]

    def read(
        self,
        after: int | None = None,
        limit: int = 20,
        *,
        board: bool = False,
        remote: bool = False,
    ) -> dict:
        incremental = after is not None
        if after is None:
            after = 0
        if after < 0 or after > 2**63 - 1 or not 1 <= limit <= (500 if board else 50):
            raise ValueError("Expected a non-negative cursor and limit in 1..50")
        with self._transaction() as db:
            revision = db.execute("SELECT COALESCE(MAX(id),0) FROM notes").fetchone()[0]
            if after > revision:
                raise ValueError("Cursor ahead of this project. Read again without after.")
            # A first read gives recent entries. Subsequent reads never skip a burst.
            order = "ASC" if incremental else "DESC"
            rows = db.execute(
                f"SELECT * FROM notes WHERE id>? ORDER BY id {order} LIMIT ?", (after, limit + 1)
            ).fetchall()
            notes = [_note(r) for r in rows[:limit]]
            tasks = self._tasks(db, 501 if board else 51)
            result = {
                "project": self.project,
                "revision": revision,
                "agent": self.agent,
                "next_after": notes[-1]["id"] if incremental and notes else revision,
                "has_more": len(rows) > limit and incremental,
                "history_truncated": not incremental and len(rows) > limit,
                "notes": notes,
                "tasks": tasks[: 500 if board else 50],
                "tasks_truncated": len(tasks) > (500 if board else 50),
            }
            from .transfer import annotate_origins

            annotate_origins(db, notes)
            if remote:
                from .worker import active_workers

                workers = active_workers(db)
                pending = self._pending(db)
                result["agents"] = self._roster(db, workers)
                for task in result["tasks"]:
                    task["dispatched"] = task["id"] in pending
                result["remote_tag"] = self._remote_tag(revision, workers, pending)
            if not incremental and not board:
                # IDs track ingestion for paging. Highlights rank by the original
                # UTC timestamp, and task handoffs follow the current assignment.
                cutoff = notes[-1]["id"] if notes else 0
                older = db.execute(
                    "SELECT * FROM (SELECT * FROM notes WHERE to_agent=? AND id<? "
                    "AND NOT EXISTS (SELECT 1 FROM tasks WHERE handoff_id=notes.id) "
                    "ORDER BY kind='progress',created_at DESC,id DESC LIMIT 3) UNION ALL "
                    "SELECT * FROM (SELECT * FROM notes WHERE kind='handoff' "
                    "AND to_agent IS NULL AND id<? AND NOT EXISTS "
                    "(SELECT 1 FROM tasks WHERE handoff_id=notes.id "
                    "AND (owner IS NOT NULL OR to_agent IS NOT NULL)) "
                    "ORDER BY created_at DESC,id DESC LIMIT 1) UNION ALL "
                    "SELECT * FROM (SELECT * FROM notes WHERE kind='decision' "
                    "AND to_agent IS NOT ? AND id<? ORDER BY created_at DESC,id DESC LIMIT 2) "
                    "ORDER BY created_at DESC,id DESC",
                    (self.agent, cutoff, cutoff, self.agent, cutoff),
                )
                highlights = [_note(r) for r in older]
                # Reserve a separate, bounded slot for the handoffs behind the
                # first few active tasks, even after a burst of direct messages.
                linked = [
                    task["handoff_id"]
                    for task in result["tasks"]
                    if task["handoff_id"]
                    and task["handoff_id"] < cutoff
                    and task["status"] != "done"
                    and (task["owner"] or task["to_agent"]) == self.agent
                ][:3]
                if linked:
                    params = ",".join("?" for _ in linked)
                    highlights.extend(
                        _note(row)
                        for row in db.execute(
                            f"SELECT * FROM notes WHERE kind='handoff' AND id IN ({params})",
                            linked,
                        )
                    )
                annotate_origins(db, highlights)
                result["highlights"] = highlights
            return result

    def get(self, record_type: Literal["note", "task"], record_id: int) -> dict:
        """Resolve either end of a handoff, even outside the latest page."""
        from .transfer import annotate_origins

        if record_type not in ("note", "task") or not 0 < record_id <= 2**63 - 1:
            raise ValueError("Choose note or task and a positive ID")
        with self._transaction() as db:
            if record_type == "task":
                task_row = db.execute("SELECT * FROM tasks WHERE id=?", (record_id,)).fetchone()
                if not task_row:
                    raise ValueError(f"Task #{record_id} not found")
                note_id = task_row["handoff_id"]
            else:
                note_id = record_id
                task_row = db.execute(
                    "SELECT * FROM tasks WHERE handoff_id=?", (note_id,)
                ).fetchone()
            note = task = None
            conflicts = []
            if note_id is not None:
                row = db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
                if not row:
                    raise ValueError(f"Note #{note_id} not found")
                note = _note(row)
                annotate_origins(db, [note])
            if task_row:
                task = _task(task_row)
                if task["status"] != "done":
                    conflicts = [
                        other
                        for other in self._conflicts(db, task["files"])
                        if other["id"] != task["id"]
                    ]
            return {"note": note, "task": task, "conflicts": conflicts}

    def search(
        self,
        query: str,
        limit: int = 20,
        before: int | None = None,
        *,
        kind: Kind | None = None,
        agent: str | None = None,
        to_agent: str | None = None,
        file: str | None = None,
        match_all: bool = False,
    ) -> dict:
        if not 1 <= limit <= 50 or (before is not None and not 0 < before <= 2**63 - 1):
            raise ValueError("Expected a positive before ID and limit in 1..50")
        if kind is not None and kind not in KINDS:
            raise ValueError("Invalid note kind")
        if agent is not None:
            agent = name(agent)
        if to_agent is not None:
            to_agent = name(to_agent)
        if file is not None:
            file = _files([file])[0]
        query = _fold(clean(query, "query", 300))
        terms = query.split() if match_all else [query]

        def matches(body, paths, author, record_kind, recipient):
            # Match decoded fields, never the serialized JSON delimiters or escaping.
            paths = _legacy_files(json.loads(paths))
            if file is not None and file not in paths:
                return False
            fields = [_fold(v) for v in (body, author, record_kind, recipient or "", *paths)]
            return all(any(term in value for value in fields) for term in terms)

        with self._transaction() as db:
            db.create_function("matches", 5, matches, deterministic=True)
            rows = db.execute(
                "SELECT * FROM notes WHERE id<? AND (? IS NULL OR kind=?) "
                "AND (? IS NULL OR agent=?) AND (? IS NULL OR to_agent=?) "
                "AND matches(body,files,agent,kind,to_agent) ORDER BY id DESC LIMIT ?",
                (before or 2**63 - 1, kind, kind, agent, agent, to_agent, to_agent, limit + 1),
            ).fetchall()
            from .transfer import annotate_origins

            notes = [_note(r) for r in rows[:limit]]
            annotate_origins(db, notes)
            return {
                "project": self.project,
                "notes": notes,
                "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    def list_tasks(
        self,
        status: str | None = None,
        limit: int = 20,
        before: int | None = None,
        *,
        owner: str | None = None,
        to_agent: str | None = None,
    ) -> dict:
        if status not in (None, "open", "claimed", "done"):
            raise ValueError("Invalid task status")
        if not 1 <= limit <= 50 or (before is not None and not 0 < before <= 2**63 - 1):
            raise ValueError("Expected a positive before ID and limit in 1..50")
        if owner is not None:
            owner = name(owner)
        if to_agent is not None:
            to_agent = name(to_agent)
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM tasks WHERE id<? AND (? IS NULL OR status=?) "
                "AND (? IS NULL OR owner=?) AND (? IS NULL OR to_agent=?) ORDER BY id DESC LIMIT ?",
                (before or 2**63 - 1, status, status, owner, owner, to_agent, to_agent, limit + 1),
            ).fetchall()
            return {
                "tasks": [_task(r) for r in rows[:limit]],
                "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    def _create_task(self, db, title, files, to_agent, request_id=None, handoff_id=None):
        next_id = db.execute("SELECT COALESCE(MAX(id),0)+1 FROM tasks").fetchone()[0]
        note = self._add(db, f"Task #{next_id} opened · {title}", "progress", files, to_agent)
        db.execute(
            "INSERT INTO tasks(id,title,status,created_by,updated_at,revision,files,to_agent,"
            "request_id,handoff_id) VALUES (?,?,'open',?,?,?,?,?,?,?)",
            (
                next_id,
                title,
                self.agent,
                note["created_at"],
                note["id"],
                json.dumps(files, ensure_ascii=False),
                to_agent,
                request_id,
                handoff_id,
            ),
        )
        if request_id is not None:
            db.execute(_TASK_REQUESTS)
            db.execute(
                "INSERT INTO task_requests(task_id,creation) VALUES (?,?)", (next_id, note["id"])
            )
        return _task(db.execute("SELECT * FROM tasks WHERE id=?", (next_id,)).fetchone())

    @staticmethod
    def _original_recipient(db, task):
        db.execute(_TASK_REQUESTS)
        origin = db.execute(
            "SELECT n.to_agent FROM task_requests r JOIN notes n ON n.id=r.creation "
            "WHERE r.task_id=?",
            (task["id"],),
        ).fetchone()
        if origin:
            return origin[0]
        # Before creation IDs were recorded, the immutable opening note still
        # carried the original recipient. Never guess from a mutable assignment.
        matches = db.execute(
            "SELECT id,to_agent FROM notes WHERE agent=? AND kind='progress' AND body=? "
            "AND id<=? AND files=? LIMIT 2",
            (
                task["created_by"],
                f"Task #{task['id']} opened · {task['title']}",
                task["revision"],
                task["files"],
            ),
        ).fetchall()
        if len(matches) != 1:
            raise ValueError("Cannot verify the original request. Check the existing task.")
        db.execute("INSERT INTO task_requests VALUES (?,?)", (task["id"], matches[0][0]))
        return matches[0][1]

    def create_task(
        self,
        title: str,
        files: list[str] | None = None,
        to_agent: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        title = clean(title, "title", 240)
        paths = _files(files)
        if to_agent is not None:
            to_agent = name(to_agent)
        if request_id is not None:
            request_id = clean(request_id, "request_id", 128)
        with self._transaction(write=True) as db:
            if request_id is not None:
                row = db.execute(
                    "SELECT * FROM tasks WHERE created_by=? AND request_id=?",
                    (self.agent, request_id),
                ).fetchone()
                if row:
                    old = _task(row)
                    original = self._original_recipient(db, row)
                    if (old["title"], old["files"], original) != (title, paths, to_agent):
                        raise ValueError("request_id has already been used with different content")
                    return old
            return self._create_task(db, title, paths, to_agent, request_id)

    def handoff(
        self,
        body: str,
        *,
        to_agent: str | None = None,
        files: list[str] | None = None,
        task_title: str | None = None,
        request_id: str | None = None,
    ) -> dict:
        """One commit records both a handoff and its optional follow-up task."""
        body = clean(body, "body", 4000)
        paths = _files(files)
        if to_agent is not None:
            to_agent = name(to_agent)
        if task_title is not None:
            task_title = clean(task_title, "task_title", 240)
        if request_id is not None:
            request_id = clean(request_id, "request_id", 128)
        with self._transaction(write=True) as db:
            if request_id is not None:
                old = db.execute(
                    "SELECT * FROM notes WHERE agent=? AND request_id=?", (self.agent, request_id)
                ).fetchone()
                if old:
                    note = _note(old)
                    linked = db.execute(
                        "SELECT * FROM tasks WHERE handoff_id=?", (note["id"],)
                    ).fetchone()
                    task = _task(linked) if linked else None
                    if (
                        note["kind"],
                        note["body"],
                        note["to_agent"],
                        note["files"],
                        task and task["title"],
                    ) != ("handoff", body, to_agent, paths, task_title):
                        raise ValueError("request_id has already been used with different content")
                    return {"note": note, "task": task}
            note = self._add(db, body, "handoff", paths, to_agent, request_id)
            task = None
            if task_title:
                task = self._create_task(db, task_title, paths, to_agent, handoff_id=note["id"])
            return {"note": note, "task": task}

    @staticmethod
    def _conflicts(db, files):
        if not files:
            return []
        wanted = {os.path.normcase(f) for f in files}
        result = []
        for row in db.execute(
            "SELECT id,owner,files FROM tasks WHERE status='claimed' ORDER BY id"
        ):
            shared = [f for f in json.loads(row["files"]) if os.path.normcase(f) in wanted]
            if shared:
                result.append({"id": row["id"], "owner": row["owner"], "files": shared})
        return result

    def claimed_overlaps(self) -> dict:
        """Return only paths shared by at least two currently claimed tasks."""
        owners = {}
        with self._transaction() as db:
            for row in db.execute(
                "SELECT id,owner,files FROM tasks WHERE status='claimed' ORDER BY id"
            ):
                for path in json.loads(row["files"]):
                    group = owners.setdefault(os.path.normcase(path), {"file": path, "tasks": {}})
                    group["tasks"][row["id"]] = {"id": row["id"], "owner": row["owner"]}
        return {
            "conflicts": [
                {"file": g["file"], "tasks": list(g["tasks"].values())}
                for g in owners.values()
                if len(g["tasks"]) > 1
            ]
        }

    def conflicts(self, files: list[str]) -> dict:
        paths = _files(files)
        if not paths:
            raise ValueError("Provide at least one relative file path")
        with self._transaction() as db:
            return {"conflicts": self._conflicts(db, paths)}

    def change_task(
        self,
        task_id: int,
        action: str,
        summary: str | None = None,
        *,
        allow_overlap: bool = False,
        expected_revision: int | None = None,
        expected_task_version: int | None = None,
    ) -> dict:
        if (
            type(task_id) is not int
            or not 0 < task_id < 2**63
            or action not in ("claim", "release", "finish")
        ):
            raise ValueError("Invalid task operation or ID")
        if expected_revision is not None and (
            type(expected_revision) is not int or not 0 < expected_revision < 2**63
        ):
            raise ValueError("Invalid task revision")
        if expected_task_version is not None and (
            type(expected_task_version) is not int or not 0 < expected_task_version < 2**63
        ):
            raise ValueError("Invalid task version")
        summary = clean(summary, "summary", 1000) if action == "finish" else None
        with self._transaction(write=True) as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError(f"Task #{task_id} not found")
            if (expected_revision is not None and row["revision"] != expected_revision) or (
                expected_task_version is not None and row["task_version"] != expected_task_version
            ):
                raise TaskVersionConflict(row)
            return self._transition(
                db,
                row,
                action,
                summary,
                allow_overlap,
                checked=expected_revision is not None or expected_task_version is not None,
            )

    def _transition(
        self, db, row, action, summary=None, allow_overlap=False, *, checked=False, token=None
    ):
        task_id = row["id"]
        db.execute(_CLAIMS)
        db.execute("DELETE FROM dispatches WHERE task_id=?", (task_id,))
        paths = json.loads(row["files"])
        if action == "claim":
            if row["status"] != "open":
                raise ValueError(f"Task #{task_id} is {row['status']} by {row['owner']}")
            collisions = self._conflicts(db, paths)
            if collisions and not allow_overlap:
                first = collisions[0]
                raise ValueError(
                    f"{first['files'][0]} overlaps task #{first['id']} claimed by {first['owner']}. "
                    "Coordinate before using --allow-overlap (MCP: allow_overlap=true)."
                )
            status, owner = "claimed", self.agent
        else:
            if row["status"] != "claimed" or row["owner"] != self.agent:
                raise ValueError(
                    "Only the current owner of a claimed task can release or finish it"
                )
            # Older clients may omit the revision on their first claim. Once
            # the same name reclaims a task, a delayed request is ambiguous.
            claim = db.execute(
                "SELECT revision,repeated,token FROM task_claims WHERE task_id=? AND agent=?",
                (task_id, self.agent),
            ).fetchone()
            if (
                not checked
                and claim
                and (claim["repeated"] or claim["revision"] != row["revision"])
            ):
                raise ValueError(
                    "Reclaimed task. Supply the task_version or revision returned when you claimed it."
                )
            if (
                action == "finish"
                and claim
                and claim["token"]
                and claim["revision"] == row["revision"]
                and not db.execute(
                    "SELECT 1 FROM worker_leases WHERE agent=? AND token=? AND expires>?",
                    (self.agent, claim["token"], time.time()),
                ).fetchone()
            ):
                raise ValueError("Worker lease expired")
            status, owner = ("done", self.agent) if action == "finish" else ("open", None)
        body = f"Task #{task_id} {status} · {row['title']}"
        if summary:
            body += f"\n{summary}"
        note = self._add(db, body, "progress", paths)
        db.execute(
            "UPDATE tasks SET status=?,owner=?,updated_at=?,summary=?,revision=? WHERE id=?",
            (status, owner, note["created_at"], summary, note["id"], task_id),
        )
        if action == "claim":
            db.execute(
                "INSERT INTO task_claims(task_id,agent,revision,token) VALUES (?,?,?,?) "
                "ON CONFLICT(task_id,agent) DO UPDATE SET revision=excluded.revision,"
                "repeated=1,token=excluded.token",
                (task_id, self.agent, note["id"], token),
            )
        elif action == "release":
            # Remember even a pre-upgrade claim so the next owner with this
            # name has to present a fresh revision. Discard any worker token.
            db.execute(
                "INSERT INTO task_claims(task_id,agent,revision) VALUES (?,?,?) "
                "ON CONFLICT(task_id,agent) DO UPDATE SET token=NULL",
                (task_id, self.agent, row["revision"]),
            )
        else:
            db.execute("DELETE FROM task_claims WHERE task_id=?", (task_id,))
        return _task(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())

    def _recover_claims(self, db):
        """Retire orphaned automatic claims under the lease write lock. Never requeue."""
        db.execute(_CLAIMS)
        lost = db.execute(
            "SELECT c.task_id,c.agent,c.revision,t.files FROM task_claims c "
            "JOIN tasks t ON t.id=c.task_id "
            "WHERE c.token IS NOT NULL AND NOT EXISTS (SELECT 1 FROM worker_leases l "
            "WHERE l.agent=c.agent AND l.token=c.token AND l.expires>?)",
            (time.time(),),
        ).fetchall()
        for task_id, owner, revision, files in lost:
            db.execute(
                "UPDATE task_claims SET token=NULL WHERE task_id=? AND agent=?", (task_id, owner)
            )
            if not db.execute(
                "SELECT 1 FROM tasks WHERE id=? AND owner=? AND revision=? AND status='claimed'",
                (task_id, owner, revision),
            ).fetchone():
                continue
            note = self._add(
                db,
                f"Task #{task_id} · {owner} worker interrupted. Check results before retrying.",
                "blocker",
                json.loads(files),
            )
            db.execute(
                "UPDATE tasks SET status='open',owner=NULL,updated_at=?,revision=? WHERE id=?",
                (note["created_at"], note["id"], task_id),
            )

    @staticmethod
    def _pending(db):
        rows = db.execute(
            "SELECT d.task_id FROM dispatches d JOIN tasks t ON t.id=d.task_id "
            "WHERE d.expires>? AND d.revision=t.revision AND t.status='open' ORDER BY d.task_id",
            (time.time(),),
        )
        return [r[0] for r in rows]

    @staticmethod
    def _remote_tag(revision, workers, pending):
        inputs = json.dumps([revision, sorted(workers), pending]).encode()
        return hashlib.sha256(inputs).hexdigest()[:32]

    def remote_tag(self):
        from .worker import active_workers

        with self._transaction() as db:
            revision = db.execute("SELECT COALESCE(MAX(id),0) FROM notes").fetchone()[0]
            return self._remote_tag(revision, active_workers(db), self._pending(db))

    @staticmethod
    def _roster(db, workers):
        agents = {}

        def entry(agent):
            if agent not in agents:
                agents[agent] = {
                    "name": agent,
                    "open": 0,
                    "claimed": 0,
                    "done": 0,
                    "last_at": None,
                    "worker": agent in workers,
                }
            return agents[agent]

        for worker in workers:
            entry(worker)
        for agent, last in db.execute("SELECT agent, MAX(created_at) FROM notes GROUP BY agent"):
            entry(agent)["last_at"] = last
        for agent, status, count in db.execute(
            "SELECT COALESCE(owner,to_agent), status, COUNT(*) FROM tasks "
            "GROUP BY COALESCE(owner,to_agent), status"
        ):
            if agent:
                entry(agent)[status] = count
        return sorted(
            agents.values(), key=lambda a: (not a["worker"], -a["claimed"], -a["open"], a["name"])
        )

    @staticmethod
    def _open_task(db, task_id, revision):
        if any(type(n) is not int or not 1 <= n < 2**63 for n in (task_id, revision)):
            raise ValueError("Invalid task ID or revision")
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            raise ValueError("Task changed. Refresh and check its latest state.")
        if row["status"] != "open" or row["revision"] != revision:
            raise TaskVersionConflict(row)
        return row

    @staticmethod
    def _dispatch_note(db, task):
        # Only the handoff created with this task may accompany a dispatch.
        # A new recipient can be assigned later, but the author cannot change.
        if task["handoff_id"] is None:
            return None
        row = db.execute(
            "SELECT * FROM notes WHERE id=? AND agent=? AND kind='handoff'",
            (task["handoff_id"], task["created_by"]),
        ).fetchone()
        if row is None:
            raise ValueError("Cannot verify this task's linked handoff. Review the task.")
        clean(row["body"], "handoff", 4000)
        return _note(row)

    @staticmethod
    def _engine(db, agent):
        from .worker import active_workers

        if not agent or agent not in active_workers(db):
            raise ValueError("Worker is offline. Start it on the computer.")
        return db.execute("SELECT engine FROM worker_leases WHERE agent=?", (agent,)).fetchone()[0]

    def preview_dispatch(self, task_id, revision):
        with self._transaction() as db:
            row = self._open_task(db, task_id, revision)
            info = {
                "task": _task(row),
                "note": self._dispatch_note(db, row),
                "engine": self._engine(db, row["to_agent"]),
            }
            if info["engine"] in ("ollama", "stdio", "codex"):
                from .worker import worker_details

                info.update(worker_details(db, row["to_agent"], info["engine"]))
            return info

    def route_task(
        self, task_id, revision, *, to_agent=None, device=None, engine=None, model_id=None
    ):
        """Reassign open work, or explicitly authorize one short-lived worker run."""

        with self._transaction(write=True) as db:
            row = self._open_task(db, task_id, revision)
            if device is not None:
                target = row["to_agent"]
                current_engine = self._engine(db, target)
                if engine is not None and current_engine != engine:
                    raise ValueError("Worker changed. Preview the task again.")
                if current_engine in ("ollama", "stdio", "codex"):
                    from .worker import worker_details

                    if model_id != worker_details(db, target, current_engine).get("model_id"):
                        raise ValueError("Worker model changed. Preview the task again.")
                elif model_id is not None:
                    raise ValueError("Unexpected model ID")
                self._dispatch_note(db, row)
                if task_id in self._pending(db):
                    raise ValueError("Task is already waiting for this worker")
                verb = "dispatched to"
            else:
                target = name(to_agent)
                verb = "assigned to"
            note = self._add(
                db,
                f"Task #{task_id} {verb} {target} · {row['title']}",
                "progress",
                json.loads(row["files"]),
                target,
            )
            db.execute(
                "UPDATE tasks SET to_agent=?,updated_at=?,revision=? WHERE id=?",
                (target, note["created_at"], note["id"], task_id),
            )
            db.execute("DELETE FROM dispatches WHERE task_id=?", (task_id,))
            if device is not None:
                db.execute(
                    "INSERT INTO dispatches(task_id,revision,device,expires) VALUES (?,?,?,?)",
                    (task_id, note["id"], device, time.time() + 120),
                )
            return _task(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())

    def revoke_dispatches(self, device):
        with self._transaction(write=True) as db:
            db.execute("DELETE FROM dispatches WHERE device=? OR expires<=?", (device, time.time()))

    def claim_dispatch(self, *, token=None):
        """Only explicit phone dispatches qualify. Normal task routing never runs a CLI."""

        def candidates(db):
            if (
                token is not None
                and not db.execute(
                    "SELECT 1 FROM worker_leases WHERE agent=? AND token=? AND expires>?",
                    (self.agent, token, time.time()),
                ).fetchone()
            ):
                raise ValueError("Worker lease expired")
            return db.execute(
                "SELECT t.* FROM dispatches d JOIN tasks t ON t.id=d.task_id "
                "WHERE t.status='open' AND t.revision=d.revision AND t.to_agent=? AND d.expires>? "
                "ORDER BY d.revision",
                (self.agent, time.time()),
            )

        # Polling an idle worker should not take the project's only writer lock.
        # The read is a hint. Recheck the lease and queue under the write lock.
        with self._transaction() as db:
            if candidates(db).fetchone() is None:
                return None
        with self._transaction(write=True) as db:
            for row in candidates(db):
                if self._conflicts(db, json.loads(row["files"])):
                    continue
                note = self._dispatch_note(db, row)
                # Tool permission is bound to this specific dispatch and is consumed
                # by the claim's cascading delete. It never follows an ordinary retry.
                job = {"note": note}
                if db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_tool_grants'"
                ).fetchone():
                    grant = db.execute(
                        "SELECT lang FROM personal_tool_grants WHERE task_id=?", (row["id"],)
                    ).fetchone()
                    if grant:
                        job["tools_lang"] = grant[0]
                job["task"] = self._transition(db, row, "claim", token=token)
                return job
        return None
