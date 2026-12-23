"""Check a personal commitment against a meeting, past replies and dated journeys.

All times are instants. Routes are supplied end-to-end journeys (including walking),
not a live journey planner. The caller selects a meeting and a personal topic,
owns the sender identities, approval and delivery state, and persists the result.
A chat message cannot approve an action. Cancellation edits a local snapshot only.
"""

import math
import re
from datetime import UTC, datetime, timedelta

from .store import clean
from .stream_sources import _start

_FIELDS = {"UID", "SUMMARY", "DTSTART", "DTEND", "STATUS", "SEQUENCE", "DTSTAMP", "LAST-MODIFIED"}
_REPEAT = {"RRULE", "RDATE", "EXDATE", "RECURRENCE-ID", "EXRULE"}


def _instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Use ISO timestamps with a time zone offset")
    return value.astimezone(UTC)


def _time(prop, value):
    if "T" not in value or (value.endswith("Z") and "TZID=" in prop.upper()):
        raise ValueError("Use timed events with one explicit time zone")
    try:
        stamp = _start(prop, value)
    except KeyError as exc:
        raise ValueError("Unknown calendar time zone") from exc
    if stamp.utcoffset() != stamp.replace(fold=1).utcoffset():
        raise ValueError("Use UTC for ambiguous or nonexistent local times")
    return stamp.isoformat()


def _snapshot(text, wanted=None, *, topic=None):
    """Index top-level event properties and retain original folded lines for edits."""
    if not isinstance(text, str) or not 0 < len(text) <= 2_000_000 or "\x00" in text:
        raise ValueError("Expected a bounded calendar snapshot")
    lines = re.split(r"\r?\n(?![ \t])", text.strip().lstrip("\ufeff"))
    stack, blocks = [], []
    for i, raw in enumerate(lines):
        line = re.sub(r"\r?\n[ \t]", "", raw)
        prop, sep, value = line.partition(":")
        if not sep or "\r" in line or len(stack) > 8:
            raise ValueError("Malformed calendar line")
        name = prop.split(";")[0].upper()
        component = value.upper()
        if name == "BEGIN":
            if not stack and (i or component != "VCALENDAR"):
                raise ValueError("Expected a single VCALENDAR")
            if component == "VEVENT":
                if stack != ["VCALENDAR"]:
                    raise ValueError("Unexpected nested event")
                start, fields, positions, duplicates = i, {}, {}, set()
            stack.append(component)
        elif name == "END":
            if not stack or stack.pop() != component:
                raise ValueError("Mismatched calendar component")
            if component != "VEVENT":
                continue
            uid = fields.get("UID", ("", ""))[1]
            if "UID" in duplicates:
                raise ValueError("Ambiguous event identity")
            blocks.append((uid, start, i, fields, positions, duplicates))
        elif stack == ["VCALENDAR", "VEVENT"] and name in _FIELDS | _REPEAT:
            if name in fields:
                duplicates.add(name)
            fields[name] = (prop, value)
            positions[name] = i
        elif not stack or (stack == ["VCALENDAR"] and name == "METHOD" and component != "PUBLISH"):
            raise ValueError("Expected a calendar snapshot, not a scheduling message")
    if wanted is None:
        # A newer revision can remove the title or withdraw the invitation.
        # Collect candidate IDs before resolving ALL revisions of each ID.
        wanted = {
            uid
            for uid, _, _, fields, _, _ in blocks
            if uid and topic in fields.get("SUMMARY", ("", ""))[1]
        }
    events = {}
    for uid, start, i, fields, positions, duplicates in blocks:
        if uid not in wanted:
            continue
        if duplicates or _REPEAT.intersection(fields):
            raise ValueError("Use single events with unambiguous properties")
        seq = fields.get("SEQUENCE", ("", "0"))[1]
        if not re.fullmatch(r"[0-9]{1,10}", seq) or int(seq) > 2**31 - 1:
            raise ValueError("Invalid calendar sequence")
        revisions = events.setdefault(uid, {})
        if int(seq) in revisions:
            raise ValueError("Conflicting copies of one calendar revision")
        revisions[int(seq)] = (start, i, fields, positions)
    if stack or set(events) != wanted:
        raise ValueError("Missing calendar event or incomplete snapshot")
    return lines, events


