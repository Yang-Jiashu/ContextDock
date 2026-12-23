"""Durable local agenda, explicit mandates and reviewable low-risk decisions.

A review can curate a private brief or maintain one reminder. It has no path to
send mail, approve a calendar change or execute a workspace command. The private
database is the shared lock for browser, background service and CLI checks.
"""

import hashlib
import json
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from . import goals, personal, reminders, stream
from .secretary_clock import advance, schedule
from .secretary_preferences import decide, perspective, profile
from .store import clean

POLICIES = ("brief", "remind", "adaptive", "review")
TABLES = {
    "secretary_intents": (
        """CREATE TABLE IF NOT EXISTS secretary_intents(
        id INTEGER PRIMARY KEY AUTOINCREMENT, revision INTEGER NOT NULL, state TEXT NOT NULL,
        config TEXT NOT NULL, next_at TEXT, slot INTEGER NOT NULL,
        request TEXT UNIQUE, fingerprint TEXT NOT NULL)""",
        "CREATE INDEX IF NOT EXISTS secretary_due ON secretary_intents(state,next_at)",
    ),
    "secretary_history": (
        """CREATE TABLE IF NOT EXISTS secretary_history(
        intent_id INTEGER NOT NULL REFERENCES secretary_intents(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL, at TEXT NOT NULL, event TEXT NOT NULL, snapshot TEXT NOT NULL,
        PRIMARY KEY(intent_id,revision))""",
    ),
    "secretary_choices": (
        """CREATE TABLE IF NOT EXISTS secretary_choices(
        id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL, value TEXT NOT NULL, at TEXT NOT NULL,
        explicit INTEGER NOT NULL, source TEXT NOT NULL, UNIQUE(topic,source))""",
        "CREATE INDEX IF NOT EXISTS secretary_choices_topic ON secretary_choices(topic,at)",
    ),
    "secretary_reviews": (
        """CREATE TABLE IF NOT EXISTS secretary_reviews(
        id INTEGER PRIMARY KEY AUTOINCREMENT, intent_id INTEGER NOT NULL REFERENCES secretary_intents(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL, at TEXT NOT NULL, scheduled TEXT NOT NULL, skipped INTEGER NOT NULL,
        decision TEXT NOT NULL, summary TEXT NOT NULL, reason TEXT NOT NULL, open INTEGER NOT NULL,
        todo_id INTEGER REFERENCES personal_todos(id), UNIQUE(intent_id,revision,scheduled))""",
        "CREATE INDEX IF NOT EXISTS secretary_open ON secretary_reviews(intent_id,open,id)",
        "CREATE INDEX IF NOT EXISTS secretary_todo ON secretary_reviews(todo_id,id)",
    ),
}
_PARAMETERS = {
    "title",
    "why",
    "next",
    "at",
    "zone",
    "every",
    "topic",
    "constraint",
    "policy",
    "goal_id",
}
FIELDS = {
    "secretary_track": _PARAMETERS | {"request_id"},
    "secretary_revise": _PARAMETERS | {"id", "revision"},
    "secretary_state": {"id", "revision", "state"},
    "secretary_list": set(),
    "secretary_show": {"id", "before"},
    "secretary_ack": {"id", "revision", "review_id"},
    "secretary_choose": {"topic", "value", "source", "explicit"},
}
_REQUIRED = {
    "secretary_track": {"title", "why", "next", "at", "zone", "every"},
    "secretary_revise": {"id", "revision"},
    "secretary_show": {"id"},
    "secretary_choose": {"topic", "value", "source"},
}


