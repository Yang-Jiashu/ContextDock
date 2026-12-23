"""Reconstruct the current mandate separately from its superseded history.

Owner-entered milestones are the only durable evidence in this view. A connected
source can disappear at any time and is resolved separately by secretary.show.
"""

import json
from datetime import datetime

from . import personal
from .store import clean

STATUSES = ("progress", "waiting", "blocked", "changed", "completed")
DDL = """CREATE TABLE IF NOT EXISTS secretary_milestones(
    intent_id INTEGER NOT NULL, revision INTEGER NOT NULL, status TEXT NOT NULL,
    outcome TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(intent_id,revision),
    FOREIGN KEY(intent_id,revision) REFERENCES secretary_history(intent_id,revision)
        ON DELETE CASCADE)"""


def validate(status, outcome, evidence):
    if status not in STATUSES:
        raise ValueError("Choose progress, waiting, blocked, changed or completed")
    return clean(outcome, "outcome", 720), clean(
        evidence, "evidence", 180
    ) if evidence != "" else ""


def _events(db, ident):
    if not personal._exists(db, "secretary_milestones"):
        return []
    return [
        dict(row)
        for row in db.execute(
            """SELECT m.revision,h.at,m.status,m.outcome,m.evidence
           FROM secretary_milestones m JOIN secretary_history h USING(intent_id,revision)
           WHERE m.intent_id=? ORDER BY m.revision DESC LIMIT 5""",
            (ident,),
        )
    ]


def _supersession(db, intent, last):
    # Iterate only manual edits backwards. A change back to an old wording must
    # not revive a waiting/blocked status from before an intervening correction.
    before, changed_at = None, None
    revised_at = None
    for row in db.execute(
        """SELECT h.at, p.snapshot, h.snapshot AS replacement,h.event,h.revision
           FROM secretary_history h JOIN secretary_history p
             ON p.intent_id=h.intent_id AND p.revision=h.revision-1
           WHERE h.intent_id=? AND h.event IN ('revised','changed')
           ORDER BY h.revision DESC""",
        (intent["id"],),
    ):
        old = json.loads(row["snapshot"])
        newer = json.loads(row["replacement"])
        changed = {
            k
            for k in ("why", "next", "constraint", "title", "goal_id", "topic")
            if old[k] != newer[k]
        }
        # No-op saves and scheduling edits cannot renew a dormant mandate.
        # History is in revision order, even after a local clock correction.
        if changed and revised_at is None:
            revised_at = row["at"]
            if last and row["revision"] > last["revision"]:
                last = None
        if (
            changed & {"why", "constraint", "title", "goal_id", "topic"}
            or row["event"] == "changed"
        ):
            before = {k: old[k] for k in ("why", "next", "revision", "constraint")}
            changed_at = row["at"]
            break
    return last, before, changed_at, revised_at


def latest(db, intent):
    events = _events(db, intent["id"])
    if not events:
        return None
    return _supersession(db, intent, events[0])[0]


def continuity(db, intent, now, preference=None):
    """Bound the handoff even if there are decades of hourly reviews."""
    ident = intent["id"]
    origin = db.execute(
        "SELECT at FROM secretary_history WHERE intent_id=? AND revision=1", (ident,)
    ).fetchone()[0]
    events = _events(db, ident)
    last, previous, changed_at, revised_at = _supersession(
        db, intent, events[0] if events else None
    )
    recent = last["at"] if last else (revised_at or origin)
    if intent["state"] in ("done", "stopped") and last and last["status"] != "completed":
        last = None
    yearly = {}
    if personal._exists(db, "secretary_milestones"):
        for year, status, count in db.execute(
            """SELECT substr(h.at,1,4),m.status,count(*) FROM secretary_milestones m
               JOIN secretary_history h USING(intent_id,revision)
               WHERE m.intent_id=? GROUP BY 1,2 ORDER BY 1 DESC""",
            (ident,),
        ):
            yearly.setdefault(year, {})[status] = count
    pending = db.execute(
        "SELECT id,decision,scheduled FROM secretary_reviews WHERE intent_id=? AND open=1 ORDER BY id DESC LIMIT 1",
        (ident,),
    ).fetchone()
    active = intent["state"] == "active"
    now_days = max(0, (now - datetime.fromisoformat(origin)).days)
    idle = max(0, (now - datetime.fromisoformat(recent)).days)
    uncertainties = []
    if active:
        if last and last["status"] in ("waiting", "blocked"):
            uncertainties.append(last["status"])
        if idle >= 365:
            uncertainties.append("year_without_update")
        if pending and pending["decision"] == "review":
            uncertainties.append("owner_review")
        if preference and intent["policy"] == "adaptive":
            if preference["possible_change"]:
                uncertainties.append("preference_conflict")
            elif preference["stale"]:
                uncertainties.append("preference_stale")
            elif preference["origin"] in ("unknown", "changing"):
                uncertainties.append("preference_uncertain")
    current = {
        key: intent[key]
        for key in ("title", "why", "constraint", "revision", "state", "topic", "next_at")
    }
    current["next"] = intent["next"] if active else None
    return {
        "current": current,
        "started_at": origin,
        "age_days": now_days,
        "days_since_update": idle,
        "unresolved": current["next"],
        "last": last,
        "progress": events,
        "previous_decision": previous,
        "changed_at": changed_at,
        "uncertainties": uncertainties,
        "pending": dict(pending) if pending else None,
        "years": yearly,
    }
