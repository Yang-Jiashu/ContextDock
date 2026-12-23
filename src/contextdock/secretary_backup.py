"""Validate private recurring commitments before copying to a new workspace."""

import json
import re
import sqlite3
from datetime import datetime

from . import secretary, secretary_recall, stream
from .store import clean


def _timestamp(value):
    return secretary._time(datetime.fromisoformat(value)).isoformat() == value


def _rows(db, query, params=()):
    cursor = db.execute(query, params)
    cursor.row_factory = sqlite3.Row
    return cursor


def _check(db, tables):
    required = set(secretary.TABLES) - {"secretary_milestones", "secretary_choice_floor"}
    if not required.union({"personal_todos"}) <= tables:
        raise ValueError
    current = {}
    for row in _rows(db, "SELECT * FROM secretary_intents"):
        config = json.loads(row["config"])
        goal = config["goal_id"]
        if goal is not None and (
            "personal_goals" not in tables
            or not db.execute("SELECT 1 FROM personal_goals WHERE id=?", (goal,)).fetchone()
        ):
            raise ValueError
        if (
            secretary._config(config)[0] != config
            or row["state"] not in ("active", "paused", "done", "stopped")
            or (row["next_at"] is None) != (row["state"] in ("done", "stopped"))
            or (row["next_at"] is not None and not _timestamp(row["next_at"]))
            or type(row["slot"]) is not int
            or row["slot"] < 0
            or row["request"] is not None
            and not re.fullmatch("[a-f0-9]{64}", row["request"])
        ):
            raise ValueError
        ident = secretary._id(row["id"])
        revisions = secretary._id(row["revision"])
        current[ident] = (revisions, row["state"])
        history = _rows(
            db, "SELECT * FROM secretary_history WHERE intent_id=? ORDER BY revision", (ident,)
        )
        milestones = {}
        if "secretary_milestones" in tables:
            milestones = {
                r["revision"]: dict(r)
                for r in _rows(db, "SELECT * FROM secretary_milestones WHERE intent_id=?", (ident,))
            }
        previous = None
        last = 0
        for last, event in enumerate(history, 1):
            snapshot = json.loads(event["snapshot"])
            if (
                event["revision"] != last
                or snapshot["revision"] != last
                or snapshot["id"] != ident
                or not _timestamp(event["at"])
                or event["event"]
                not in (
                    "created",
                    "revised",
                    "paused",
                    "active",
                    "done",
                    "stopped",
                    *secretary_recall.STATUSES,
                )
            ):
                raise ValueError
            original = {k: snapshot[k] for k in secretary._PARAMETERS}
            if secretary._config(original)[0] != original:
                raise ValueError
            kind = event["event"]
            if (
                (kind == "created") != (last == 1)
                or snapshot["state"] not in ("active", "paused", "done", "stopped")
                or (previous and previous["state"] in ("done", "stopped"))
            ):
                raise ValueError
            milestone = milestones.pop(last, None)
            if kind in secretary_recall.STATUSES:
                if not milestone or milestone["status"] != kind or previous is None:
                    raise ValueError
                pair = (milestone["outcome"], milestone["evidence"])
                if secretary_recall.validate(kind, *pair) != pair:
                    raise ValueError
                prior_state = previous["state"]
                expected = "done" if kind == "completed" else prior_state
                changed = {k for k in secretary._PARAMETERS if previous[k] != original[k]}
                if (
                    snapshot["state"] != expected
                    or changed - {"why", "next"}
                    or (kind == "changed") != ("why" in changed)
                    or kind == "completed"
                    and changed
                ):
                    raise ValueError
            elif milestone:
                raise ValueError
            elif kind in ("created", "paused", "active", "done", "stopped"):
                expected = "active" if kind == "created" else kind
                if snapshot["state"] != expected:
                    raise ValueError
                if previous and any(previous[k] != original[k] for k in secretary._PARAMETERS):
                    raise ValueError
            elif previous and snapshot["state"] != previous["state"]:
                raise ValueError
            previous = snapshot
            if last == 1 and stream._hash(original) != row["fingerprint"]:
                raise ValueError
            if last == revisions and (original != config or snapshot["state"] != row["state"]):
                raise ValueError
        if last != revisions or milestones:
            raise ValueError
    if "secretary_choice_floor" in tables:
        seq = db.execute(
            "SELECT seq FROM sqlite_sequence WHERE name='secretary_choices'"
        ).fetchone()
        for row in _rows(db, "SELECT * FROM secretary_choice_floor"):
            clean(row["topic"], "topic", 120)
            if not seq or secretary._id(row["through_id"]) > secretary._id(seq[0]):
                raise ValueError
    for row in _rows(db, "SELECT * FROM secretary_choices"):
        if row["explicit"] not in (0, 1) or not _timestamp(row["at"]):
            raise ValueError
        for key, size in (("topic", 120), ("value", 160), ("source", 160)):
            clean(row[key], key, size)
    # Verify ownership of all generated reminders, including those carried across
    # multiple check-ins. A bad reference must never let an acknowledgement close
    # an unrelated personal to-do.
    reminders = {}
    opened = set()
    for row in _rows(
        db,
        """SELECT r.*,t.request_hash FROM secretary_reviews r
                         LEFT JOIN personal_todos t ON t.id=r.todo_id ORDER BY r.id""",
    ):
        ident, rev = row["intent_id"], secretary._id(row["revision"])
        if (
            rev > current[ident][0]
            or row["decision"] not in ("brief", "remind", "review")
            or row["open"] not in (0, 1)
            or row["decision"] == "brief"
            and (row["open"] or row["todo_id"] is not None)
            or not _timestamp(row["at"])
            or not _timestamp(row["scheduled"])
        ):
            raise ValueError
        if row["open"]:
            if ident in opened or current[ident] != (rev, "active"):
                raise ValueError
            opened.add(ident)
        if row["todo_id"] is not None:
            key = (ident, rev, row["todo_id"])
            expected = reminders.setdefault(
                key, secretary._reminder_key(ident, rev, row["scheduled"])
            )
            if expected != row["request_hash"]:
                raise ValueError


def validate(db, tables):
    try:
        _check(db, tables)
    except (
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError("Invalid secretary history in personal backup") from None