def _event(uid, revisions):
    seq = max(revisions)
    fields = revisions[seq][2]
    status = fields.get("STATUS", ("", "CONFIRMED"))[1].upper()
    if status not in {"CONFIRMED", "TENTATIVE", "CANCELLED"}:
        raise ValueError("Invalid event status")
    summary = clean(fields.get("SUMMARY", ("", uid))[1], "summary", 512)
    event = {"uid": uid, "summary": summary, "sequence": seq, "cancelled": status == "CANCELLED"}
    if not event["cancelled"]:
        if not {"DTSTART", "DTEND"} <= fields.keys():
            raise ValueError("Expected both DTSTART and DTEND")
        event.update(start=_time(*fields["DTSTART"]), end=_time(*fields["DTEND"]))
        if _instant(event["end"]) <= _instant(event["start"]):
            raise ValueError("Event must end after it starts")
    return event


_INVITE = re.compile(
    r"(?:来听|来吗|过来|一起|老地方|参加|能来|要来|来看|来不来|can you come|join us)", re.IGNORECASE
)
_DECLINE = re.compile(
    r"(?:下次一定|去不了|赶不上|没法去|没法来|来不了|改天吧|can't make it|next time)[。！! .]*$",
    re.IGNORECASE,
)


def _missed(config, records, now):
    """Only count separate, paired invitations and declines from the same conversation."""
    owner, topic = config["owner"], config["topic"]
    pending, pairs = {}, {}
    for when, row in records:
        sender, kind = row.get("sender"), row.get("kind", "chat")
        if row.get("topic") != topic or not sender or when < now - timedelta(days=90):
            continue
        if clean(sender, "sender", 160) != sender:
            raise ValueError("Inconsistent sender ID")
        if sender != owner and sender != config.get("inviter", sender):
            continue
        if kind not in {"chat", "message", "invite", "decline", "accept"}:
            continue
        text = clean(row.get("text"), "chat", 4096)
        if sender != owner:
            if kind == "invite" or (
                kind in {"chat", "message"} and _INVITE.search(text) and re.search("[?？]", text)
            ):
                pending[sender] = when, row
            continue
        # A reply on a shared topic without a unique addressee isn't attributable.
        pending = {s: pair for s, pair in pending.items() if when - pair[0] <= timedelta(hours=48)}
        target = row.get("reply_to") or (next(iter(pending)) if len(pending) == 1 else None)
        if target not in pending:
            continue
        if kind == "accept":
            pending.pop(target)
            continue
        if kind != "decline" and not (
            kind in {"chat", "message"}
            and _DECLINE.search(text)
            and not re.search(r"[?？]|不是|并非|转述|他说|她说", text)
        ):
            continue
        invited, source = pending.pop(target)
        if when > invited:
            day = datetime.fromisoformat(source["at"]).date()
            pairs.setdefault(target, {})[day] = {
                "sender": target,
                "invited_at": source["at"],
                "at": row["at"],
                "invitation": source["text"],
                "reply": text,
            }
    repeat = [group for group in pairs.values() if len(group) >= 2]
    if len(repeat) > 1:
        return []  # Multiple possible invitees: require a narrower topic or inviter.
    return list(max(pairs.values(), key=len, default={}).values())


def _receipts(config, records, meeting, now, timeline=None):
    roster = config.get("roster", [])
    if not isinstance(roster, list) or any(clean(s, "participant", 160) != s for s in roster):
        raise ValueError("Expected participant IDs")
    if config["owner"] in roster or len(set(roster)) != len(roster):
        raise ValueError("Expected distinct participants excluding the owner")
    # Delivery must have been bound to the exact revision, even if participants
    # later supply valid-looking acknowledgements of another revision.
    seq = config.get("requested_sequence")
    requested = config.get("requested_at")
    sent = requested is not None and type(seq) is int and seq == meeting["sequence"]
    votes, batches = {}, {}
    if sent:
        start = _instant(requested)
        sent = start <= now
        for when, row in records:
            sender = row.get("sender")
            if (
                when < start
                or sender not in roster
                or row.get("kind") not in ("confirm", "reject")
                or row.get("meeting_uid") != meeting["uid"]
                or type(row.get("sequence")) is not int
                or row["sequence"] != seq
            ):
                continue
            # A simultaneous rejection wins, regardless of file order.
            batch = batches.setdefault(when, {})
            batch[sender] = batch.get(sender, False) or row["kind"] == "reject"
    count = 0
    for when, batch in sorted(batches.items()):
        changed = {s: reject for s, reject in batch.items() if votes.get(s) != reject}
        withdrawn = any(reject and votes.get(s) is False for s, reject in changed.items())
        count += sum(1 if not reject else -int(s in votes) for s, reject in changed.items())
        votes.update(changed)
        if timeline is not None and changed:
            timeline.append((when.isoformat(), count, withdrawn, changed))
    confirmed = [s for s in roster if s in votes and not votes[s]]
    return sent, confirmed, [s for s in roster if s not in confirmed]


