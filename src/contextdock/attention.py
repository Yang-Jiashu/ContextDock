"""User-confirmed personal watches. Evaluate live evidence without writing on a read."""

import hashlib
import json
import math
from datetime import datetime, timedelta

from . import __attention_version__, goals, memory_lifecycle, personal, reminders

VERSION = __attention_version__
_TABLE = "personal_watches"
# References survive edits and deletion so a missing source can be distinguished
# from a watch created without that source. IDs are never reused by these tables.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_watches (
    id INTEGER PRIMARY KEY,
    request_hash BLOB NOT NULL UNIQUE CHECK(length(request_hash)=32),
    fingerprint BLOB,
    revision INTEGER NOT NULL CHECK(revision>0),
    state TEXT NOT NULL CHECK(state IN ('active','paused','resolved','dismissed','deleted')),
    intent TEXT, expectation TEXT, check_at TEXT,
    goal_id INTEGER, item_id INTEGER, memory_id INTEGER, memory_revision INTEGER,
    created_at TEXT, updated_at TEXT,
    CHECK((goal_id IS NULL)=(item_id IS NULL)),
    CHECK((memory_id IS NULL)=(memory_revision IS NULL))
)
"""
_INDEX = "CREATE INDEX IF NOT EXISTS watches_due ON personal_watches(state,check_at,id)"
_LIVE = "state!='deleted'"


class WatchVersionConflict(ValueError):
    def __init__(self, watch_id, current_revision):
        self.watch_id = watch_id
        self.current_revision = current_revision
        super().__init__(
            f"Watch #{watch_id} changed. Current revision: {current_revision}. Refresh first."
        )


def _ref(value, *keys):
    if value is None:
        return (None, None)
    if (
        not isinstance(value, dict)
        or value.keys() != set(keys)
        or not all(goals._valid_id(n) for n in value.values())
    ):
        raise ValueError("Expected positive integer references for " + ", ".join(keys))
    return tuple(value[key] for key in keys)


def _when(stamp):
    result = reminders._canonical(stamp)
    if result is None:
        raise ValueError("A check time with UTC offset is required")
    return result


def _values(intent, expectation, check_at, step, memory):
    return (
        personal._checked(intent, "intent", 160),
        personal._checked(expectation, "expectation", 300),
        _when(check_at),
        *_ref(step, "goal_id", "item_id"),
        *_ref(memory, "id", "revision"),
    )


def _check_links(db, values):
    goal, item, memory, revision = values[3:]
    if goal is not None:
        goals.check_step(db, goal, item)
    if memory is not None:
        records = memory_lifecycle.active(db, [memory])
        if not records or records[0]["revision"] != revision:
            raise ValueError(
                "Memory unavailable or changed. Refresh and confirm the current revision."
            )


def _step(row):
    if row["goal_id"] is not None:
        return {"goal_id": row["goal_id"], "item_id": row["item_id"]}


def _memory(row):
    if row["memory_id"] is not None:
        return {"id": row["memory_id"], "revision": row["memory_revision"]}


def validate(db):
    """Validate both legacy raw sqlite3 connections and connections with a row factory."""
    cursor = db.execute("SELECT * FROM personal_watches")
    columns = [col[0] for col in cursor.description]
    for item in cursor:
        row = dict(zip(columns, item))
        try:
            if (
                not goals._valid_id(row["id"])
                or not goals._valid_id(row["revision"])
                or not isinstance(row["request_hash"], bytes)
                or len(row["request_hash"]) != 32
            ):
                raise ValueError
            if row["state"] == "deleted":
                if any(
                    v is not None
                    for k, v in row.items()
                    if k not in {"id", "revision", "state", "request_hash"}
                ):
                    raise ValueError
                continue
            if (
                row["state"] not in ("active", "paused", "resolved", "dismissed")
                or not isinstance(row["fingerprint"], bytes)
                or len(row["fingerprint"]) != 32
                or any(_when(row[k]) != row[k] for k in ("created_at", "updated_at", "check_at"))
                or (row["item_id"] is None) != (row["goal_id"] is None)
                or (row["memory_id"] is None) != (row["memory_revision"] is None)
            ):
                raise ValueError
            _values(row["intent"], row["expectation"], row["check_at"], _step(row), _memory(row))
        except (KeyError, ValueError, TypeError):
            raise ValueError("Invalid personal watch in backup") from None


def _find(db, watch_id, expected_revision=None):
    if not goals._valid_id(watch_id):
        raise ValueError("Invalid watch ID")
    row = None
    if personal._exists(db, _TABLE):
        row = db.execute(
            f"SELECT * FROM personal_watches WHERE id=? AND {_LIVE}", (watch_id,)
        ).fetchone()
    if not row:
        raise ValueError("Watch not found")
    if expected_revision is not None and row["revision"] != expected_revision:
        raise WatchVersionConflict(watch_id, row["revision"])
    return row


def _sources(db, rows):
    """Read each dependency class once per snapshot, not once per watch."""
    steps = {}
    memories = set()
    wanted = set()
    for row in rows:
        if row["state"] == "active":
            if row["item_id"] is not None:
                wanted.add(row["item_id"])
            if row["memory_id"] is not None:
                memories.add(row["memory_id"])
    if wanted and personal._exists(db, "personal_goal_steps"):
        # A missing/deleted step is never evidence that the work was completed.
        runs = personal._exists(db, "personal_step_runs")
        latest = (
            "(SELECT max(task_id) FROM personal_step_runs r WHERE r.item_id=s.item_id)"
            if runs
            else "NULL"
        )
        q = f"""SELECT s.goal_id,s.item_id,p.done,t.id,t.status
                FROM personal_goal_steps s JOIN personal_goals g ON g.id=s.goal_id
                JOIN personal_todos p ON p.id=s.item_id
                LEFT JOIN tasks t ON t.id={latest} AND t.created_by='phone'
                WHERE g.archived=0 AND p.title IS NOT NULL"""
        if len(wanted) <= 900:
            q += " AND s.item_id IN (" + ",".join("?" for _ in wanted) + ")"
        for goal, item, done, task, status in db.execute(
            q, tuple(wanted) if len(wanted) <= 900 else ()
        ):
            steps[(goal, item)] = (done, task if status == "done" else None)
    blocked = memory_lifecycle.stale_turns(db) if any(task for _, task in steps.values()) else set()
    versions = (
        {m["id"]: m["revision"] for m in memory_lifecycle.active(db, memories)} if memories else {}
    )
    return steps, versions, blocked


def _decision(row, sources, due):
    if row["state"] != "active":
        return row["state"], row["state"], None
    steps, versions, stale = sources
    task = None
    if row["item_id"] is not None:
        ref = steps.get((row["goal_id"], row["item_id"]))
        if ref is None:
            return "unavailable", "step_unavailable", None
        done, task = ref
        if done:
            return "covered", "step_done", None
    if row["memory_id"] is not None:
        current = versions.get(row["memory_id"])
        if current is None:
            return "unavailable", "memory_unavailable", None
        if current != row["memory_revision"]:
            return "changed", "memory_changed", None
    if task in stale:
        return "changed", "reply_stale", None
    if task is not None:
        return "review", "reply_ready", task
    if due:
        return "due", "missing", None
    return "waiting", "awaiting", None


def _entries(db, rows, now):
    sources = _sources(db, rows)
    for row in rows:
        due = row["check_at"] <= now
        status, reason, task = _decision(row, sources, due)
        yield {
            **{
                key: row[key]
                for key in (
                    "id",
                    "revision",
                    "intent",
                    "expectation",
                    "check_at",
                    "created_at",
                    "updated_at",
                )
            },
            "memory": _memory(row),
            "step": _step(row),
            "task_id": task,
            "alert": due and status in ("changed", "review", "due"),
            "status": status,
            "reason": reason,
        }


def _one(db, row):
    return next(_entries(db, [row], reminders.now_utc()))


def _list(db):
    if not personal._exists(db, _TABLE):
        return []
    rows = db.execute(f"SELECT * FROM personal_watches WHERE {_LIVE} ORDER BY id DESC").fetchall()
    return list(_entries(db, rows, reminders.now_utc()))


def list_watches(store):
    with personal._private(store) as db:
        return _list(db)


def snapshot(store):
    """Invalidate an open detail panel when another client edits its memory graph."""
    with personal._private(store) as db:
        watches = _list(db)
        if not any(w["memory"] for w in watches) or not personal._exists(
            db, "personal_memory_links"
        ):
            return watches, None
        edges = db.execute(
            """WITH pins AS (SELECT memory_id FROM personal_watches
               WHERE state!='deleted' AND memory_id IS NOT NULL)
               SELECT source,target,kind,source_revision,target_revision FROM personal_memory_links
               WHERE source IN pins OR target IN pins ORDER BY rowid DESC"""
        )
        digest = hashlib.sha256()
        found = False
        for edge in edges:
            digest.update(json.dumps(tuple(edge)).encode())
            found = True
        return watches, digest.hexdigest() if found else None


def handled_references(db):
    """Skip prompts already acted on, including currently watched or closed items."""
    if not personal._exists(db, _TABLE):
        return set(), set()
    rows = db.execute(
        f"SELECT item_id,memory_id,memory_revision FROM personal_watches WHERE {_LIVE}"
    ).fetchall()
    return (
        {i for i, _, _ in rows if i is not None},
        {(m, v) for i, m, v in rows if i is None and m is not None},
    )


def create(store, *, intent, expectation, check_at, request_id, step=None, memory=None):
    values = _values(intent, expectation, check_at, step, memory)
    with personal._private(store, write=True) as db:
        return _create(db, request_id, values)


def _create(db, request_id, values):
    """Insert in the caller's transaction, including a reviewed source note if any."""
    key = hashlib.sha256(personal._checked(request_id, "request_id", 128).encode()).digest()
    fingerprint = hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).digest()
    db.execute(_SCHEMA)
    db.execute(_INDEX)
    old = db.execute("SELECT * FROM personal_watches WHERE request_hash=?", (key,)).fetchone()
    if old:
        if old["fingerprint"] != fingerprint:
            raise ValueError("request_id already used for a different or deleted watch")
        return _one(db, old)
    _check_links(db, values)
    now = reminders.now_utc()
    watch_id = db.execute(
        """INSERT INTO personal_watches
        (request_hash,fingerprint,revision,state,intent,expectation,check_at,
         goal_id,item_id,memory_id,memory_revision,created_at,updated_at)
        VALUES (?,?,1,'active',?,?,?,?,?,?,?,?,?)""",
        (key, fingerprint, *values, now, now),
    ).lastrowid
    return _one(db, _find(db, watch_id))


