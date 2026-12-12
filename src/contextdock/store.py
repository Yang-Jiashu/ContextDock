"""One private SQLite journal per project. A task change and its note commit together."""

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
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
# A small guard against accidentally pasting common secrets. Never log the input.
_SECRET = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|"
    r"\b(?:sk-[a-zA-Z0-9_-]{20,}|gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_\w{30,})|"
    r"(?i:\bauthorization\s*:\s*bearer\s+\S{12,})"
)


def clean(text: str, field: str, maximum: int) -> str:
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        raise ValueError(f"{field} must be nonempty text")
    value = text.strip()
    if len(value) > maximum:
        raise ValueError(f"{field} exceeds {maximum} characters")
    if _SECRET.search(value):
        raise ValueError(f"Possible credential in {field}. Remove it before sharing.")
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
    """Return local checkout root and identity shared by its linked worktrees."""
    directory = directory.expanduser().resolve(strict=True)
    if not directory.is_dir():
        raise ValueError("Project must be a directory")
    root = _git(directory, "--show-toplevel")
    if root is None:
        return directory, directory
    common = _git(root, "--git-common-dir")
    if common and common.name == ".git":
        return root, common.parent
    return root, common or root


def _note(row: sqlite3.Row) -> dict:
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
        if path not in result:
            result.append(path)
    return result


class Store:
    def __init__(self, project: Path, agent: str, *, home: Path | None = None):
        self.agent = name(agent)
        self.root, identity = project_paths(project)
        self.project = identity.name or str(identity)
        home = (
            home
            or Path(os.environ.get("CONTEXTDOCK_HOME") or Path.home() / ".contextdock").expanduser()
        )
        home = home.expanduser().resolve()
        home.mkdir(parents=True, mode=0o700, exist_ok=True)
        project_id = hashlib.sha256(os.fsencode(os.path.normcase(str(identity)))).hexdigest()
        self.path = home / f"{project_id}.sqlite3"
        self.path.touch(mode=0o600, exist_ok=True)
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

    @contextmanager
    def _transaction(self, *, write=False):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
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

    @staticmethod
    def _tasks(db, limit):
        rows = db.execute(
            "SELECT * FROM tasks ORDER BY status='done',revision DESC LIMIT ?", (limit,)
        )
        return [dict(row) for row in rows]

    def read(self, after: int | None = None, limit: int = 20, *, board: bool = False) -> dict:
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
            if not incremental and not board:
                # Look behind the latest page. A burst of general decisions must
                # never crowd all earlier messages to this particular agent out.
                cutoff = notes[-1]["id"] if notes else 0
                older = db.execute(
                    "SELECT * FROM (SELECT * FROM notes WHERE to_agent=? AND id<? "
                    "ORDER BY id DESC LIMIT 3) UNION ALL "
                    "SELECT * FROM (SELECT * FROM notes WHERE kind='decision' "
                    "AND to_agent IS NOT ? AND id<? ORDER BY id DESC LIMIT 2) ORDER BY id DESC",
                    (self.agent, cutoff, self.agent, cutoff),
                )
                highlights = [_note(r) for r in older]
                annotate_origins(db, highlights)
                result["highlights"] = highlights
            return result

    def search(self, query: str, limit: int = 20, before: int | None = None) -> dict:
        if not 1 <= limit <= 50 or (before is not None and not 0 < before <= 2**63 - 1):
            raise ValueError("Expected a positive before ID and limit in 1..50")
        query = _fold(clean(query, "query", 300))
        with self._transaction() as db:
            db.create_function("fold", 1, _fold, deterministic=True)
            rows = db.execute(
                "SELECT * FROM notes WHERE id<? AND instr(fold(body||char(10)||files||char(10)||"
                "agent||char(10)||kind||char(10)||coalesce(to_agent,'')),?)>0 ORDER BY id DESC LIMIT ?",
                (before or 2**63 - 1, query, limit + 1),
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
        self, status: str | None = None, limit: int = 20, before: int | None = None
    ) -> dict:
        if status not in (None, "open", "claimed", "done"):
            raise ValueError("Invalid task status")
        if not 1 <= limit <= 50 or (before is not None and not 0 < before <= 2**63 - 1):
            raise ValueError("Expected a positive before ID and limit in 1..50")
        with self._transaction() as db:
            rows = db.execute(
                "SELECT * FROM tasks WHERE id<? AND (? IS NULL OR status=?) ORDER BY id DESC LIMIT ?",
                (before or 2**63 - 1, status, status, limit + 1),
            ).fetchall()
            return {
                "tasks": [dict(r) for r in rows[:limit]],
                "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    def create_task(self, title: str) -> dict:
        title = clean(title, "title", 240)
        with self._transaction(write=True) as db:
            next_id = db.execute("SELECT COALESCE(MAX(id),0)+1 FROM tasks").fetchone()[0]
            note = self._add(db, f"Task #{next_id} opened · {title}", "progress", [])
            db.execute(
                "INSERT INTO tasks(id,title,status,created_by,updated_at,revision) "
                "VALUES (?,?,'open',?,?,?)",
                (next_id, title, self.agent, note["created_at"], note["id"]),
            )
            return dict(db.execute("SELECT * FROM tasks WHERE id=?", (next_id,)).fetchone())

    def change_task(self, task_id: int, action: str, summary: str | None = None) -> dict:
        if not 0 < task_id <= 2**63 - 1 or action not in ("claim", "release", "finish"):
            raise ValueError("Invalid task operation or ID")
        summary = clean(summary, "summary", 1000) if action == "finish" else None
        with self._transaction(write=True) as db:
            row = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                raise ValueError(f"Task #{task_id} not found")
            if action == "claim":
                if row["status"] != "open":
                    raise ValueError(f"Task #{task_id} is {row['status']} by {row['owner']}")
                status, owner = "claimed", self.agent
            else:
                if row["status"] != "claimed" or row["owner"] != self.agent:
                    raise ValueError(
                        "Only the current owner of a claimed task can release or finish it"
                    )
                status, owner = ("done", self.agent) if action == "finish" else ("open", None)
            body = f"Task #{task_id} {status} · {row['title']}"
            if summary:
                body += f"\n{summary}"
            note = self._add(db, body, "progress", [])
            db.execute(
                "UPDATE tasks SET status=?,owner=?,updated_at=?,summary=?,revision=? WHERE id=?",
                (status, owner, note["created_at"], summary, note["id"], task_id),
            )
            return dict(db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())
