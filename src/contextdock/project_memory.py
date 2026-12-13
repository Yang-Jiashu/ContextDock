"""Versioned project memory. Only material explicitly published here can be recalled.

Every change and its text-free journal pointer share one write transaction. Old
journal entries never duplicate the text of a corrected or forgotten memory.
"""

import hashlib
import json
from datetime import UTC, datetime

from .personal import _checked
from .store import Store, _now, clean

KINDS = ("note", "decision", "preference", "experience", "finding")
_HEADS = """
CREATE TABLE IF NOT EXISTS project_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    revision INTEGER NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
)
"""
_VERSIONS = """
CREATE TABLE IF NOT EXISTS project_memory_versions (
    memory_id INTEGER NOT NULL REFERENCES project_memories(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    body TEXT NOT NULL,
    kind TEXT NOT NULL,
    source_note INTEGER REFERENCES notes(id),
    valid_until TEXT,
    archived INTEGER NOT NULL,
    editor TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (memory_id, revision)
)
"""
# Deletion leaves only a hash to prevent a delayed publication from reviving a memory.
_KEYS = """
CREATE TABLE IF NOT EXISTS project_memory_requests (
    key BLOB PRIMARY KEY NOT NULL,
    memory_id INTEGER REFERENCES project_memories(id) ON DELETE SET NULL
)
"""
_COLUMNS = """
    m.id, m.created_by, m.created_at, v.revision, v.body, v.kind, v.source_note,
    v.valid_until, v.archived, v.editor, v.updated_at
"""
_FROM = """
    FROM project_memories m JOIN project_memory_versions v ON v.memory_id=m.id
"""
_LATEST = _FROM + " AND v.revision=m.revision"
_LIVE = " v.archived=0 AND (v.valid_until IS NULL OR v.valid_until>?)"


def _project(store):
    if store.isolated or store.vault is not None:
        raise ValueError("Shared memory requires a project workspace")


def _exists(db):
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_memories'"
        ).fetchone()
        is not None
    )