def _current(db, watch_id, expected_revision):
    if not goals._valid_id(expected_revision):
        raise ValueError("The current watch revision is required")
    return _find(db, watch_id, expected_revision)


def edit(store, *, watch_id, expected_revision, intent, expectation, check_at, step, memory):
    """Reconfirm the entire watch. A new selection always requires active sources."""
    values = _values(intent, expectation, check_at, step, memory)
    with personal._private(store, write=True) as db:
        _current(db, watch_id, expected_revision)
        _check_links(db, values)
        db.execute(
            """UPDATE personal_watches SET intent=?,expectation=?,check_at=?,goal_id=?,item_id=?,
            memory_id=?,memory_revision=?,revision=revision+1,state='active',updated_at=? WHERE id=?""",
            (*values, reminders.now_utc(), watch_id),
        )
        return _one(db, _find(db, watch_id))


def act(store, *, watch_id, expected_revision, action, until=None):
    """Feedback is local and explicit. No goal, agent action or memory is changed."""
    with personal._private(store, write=True) as db:
        row = _current(db, watch_id, expected_revision)
        if action != "snooze" and until is not None:
            raise ValueError("Only snooze accepts a new check time")
        if action == "delete":
            db.execute(
                """UPDATE personal_watches SET state='deleted',revision=revision+1,
                fingerprint=NULL,intent=NULL,expectation=NULL,check_at=NULL,goal_id=NULL,
                item_id=NULL,memory_id=NULL,memory_revision=NULL,created_at=NULL,updated_at=NULL
                WHERE id=?""",
                (watch_id,),
            )
            return {"id": watch_id, "removed": True}
        choices = {
            "active": {
                "pause": "paused",
                "snooze": "active",
                "resolve": "resolved",
                "dismiss": "dismissed",
            },
            "paused": {"resume": "active", "resolve": "resolved", "dismiss": "dismissed"},
        }
        state = choices.get(row["state"], {}).get(action) if isinstance(action, str) else None
        if not state:
            raise ValueError("Invalid action for this watch state. Refresh and try again.")
        check_at = row["check_at"]
        now = reminders.now_utc()
        if action == "snooze":
            check_at = _when(until)
            if check_at <= max(now, row["check_at"]):
                raise ValueError("Snooze must move the check to a later time in the future")
        db.execute(
            "UPDATE personal_watches SET state=?,check_at=?,updated_at=?,revision=revision+1 WHERE id=?",
            (state, check_at, now, watch_id),
        )
        return _one(db, _find(db, watch_id))


