"""Private to-dos, separate from the shared agent journal and its export stream."""

import hashlib
import math
import re
from datetime import UTC, datetime, timedelta

from .store import Store, clean

_TTL = 300
# Keep an opaque retry key after deletion. A delayed client retry must not
# recreate a deleted item or cause SQLite to reuse a notification's deep link.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_todos (
    id INTEGER PRIMARY KEY,
    request_hash BLOB UNIQUE NOT NULL,
    title TEXT,
    due_at TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    active_at TEXT NOT NULL
)
"""
_FIELDS = "id,title,due_at,done,created_at"


def _now() -> datetime:
    return datetime.now(UTC)


def _stamp(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def now_utc() -> str:
    return _stamp(_now())


def _canonical(value: str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?"
        r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
        value,
    ):
        try:
            # The SQLite due index and the retry comparison both rely on
            # a single lexically ordered representation for each instant.
            return _stamp(datetime.fromisoformat(value).astimezone(UTC))
        except (ValueError, OverflowError):
            pass
    raise ValueError(
        "Use a due date with a UTC offset such as 2026-12-14T07:00:00+08:00, Z or null."
    )


def _exists(db) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='personal_todos'"
        ).fetchone()
        is not None
    )


def _item(row) -> dict:
    return {**dict(row), "done": bool(row["done"])}


def _list_items(db) -> list[dict]:
    if not _exists(db):
        return []
    rows = db.execute(
        f"SELECT {_FIELDS} FROM personal_todos WHERE title IS NOT NULL "
        "ORDER BY done, due_at IS NULL, due_at, id DESC"
    )
    return [_item(row) for row in rows]


def list_items(store: Store) -> list[dict]:
    with store._transaction() as db:
        return _list_items(db)


def add(store: Store, *, title: str, due_at: str | None = None, request_id: str) -> dict:
    title = clean(title, "title", 240)
    due_at = _canonical(due_at)
    key = hashlib.sha256(clean(request_id, "request_id", 128).encode()).digest()
    with store._transaction(write=True) as db:
        db.execute(_SCHEMA)
        db.execute("CREATE INDEX IF NOT EXISTS personal_todos_due ON personal_todos(done,due_at)")
        created = now_utc()
        db.execute(
            "INSERT INTO personal_todos(request_hash,title,due_at,created_at,active_at) "
            "VALUES (?,?,?,?,?) ON CONFLICT(request_hash) DO NOTHING",
            (key, title, due_at, created, created),
        )
        row = db.execute(
            f"SELECT {_FIELDS} FROM personal_todos WHERE request_hash=?", (key,)
        ).fetchone()
        if row["title"] != title or row["due_at"] != due_at:
            raise ValueError("request_id has already been used for a different or deleted item")
        return _item(row)


def _lookup(db, item_id):
    if type(item_id) is not int or not 1 <= item_id < 2**63:
        raise ValueError("Invalid to-do ID")
    if _exists(db):
        row = db.execute(f"SELECT {_FIELDS} FROM personal_todos WHERE id=?", (item_id,)).fetchone()
        if row:
            return row
    raise ValueError("To-do not found")


def set_done(store: Store, *, item_id: int, done: bool) -> dict:
    if type(done) is not bool:
        raise ValueError("Expected a boolean for done")
    with store._transaction(write=True) as db:
        row = _lookup(db, item_id)
        if row["title"] is None:
            raise ValueError("To-do not found")
        if bool(row["done"]) != done:
            from .secretary import reminder_changed

            reminder_changed(db, item_id, done)
            # Reopening an overdue item does not resurrect its past alarm.
            db.execute(
                "UPDATE personal_todos SET done=?,active_at=? WHERE id=?",
                (done, now_utc(), item_id),
            )
        return {**_item(row), "done": done}


def remove(store: Store, *, item_id: int) -> dict:
    with store._transaction(write=True) as db:
        from .secretary import reminder_changed

        _lookup(db, item_id)
        db.execute("UPDATE personal_todos SET title=NULL,due_at=NULL,done=1 WHERE id=?", (item_id,))
        # Let the scheduling hook distinguish removal from a checked item.
        reminder_changed(db, item_id, True)
        return {"id": item_id, "removed": True}


def due_since(store: Store, after: str) -> tuple[str, list]:
    """Collect only IDs and times. Never recover old alarms after a long sleep."""
    now = _now()
    through = _stamp(now)
    after = max(after, _stamp(now - timedelta(seconds=_TTL)))
    with store._transaction() as db:
        if not _exists(db):
            return through, []
        rows = db.execute(
            "SELECT id,due_at FROM personal_todos WHERE done=0 AND due_at>? AND due_at<=? "
            "AND active_at<=due_at ORDER BY due_at,id",
            (after, through),
        ).fetchall()
        return through, rows


def ttl_remaining(store: Store, item_id: int) -> int:
    """Check cancellation and expiry again just before each delivery attempt."""
    with store._transaction() as db:
        row = db.execute(
            "SELECT due_at FROM personal_todos WHERE id=? AND done=0 AND active_at<=due_at",
            (item_id,),
        ).fetchone()
    if not row:
        return 0
    age = (_now() - datetime.fromisoformat(row[0])).total_seconds()
    return math.ceil(_TTL - age) if 0 <= age < _TTL else 0
