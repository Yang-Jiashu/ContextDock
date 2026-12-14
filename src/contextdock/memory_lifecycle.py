"""Private, explicitly saved memories. Never add anything to the project journal here.

Keep the v1 table and IDs intact. An unversioned note is revision 1. On its
first edit we snapshot the original in the same transaction as the update.
"""

from datetime import UTC, datetime

from . import personal
from .store import _now

KINDS = ("note", "preference", "decision", "experience", "finding")

_VERSIONS = """
CREATE TABLE IF NOT EXISTS personal_memory_versions (
    memory_id INTEGER NOT NULL REFERENCES personal_memories(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK(revision > 0),
    body TEXT NOT NULL, kind TEXT NOT NULL
        CHECK(kind IN ('note','preference','decision','experience','finding')),
    valid_until TEXT, archived INTEGER NOT NULL CHECK(archived IN (0,1)),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (memory_id, revision)
) WITHOUT ROWID
"""
_HEAD_VERSION = (
    " LEFT JOIN personal_memory_versions v ON v.memory_id=m.id AND v.revision="
    "(SELECT max(revision) FROM personal_memory_versions WHERE memory_id=m.id)"
)
# Deliberately retain only the ID and version of a deleted input. Retiring a
# memory must never make an old answer derived from it appear independent.
_SEEN = """
CREATE TABLE IF NOT EXISTS personal_memory_seen (
    task_id INTEGER NOT NULL REFERENCES conversation_turns(task_id),
    memory_id INTEGER NOT NULL CHECK(memory_id > 0),
    revision INTEGER NOT NULL CHECK(revision > 0),
    PRIMARY KEY (task_id, memory_id)
) WITHOUT ROWID
"""
_PARENTS = """
CREATE TABLE IF NOT EXISTS personal_turn_parents (
    task_id INTEGER NOT NULL REFERENCES conversation_turns(task_id),
    parent_id INTEGER NOT NULL REFERENCES conversation_turns(task_id),
    CHECK(parent_id < task_id),
    PRIMARY KEY (task_id, parent_id)
) WITHOUT ROWID
"""
_PARENT_INDEX = """
CREATE INDEX IF NOT EXISTS turns_by_parent ON personal_turn_parents(parent_id,task_id)
"""
_SEEN_INDEX = """
CREATE INDEX IF NOT EXISTS seen_by_memory ON personal_memory_seen(memory_id,task_id)
"""