def _id(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Expected a positive ID or revision")
    return value


def _time(now):
    now = reminders._now() if now is None else now
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Use an aware timestamp")
    return now.astimezone(UTC)


@contextmanager
def _write(store):
    with stream.transaction(store, write=True) as db:
        db.execute(reminders._SCHEMA)
        db.execute("CREATE INDEX IF NOT EXISTS personal_todos_due ON personal_todos(done,due_at)")
        for definitions in TABLES.values():
            for sql in definitions:
                db.execute(sql)
        yield db


def _config(data):
    if data.get("policy", "brief") not in POLICIES:
        raise ValueError("Choose a private brief, reminder, adaptive review or owner review")
    if set(data) - _PARAMETERS or not _REQUIRED["secretary_track"] <= set(data):
        raise ValueError("Incomplete or unknown intent fields")
    out = dict(data)
    out.setdefault("topic", out["title"])
    out.setdefault("constraint", "")
    out.setdefault("policy", "brief")
    out.setdefault("goal_id", None)
    if out["goal_id"] is not None:
        _id(out["goal_id"])
    for key, limit in (
        ("title", 120),
        ("why", 480),
        ("next", 240),
        ("topic", 120),
        ("constraint", 480),
        ("zone", 80),
    ):
        if key != "constraint" or out[key] != "":
            out[key] = clean(out[key], key, limit)
    first = schedule(out["at"], out["zone"], out["every"])
    return out, first.isoformat()


def _intent(row):
    return {
        **json.loads(row["config"]),
        **{k: row[k] for k in ("id", "state", "revision", "next_at")},
    }


def _row(db, ident, revision=None):
    if not personal._exists(db, "secretary_intents"):
        raise ValueError("Unknown intent")
    row = db.execute("SELECT * FROM secretary_intents WHERE id=?", (_id(ident),)).fetchone()
    if not row:
        raise ValueError("Unknown intent")
    if revision is not None and row["revision"] != _id(revision):
        raise ValueError(f"Intent changed. Current revision is {row['revision']}")
    return row


def _record(db, ident, now, event):
    intent = _intent(_row(db, ident))
    db.execute(
        "INSERT INTO secretary_history VALUES(?,?,?,?,?)",
        (ident, intent["revision"], now.isoformat(), event, json.dumps(intent, ensure_ascii=False)),
    )
    return {"intent": intent}


def _check_goal(db, config):
    if config["goal_id"] and not goals._read(db, config["goal_id"]):
        raise ValueError("Choose an active personal goal")


def track(store, *, request_id=None, now=None, **params):
    config, due = _config(params)
    key = None if request_id is None else stream._hash(clean(request_id, "request ID", 128))
    digest = stream._hash(config)
    with _write(store) as db:
        if key:
            old = db.execute("SELECT * FROM secretary_intents WHERE request=?", (key,)).fetchone()
            if old is not None:
                if old["fingerprint"] != digest:
                    raise ValueError("Request ID already used for a different intent")
                return {"intent": _intent(old)}
        _check_goal(db, config)
        ident = db.execute(
            """INSERT INTO secretary_intents(revision,state,config,next_at,slot,request,fingerprint)
                    VALUES(1,'active',?,?,0,?,?)""",
            (json.dumps(config, ensure_ascii=False), due, key, digest),
        ).lastrowid
        return _record(db, ident, _time(now), "created")


def _pending(db, ident):
    return db.execute(
        "SELECT * FROM secretary_reviews WHERE intent_id=? AND open=1 ORDER BY id DESC LIMIT 1",
        (ident,),
    ).fetchone()


def _close(db, ident, now):
    current = _pending(db, ident)
    if current:
        if current["todo_id"]:
            db.execute(
                "UPDATE personal_todos SET done=1,active_at=? WHERE id=? AND done=0",
                (reminders._stamp(now), current["todo_id"]),
            )
        db.execute("UPDATE secretary_reviews SET open=0 WHERE id=?", (current["id"],))


def change(store, ident, revision, *, state=None, changes=None, now=None):
    now = _time(now)
    with _write(store) as db:
        row = _row(db, ident, _id(revision))
        if row["state"] in ("done", "stopped"):
            raise ValueError("This intent has ended")
        config = json.loads(row["config"])
        slot, due = row["slot"], row["next_at"]
        if changes is not None:
            if not changes or state is not None:
                raise ValueError("Specify at least one correction")
            previous = config
            config, first = _config({**config, **changes})
            if "goal_id" in changes:
                _check_goal(db, config)
            if any(config[key] != previous[key] for key in ("at", "zone", "every")):
                slot, due = 0, first
            state = row["state"]
            event = "revised"
        elif state in ("paused", "active", "done", "stopped") and state != row["state"]:
            event = state
            if state in ("done", "stopped"):
                due = None
        else:
            raise ValueError("Invalid intent transition")
        _close(db, ident, now)
        db.execute(
            """UPDATE secretary_intents SET state=?,revision=revision+1,config=?,next_at=?,slot=?
                        WHERE id=?""",
            (state, json.dumps(config, ensure_ascii=False), due, slot, ident),
        )
        return _record(db, ident, now, event)


def acknowledge(store, ident, revision, review_id, *, now=None):
    with _write(store) as db:
        intent = _intent(_row(db, ident, _id(revision)))
        pending = _pending(db, ident)
        if not pending or pending["id"] != _id(review_id):
            raise ValueError("Review is closed or was replaced")
        _close(db, ident, _time(now))
        return {"intent": intent, "acknowledged": review_id}


def reminder_changed(db, item_id, done):
    """Keep to-do edits and their originating review in the same transaction."""
    if not personal._exists(db, "secretary_reviews"):
        return
    if done:
        # A reminder is resolved by checking it off. Completing a to-do on a
        # paired device cannot substitute for an explicit owner review.
        db.execute(
            """UPDATE secretary_reviews SET open=0 WHERE todo_id=? AND open=1
                     AND decision='remind'""",
            (item_id,),
        )
        return
    link = db.execute(
        "SELECT * FROM secretary_reviews WHERE todo_id=? ORDER BY id DESC LIMIT 1", (item_id,)
    ).fetchone()
    if not link:
        return
    # Undo may restore this slot only. An old checkbox cannot restart a
    # paused, superseded or silenced schedule, or duplicate a newer reminder.
    intent = _intent(_row(db, link["intent_id"]))
    latest = db.execute(
        "SELECT id FROM secretary_reviews WHERE intent_id=? ORDER BY id DESC LIMIT 1",
        (intent["id"],),
    ).fetchone()
    if (
        intent["state"] != "active"
        or link["revision"] != intent["revision"]
        or latest["id"] != link["id"]
        or (link["decision"] == "review" and not link["open"])
        or (
            intent["policy"] == "adaptive"
            and decide(intent, profile(db, intent["topic"], _time(None)))[0] != "remind"
        )
    ):
        raise ValueError("This recurring reminder is no longer current.")
    db.execute("UPDATE secretary_reviews SET open=1 WHERE id=?", (link["id"],))


def _apply_preference(db, topic, now):
    preference = profile(db, topic, now)
    # Cancel any queued adaptive alert immediately when the decision changes.
    # The next scheduled review still runs. Explicit reminder or owner-review
    # policies are independent of learned preferences, even on the same topic.
    rows = db.execute("""SELECT i.* FROM secretary_intents i JOIN secretary_reviews r
                     ON r.intent_id=i.id WHERE i.state='active' AND r.open=1 AND r.decision='remind'""").fetchall()
    for row in rows:
        intent = _intent(row)
        if (
            intent["topic"] == topic
            and intent["policy"] == "adaptive"
            and decide(intent, preference)[0] == "brief"
        ):
            _close(db, intent["id"], now)
    return preference


def choose(store, topic, value, source, *, explicit=False, now=None):
    now = _time(now)
    topic = clean(topic, "topic", 120)
    value = clean(value, "choice", 160)
    source = clean(source, "source", 160)
    if type(explicit) is not bool:
        raise ValueError("Explicit must be true or false")
    with _write(store) as db:
        row = db.execute(
            "SELECT value,explicit FROM secretary_choices WHERE topic=? AND source=?",
            (topic, source),
        ).fetchone()
        if row and tuple(row) != (value, int(explicit)):
            raise ValueError(
                "This evidence ID is already used. Record a new choice or forget it first."
            )
        if not row:
            db.execute(
                "INSERT INTO secretary_choices(topic,value,at,explicit,source) VALUES(?,?,?,?,?)",
                (topic, value, now.isoformat(), int(explicit), source),
            )
        return {"preference": _apply_preference(db, topic, now)}


def preference(store, topic, *, now=None):
    with stream.transaction(store) as db:
        return {"preference": profile(db, clean(topic, "topic", 120), _time(now))}


def forget_preference(store, topic, *, source=None, now=None):
    topic = clean(topic, "topic", 120)
    with _write(store) as db:
        if source is None:
            count = db.execute("DELETE FROM secretary_choices WHERE topic=?", (topic,)).rowcount
        else:
            count = db.execute(
                "DELETE FROM secretary_choices WHERE topic=? AND source=?",
                (topic, clean(source, "source", 160)),
            ).rowcount
        if count:
            _apply_preference(db, topic, _time(now))
        return {"deleted": count}


def _review(row):
    return {**dict(row), "open": bool(row["open"])}


def overview(store):
    with stream.transaction(store) as db:
        if not personal._exists(db, "secretary_intents"):
            return {"intents": [], "reviews": []}
        rows = db.execute("""SELECT * FROM secretary_intents
                 ORDER BY state='active' DESC,state='paused' DESC,next_at,id""")
        recent = db.execute("""SELECT * FROM secretary_reviews WHERE open=1 OR id IN (
        SELECT id FROM secretary_reviews ORDER BY id DESC LIMIT 50) ORDER BY id DESC""")
        return {"intents": [_intent(r) for r in rows], "reviews": [_review(r) for r in recent]}


def _live_context(db, topic, now):
    """Resolve leads only on read so revocations never leave a cached quote in the agenda."""
    leads = stream._rank(stream._snapshot(db), now=now)
    return [lead for lead in leads if lead["topic"] == topic][:3]


def show(store, ident, *, before=None, now=None):
    with stream.transaction(store) as db:
        intent = _intent(_row(db, ident))
        history = db.execute(
            "SELECT * FROM secretary_history WHERE intent_id=? ORDER BY revision DESC", (ident,)
        )
        rows = db.execute(
            "SELECT * FROM secretary_reviews WHERE intent_id=? AND id<? ORDER BY id DESC LIMIT 51",
            (ident, 2**63 - 1 if before is None else _id(before)),
        )
        items = [_review(r) for r in rows]
        return {
            "intent": intent,
            "history": [{**dict(h), "snapshot": json.loads(h["snapshot"])} for h in history],
            "reviews": items[:50],
            "next_before": items[49]["id"] if len(items) > 50 else None,
            "preference": profile(db, intent["topic"], _time(now)),
            "cues": perspective(intent),
            "context": _live_context(db, intent["topic"], _time(now)),
        }


def _brief(db, intent, now):
    # Never copy a linked to-do's private body into review history. A link may
    # be deleted independently. The persistent next step belongs to this intent.
    pieces = [intent["title"], intent["why"], intent["next"]]
    if intent["constraint"]:
        pieces.append(intent["constraint"])
    linked = intent["goal_id"]
    if linked:
        found = goals._read(db, linked)
        if not found:
            return " · ".join(pieces + ["目标已移除，请复核关联"]), True
        goal = found[0]
        pieces.append(f"目标 #{linked} · 已完成 {goal['done']}/{goal['total']}")
        if goal["completed"] or goal["removed"]:
            return " · ".join(pieces + ["请复核目标状态"]), True
        pending = [reminders._lookup(db, i) for i in goal["items"]]
        pending = [r for r in pending if not r["done"]]
        if pending:
            overdue = sum(
                bool(r["due_at"] and r["due_at"] <= reminders._stamp(now)) for r in pending
            )
            pieces.append(f"下一步 #{pending[0]['id']} · 已到期 {overdue} 项")
    return " · ".join(pieces), False


def _reminder_key(ident, revision, scheduled):
    # An ordinary reminder's request ID cannot contain a NUL.
    return hashlib.sha256(f"secretary\x00{ident}:{revision}:{scheduled}".encode()).digest()


def _remind(db, intent, scheduled, now, previous):
    # One local reminder per outstanding review. The existing private notebook
    # and notification pipeline see this row in the same commit as the review.
    stamp = reminders._stamp(now)
    due = reminders._stamp(now + timedelta(seconds=5))
    if previous and previous["todo_id"] is not None:
        # Re-arm the same unfinished row for this slot. A past due_at alone
        # would never cross the notification service's cursor a second time.
        updated = db.execute(
            """UPDATE personal_todos SET due_at=?,active_at=?
                          WHERE id=? AND done=0 AND title IS NOT NULL""",
            (due, stamp, previous["todo_id"]),
        )
        if updated.rowcount:
            return previous["todo_id"]
    title = clean(f"{intent['title']} · {intent['next']}"[:240], "reminder", 240)
    key = _reminder_key(intent["id"], intent["revision"], scheduled)
    return db.execute(
        """INSERT INTO personal_todos(request_hash,title,due_at,created_at,active_at)
                  VALUES(?,?,?,?,?)""",
        (key, title, due, stamp, stamp),
    ).lastrowid


def _run(db, row, now):
    intent = _intent(row)
    ident = intent["id"]
    scheduled = row["next_at"]
    slot, due = advance(intent, now)
    skipped = max(0, slot - row["slot"] - 1)
    preferences = profile(db, intent["topic"], now)
    summary, blocked = _brief(db, intent, now)
    decision, reason = decide(intent, preferences)
    if blocked:
        decision, reason = "review", "goal_changed"
    prev = _pending(db, ident)
    if decision == "brief" or blocked:
        _close(db, ident, now)
        todo = None
    else:
        todo = _remind(db, intent, scheduled, now, prev)
        # Advance one open review slot, retaining a complete audit trail.
        if prev:
            db.execute("UPDATE secretary_reviews SET open=0 WHERE id=?", (prev["id"],))
    review = db.execute(
        """INSERT INTO secretary_reviews
           (intent_id,revision,at,scheduled,skipped,decision,summary,reason,open,todo_id)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            ident,
            row["revision"],
            now.isoformat(),
            scheduled,
            skipped,
            decision,
            summary,
            reason,
            int(decision != "brief"),
            todo,
        ),
    ).lastrowid
    db.execute(
        "UPDATE secretary_intents SET next_at=?,slot=? WHERE id=?", (due.isoformat(), slot, ident)
    )
    return _review(db.execute("SELECT * FROM secretary_reviews WHERE id=?", (review,)).fetchone())


def tick(store, *, now=None):
    """Check once. Overlapping callers serialize before re-reading the due rows."""
    now = _time(now)
    sql = """SELECT * FROM secretary_intents WHERE state='active' AND next_at<=?
            ORDER BY next_at,id LIMIT 50"""
    with stream.transaction(store) as db:
        if (
            not personal._exists(db, "secretary_intents")
            or not db.execute(sql, (now.isoformat(),)).fetchone()
        ):
            return {"reviews": []}
    with _write(store) as db:
        rows = db.execute(sql, (now.isoformat(),)).fetchall()
        return {"reviews": [_run(db, row, now) for row in rows]}


def web(store, op, data):
    """Caller enforces local writes and explicitly authorized mobile reads."""
    if (
        op not in FIELDS
        or not isinstance(data, dict)
        or set(data) - FIELDS[op]
        or not _REQUIRED.get(op, FIELDS[op]) <= data.keys()
    ):
        raise ValueError("Invalid secretary operation")
    data = dict(data)
    if op == "secretary_list":
        return overview(store)
    if op == "secretary_track":
        return track(store, **data)
    if op == "secretary_choose":
        return choose(store, **data)
    ident = data.pop("id")
    if op == "secretary_show":
        return show(store, ident, **data)
    revision = data.pop("revision")
    if op == "secretary_ack":
        return acknowledge(store, ident, revision, data["review_id"])
    if op == "secretary_revise":
        return change(store, ident, revision, changes=data)
    return change(store, ident, revision, state=data["state"])
