"""One-time, device-local delegation for a private focus block.

Authority comes only from the user's current intent revision and explicit
bounds. A block can move, but the scheduler can never send, pay, sign,
dispatch a worker, complete the intent or edit an external calendar.
"""

import json
import secrets

from . import autonomy_clock as clock
from . import personal, reminders, secretary, secretary_recall, stream
from .secretary_preferences import profile

FIELDS = {
    "autonomy_grant": {
        "id",
        "revision",
        "minutes",
        "window_start",
        "window_end",
        "deadline",
        "priority",
        "calendar_free",
        "not_before",
    },
    "autonomy_list": set(),
    "autonomy_revoke": {"grant_id"},
    "autonomy_done": {"grant_id"},
}
_SQL = (
    """CREATE TABLE IF NOT EXISTS autonomy_grants(
        id INTEGER PRIMARY KEY AUTOINCREMENT,intent_id INTEGER NOT NULL REFERENCES secretary_intents(id),
        revision INTEGER NOT NULL,deadline TEXT NOT NULL,minutes INTEGER NOT NULL,
        window_start TEXT NOT NULL,window_end TEXT NOT NULL,priority INTEGER NOT NULL,
        not_before TEXT NOT NULL,scope TEXT NOT NULL,preference TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL,reason TEXT NOT NULL,start TEXT,end TEXT,
        todo_id INTEGER UNIQUE REFERENCES personal_todos(id),evidence TEXT NOT NULL DEFAULT '[]')""",
    """CREATE UNIQUE INDEX IF NOT EXISTS autonomy_one_open ON autonomy_grants(intent_id)
        WHERE state IN ('planned','review')""",
    """CREATE TABLE IF NOT EXISTS autonomy_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,grant_id INTEGER NOT NULL REFERENCES autonomy_grants(id),
        at TEXT NOT NULL,state TEXT NOT NULL,reason TEXT NOT NULL,start TEXT,end TEXT)""",
)
_OPEN = "state IN ('planned','review')"
_id = secretary._id


def _read(row):
    out = dict(row)
    out.pop("scope")
    out["evidence"] = json.loads(out["evidence"])
    return out


def _get(db, grant_id):
    if personal._exists(db, "autonomy_grants"):
        row = db.execute("SELECT * FROM autonomy_grants WHERE id=?", (_id(grant_id),)).fetchone()
        if row:
            return dict(row)
    raise ValueError("Unknown delegation")


def overview(store):
    with stream.transaction(store) as db:
        if not personal._exists(db, "autonomy_grants"):
            return {"grants": [], "history": []}
        return {
            "grants": [
                _read(r)
                for r in db.execute(f"""SELECT * FROM autonomy_grants
                WHERE {_OPEN} OR id IN (SELECT id FROM autonomy_grants ORDER BY id DESC LIMIT 100)
                ORDER BY id DESC""")
            ],
            "history": [
                dict(r) for r in db.execute("SELECT * FROM autonomy_log ORDER BY id DESC LIMIT 100")
            ],
        }


def _update(db, g, now, state, reason, *, intent=None, start=None, preference="", evidence=()):
    end = start + clock.MINUTE * g["minutes"] if start else None
    a = start.isoformat() if start else None
    b = end.isoformat() if end else None
    evidence = json.dumps(list(evidence))
    if (g["state"], g["reason"], g["start"], g["preference"], g["evidence"]) == (
        state,
        reason,
        a,
        preference,
        evidence,
    ):
        return None
    todo = g["todo_id"]
    stamp = reminders._stamp(now)
    if start:
        title = f"{g['minutes']} min · {intent['title']} · {intent['next']}"[:240]
        due = reminders._stamp(start)
        if todo is None:
            # A restored home retains tombstone IDs but never reuses authority.
            key = secrets.token_bytes(32)
            todo = db.execute(
                """INSERT INTO personal_todos(request_hash,title,due_at,created_at,active_at)
                VALUES (?,?,?,?,?)""",
                (key, title, due, stamp, stamp),
            ).lastrowid
        elif a != g["start"]:
            db.execute(
                "UPDATE personal_todos SET title=?,due_at=?,active_at=?,done=0 WHERE id=?",
                (title, due, stamp, todo),
            )
    elif todo:
        if state == "done":
            db.execute("UPDATE personal_todos SET done=1,active_at=? WHERE id=?", (stamp, todo))
        else:
            db.execute(
                "UPDATE personal_todos SET done=1,active_at=?,title=NULL,due_at=NULL WHERE id=?",
                (stamp, todo),
            )
    db.execute(
        """UPDATE autonomy_grants SET state=?,reason=?,start=?,end=?,todo_id=?,
               preference=?,evidence=? WHERE id=?""",
        (state, reason, a, b, todo, preference, evidence, g["id"]),
    )
    db.execute(
        """INSERT INTO autonomy_log(grant_id,at,state,reason,start,end)
                VALUES(?,?,?,?,?,?)""",
        (g["id"], now.isoformat(), state, reason, a, b),
    )
    if state == "done" and g["start"] and personal._exists(db, "quiet_rhythms"):
        from . import quiet_policy

        quiet_policy.record_completion(db, g, now)
    return _read(_get(db, g["id"]))


