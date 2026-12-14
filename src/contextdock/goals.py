"""Reviewed personal goals. Each step is an ordinary, private to-do."""

import hashlib
import json
from itertools import groupby
from operator import itemgetter

from . import reminders
from .personal import _checked
from .store import Store

_GOALS = """
CREATE TABLE IF NOT EXISTS personal_goals (
    id INTEGER PRIMARY KEY,
    request_hash BLOB UNIQUE NOT NULL,
    fingerprint BLOB NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0
)
"""
_STEPS = """
CREATE TABLE IF NOT EXISTS personal_goal_steps (
    goal_id INTEGER NOT NULL REFERENCES personal_goals(id),
    position INTEGER NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    item_id INTEGER UNIQUE NOT NULL REFERENCES personal_todos(id),
    PRIMARY KEY (goal_id, position)
)
"""

# Completing and reopening a step must invalidate an old approval even when both
# edits happen within one millisecond or come from an older to-do client.
_TRACK = """
CREATE TRIGGER IF NOT EXISTS personal_goal_step_changed
AFTER UPDATE OF done,title,due_at ON personal_todos
WHEN OLD.done IS NOT NEW.done OR OLD.title IS NOT NEW.title OR OLD.due_at IS NOT NEW.due_at
BEGIN
    UPDATE personal_goal_steps SET revision=revision+1 WHERE item_id=NEW.id;
END
"""


def _exists(db):
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_goals'"
        ).fetchone()
        is not None
    )


def _steps(steps):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ValueError("A goal needs 1 to 12 steps")
    result = []
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"title", "due_at"}:
            raise ValueError("Expected a step title and a due date with UTC offset or null")
        title = _checked(step["title"], "step title", 240)
        value = (title, reminders._canonical(step["due_at"]))
        if value in result:
            raise ValueError("Duplicate goal step. Change its title or time.")
        result.append(value)
    return result


def _read(db, goal_id=None):
    if not _exists(db):
        return []
    query = (
        "SELECT g.id,g.title,g.created_at,s.item_id,t.title IS NOT NULL AS present,t.done "
        "FROM personal_goals g JOIN personal_goal_steps s ON s.goal_id=g.id "
        "LEFT JOIN personal_todos t ON t.id=s.item_id WHERE g.archived=0"
    )
    if goal_id is not None:
        query += " AND g.id=?"
    rows = db.execute(
        query + " ORDER BY g.id DESC,s.position", (goal_id,) if goal_id is not None else ()
    )
    result = []
    for key, group in groupby(rows, itemgetter("id", "title", "created_at")):
        ident, title, created = key
        links = list(group)
        # Removal wipes a to-do's title and sets done=1. Exclude these tombstones
        # from both counts so deleting a step never counts as completing it.
        items = [row["item_id"] for row in links if row["present"]]
        done = sum(bool(row["done"]) for row in links if row["present"])
        result.append(
            {
                "id": ident,
                "title": title,
                "created_at": created,
                "items": items,
                "total": len(items),
                "done": done,
                "removed": len(links) - len(items),
                "completed": bool(items) and len(items) == done,
            }
        )
    return result


def list_goals(store: Store) -> list[dict]:
    """Newest first. Item IDs follow the approved order, independent of due dates."""
    with store._transaction() as db:
        return _read(db)


def snapshot(store: Store) -> tuple[list[dict], list[dict]]:
    """Read all to-dos and goals together so every visible step can be resolved."""
    with store._transaction() as db:
        return reminders._list_items(db), _read(db)


def _valid_id(value):
    return type(value) is int and 1 <= value < 2**63


def step_revision(db, goal_id: int, item_id: int) -> int:
    """Bind the preview to this active step inside the caller's transaction."""
    if not _valid_id(goal_id) or not _valid_id(item_id):
        raise ValueError("Invalid goal or step ID")
    if _exists(db):
        row = db.execute(
            "SELECT s.revision FROM personal_goals g JOIN personal_goal_steps s ON g.id=s.goal_id "
            "JOIN personal_todos t ON t.id=s.item_id "
            "WHERE g.id=? AND g.archived=0 AND t.id=? AND t.done=0 AND t.title IS NOT NULL",
            (goal_id, item_id),
        ).fetchone()
        if row:
            return row[0]
    raise ValueError("Goal step unavailable or already done")


def check_step(db, goal_id: int, item_id: int) -> None:
    step_revision(db, goal_id, item_id)


def create(store: Store, *, title: str, steps: list[dict], request_id: str) -> dict:
    """Save an explicitly confirmed batch in one transaction, including retry state."""
    title = _checked(title, "goal title", 240)
    entries = _steps(steps)
    key = hashlib.sha256(_checked(request_id, "request_id", 128).encode()).digest()
    fingerprint = hashlib.sha256(
        json.dumps([title, entries], separators=(",", ":")).encode()
    ).digest()
    with store._transaction(write=True) as db:
        # Keep schema creation in this same transaction. executescript would commit it.
        db.execute(reminders._SCHEMA)
        db.execute("CREATE INDEX IF NOT EXISTS personal_todos_due ON personal_todos(done,due_at)")
        db.execute(_GOALS)
        db.execute(_STEPS)
        db.execute(_TRACK)
        old = db.execute(
            "SELECT id,fingerprint,archived FROM personal_goals WHERE request_hash=?", (key,)
        ).fetchone()
        if old is not None:
            if old["archived"] or old["fingerprint"] != fingerprint:
                raise ValueError(
                    "request_id has already been used for a different or archived goal"
                )
            return _read(db, old["id"])[0]

        created = reminders.now_utc()
        goal_id = db.execute(
            "INSERT INTO personal_goals(request_hash,fingerprint,title,created_at) VALUES (?,?,?,?)",
            (key, fingerprint, title, created),
        ).lastrowid
        for position, (step_title, due_at) in enumerate(entries):
            # A normal reminder request ID cannot contain a NUL. Keep the two
            # retry namespaces separate even if a client uses the same ID for both.
            item_key = hashlib.sha256(b"goal\x00" + key + bytes([position])).digest()
            item_id = db.execute(
                "INSERT INTO personal_todos(request_hash,title,due_at,created_at,active_at) "
                "VALUES (?,?,?,?,?)",
                (item_key, step_title, due_at, created, created),
            ).lastrowid
            db.execute(
                "INSERT INTO personal_goal_steps(goal_id,position,item_id) VALUES (?,?,?)",
                (goal_id, position, item_id),
            )
        return _read(db, goal_id)[0]


def archive(store: Store, *, goal_id: int) -> dict:
    """Hide the goal and preserve all of its reminders, including pending alarms."""
    if not _valid_id(goal_id):
        raise ValueError("Invalid goal ID")
    with store._transaction(write=True) as db:
        if (
            not _exists(db)
            or not db.execute(
                "UPDATE personal_goals SET archived=1 WHERE id=?", (goal_id,)
            ).rowcount
        ):
            raise ValueError("Goal not found")
        return {"id": goal_id, "archived": True}
