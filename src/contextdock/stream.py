"""Device-local, explicitly connected streams for the personal assistant.

Snapshot replacement, feedback and revocation are transactional. No source
locations, cached evidence, model suggestions or grants migrate via backups.
"""

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread

from . import personal
from .store import _now

TABLES = {
    "quiet_rhythms",
    "quiet_checks",
    "quiet_events",
    "quiet_todos",
    "quiet_grants",
    "quiet_bindings",
    "stream_link_checks",
    "stream_context",
    "quiet_transitions",
    "stream_intervals",
    "stream_semantics",
    "stream_link_feedback",
    "autonomy_grants",
    "autonomy_log",
    "secretary_milestones",
    "secretary_intents",
    "secretary_history",
    "secretary_choices",
    "secretary_choice_floor",
    "secretary_reviews",
    "case_deliveries",
    "case_state",
    "case_nodes",
    "case_edges",
    "stream_sources",
    "stream_records",
    "stream_edges",
    "stream_feedback",
    "stream_settings",
    "stream_model",
    "stream_plans",
}
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS stream_sources(
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, path TEXT NOT NULL,
    checked TEXT NOT NULL, error INTEGER NOT NULL DEFAULT 0, UNIQUE(kind,path))""",
    """CREATE TABLE IF NOT EXISTS stream_records(
    id INTEGER PRIMARY KEY AUTOINCREMENT, source INTEGER NOT NULL
    REFERENCES stream_sources(id) ON DELETE CASCADE, key TEXT NOT NULL, version INTEGER NOT NULL,
    at TEXT NOT NULL,title TEXT NOT NULL,text TEXT NOT NULL,topic TEXT NOT NULL,
    UNIQUE(source,key))""",
    """CREATE TABLE IF NOT EXISTS stream_context(
    record INTEGER PRIMARY KEY REFERENCES stream_records(id) ON DELETE CASCADE,
    data TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS stream_intervals(
    record INTEGER PRIMARY KEY REFERENCES stream_records(id) ON DELETE CASCADE,
    until TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS stream_feedback(
    id INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL,topic TEXT NOT NULL,
    kind TEXT NOT NULL,action TEXT NOT NULL,at TEXT NOT NULL,sources TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS stream_settings(
    name TEXT PRIMARY KEY,value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS stream_model(
    id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL,
    answer TEXT NOT NULL, at TEXT NOT NULL)""",
)
VOTES = ("useful", "dismiss", "snooze", "done", "confirm", "reject")
_LIMIT = 5000


def eligible(store):
    return store.agent == "phone" and store.isolated and store.vault is None


@contextmanager
def transaction(store, write=False):
    if not eligible(store):
        raise ValueError("Use the standalone personal space. File connections are device-local.")
    with personal._private(store, write=write) as db:
        if write:
            for stmt in _SCHEMA:
                db.execute(stmt)
        yield db


def _hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def _settings(db):
    return (
        dict(db.execute("SELECT name,value FROM stream_settings"))
        if personal._exists(db, "stream_settings")
        else {}
    )


def _set(db, name, value):
    db.execute("INSERT OR REPLACE INTO stream_settings VALUES(?,?)", (name, value))


def configure(store, *, mobile=None, alerts=None):
    with transaction(store, True) as db:
        for name, value in (("mobile", mobile), ("alerts", alerts)):
            if value is not None:
                if value not in ("on", "off"):
                    raise ValueError("Choose on or off")
                _set(db, name, value)
        if "off" in (mobile, alerts):
            db.execute("DELETE FROM stream_settings WHERE name='alert_ticket'")
        return {k: _settings(db).get(k, "off") for k in ("mobile", "alerts")}


def allowed(store, local):
    if not eligible(store):
        return False
    with transaction(store) as db:
        return local or _settings(db).get("mobile") == "on"


def _journal(db):
    """Never treat model replies as first-person claims."""
    from . import goals, memory_lifecycle

    rows = []

    def add(key, at, title, body):
        rows.append(
            {
                "key": key,
                "at": datetime.fromisoformat(at).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "title": title,
                "text": personal._checked(body, "record", 1800),
                "topic": "",
            }
        )

    for entry in memory_lifecycle.active(db):
        # Preserving provenance keeps imported and assistant-derived notes from
        # withdrawing a first-person expectation, including after a refresh.
        prefix = "derived" if "source_task_id" in entry or "docthinker_id" in entry else "memory"
        add(f"{prefix}-{entry['id']}", entry["updated_at"], entry["kind"], entry["body"])
    for goal in goals._read(db):
        if goal["done"] < len(goal["items"]):
            add(f"goal-{goal['id']}", goal["created_at"], "Goal", goal["title"])
    if personal._exists(db, "conversation_turns"):
        for row in db.execute("""SELECT c.task_id,t.updated_at,c.text FROM conversation_turns c
            JOIN tasks t ON t.id=c.task_id WHERE t.created_by='phone'
            AND t.status='done' ORDER BY c.task_id DESC LIMIT 200"""):
            if len(row["text"]) <= 1800:
                add(f"turn-{row['task_id']}", row["updated_at"], "Question", row["text"])
    return rows


def _scan(store, kind, path):
    from . import stream_sources

    if kind == "personal":
        with transaction(store) as db:
            return _journal(db)
    file = Path(path)
    if file.is_symlink() or file.resolve(strict=True) != file:
        raise ValueError("The authorized path has moved")
    return stream_sources.scan(kind, path)


def _replace(db, ident, rows):
    if len(rows) > _LIMIT or len({r["key"] for r in rows}) != len(rows):
        raise ValueError("Too many records or duplicate keys")
    if (
        db.execute("SELECT COUNT(*) FROM stream_records WHERE source!=?", (ident,)).fetchone()[0]
        + len(rows)
        > _LIMIT
    ):
        raise ValueError("Personal stream limit reached (5000 active records)")
    before = {
        r["key"]: dict(r)
        for r in db.execute(
            """SELECT r.*, i.until, m.data AS meta FROM stream_records r
                  LEFT JOIN stream_context m ON m.record=r.id
                  LEFT JOIN stream_intervals i ON i.record=r.id WHERE r.source=?""",
            (ident,),
        )
    }
    changed = 0
    for row in rows:
        old = before.pop(row["key"], None)
        meta = json.dumps(row["meta"], sort_keys=True) if row.get("meta") else None
        if (
            old
            and old["until"] == row.get("until")
            and old["meta"] == meta
            and all(old[k] == row[k] for k in ("at", "title", "text", "topic"))
        ):
            continue
        db.execute(
            """INSERT INTO stream_records(source,key,version,at,title,text,topic)
            VALUES(:source,:key,1,:at,:title,:text,:topic)
            ON CONFLICT(source,key) DO UPDATE SET version=stream_records.version+1,
            at=:at,title=:title,text=:text,topic=:topic""",
            {**row, "source": ident},
        )
        if meta:
            db.execute(
                """INSERT OR REPLACE INTO stream_context(record,data)
                SELECT id,? FROM stream_records WHERE source=? AND key=?""",
                (meta, ident, row["key"]),
            )
        elif old and old["meta"]:
            db.execute("DELETE FROM stream_context WHERE record=?", (old["id"],))
        # Keep calendar boundaries outside the human-authored evidence.
        if row.get("until") is not None:
            db.execute(
                """INSERT OR REPLACE INTO stream_intervals(record,until)
                SELECT id,? FROM stream_records WHERE source=? AND key=?""",
                (row["until"], ident, row["key"]),
            )
        elif old and old["until"] is not None:
            db.execute("DELETE FROM stream_intervals WHERE record=?", (old["id"],))
        changed += 1
    db.executemany("DELETE FROM stream_records WHERE id=?", [(x["id"],) for x in before.values()])
    if (
        (changed or before)
        and db.execute("SELECT 1 FROM stream_model").fetchone()
        and not _snapshot(db)[2]
    ):
        db.execute("DELETE FROM stream_model")
    from . import stream_graph

    recovering = db.execute("SELECT error FROM stream_sources WHERE id=?", (ident,)).fetchone()[0]
    db.execute("UPDATE stream_sources SET checked=?,error=0 WHERE id=?", (_now(), ident))
    if (
        changed
        or before
        or recovering
        or not personal._exists(db, "stream_edges")
        or not personal._exists(db, "stream_semantics")
    ):
        stream_graph.refresh(db)
        from . import autonomy

        autonomy.calendar_changed(db)
    return {"id": ident, "records": len(rows), "changed": changed, "removed": len(before)}


def connect(store, kind, path=None, confirm=None):
    if not eligible(store):
        raise ValueError("Connect sources in a standalone personal space")
    if kind == "personal":
        if path is not None:
            raise ValueError("The personal journal has no path")
        location = ""
    else:
        if not path or Path(path).expanduser().is_symlink():
            raise ValueError("Choose an existing local file or folder, not a link")
        folder = Path(path).expanduser().resolve(strict=True)
        if folder.is_relative_to(store.path.parent.resolve()):
            raise ValueError("Keep connected sources outside the personal data and outbox folders.")
        location = str(folder)
    rows = _scan(store, kind, location)
    digest = _hash([store.workspace_id, kind, location, rows, "ongoing-v1"])
    if confirm is None:
        return {
            "kind": kind,
            "path": location,
            "records": len(rows),
            "sample": rows[:2],
            "consent": "Continuously read future changes here. Cached locally in plain text. Editable phones can see evidence only if mobile access is on.",
            "digest": digest,
        }
    if confirm != digest:
        raise ValueError("Source changed. Review and confirm the current snapshot.")
    with transaction(store, True) as db:
        old = db.execute(
            "SELECT id FROM stream_sources WHERE kind=? AND path=?", (kind, location)
        ).fetchone()
        if old:
            return {"id": old[0], "connected": True}
        if db.execute("SELECT count(*) FROM stream_sources").fetchone()[0] >= 32:
            raise ValueError("Maximum 32 sources")
        ident = db.execute(
            "INSERT INTO stream_sources(kind,path,checked) VALUES(?,?,?)", (kind, location, _now())
        ).lastrowid
        if personal._exists(db, "quiet_grants"):
            from . import quiet_policy

            quiet_policy.invalidate(db, datetime.now(UTC), source=ident)
        result = _replace(db, ident, rows)
        if kind == "calendar" and not rows:
            # Even an empty calendar changes the permissions behind each plan.
            # An unchanged empty snapshot need not trigger graph rebuilding.
            from . import autonomy

            autonomy.calendar_changed(db)
        return result


def disconnect(store, source_id):
    if type(source_id) is not int or not 0 < source_id < 2**63:
        raise ValueError("Invalid source ID")
    with transaction(store, True) as db:
        if not db.execute("DELETE FROM stream_sources WHERE id=?", (source_id,)).rowcount:
            raise ValueError("No such connection")
        db.execute("DELETE FROM stream_model")
        from . import stream_graph

        stream_graph.refresh(db)
        from . import autonomy

        autonomy.calendar_changed(db)
        if personal._exists(db, "quiet_grants"):
            from . import quiet_policy

            quiet_policy.invalidate(db, datetime.now(UTC), source=source_id)
        # Votes carry a topic and are private derivatives of the evidence.
        db.execute(
            "DELETE FROM stream_feedback WHERE key IN (SELECT key FROM stream_feedback WHERE instr(sources,?)>0)",
            (f",{source_id},",),
        )
    return {"removed": source_id}


def sources(store, *, paths=False):
    with transaction(store) as db:
        if not personal._exists(db, "stream_sources"):
            return []
        return [
            dict(r)
            for r in db.execute(
                """SELECT s.id,s.kind,s.checked,s.error,count(r.id) AS records"""
                + (",s.path" if paths else "")
                + " FROM stream_sources s LEFT JOIN stream_records r ON r.source=s.id GROUP BY s.id ORDER BY s.id"
            )
        ]


def sync(store):
    results = []
    for row in sources(store, paths=True):
        ident = row["id"]
        try:
            items = _scan(store, row["kind"], row["path"])
            with transaction(store, True) as db:
                # Never reattach a removed source or overwrite a newer scan.
                if db.execute(
                    "SELECT 1 FROM stream_sources WHERE id=? AND checked=?", (ident, row["checked"])
                ).fetchone():
                    results.append(_replace(db, ident, items))
        except (OSError, ValueError, RuntimeError, OverflowError):
            with transaction(store, True) as db:
                if db.execute(
                    "UPDATE stream_sources SET error=1,checked=? WHERE id=? AND checked=?",
                    (_now(), ident, row["checked"]),
                ).rowcount:
                    from . import stream_graph

                    db.execute("DELETE FROM stream_model")
                    stream_graph.refresh(db)
                    from . import autonomy

                    autonomy.calendar_changed(db)
                    results.append(
                        {
                            "id": ident,
                            "error": "Source unavailable or invalid. Cached evidence excluded.",
                        }
                    )
    return results


def _attach_context(db, records):
    # The envelope is separate from prose. A message quoting our UI or a
    # forwarded "From:" line can never turn itself into a sent item.
    if personal._exists(db, "stream_context"):
        context = dict(db.execute("SELECT record,data FROM stream_context"))
        for r in records:
            if r["id"] in context:
                r["meta"] = json.loads(context[r["id"]])
    return records


def _snapshot(db):
    if not personal._exists(db, "stream_sources"):
        return [], [], None
    records = [
        dict(r)
        for r in db.execute("""SELECT r.*,s.kind FROM stream_records r
        JOIN stream_sources s ON r.source=s.id WHERE s.error=0 ORDER BY r.at DESC,r.id DESC""")
    ]
    _attach_context(db, records)
    if any(r["kind"] == "personal" for r in records):
        # Suppress corrected, expired or deleted journal evidence even between polls.
        live = {r["key"]: r for r in _journal(db)}
        records = [
            r
            for r in records
            if r["kind"] != "personal"
            or (r["key"] in live and all(r[k] == v for k, v in live[r["key"]].items()))
        ]
    votes = [
        dict(r)
        for r in db.execute("SELECT key,topic,kind,action,at FROM stream_feedback ORDER BY id")
    ]
    model = db.execute("SELECT answer,at FROM stream_model").fetchone()
    if model:
        from .stream_model import REVIEW_VERSION, selection

        data = json.loads(model["answer"])
        if data and data.get("window") != _hash([REVIEW_VERSION, selection(records)]):
            model = None
    return records, votes, model


def _rank(snapshot, lang="zh", now=None, *, db=None):
    from . import stream_mind

    records, votes, model = snapshot
    now = now or datetime.now(UTC)
    cards = stream_mind.analyze(records, votes, now, lang=lang)
    if (
        db is not None
        and _settings(db).get("quiet") == "on"
        and any(c["kind"] == "absence" for c in cards)
    ):
        # A regular newsletter stopping is not evidence that the owner was
        # waiting for it. Require an independent expression of interest.
        from . import quiet_mind, semantic

        roots = {semantic.folded(r["topic"]) for r in quiet_mind._rows(records, now) if r["owner"]}
        roots.update(semantic.folded(v["topic"]) for v in votes if v["action"] == "useful")
        if personal._exists(db, "secretary_intents"):
            roots.update(
                semantic.folded(json.loads(r[0])["topic"])
                for r in db.execute("SELECT config FROM secretary_intents WHERE state='active'")
            )
        cards = [c for c in cards if c["kind"] != "absence" or semantic.folded(c["topic"]) in roots]
    if model and datetime.fromisoformat(model["at"]) > now - timedelta(days=1):
        card = json.loads(model["answer"])
        if card and set(card["evidence"]) <= {r["id"] for r in records}:
            history = [v for v in votes if v["key"] == card.get("feedback_key", card["key"])]
            if not any(
                v["action"] not in ("useful", "snooze")
                or (
                    v["action"] == "snooze"
                    and datetime.fromisoformat(v["at"]) > now - timedelta(hours=1)
                )
                for v in history
            ):
                cards.append(card)
    return sorted(cards, key=lambda c: -c["score"])


def insights(store, lang="zh"):
    with transaction(store) as db:
        snapshot = _snapshot(db)
        return _rank(snapshot, lang, db=db)


def _pick(snapshot, key, lang, db):
    found = next((c for c in _rank(snapshot, lang, db=db) if c["key"] == key), None)
    if not found:
        raise ValueError("Evidence changed or insight closed. Refresh before continuing.")
    return found


def detail(store, key, lang="zh"):
    with transaction(store) as db:
        snapshot = _snapshot(db)
        card = _pick(snapshot, key, lang, db)
    return {"insight": card, "records": [r for r in snapshot[0] if r["id"] in card["evidence"]]}


def feedback(store, key, action):
    if action not in VOTES:
        raise ValueError("Unknown feedback")
    with transaction(store, True) as db:
        snapshot = _snapshot(db)
        card = _pick(snapshot, key, "zh", db)
        vote_key = card.get("feedback_key", key)
        ids = sorted({r["source"] for r in snapshot[0] if r["id"] in card["evidence"]})
        if not any(
            v["key"] == vote_key and v["action"] == action and action == "useful"
            for v in snapshot[1]
        ):
            db.execute(
                "INSERT INTO stream_feedback(key,topic,kind,action,at,sources) VALUES(?,?,?,?,?,?)",
                (
                    vote_key,
                    card["topic"],
                    card["kind"],
                    action,
                    _now(),
                    "," + ",".join(map(str, ids)) + ",",
                ),
            )
        db.execute(
            "DELETE FROM stream_feedback WHERE id NOT IN (SELECT id FROM stream_feedback ORDER BY id DESC LIMIT 2000)"
        )
    return {"key": key, "action": action}


def keep(store, key, lang="zh", *, refreshed=False):
    """Only an explicit decision becomes an independent, versioned finding."""
    if not refreshed:
        sync(store)
    with transaction(store, True) as db:
        card = _pick(_snapshot(db), key, lang, db)
        body = (card["headline"] + "\n" + card["reason"])[:500]
        return personal._remember(db, body=body, request_id="insight-" + key[:32], kind="finding")


def review(store, *, model, port, lang="zh", force=False):
    from .stream_model import REVIEW_VERSION, feedback_identity, infer, selection

    with transaction(store) as db:
        records, _, _ = _snapshot(db)
        batch = selection(records)
        if not batch:
            raise ValueError("No connected evidence to review")
        fingerprint = _hash([REVIEW_VERSION, model, port, lang, batch])
        if (
            not force
            and db.execute(
                "SELECT 1 FROM stream_model WHERE fingerprint=? AND at>?",
                (fingerprint, (datetime.now(UTC) - timedelta(hours=24)).isoformat()),
            ).fetchone()
        ):
            return {"unchanged": True}

    def recheck():
        # The first pass may take minutes. Recheck source consent and revisions
        # before disclosing excerpts again, without holding a lock across I/O.
        with transaction(store) as current:
            if selection(_snapshot(current)[0]) != batch:
                raise ValueError("Evidence changed while reviewing. Run again.")

    card = infer(batch, model, port, lang, before_answer=recheck)
    if card:
        card["window"] = _hash([REVIEW_VERSION, batch])
        card["feedback_key"] = feedback_identity(batch)
    with transaction(store, True) as db:
        if selection(_snapshot(db)[0]) != batch:
            raise ValueError("Evidence changed while reviewing. Run again.")
        db.execute(
            "INSERT OR REPLACE INTO stream_model VALUES(1,?,?,?)",
            (fingerprint, json.dumps(card, ensure_ascii=False), _now()),
        )
    return {"model": model, "insight": card, "fingerprint": fingerprint}


def plan(store, key, action, due_at, lang, digest=None, *, refreshed=False):
    from . import stream_actions

    if digest is not None and not refreshed:
        sync(store)
    card = detail(store, key, lang)["insight"]
    if digest is None:
        return stream_actions.preview(store, card, action=action, due_at=due_at)
    return stream_actions.approve(store, card, action=action, due_at=due_at, digest=digest)


def cycle(store, *, model=None, port=None, lang="zh"):
    from . import autonomy, secretary, stream_actions

    audit = sync(store)
    due = secretary.tick(store)
    decisions = autonomy.tick(store)
    updates = []
    with transaction(store) as db:
        active = personal._exists(db, "stream_plans")
        learn = _settings(db).get("quiet") == "on"
    if learn:
        from . import quiet

        quiet.tick(store, lang=lang)
    if active:
        keys = {i["key"] for i in insights(store)}
        updates = stream_actions.tick(store, keys)
    result = {"sync": audit, "steps": updates}
    if decisions["changes"]:
        result["autonomy"] = decisions
    if due["reviews"]:
        result["secretary"] = due
    if model and any(s["records"] and not s["error"] for s in sources(store)):
        result["review"] = review(store, model=model, port=port, lang=lang)
    return result


@contextmanager
def running(store, enabled):
    """One polling loop per foreground assistant. Never ask a model by default."""
    if not enabled or not eligible(store):
        yield
        return
    stop = Event()

    def poll():
        while not stop.is_set():
            try:
                cycle(store)
            except (sqlite3.Error, OSError, ValueError):
                import logging

                logging.getLogger(__name__).warning("Personal stream check deferred. Retrying.")
            stop.wait(30)

    thread = Thread(target=poll, daemon=True, name="ContextDock-Stream")
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=5)


FIELDS = {
    "stream_reject_link": {"source", "target", "source_version", "target_version"},
    "stream_list": {"lang"},
    "stream_detail": {"lang", "key"},
    "stream_feedback": {"key", "action"},
    "stream_keep": {"lang", "key"},
    "stream_preview": {"lang", "key", "action", "due_at"},
    "stream_approve": {"lang", "key", "action", "due_at", "digest"},
    "stream_cancel": {"plan_id"},
    "stream_journal": {"digest"},
    "stream_disconnect": {"source_id"},
    "stream_configure": {"mobile", "alerts"},
}


def badge(store, local):
    """Only send a count and change token during normal board polling."""
    if not allowed(store, local):
        return None
    with transaction(store) as db:
        if not personal._exists(db, "stream_sources"):
            return {"count": 0, "token": "empty"}
        meta = [
            tuple(db.execute("SELECT count(*),max(id),sum(error) FROM stream_sources").fetchone()),
            tuple(
                db.execute("SELECT count(*),max(id),sum(version) FROM stream_records").fetchone()
            ),
            db.execute("SELECT max(id) FROM stream_feedback").fetchone()[0],
            db.execute("SELECT max(at) FROM stream_model").fetchone()[0],
            int(datetime.now(UTC).timestamp() // 60),
        ]
        if personal._exists(db, "stream_edges"):
            meta.append(
                tuple(
                    db.execute(
                        "SELECT COUNT(*),max(observed_at),sum(source),sum(target) FROM stream_edges"
                    ).fetchone()
                )
            )
        if local:
            meta.append(_settings(db).get("quiet_generation"))
        if personal._exists(db, "autonomy_log") and local:
            meta.append(db.execute("SELECT max(id) FROM autonomy_log").fetchone()[0])
        if personal._exists(db, "secretary_history"):
            meta.append(db.execute("SELECT max(rowid) FROM secretary_history").fetchone()[0])
        if personal._exists(db, "stream_plans"):
            meta.append(
                [
                    tuple(r)
                    for r in db.execute(
                        "SELECT id,status FROM stream_plans ORDER BY id DESC LIMIT 10"
                    )
                ]
            )
        return {"count": meta[0][0], "token": _hash(meta)}


def web(store, op, data, local):
    from . import stream_actions

    if not allowed(store, local) or op not in FIELDS or set(data) != FIELDS[op]:
        raise ValueError("Personal insights unavailable for this device")
    if "lang" in data and data["lang"] not in ("zh", "en"):
        raise ValueError("Choose a language")
    if "key" in data and not isinstance(data["key"], str):
        raise ValueError("Invalid insight key")
    if "due_at" in data and data["due_at"] is not None and not isinstance(data["due_at"], str):
        raise ValueError("Expected a timestamp")
    if "source_id" in data and (
        type(data["source_id"]) is not int or not 0 < data["source_id"] < 2**63
    ):
        raise ValueError("Invalid source ID")
    if op == "stream_list":
        with transaction(store) as db:
            prefs = _settings(db)
        return {
            "sources": sources(store),
            "insights": insights(store, **data)[:24],
            "plans": stream_actions.plans(store, limit=25),
            "local": local,
            "mobile": prefs.get("mobile", "off"),
            "alerts": prefs.get("alerts", "off"),
        }
    if op == "stream_detail":
        return detail(store, **data)
    if op == "stream_keep":
        return keep(store, **data, refreshed=True)
    if op == "stream_feedback":
        return feedback(store, **data)
    if op == "stream_cancel":
        return stream_actions.cancel(store, data["plan_id"])
    if op in ("stream_approve", "stream_preview"):
        if op == "stream_approve" and not isinstance(data["digest"], str):
            raise ValueError("Approval requires a preview")
        return plan(store, **data, refreshed=True)
    if local:
        if op == "stream_reject_link":
            from . import stream_graph

            if any(
                type(data[k]) is not int or data[k] < 1
                for k in ("source_version", "target_version")
            ):
                raise ValueError("Refresh the graph before dismissing this link")
            return stream_graph.reject(store, **data)
        if op == "stream_journal":
            return connect(store, "personal", confirm=data["digest"])
        if op == "stream_configure":
            return configure(store, **data)
        if op == "stream_disconnect" and type(data["source_id"]) is int:
            return disconnect(store, data["source_id"])
    raise ValueError("Only the local desktop can manage connections")