def _calendar_scope(db):
    calendars = list(
        db.execute("SELECT id,error FROM stream_sources WHERE kind='calendar' ORDER BY id")
    )
    return json.dumps([c["id"] for c in calendars]), any(c["error"] for c in calendars)


def _open(db):
    return [
        dict(g)
        for g in db.execute(f"""SELECT * FROM autonomy_grants WHERE {_OPEN}
        ORDER BY priority DESC,deadline,id""")
    ]


def _hold(g, now, failed):
    """Never reissue work that might already have been started or finished."""
    if g["reason"] in ("missed", "active_conflict"):
        return g["reason"]
    if g["end"] and now >= clock.absolute(g["end"]):
        return "missed"
    if failed:
        if g["start"] and now >= clock.absolute(g["start"]):
            return "active_conflict"
        return "calendar_unavailable"
    return None


def _decision(db, g, now, scope, failed):
    if scope != g["scope"]:
        return None, "stale", "calendar_scope_changed"
    if clock.absolute(g["deadline"]) <= now:
        return None, "expired", "deadline_passed"
    if reason := _hold(g, now, failed):
        return None, "review", reason
    i = secretary._intent(secretary._row(db, g["intent_id"]))
    if i["state"] != "active" or i["revision"] != g["revision"]:
        return None, "stale", "intent_changed"
    if i["policy"] == "review" or secretary._brief(db, i, now)[1]:
        return None, "review", "owner_review"
    for flag in secretary_recall.continuity(db, i, now)["uncertainties"]:
        if flag in ("waiting", "blocked", "year_without_update", "owner_review"):
            return None, "review", flag
    return i, None, None


def _plan(db, now):
    changes = []
    rows = _open(db)
    if not rows:
        return changes
    scope, failed = _calendar_scope(db)
    events = clock.calendar(db) if not failed else []
    from . import quiet_policy

    learned = {(r["topic"], r["zone"]): r["period"] for r in quiet_policy.rhythms(db, now)}
    reserved = []
    # In-progress work is not displaced to make room for a different grant.
    rows.sort(key=lambda g: not (g["start"] and clock.absolute(g["start"]) <= now))
    for g in rows:
        intent, state, reason = _decision(db, g, now, scope, failed)
        if state:
            change = _update(db, g, now, state, reason)
        else:
            pref = profile(db, intent["topic"], now)
            value = pref["value"]
            if pref["stale"] or pref["possible_change"] or value not in ("morning", "afternoon"):
                value = ""
            if not value and not pref["explicit"] and not pref["possible_change"]:
                value = learned.get((intent["topic"], intent["zone"]), "")
            busy = [*clock.in_zone(events, intent["zone"]), *reserved]
            start, reason, refs = clock.choose(g, intent["zone"], now, busy, value)
            if start:
                reserved.append((start, start + clock.MINUTE * g["minutes"], f"block:{g['id']}"))
                # Reuse an unchanged slot. Evidence references are not persisted
                # in history, and expired references need not be retained here.
                if refs is None:
                    live = {r[2] for r in busy}
                    refs = [r for r in json.loads(g["evidence"]) if r in live]
                change = _update(
                    db,
                    g,
                    now,
                    "planned",
                    reason,
                    intent=intent,
                    start=start,
                    preference=value,
                    evidence=refs,
                )
            else:
                change = _update(db, g, now, "review", reason, evidence=refs)
        if change:
            changes.append(change)
    return changes