def _number(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("Expected a positive integer")
    return value


def _limit(value):
    if _number(value) > 20:
        raise ValueError("Memory limit must be in 1..20")
    return value


def _deadline(value):
    if value in (None, "never"):
        return None
    try:
        until = datetime.fromisoformat(clean(value, "valid_until", 48))
        if until.tzinfo is None:
            raise ValueError
        return until.astimezone(UTC).isoformat(timespec="milliseconds")
    except (ValueError, OverflowError):
        raise ValueError("Use an ISO timestamp with UTC offset, or never") from None


def _item(row, now, *, historical=False):
    item = dict(row)
    if item.pop("archived"):
        item["status"] = "archived"
    elif item["valid_until"] is not None and item["valid_until"] <= now:
        item["status"] = "expired"
    else:
        item["status"] = "active"
    # History is the only explicit interface for reading retired text.
    if not historical and item["status"] != "active":
        del item["body"]
    return item


def _current(db, memory_id):
    ident = _number(memory_id)
    row = (
        _exists(db)
        and db.execute("SELECT " + _COLUMNS + _LATEST + " WHERE m.id=?", (ident,)).fetchone()
    )
    if not row:
        raise ValueError("Unknown project memory")
    return row


def _save(store, db, ident, version, body, kind, source_note, until, archived, action, now):
    db.execute(
        "INSERT INTO project_memory_versions VALUES (?,?,?,?,?,?,?,?,?)",
        (ident, version, body, kind, source_note, until, archived, store.agent, now),
    )
    store._add(db, f"Project memory #{ident} · v{version} · {action}", "progress", [])
    return {"memory": _item(_current(db, ident), now)}


def publish(
    store: Store, body, *, kind="note", source_note=None, valid_until=None, request_id=None
):
    """Publish reviewed text, optionally pointing to an existing shared note."""
    _project(store)
    if kind not in KINDS:
        raise ValueError(f"Choose a memory kind from {KINDS}")
    body = _checked(body, "memory", 1000)
    until = _deadline(valid_until)
    with store._transaction(write=True) as db:
        if (
            source_note is not None
            and not db.execute("SELECT 1 FROM notes WHERE id=?", (_number(source_note),)).fetchone()
        ):
            raise ValueError("Unknown source note")
        for sql in (_HEADS, _VERSIONS, _KEYS):
            db.execute(sql)
        now = _now()
        if request_id is not None:
            key = hashlib.sha256(
                json.dumps([store.agent, clean(request_id, "request_id", 128)]).encode()
            ).digest()
            old = db.execute(
                "SELECT memory_id FROM project_memory_requests WHERE key=?", (key,)
            ).fetchone()
            if old:
                if old[0] is not None:
                    row = _current(db, old[0])
                    if row["revision"] == 1 and (
                        row["body"],
                        row["kind"],
                        row["source_note"],
                        row["valid_until"],
                    ) == (body, kind, source_note, until):
                        return {"memory": _item(row, now)}
                raise ValueError("Publication key already used. Check current memory.")
        if until and until <= now:
            raise ValueError("Use a future valid_until")
        ident = db.execute(
            "INSERT INTO project_memories(revision,created_by,created_at) VALUES (1,?,?)",
            (store.agent, now),
        ).lastrowid
        if request_id is not None:
            db.execute("INSERT INTO project_memory_requests VALUES (?,?)", (key, ident))
        return _save(store, db, ident, 1, body, kind, source_note, until, 0, "published", now)


def change(
    store: Store, action, memory_id, revision, *, body=None, valid_until=None, from_revision=None
):
    """Compare and swap. A correction cannot implicitly unarchive or extend expiry."""
    _project(store)
    with store._transaction(write=True) as db:
        row = _current(db, memory_id)
        if row["revision"] != _number(revision):
            raise ValueError("Project memory changed. Refresh before editing.")
        if action == "forget":
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM project_memories WHERE id=?", (memory_id,))
            store._add(db, f"Project memory #{memory_id} · forgotten", "progress", [])
            return {"id": memory_id, "deleted": True}

        now = _now()
        archived = row["archived"]
        until = row["valid_until"]
        if action == "archive":
            if archived:
                raise ValueError("Already archived")
            archived = 1
        elif action == "restore":
            if from_revision is not None:
                row = db.execute(
                    "SELECT " + _COLUMNS + _FROM + " WHERE m.id=? AND v.revision=?",
                    (memory_id, _number(from_revision)),
                ).fetchone()
                if not row:
                    raise ValueError("Unknown project memory revision")
            archived = 0
        elif action == "correct":
            body = _checked(body, "memory", 1000)
        else:
            raise ValueError("Unknown memory action")
        if valid_until is not None:
            until = _deadline(valid_until)
        if action != "archive" and until and until <= now:
            raise ValueError("Specify a new future valid_until or never")
        db.execute("UPDATE project_memories SET revision=revision+1 WHERE id=?", (memory_id,))
        return _save(
            store,
            db,
            memory_id,
            revision + 1,
            body or row["body"],
            row["kind"],
            row["source_note"],
            until,
            archived,
            {"archive": "archived", "restore": "restored", "correct": "corrected"}[action],
            now,
        )


def get(store, memory_id):
    _project(store)
    with store._transaction() as db:
        return {"memory": _item(_current(db, memory_id), _now())}


def page(store, *, memory_id=None, limit=10, before=None):
    """Page current heads by ID or a single memory's explicit history by revision."""
    _project(store)
    params = []
    limit = _limit(limit)
    with store._transaction() as db:
        history = memory_id is not None
        if history:
            head = _current(db, memory_id)["revision"]
            order = "v.revision"
            select = _FROM + " WHERE m.id=?"
            params.append(memory_id)
        else:
            if not _exists(db):
                return {"memories": [], "next_before": None}
            order = "m.id"
            select = _LATEST + " WHERE 1"
        if before is not None:
            select += f" AND {order}<?"
            params.append(_number(before))
        rows = db.execute(
            "SELECT " + _COLUMNS + select + f" ORDER BY {order} DESC LIMIT ?",
            [*params, limit + 1],
        ).fetchall()
        now = _now()
        records = [_item(row, now, historical=history) for row in rows[:limit]]
        if history:
            for item in records:
                if item["revision"] != head:
                    item["status"] = "superseded"
        cursor = records[-1]["revision" if history else "id"] if len(rows) > limit else None
        return {"memories": records, "next_before": cursor}


def recall(store, query, *, limit=5):
    """Rank the full active project corpus. Never return retired versions."""
    from .memory_rank import rank

    _project(store)
    query = _checked(query, "query", 2000)
    limit = _limit(limit)
    with store._transaction() as db:
        return {"memories": rank(query, active(db), limit=limit)}


def active(db):
    """Only call with a shared project connection, never an isolated assistant."""
    if not _exists(db):
        return []
    now = _now()
    rows = db.execute(
        "SELECT " + _COLUMNS + _LATEST + " WHERE " + _LIVE + " ORDER BY m.id DESC", (now,)
    )
    return [_item(row, now) for row in rows]


def indexed(store, state):
    """Hint in brief even after memory events age out of the recent journal."""
    _project(store)
    state = state.copy()
    state.pop("project_memories", None)
    with store._transaction() as db:
        # A writer may have committed between Store.read and this connection.
        # Never attach pointers from a newer journal to the supplied snapshot.
        if (
            _exists(db)
            and db.execute("SELECT MAX(id) FROM notes").fetchone()[0] == state["revision"]
        ):
            rows = db.execute(
                "SELECT m.id,m.revision"
                + _LATEST
                + " WHERE "
                + _LIVE
                + " ORDER BY m.id DESC LIMIT 3",
                (_now(),),
            ).fetchall()
            if rows:
                state["project_memories"] = [dict(row) for row in rows]
    return state
