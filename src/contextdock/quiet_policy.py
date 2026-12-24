"""Device-only permission boundaries and attention budget. No model or external I/O."""

from datetime import datetime, timedelta

from . import personal, reminders, stream
from .store import clean

BINDINGS = """CREATE TABLE IF NOT EXISTS quiet_bindings(
    grant_id INTEGER PRIMARY KEY REFERENCES quiet_grants(id) ON DELETE CASCADE,
    episode TEXT NOT NULL)"""
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS quiet_events(
        id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, topic TEXT NOT NULL,
        kind TEXT NOT NULL, signal TEXT NOT NULL, action TEXT NOT NULL, sources TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS quiet_grants(
        id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT UNIQUE NOT NULL, since TEXT NOT NULL,
        until TEXT NOT NULL, intent_id INTEGER, revision INTEGER, sources TEXT NOT NULL,
        signal TEXT, todo_id INTEGER UNIQUE)""",
    """CREATE TABLE IF NOT EXISTS quiet_checks(
        evidence TEXT PRIMARY KEY, model TEXT NOT NULL, verdict TEXT NOT NULL, at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS quiet_todos(
        todo_id INTEGER PRIMARY KEY REFERENCES personal_todos(id))""",
    """CREATE TABLE IF NOT EXISTS quiet_rhythms(
          grant_id INTEGER PRIMARY KEY, topic TEXT NOT NULL, zone TEXT NOT NULL,
          at TEXT NOT NULL, day TEXT NOT NULL, period TEXT NOT NULL)""",
    BINDINGS,
    reminders._SCHEMA,
)
DAY = timedelta(days=1)


def enabled(db):
    return stream._settings(db).get("quiet") == "on"


def changed(db):
    import secrets

    stream._set(db, "quiet_generation", secrets.token_hex(12))


def log(db, now, card, action):
    db.execute(
        """INSERT INTO quiet_events(at,topic,kind,signal,action,sources)
          VALUES(?,?,?,?,?,?)""",
        (
            now.isoformat(),
            card["topic"],
            card.get("kind", ""),
            card.get("signal_key", ""),
            action,
            card["sources"],
        ),
    )
    db.execute("DELETE FROM quiet_events WHERE id <= (SELECT max(id)-2000 FROM quiet_events)")
    changed(db)


def scope(db):
    return (
        ","
        + ",".join(str(r[0]) for r in db.execute("SELECT id FROM stream_sources ORDER BY id"))
        + ","
    )


def active(db):
    bound = {}
    if personal._exists(db, "quiet_bindings"):
        bound = dict(db.execute("SELECT grant_id,episode FROM quiet_bindings"))
    return [
        dict(row, episode=bound.get(row["id"]))
        for row in db.execute("SELECT * FROM quiet_grants ORDER BY id")
    ]


def applies(grant, card):
    if grant.get("episode"):
        return grant["episode"] == card.get("episode")
    return not card.get("episode") and grant["topic"] == card["topic"]


def grantable(card):
    if "episode" not in card:
        return card["policy"] not in ("stale", "owner")
    return (
        card["policy"] in {"budget", "decision"}
        and card["stage"] in {"dated", "revised", "risk", "open", "promised"}
        and (card["kind"] != "deadline" or bool(card["due"]))
    )


def withdraw(db, grant, now, *, revoke=False):
    if grant["todo_id"] is not None:
        db.execute(
            """UPDATE personal_todos SET done=1,title=NULL,due_at=NULL,active_at=?
            WHERE id=? AND done=0""",
            (reminders._stamp(now), grant["todo_id"]),
        )
        db.execute("UPDATE quiet_grants SET signal=NULL,todo_id=NULL WHERE id=?", (grant["id"],))
        log(db, now, grant, "withdrawn")
    if revoke:
        db.execute("DELETE FROM quiet_grants WHERE id=?", (grant["id"],))
        log(db, now, grant, "revoke")


def reset(db, now, *, erase=False):
    for grant in active(db):
        withdraw(db, grant, now, revoke=True)
    db.execute("DELETE FROM stream_settings WHERE name IN ('quiet_runner','quiet_reviewer')")
    if erase:
        if personal._exists(db, "quiet_transitions"):
            db.execute("DELETE FROM quiet_transitions")
        db.execute("DELETE FROM quiet_checks")
        db.execute("DELETE FROM quiet_rhythms")
        db.execute("DELETE FROM quiet_events")
        db.execute("DELETE FROM stream_settings WHERE name='quiet_last'")
        db.execute("""UPDATE personal_todos SET title=NULL,done=1
                  WHERE id IN (SELECT todo_id FROM quiet_todos)""")
        db.execute("DELETE FROM quiet_todos")
    changed(db)


def invalidate(db, now, *, source=None, intent=None, topic=None):
    if not personal._exists(db, "quiet_grants"):
        return
    from .semantic import folded

    for grant in active(db):
        if (
            source is not None
            or grant["intent_id"] == intent
            or (topic and folded(grant["topic"]) == folded(topic))
        ):
            withdraw(db, grant, now, revoke=True)
    if source is not None:
        if personal._exists(db, "quiet_transitions"):
            db.execute("DELETE FROM quiet_transitions WHERE instr(sources,?)>0", (f",{source},",))
        db.execute("DELETE FROM quiet_events WHERE instr(sources,?)>0", (f",{source},",))
    changed(db)


def evaluate(card, votes, order, now):
    """Distinguish a correction of this episode from evidence for a durable pattern."""
    card["state"] = "watch"
    card["policy"] = "observe"
    recent = {}
    for v in votes:
        if v["kind"] != card["kind"] or (
            v["topic"] != card["topic"] and v["signal"] != card["signal_key"]
        ):
            continue
        if v["signal"] == card["signal_key"] and v["action"] in ("done", "completed"):
            card.update(state="quiet", policy=v["action"])
            return
        if v["action"] in ("useful", "less", "snooze", "done", "completed"):
            recent.setdefault(v["signal"], v)
    direct = recent.get(card["signal_key"])
    if direct:
        act = direct["action"]
        if act in ("less", "done", "completed") or (
            act == "snooze" and now - datetime.fromisoformat(direct["at"]) < DAY
        ):
            card.update(state="quiet", policy=act)
            return
    # Distinct dates AND distinct episodes. An explicit reversal takes effect immediately.
    days = {}
    for row in recent.values():
        if now - datetime.fromisoformat(row["at"]) > 90 * DAY:
            continue
        if row["action"] in ("useful", "less"):
            days.setdefault(row["at"][:10], row["action"])
    pattern = list(days.values())
    if pattern[:2] == ["less", "less"] and card["kind"] != "conflict" and card["score"] < 90:
        card.update(state="quiet", policy="learned")
        return
    if pattern[:1] == ["useful"]:
        card["score"] = min(100, card["score"] + 5)
    if card["kind"] == "interest" or card["score"] < 75 or not card["signal"]:
        return
    if order == "brief" or card["verdict"] in ("uncertain", "dismiss"):
        card.update(state="quiet", policy="brief" if order == "brief" else "model")
        return
    card.update(state="quiet", policy="budget")


def follow_up(db, grant, card, now, lang):
    """Materialize one undated, retractable next step. Never copy raw quotes into a task."""
    stamp = reminders._stamp(now)
    if grant["todo_id"] is not None and grant["signal"] == card["signal_key"]:
        return grant["todo_id"]
    label = (
        card["topic"][:100]
        if "episode" not in card
        else ("Private check" if lang == "en" else "私密跟进")
    )
    title = clean((label + " · " + card["next"])[:240], "follow-up", 240)
    tid = grant["todo_id"]
    if tid is None:
        import secrets

        tid = db.execute(
            """INSERT INTO personal_todos(request_hash,title,created_at,active_at)
           VALUES(?,?,?,?)""",
            (secrets.token_bytes(32), title, stamp, stamp),
        ).lastrowid
        db.execute("INSERT INTO quiet_todos VALUES(?)", (tid,))
        log(db, now, card, "created")
    else:
        db.execute(
            "UPDATE personal_todos SET title=?,active_at=? WHERE id=? AND done=0",
            (title, stamp, tid),
        )
        log(db, now, card, "updated")
    db.execute(
        "UPDATE quiet_grants SET signal=?,todo_id=? WHERE id=?",
        (card["signal_key"], tid, grant["id"]),
    )
    return tid


def reminder_changed(db, ident, done, now):
    if (
        not personal._exists(db, "quiet_todos")
        or not db.execute("SELECT 1 FROM quiet_todos WHERE todo_id=?", (ident,)).fetchone()
    ):
        return
    if not done:
        raise ValueError("This follow-up is attached to a retired signal.")
    for grant in active(db):
        if grant["todo_id"] != ident:
            continue
        if reminders._lookup(db, ident)["title"] is None:
            withdraw(db, grant, now, revoke=True)
        else:
            db.execute(
                "UPDATE quiet_grants SET todo_id=NULL,signal=NULL WHERE id=?", (grant["id"],)
            )
            log(
                db,
                now,
                {**grant, "signal_key": grant["signal"], "kind": grant["signal"].split(":")[0]},
                "completed",
            )


def record_completion(db, grant, now):
    """Learn check-off times, never the slots we assigned or the text of the work."""
    from . import autonomy_clock, secretary

    if not enabled(db) or not datetime.fromisoformat(
        grant["start"]
    ) <= now < datetime.fromisoformat(grant["deadline"]):
        return
    intent = secretary._intent(secretary._row(db, grant["intent_id"]))
    local = now.astimezone(autonomy_clock.timezone_for(intent["zone"]))
    db.execute(
        "INSERT OR IGNORE INTO quiet_rhythms VALUES(?,?,?,?,?,?)",
        (
            grant["id"],
            intent["topic"],
            intent["zone"],
            now.isoformat(),
            local.date().isoformat(),
            "morning" if local.hour < 12 else "afternoon",
        ),
    )
    db.execute("DELETE FROM quiet_rhythms WHERE at<?", ((now - 180 * DAY).isoformat(),))
    changed(db)


def rhythms(db, now):
    if not personal._exists(db, "quiet_rhythms") or not enabled(db):
        return []
    history = {}
    for topic, zone, day, period in db.execute(
        """SELECT topic,zone,day,period FROM quiet_rhythms
        WHERE at>=? AND at<=? ORDER BY at DESC LIMIT 2000""",
        ((now - 180 * DAY).isoformat(), now.isoformat()),
    ):
        history.setdefault((topic, zone), {}).setdefault(day, set()).add(period)
    results = []
    for (topic, zone), days in history.items():
        window = list(days.values())[:3]
        if len(window) == 3 and len(window[0]) == 1 and window[0] == window[1] == window[2]:
            results.append(
                {"topic": topic, "zone": zone, "days": 3, "period": next(iter(window[0]))}
            )
    return results