def _routes(config, now, start, end):
    routes = []
    for row in config.get("routes", []):
        depart, arrive = _instant(row.get("depart")), _instant(row.get("arrive"))
        if arrive <= depart:
            raise ValueError("Arrival must follow departure")
        if now <= depart and abs(start - depart) < timedelta(days=1):
            routes.append((depart, arrive, {"depart": row["depart"], "arrive": row["arrive"]}))
    routes.sort(key=lambda item: item[:2])
    safe = [row for row in routes if row[1] <= start]
    # An express service may leave later and still arrive sooner.
    after = next((r for r in routes if r[0] >= end and r[1] <= start), None)
    after = after or next((r for r in routes if r[0] >= end), None)
    return {
        "route": safe[0][2] if safe else None,
        "last_departure": safe[-1][2]["depart"] if safe else None,
        "after_meeting": after[2] if after else None,
        "minutes_left": (safe[-1][0] - now) // timedelta(minutes=1) if safe else None,
        "early_minutes": (start - safe[0][1]) // timedelta(minutes=1) if safe else None,
        "late_minutes": max(0, math.ceil((after[1] - start).total_seconds() / 60))
        if after
        else None,
    }


def _records(chat_records, now):
    records = [(_instant(row.get("at")), row) for row in chat_records]
    return sorted((r for r in records if r[0] <= now), key=lambda r: r[0])


def discover(config, calendar_text, chat_records, now, *, inferred_topic=False):
    """Copy an explicit selection, or resolve a unique personal commitment.

    Require separate invitation/decline pairs on two dates within the last 90 days
    with one sender on this exact topic. Match the literal topic in the latest
    SUMMARY of an active timed event starting within 30 days. Never guess among
    multiple matches, or use text from alarms, descriptions or obsolete revisions.
    """
    # A pinned UID alone doesn't tell us which conversation it belongs to.
    pinned = config.get("event_uid")
    if pinned and not inferred_topic:
        return config.copy()
    now = _instant(now)
    topic = clean(config.get("topic"), "topic", 255)
    if len(_missed(config, _records(chat_records, now), now)) < 2:
        return None
    _, events = _snapshot(calendar_text, topic=topic)
    matches = []
    for uid, revisions in events.items():
        if uid == config["meeting_uid"] or (pinned and uid != pinned):
            continue
        event = _event(uid, revisions)
        if (
            not event["cancelled"]
            and topic in event["summary"]
            and now < _instant(event["start"]) <= now + timedelta(days=30)
        ):
            matches.append(uid)
    return {**config, "event_uid": matches[0]} if len(matches) == 1 else None