def _number(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("Invalid memory ID or revision")
    return value


def normalize_until(value):
    if value is None:
        return None
    if isinstance(value, str) and 0 < len(value) <= 64:
        try:
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is not None:
                return dt.astimezone(UTC).isoformat()
        except (ValueError, OverflowError):
            pass
    raise ValueError("Use an ISO expiry with a timezone offset, or null")


def attributes(body, kind, valid_until):
    if kind not in KINDS:
        raise ValueError("Unsupported memory kind")
    return personal._checked(body, "memory", 500), kind, normalize_until(valid_until)


def _legacy_included(body, text, prior):
    """Match complete v1 Q/A suffixes, never an arbitrary mention of a fact."""
    for title, selections, heading, speaker in (
        ("Current request", "Selected memories", "Recent conversation", "Me"),
        ("当前请求", "选中记忆", "近期对话", "我"),
    ):
        prefix = title + "\n" + text
        if not body or not body.startswith(prefix):
            continue
        tail = body[len(prefix) :]
        marker = "\n\n" + heading + "\n"
        if marker not in tail:
            if not tail or tail.startswith("\n\n" + selections + "\n- "):
                return []
            break
        match, entries = None, []
        for count, (_, question, agent, answer) in enumerate(reversed(prior), 1):
            entries.insert(0, f"{speaker} · {question}\n{agent} · {answer}")
            if tail.endswith(marker + "\n\n".join(entries)):
                match = prior[-count:]
        if match:
            return match
    # Missing/unrecognized old handoff. Only err on the side of withholding
    # context within this thread, and never beyond the four v1 candidates.
    return prior


def _parents(db, before=None):
    if personal._exists(db, "personal_turn_parents"):
        return
    db.execute(_PARENTS)
    db.execute(_PARENT_INDEX)
    if not personal._exists(db, "personal_memory_uses"):
        return
    # Only migrate threads with explicit old input selections. On the first
    # v2 dispatch exclude the just-inserted turn; its exact IDs are recorded below.
    query = """
        SELECT c.thread_id,c.task_id,c.text,t.status,coalesce(t.owner,t.to_agent),t.summary,n.body
        FROM conversation_turns c JOIN tasks t ON t.id=c.task_id
        LEFT JOIN notes n ON n.id=t.handoff_id AND n.kind='handoff' AND n.agent='phone'
        WHERE (? IS NULL OR c.task_id < ?) AND c.thread_id IN (
            SELECT x.thread_id FROM conversation_turns x
            JOIN personal_memory_uses u ON u.task_id=x.task_id
        )
        ORDER BY c.thread_id,c.task_id
    """
    thread, prior = None, []
    for group, task, text, status, agent, answer, body in db.execute(query, (before, before)):
        if thread != group:
            thread, prior = group, []
        if prior:
            db.executemany(
                "INSERT INTO personal_turn_parents VALUES (?,?)",
                ((task, p[0]) for p in _legacy_included(body, text, prior)),
            )
        if status == "done":
            prior = [*prior[-3:], (task, text, agent, answer)]


def _track(db):
    _parents(db)
    if not personal._exists(db, "personal_memory_seen"):
        db.execute(_SEEN)
        db.execute(_SEEN_INDEX)
        if personal._exists(db, "personal_memory_sources"):
            db.execute(personal._SOURCE_INDEX)
        # v1 had explicit selections, but no edits or archived records.
        if personal._exists(db, "personal_memory_uses"):
            db.execute(
                "INSERT INTO personal_memory_seen SELECT task_id,memory_id,1 FROM personal_memory_uses"
            )


def record_uses(db, task_id, memory_ids):
    """Pin the approved revisions atomically with the actual dispatch."""
    if memory_ids:
        _track(db)
        rows = active(db, memory_ids)
        if len(rows) != len(memory_ids):
            raise ValueError("Selected memory is unavailable. Preview again.")
        db.executemany(
            "INSERT OR REPLACE INTO personal_memory_seen VALUES (?,?,?)",
            ((task_id, item["id"], item["revision"]) for item in rows),
        )


def record_parents(db, task_id, prior_task_ids):
    """Remember only the prior turns the prompt actually included."""
    _parents(db, before=task_id)
    if prior_task_ids:
        db.executemany(
            "INSERT INTO personal_turn_parents VALUES (?,?)",
            ((task_id, parent) for parent in prior_task_ids),
        )


def stale_turns(db):
    """Invalidate direct and indirect dependencies, never infer them from text."""
    if not personal._exists(db, "personal_memory_seen"):
        return set()
    invalid = "m.id IS NULL OR s.revision != 1"
    versions = ""
    args = ()
    if personal._exists(db, "personal_memory_versions"):
        versions = _HEAD_VERSION
        invalid = (
            "m.id IS NULL OR s.revision != coalesce(v.revision,1) "
            "OR v.archived OR v.valid_until <= ?"
        )
        args = (datetime.now(UTC).isoformat(),)
    dependents = []
    if personal._exists(db, "personal_turn_parents"):
        dependents.append(
            "SELECT p.task_id FROM blocked b JOIN personal_turn_parents p ON p.parent_id=b.id"
        )
    if personal._exists(db, "personal_memory_sources"):
        dependents.append(
            "SELECT u.task_id FROM blocked b JOIN personal_memory_sources x ON x.source_task_id=b.id "
            "JOIN personal_memory_seen u ON u.memory_id=x.memory_id"
        )
    query = " UNION ".join(
        [
            "SELECT s.task_id FROM personal_memory_seen s LEFT JOIN personal_memories m "
            "ON m.id=s.memory_id" + versions + " WHERE " + invalid,
            *dependents,
        ]
    )
    return {
        row[0]
        for row in db.execute(
            f"WITH RECURSIVE blocked(id) AS ({query}) SELECT id FROM blocked", args
        )
    }


def turn_stale(db, task_id):
    return task_id in stale_turns(db)


def _status(item, now, blocked):
    if item["archived"]:
        return "archived"
    if item.get("source_task_id") in blocked:
        return "stale"
    if item["valid_until"] is not None and item["valid_until"] <= now:
        return "expired"
    return "active"


def library_db(db, ids=None):
    """Return all heads, including inactive ones, newest ID first."""
    if not personal._exists(db, "personal_memories"):
        return []
    where = ""
    if ids is not None:
        ids = set(ids)
        if not ids:
            return []
        if len(ids) <= 900:
            where = " WHERE m.id IN (" + ",".join("?" for _ in ids) + ")"
    columns = ["m.id,m.body,m.created_at"]
    joins = []
    if personal._exists(db, "personal_memory_versions"):
        joins.append(_HEAD_VERSION)
        columns.append(
            "coalesce(v.revision,1) revision,coalesce(v.kind,'note') kind,v.valid_until,"
            "coalesce(v.archived,0) archived,coalesce(v.updated_at,m.created_at) updated_at"
        )
    else:
        columns.append("1 revision,'note' kind,NULL valid_until,0 archived,m.created_at updated_at")
    linked = personal._exists(db, "personal_memory_sources")
    if linked:
        joins.append(" LEFT JOIN personal_memory_sources s ON s.memory_id=m.id")
        columns.append("s.source_task_id")
    if personal._exists(db, "personal_docthinker_sources"):
        joins.append(" LEFT JOIN personal_docthinker_sources d ON d.memory_id=m.id")
        columns.append(
            "d.source_id docthinker_id,d.scope docthinker_scope,d.source_version docthinker_version"
        )
    query = (
        "SELECT "
        + ",".join(columns)
        + " FROM personal_memories m"
        + "".join(joins)
        + where
        + " ORDER BY m.id DESC"
    )
    now = datetime.now(UTC).isoformat()
    blocked = stale_turns(db) if linked else set()
    rows = []
    for row in db.execute(query, tuple(ids) if where else ()):
        if ids is not None and row["id"] not in ids:
            continue
        item = dict(row)
        if item.get("source_task_id") is None:
            item.pop("source_task_id", None)
        if item.get("docthinker_id") is None:
            for field in ("docthinker_id", "docthinker_scope", "docthinker_version"):
                item.pop(field, None)
        item["archived"] = bool(item["archived"])
        item["status"] = _status(item, now, blocked)
        rows.append(item)
    return rows


def active(db, ids=None):
    return [row for row in library_db(db, ids) if row["status"] == "active"]


def library(store):
    with personal._private(store) as db:
        return library_db(db)


def _head(db, memory_id, expected_revision=None):
    rows = library_db(db, [_number(memory_id)])
    if not rows:
        raise ValueError("Memory unavailable")
    head = rows[0]
    if expected_revision is not None and head["revision"] != _number(expected_revision):
        from .errors import MemoryVersionConflict

        raise MemoryVersionConflict(memory_id, head["revision"])
    return head


def _snapshot(db, item):
    db.execute(_VERSIONS)
    db.execute(
        "INSERT INTO personal_memory_versions VALUES "
        "(:id,:revision,:body,:kind,:valid_until,:archived,:updated_at)",
        item,
    )


def _past(db, head, revision=None):
    if not personal._exists(db, "personal_memory_versions"):
        return []
    query = "SELECT * FROM personal_memory_versions WHERE memory_id=? AND revision<?"
    args = [head["id"], head["revision"]]
    if revision is not None:
        query += " AND revision=?"
        args.append(_number(revision))
    result = []
    now = datetime.now(UTC).isoformat()
    blocked = stale_turns(db) if "source_task_id" in head else set()
    for row in db.execute(query + " ORDER BY revision DESC", args):
        item = {**head, **dict(row), "archived": bool(row["archived"])}
        del item["memory_id"]
        # The external record may have been corrected since this local revision.
        item.pop("docthinker_version", None)
        item["status"] = _status(item, now, blocked)
        result.append(item)
    return result


def history(store, *, memory_id):
    with personal._private(store) as db:
        head = _head(db, memory_id)
        return [head, *_past(db, head)]


def _append(db, head, body, kind, valid_until, archived):
    if not archived:
        # An older snapshot can contain a credential now recognized by the guard.
        personal._checked(body, "memory", 500)
    ident = head["id"]
    if personal._exists(db, "personal_memory_uses"):
        _track(db)
    if head["revision"] == 1 and not (
        personal._exists(db, "personal_memory_versions")
        and db.execute(
            "SELECT 1 FROM personal_memory_versions WHERE memory_id=?", (ident,)
        ).fetchone()
    ):
        _snapshot(db, head)
    _snapshot(
        db,
        {
            "id": ident,
            "revision": head["revision"] + 1,
            "body": body,
            "kind": kind,
            "valid_until": valid_until,
            "archived": archived,
            "updated_at": _now(),
        },
    )
    db.execute("UPDATE personal_memories SET body=? WHERE id=?", (body, ident))
    # Retire prior save keys without deleting them. Delayed retries must not
    # recreate a superseded fact or alias an edited current value.
    db.execute("UPDATE personal_memory_requests SET memory_id=NULL WHERE memory_id=?", (ident,))
    return _head(db, ident)


def revise_db(db, *, memory_id, expected_revision, body, kind, valid_until):
    head = _head(db, memory_id, _number(expected_revision))
    return _append(db, head, *attributes(body, kind, valid_until), head["archived"])


def revise(store, *, memory_id, expected_revision, body, kind, valid_until):
    with personal._private(store, write=True) as db:
        return revise_db(
            db,
            memory_id=memory_id,
            expected_revision=expected_revision,
            body=body,
            kind=kind,
            valid_until=valid_until,
        )


def archive(store, *, memory_id, expected_revision, archived):
    if type(archived) is not bool:
        raise ValueError("Choose whether to archive this memory")
    with personal._private(store, write=True) as db:
        head = _head(db, memory_id, _number(expected_revision))
        if head["archived"] == archived:
            return head
        return _append(db, head, head["body"], head["kind"], head["valid_until"], archived)


def restore(store, *, memory_id, expected_revision, revision):
    """Append a fresh head. Existing prior revisions are never overwritten."""
    with personal._private(store, write=True) as db:
        head = _head(db, memory_id, _number(expected_revision))
        past = _past(db, head, _number(revision))
        if not past:
            raise ValueError("Choose an earlier memory revision")
        old = past[0]
        return _append(db, head, old["body"], old["kind"], old["valid_until"], old["archived"])


def validate_versions(db):
    """Refuse truncated histories or a head that disagrees with the v1 view."""
    invalid = db.execute(
        """SELECT 1 FROM personal_memory_versions GROUP BY memory_id
        HAVING count(*) != max(revision) OR min(revision) != 1 LIMIT 1"""
    ).fetchone()
    mismatch = db.execute(
        """SELECT 1 FROM personal_memory_versions v JOIN personal_memories m ON m.id=v.memory_id
        WHERE v.revision=(SELECT max(revision) FROM personal_memory_versions WHERE memory_id=v.memory_id)
        AND m.body != v.body LIMIT 1"""
    ).fetchone()
    if invalid or mismatch:
        raise ValueError("Invalid memory revision history.")
    for (expiry,) in db.execute(
        "SELECT DISTINCT valid_until FROM personal_memory_versions WHERE valid_until IS NOT NULL"
    ):
        if expiry != normalize_until(expiry):
            raise ValueError("Invalid memory expiry.")