def grant(
    store,
    ident,
    revision,
    *,
    deadline,
    minutes,
    window_start,
    window_end,
    priority=3,
    calendar_free=False,
    not_before=None,
    now=None,
):
    """Authorize one next step. Any revision or change of source set cancels it."""
    now = secretary._time(now)
    finish = clock.absolute(deadline)
    first = clock.absolute(not_before) if not_before is not None else now
    if (
        type(minutes) is not int
        or not 15 <= minutes <= 180
        or type(priority) is not int
        or not 1 <= priority <= 5
    ):
        raise ValueError("Choose 15–180 minutes and priority 1–5")
    if type(calendar_free) is not bool:
        raise ValueError("Calendar-free permission must be a boolean")
    if clock.clock(window_end) - clock.clock(window_start) < minutes:
        raise ValueError("Choose a same-day work window long enough for the block")
    if not max(now, first) < finish <= now + 31 * clock.DAY:
        raise ValueError("Choose a future deadline within 31 days after the start")
    stream.sync(store)
    with stream.transaction(store, True) as db:
        i = secretary._intent(secretary._row(db, ident, _id(revision)))
        if i["state"] != "active":
            raise ValueError("Only active commitments can be delegated")
        scope, failed = _calendar_scope(db)
        if failed or (scope == "[]" and not calendar_free):
            raise ValueError("Connect a working calendar or explicitly allow planning without one")
        for stmt in _SQL:
            db.execute(stmt)
        params = (finish.isoformat(), minutes, window_start, window_end, priority, scope)
        for g in _open(db):
            if g["intent_id"] == ident:
                if (
                    (
                        g["deadline"],
                        g["minutes"],
                        g["window_start"],
                        g["window_end"],
                        g["priority"],
                        g["scope"],
                    )
                    == params
                    and g["revision"] == revision
                    and (not_before is None or g["not_before"] == first.isoformat())
                ):
                    _plan(db, now)
                    return {"grant": _read(_get(db, g["id"]))}
                raise ValueError("Revoke the previous delegation before changing its limits")
        if db.execute(f"SELECT count(*) FROM autonomy_grants WHERE {_OPEN}").fetchone()[0] >= 64:
            raise ValueError("Finish or revoke an existing block first (maximum 64)")
        grant_id = db.execute(
            """INSERT INTO autonomy_grants(intent_id,revision,deadline,minutes,
            window_start,window_end,priority,scope,not_before,state,reason)
            VALUES(?,?,?,?,?,?,?,?,?,'review','requested')""",
            (ident, revision, *params, first.isoformat()),
        ).lastrowid
        _plan(db, now)
        return {"grant": _read(_get(db, grant_id))}


def tick(store, *, now=None):
    now = secretary._time(now)
    with stream.transaction(store) as db:
        if (
            not personal._exists(db, "autonomy_grants")
            or not db.execute(f"SELECT 1 FROM autonomy_grants WHERE {_OPEN} LIMIT 1").fetchone()
        ):
            return {"changes": []}
    with stream.transaction(store, True) as db:
        return {"changes": _plan(db, now)}


def finish(store, grant_id, *, done=False, now=None):
    now = secretary._time(now)
    with stream.transaction(store, True) as db:
        g = _get(db, grant_id)
        if g["state"] not in ("planned", "review"):
            raise ValueError("Delegation already closed")
        if done and g["state"] != "planned":
            raise ValueError("There is no scheduled block to complete")
        state = "done" if done else "revoked"
        return {"grant": _update(db, g, now, state, "owner_" + state)}


def invalidate(db, ident, now):
    if personal._exists(db, "autonomy_grants"):
        for g in _open(db):
            if g["intent_id"] == ident:
                _update(db, g, now, "stale", "intent_changed")


def reminder_changed(db, item_id, done):
    if not personal._exists(db, "autonomy_grants"):
        return
    row = db.execute("SELECT * FROM autonomy_grants WHERE todo_id=?", (item_id,)).fetchone()
    if row:
        if not done:
            raise ValueError("Authorize a new focus block to schedule more work")
        if (
            row["state"] in ("review", "planned")
            and reminders._lookup(db, item_id)["title"] is None
        ):
            _update(db, dict(row), secretary._time(None), "revoked", "todo_removed")
        elif row["state"] == "planned":
            _update(db, dict(row), secretary._time(None), "done", "todo_checked")


def calendar_changed(db):
    if not personal._exists(db, "autonomy_grants"):
        return
    scope, failed = _calendar_scope(db)
    now = secretary._time(None)
    busy = None
    for g in _open(db):
        if scope != g["scope"]:
            _update(db, g, now, "stale", "calendar_scope_changed")
        elif g["state"] == "planned":
            # Never leave a stale alarm armed between snapshot rotation and
            # reconciliation. Later scheduling uses the complete source set.
            if reason := _hold(g, now, failed):
                _update(db, g, now, "review", reason)
                continue
            if busy is None:
                busy = clock.calendar(db)
            zone = secretary._intent(secretary._row(db, g["intent_id"]))["zone"]
            a, b = clock.absolute(g["start"]), clock.absolute(g["end"])
            if any(start < b and end > a for start, end, _ in clock.in_zone(busy, zone)):
                reason = "active_conflict" if now >= a else "calendar_changed"
                _update(db, g, now, "review", reason)


def web(store, op, data):
    if op not in FIELDS or type(data) is not dict:
        raise ValueError("Invalid delegation request")
    optional = {"priority", "calendar_free", "not_before"} if op == "autonomy_grant" else set()
    if data.keys() - FIELDS[op] or FIELDS[op] - data.keys() - optional:
        raise ValueError("Invalid delegation fields")
    if op == "autonomy_list":
        return overview(store)
    if op == "autonomy_grant":
        params = dict(data)
        ident = params.pop("id")
        return grant(store, ident, **params)
    return finish(store, data["grant_id"], done=op == "autonomy_done")