def evaluate(config, calendar_text, chat_records, now, *, timeline=None):
    """A fresh decision. The caller deduplicates notifications and stores approvals.

    Set requested_at AND requested_sequence only from the delivery record.
    Supply one itinerary for this destination. We use departures within a day
    of the event and count only structured participant receipts, never free text.
    """
    now = _instant(now)
    for key in ("owner", "topic", "meeting_uid", "event_uid"):
        if clean(config.get(key), key, 255) != config[key]:
            raise ValueError("Unexpected whitespace in ID")
    ids = (config["meeting_uid"], config["event_uid"])
    if ids[0] == ids[1]:
        raise ValueError("Expected distinct calendar UIDs")
    _, events = _snapshot(calendar_text, set(ids))
    meeting, event = [_event(uid, events[uid]) for uid in ids]
    records = _records(chat_records, now)
    missed = _missed(config, records, now)
    sent, confirmed, pending = _receipts(config, records, meeting, now, timeline)
    goal = clean(config["goal"], "goal", 1000) if config.get("goal") else ""
    evidence = ([goal] if goal else []) + [f"{m['at'][:10]} · {m['reply']}" for m in missed]
    out = {
        "meeting": meeting,
        "event": event,
        "meeting_sequence": meeting["sequence"],
        "missed": missed,
        "confirmed": confirmed,
        "pending": pending,
        "can_cancel": False,
        "can_propose": False,
        "status": "quiet",
        "notify": False,
        "reason": "",
        "suggestion": "",
        "evidence": evidence,
        "route": None,
        "after_meeting": None,
        "last_departure": None,
        "minutes_left": None,
        "early_minutes": None,
        "late_minutes": None,
    }
    if event["cancelled"]:
        return out
    start = _instant(event["start"])
    end = _instant(meeting["end"]) if not meeting["cancelled"] else now
    out.update(_routes(config, now, start, end))
    if meeting["cancelled"]:
        out.update(status="cancelled", after_meeting=None, late_minutes=None)
        return out
    begins = _instant(meeting["start"])
    if now >= start or now >= end or begins >= start or not (goal or len(missed) >= 2):
        return out
    horizon = config.get("notice_minutes", 120)
    if type(horizon) is not int or not 0 <= horizon <= 1440:
        raise ValueError("Invalid notice window")
    if not out["route"]:
        out["status"] = (
            "too_late"
            if any(
                start - timedelta(days=1) < _instant(row["depart"])
                and _instant(row["arrive"]) <= start
                for row in config.get("routes", [])
            )
            else "unknown_route"
        )
        return out
    if min(begins, _instant(out["last_departure"])) - now > timedelta(minutes=horizon):
        return out
    late = out["late_minutes"]
    if late == 0 or (late is None and end < start):
        if late is None:
            out["status"] = "unknown_route"
        return out
    eligible = config.get("async_allowed") is True and bool(confirmed or pending) and now < begins
    status = "conflict"
    if eligible and sent:
        status = "awaiting" if pending else "ready"
    why = f"你已婉拒{missed[-1]['sender']}的邀请 {len(missed)} 次。" if len(missed) >= 2 else ""
    if goal:
        why += f"你说过「{goal}」。"
    cost = f"按现有行程将迟到 {late} 分钟" if late else "将错过开场"
    why += (
        f"开完「{meeting['summary']}」再去「{event['summary']}」，{cost}。"
        f"距最晚出发还有 {out['minutes_left']} 分钟。"
    )
    out.update(
        status=status,
        notify=status == "conflict",
        reason=why,
        can_propose=eligible and not sent,
        can_cancel=status == "ready",
        suggestion="改发书面进展，等全员确认后再取消会议。" if eligible and not sent else "",
    )
    return out


def cancel(config, calendar_text, chat_records, now, *, approved_sequence):
    """After explicit approval, return a revised local VCALENDAR. No invitations are sent."""
    state = evaluate(config, calendar_text, chat_records, now)
    seq = state["meeting_sequence"]
    if not state["can_cancel"] or type(approved_sequence) is not int or approved_sequence != seq:
        raise ValueError("Current approval and all participant confirmations required")
    if seq >= 2**31 - 1:
        raise ValueError("Calendar sequence exhausted")
    uid = config["meeting_uid"]
    lines, events = _snapshot(calendar_text, {uid})
    stamp = _instant(now).strftime("%Y%m%dT%H%M%SZ")
    for revision, (start, end, fields, pos) in events[uid].items():
        if revision != seq:
            lines[start : end + 1] = [None] * (end - start + 1)
            continue
        updates = {"SEQUENCE": seq + 1, "STATUS": "CANCELLED", "DTSTAMP": stamp}
        if "LAST-MODIFIED" in fields:
            updates["LAST-MODIFIED"] = stamp
        for name, value in updates.items():
            line = f"{name}:{value}"
            if name in pos:
                lines[pos[name]] = line
            else:
                lines[start] += "\n" + line
    body = "\n".join(line for line in lines if line is not None)
    return body.replace("\r\n", "\n").replace("\n", "\r\n") + "\r\n"
