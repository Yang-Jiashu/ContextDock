"""A private workspace reserves one insight batch per rolling day.

No subscriptions, addresses or evidence text are persisted. A short-lived
in-memory ticket lets only the original destinations retry the selected cue.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import reminders, stream

_MIN_SCORE = 75
_DAY = timedelta(days=1)
_TTL = timedelta(minutes=5)


@dataclass(frozen=True)
class Ticket:
    key: str
    issued: datetime


def _enabled(prefs):
    return prefs.get("alerts") == "on" and prefs.get("mobile") == "on"


def _cards(db, now):
    # Only reduce optional insight pushes. A task completion, owner reminder or
    # calendar alarm must never be swallowed by a learned preference.
    filtered = {}
    if stream._settings(db).get("quiet") == "on":
        from . import quiet

        filtered = {
            (c["topic"].casefold(), c["kind"]): c for c in quiet._ready(db, now, "zh")["cards"]
        }
    for card in stream._rank(stream._snapshot(db), now=now, db=db):
        match = filtered.get((card["topic"].casefold(), card["kind"]))
        if (
            match
            and match["state"] != "focus"
            and set(card["evidence"]).intersection(match["signal"])
        ):
            continue
        if card["score"] >= _MIN_SCORE and card["kind"] != "reflection":
            yield card["key"]


def reserve(store):
    """Select the highest eligible unseen cue once across concurrent services."""
    if not stream.eligible(store):
        return None
    now = reminders._now()
    with stream.transaction(store) as db:
        prefs = stream._settings(db)
    if not _enabled(prefs):
        return None
    for name, window in (("last_at", _DAY), ("checked", timedelta(minutes=1))):
        if name in prefs and datetime.fromisoformat(prefs[name]) > now - window:
            return None

    with stream.transaction(store, True) as db:
        if prefs != stream._settings(db):
            return None
        stream._set(db, "checked", now.isoformat())
        seen = set(prefs.get("alert_seen", "").split())
        key = next((k for k in _cards(db, now) if k not in seen), None)
        if not key:
            return None
        # Charge the batch up front. A restart while a provider is accepting
        # it cannot create a duplicate. Only acceptance marks the key seen.
        stream._set(db, "alert_ticket", now.isoformat())
        stream._set(db, "last_at", now.isoformat())
        return Ticket(key, now)


def remaining(store, ticket):
    """Re-evaluate before each endpoint, including retries and slow fan-out."""
    now = reminders._now()
    elapsed = now - ticket.issued
    if not timedelta(0) <= elapsed < _TTL:
        return 0
    with stream.transaction(store) as db:
        prefs = stream._settings(db)
        if not _enabled(prefs) or prefs.get("alert_ticket") != ticket.issued.isoformat():
            return 0
        if ticket.key not in _cards(db, now):
            return 0
    return math.ceil((_TTL - elapsed).total_seconds())


def accepted(store, ticket, at):
    """A provider accepted delivery. This cannot verify a lock-screen display."""
    with stream.transaction(store, True) as db:
        prefs = stream._settings(db)
        seen = prefs.get("alert_seen", "").split()
        if ticket.key not in seen:
            # The rules use a bounded history of at most 180 days.
            stream._set(db, "alert_seen", " ".join([*seen[-179:], ticket.key]))
        # When the slowest device succeeds on a later retry, leave another
        # full day before starting a new batch for the same set of devices.
        if at > datetime.fromisoformat(prefs["last_at"]):
            stream._set(db, "last_at", at.isoformat())