def detail(store, *, watch_id):
    """Keep explanations and live state in the same read snapshot."""
    from .attention_links import evidence

    with personal._private(store) as db:
        entry = _one(db, _find(db, watch_id))
        entry["evidence"] = evidence(
            db, **{k: entry[k] for k in ("intent", "expectation", "step", "memory")}
        )
        return entry


def due_since(store, after):
    """Only alarms crossed after subscribing. Never replay already-overdue watches."""
    now = reminders._now()
    through = reminders._stamp(now)
    after = max(after, reminders._stamp(now - timedelta(seconds=reminders._TTL)))
    with personal._private(store) as db:
        if not personal._exists(db, _TABLE):
            return through, []
        rows = db.execute(
            """SELECT * FROM personal_watches WHERE state='active'
               AND check_at>? AND check_at<=? AND updated_at<=check_at ORDER BY check_at,id""",
            (after, through),
        ).fetchall()
        return through, [
            (r["id"], r["revision"], r["check_at"])
            for r in _entries(db, rows, through)
            if r["alert"]
        ]


def ttl_remaining(store, watch_id, revision):
    """Re-read both the watch and its dependencies before every delivery attempt."""
    with personal._private(store) as db:
        if not personal._exists(db, _TABLE):
            return 0
        row = db.execute(
            """SELECT * FROM personal_watches WHERE id=? AND revision=?
               AND state='active' AND updated_at<=check_at""",
            (watch_id, revision),
        ).fetchone()
        if row is None or not _one(db, row)["alert"]:
            return 0
        age = (reminders._now() - datetime.fromisoformat(row["check_at"])).total_seconds()
        return math.ceil(reminders._TTL - age) if 0 <= age < reminders._TTL else 0
