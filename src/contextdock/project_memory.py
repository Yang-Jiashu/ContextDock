"""Versioned project memory. Only material explicitly published here can be recalled.

Every change and its text-free journal pointer share one write transaction. Old
journal entries never duplicate the text of a corrected or forgotten memory.
"""

import hashlib
import json
import re
import secrets
from datetime import UTC, datetime

from .personal import _checked
from .store import Store, _now, clean

KINDS = ("note", "decision", "preference", "experience", "finding")
DEFAULT_MIN_SCORE = 1.5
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


# Keep portable record identities independent of the receiving SQLite row IDs.
# Null foreign keys are intentional tombstones. Reimporting an old file must
# never recreate a record explicitly forgotten on this machine.
_IDS = """
CREATE TABLE IF NOT EXISTS project_memory_ids (
    origin TEXT PRIMARY KEY NOT NULL,
    memory_id INTEGER UNIQUE REFERENCES project_memories(id) ON DELETE SET NULL
)
"""
_EVENTS = """
CREATE TABLE IF NOT EXISTS project_memory_events (
    note_id INTEGER PRIMARY KEY REFERENCES notes(id), memory_id INTEGER NOT NULL,
    revision INTEGER
)
"""


def _native_id(store, row):
    """Stable fallback for pre-2.1 heads, including in a read-only export."""
    values = [store.origin_project, row["id"], row["created_at"], row["created_by"]]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def _register_id(store, db, ident, *, fresh=False):
    db.execute(_IDS)
    if not db.execute("SELECT 1 FROM project_memory_ids WHERE memory_id=?", (ident,)).fetchone():
        origin = secrets.token_hex(32) if fresh else _native_id(store, _current(db, ident))
        db.execute("INSERT INTO project_memory_ids VALUES(?, ?)", (origin, ident))


def _event(store, db, ident, version, action):
    # Keep IDs only. A human note that happens to look like a generated
    # message must not make the brief disclose a different record.
    db.execute(_EVENTS)
    detail = f"v{version} · {action}" if version is not None else action
    note = store._add(db, f"Project memory #{ident} · {detail}", "progress", [])
    db.execute("INSERT INTO project_memory_events VALUES(?,?,?)", (note["id"], ident, version))


def _save(store, db, ident, version, body, kind, source_note, until, archived, action, now):
    db.execute(
        "INSERT INTO project_memory_versions VALUES (?,?,?,?,?,?,?,?,?)",
        (ident, version, body, kind, source_note, until, archived, store.agent, now),
    )
    from .project_search import refresh

    refresh(db, ident)
    _register_id(store, db, ident, fresh=version == 1)
    _event(store, db, ident, version, action)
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
            from .errors import MemoryVersionConflict

            raise MemoryVersionConflict(memory_id, row["revision"])
        if action == "forget":
            _register_id(store, db, memory_id)
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DELETE FROM project_memories WHERE id=?", (memory_id,))
            _event(store, db, memory_id, None, "forgotten")
            return {"id": memory_id, "deleted": True}

        now = _now()
        archived = row["archived"]
        until = row["valid_until"]
        if action != "correct" and body is not None:
            raise ValueError("Only corrections accept replacement text")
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
            # Old versions may predate credential screening. Allow retiring
            # unsafe text without making it searchable again via a restore.
            body = _checked(row["body"], "memory", 1000)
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


def recall(store, query, *, limit=5, min_score=DEFAULT_MIN_SCORE):
    """Rank the full active project corpus. Never return retired versions."""
    from .memory_rank import rank

    _project(store)
    query = _checked(query, "query", 2000)
    limit = _limit(limit)
    with store._transaction() as db:
        now = _now()
        from .project_search import shortlist

        size, rows = shortlist(db, now, query) or (None, _rank_rows(db, now))
        hits = rank(query, rows, limit=limit, min_score=min_score, population=size)
        for hit in hits:
            hit.update(_item(_current(db, hit["id"]), now))
        return {"memories": hits}


def _rank_rows(db, now):
    """Stream only fields needed by rank. Fetch metadata for the winning IDs in the same snapshot."""
    if not _exists(db):
        return
    rows = db.execute(
        "SELECT m.id,v.kind,v.body,v.updated_at"
        + _LATEST
        + " WHERE "
        + _LIVE
        + " ORDER BY m.id DESC",
        (now,),
    )
    for ident, kind, text, when in rows:
        yield {"id": ident, "kind": kind, "body": text, "updated_at": when}


def active(db):
    """Only call with a shared project connection, never an isolated assistant."""
    if not _exists(db):
        return []
    now = _now()
    rows = db.execute(
        "SELECT " + _COLUMNS + _LATEST + " WHERE " + _LIVE + " ORDER BY m.id DESC", (now,)
    )
    return [_item(row, now) for row in rows]


def _brief_events(db, state, now, *, supplement):
    """Drop automatic pointers. Resolve decision text only from current, active heads."""
    decisions = []
    if supplement:
        decisions = [
            dict(row)
            for row in db.execute(
                "SELECT m.id,m.revision,v.body,v.updated_at"
                + _LATEST
                + " WHERE v.kind='decision' AND "
                + _LIVE
                + " ORDER BY v.updated_at DESC, m.id DESC LIMIT 3",
                (now,),
            )
        ]
    notes = []
    seen = set()
    tracked = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_memory_events'"
    ).fetchone()
    first = (
        db.execute("SELECT min(note_id) FROM project_memory_events").fetchone()[0]
        if tracked
        else None
    )
    for note in state["notes"]:
        if note["kind"] != "progress" or note["to_agent"] or note["files"]:
            notes.append(note)
            continue
        if first is not None and note["id"] >= first:
            event = db.execute(
                "SELECT memory_id,revision FROM project_memory_events WHERE note_id=?",
                (note["id"],),
            ).fetchone()
            if event is None:
                notes.append(note)
                continue
            ident, version = event
        else:
            # Never match an unmapped, imported pointer against local IDs.
            if note.get("origin"):
                notes.append(note)
                continue
            # v2.0.0 only wrote a progress note. Accept the exact old format
            # and still require the current version, editor and active status.
            match = re.fullmatch(
                r"Project memory #([1-9][0-9]{0,18}) · (?:forgotten|v([1-9][0-9]{0,18}) · "
                r"(?:published|corrected|archived|restored))",
                note["body"],
            )
            if not match or int(match[1]) >= 2**63 or int(match[2] or 0) >= 2**63:
                notes.append(note)
                continue
            ident, version = int(match[1]), int(match[2] or 0)
        if ident in seen:
            continue
        seen.add(ident)
        # Journal entries are newest first. Resolve from current project rows
        # under the same read lock, never from an old version or the note text.
        if not supplement and version and len(decisions) < 3:
            row = db.execute(
                "SELECT m.id,m.revision,v.body,v.updated_at"
                + _LATEST
                + " WHERE m.id=? AND m.revision=? AND v.editor=? AND v.kind='decision' AND "
                + _LIVE,
                (ident, version, note["agent"], now),
            ).fetchone()
            if row:
                decisions.append(dict(row))
    if decisions:
        state["brief_decisions"] = decisions
        state["brief_decision"] = {k: decisions[0][k] for k in ("id", "revision", "body")}
    state["notes"] = notes


def _older_decisions(db, state):
    """Read up to three decisions even when the recent page is all progress."""
    from .store import _note
    from .transfer import annotate_origins

    highlights = state.get("highlights", [])
    known = {n["id"] for n in state["notes"] + highlights}
    extra = [
        _note(row)
        for row in db.execute(
            "SELECT * FROM notes WHERE kind='decision' ORDER BY created_at DESC,id DESC LIMIT 3"
        )
        if row["id"] not in known
    ]
    annotate_origins(db, extra)
    state["highlights"] = highlights + extra


def _omitted_handoffs(db, state):
    """A recent note can refer to a task outside the bounded task list."""
    visible = {task["handoff_id"] for task in state["tasks"]}
    ids = [n["id"] for n in state["notes"] if n["kind"] == "handoff" and n["id"] not in visible]
    if ids:
        params = ",".join("?" for _ in ids)
        state["brief_handoffs"] = [
            dict(row)
            for row in db.execute(
                "SELECT handoff_id,status,owner,to_agent FROM tasks "
                f"WHERE handoff_id IN ({params})",
                ids,
            )
        ]


def brief_state(store, *, limit=None):
    """Use a wider decision summary by default. Respect explicitly bounded memory windows."""
    return indexed(
        store,
        store.read(limit=20 if limit is None else limit),
        include_decision=True,
        supplement=limit is None,
    )


def indexed(store, state, *, include_decision=False, supplement=False):
    """Keep raw snapshots pointer-only. Only Markdown opts in to a decision excerpt."""
    _project(store)
    state = state.copy()
    state.pop("project_memories", None)
    state.pop("brief_decision", None)
    state.pop("brief_decisions", None)
    state.pop("brief_handoffs", None)
    with store._transaction() as db:
        # A writer may have committed between Store.read and this connection.
        # Never attach pointers from a newer journal to the supplied snapshot.
        if db.execute("SELECT MAX(id) FROM notes").fetchone()[0] != state["revision"]:
            return state
        if include_decision and supplement:
            _older_decisions(db, state)
        if include_decision and state.get("tasks_truncated"):
            _omitted_handoffs(db, state)
        if _exists(db):
            now = _now()
            rows = db.execute(
                "SELECT m.id,m.revision"
                + _LATEST
                + " WHERE "
                + _LIVE
                + " ORDER BY m.id DESC LIMIT 3",
                (now,),
            ).fetchall()
            if rows:
                state["project_memories"] = [dict(row) for row in rows]
            if include_decision:
                _brief_events(db, state, now, supplement=supplement)
    return state
