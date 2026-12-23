"""Look for a real, uninterrupted private work interval. Never edit a calendar."""

import re
from bisect import bisect_right
from datetime import UTC, datetime, timedelta

from .secretary_clock import timezone_for

MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


def absolute(value):
    try:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() is not None and 1900 <= dt.year <= 9900:
            return dt.astimezone(UTC)
    except (TypeError, ValueError, OverflowError):
        pass
    raise ValueError("Use an ISO timestamp with an offset")


def clock(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Use local HH:MM for the work window")
    return int(value[:2]) * 60 + int(value[3:])


def calendar(db):
    """Read only the times, with opaque references for on-device explanations."""
    events = []
    for row in db.execute("""SELECT r.id,r.version,r.at,i.until,r.title,r.text,s.path
        FROM stream_records r JOIN stream_sources s ON s.id=r.source
        LEFT JOIN stream_intervals i ON i.record=r.id
        WHERE s.kind='calendar' AND s.error=0"""):
        begin = datetime.fromisoformat(row["at"]).astimezone(UTC)
        ref = f"signal:{row['id']}@{row['version']}"
        finish = row["until"] or ""
        if re.fullmatch(r"\d{4}-\d\d-\d\d", finish):
            events.append((begin.replace(tzinfo=None), datetime.fromisoformat(finish), ref))
            continue
        # Older Google snapshots have only the generated title/time line.
        # Never interpret an ICS description as an availability instruction.
        if not finish and row["path"].lower().endswith(".jsonl"):
            prefix = f"{row['title']} · {row['at']} → "
            if row["text"].startswith(prefix):
                finish = row["text"][len(prefix) :]
        try:
            end = absolute(finish)
        except ValueError:
            # Unknown duration occupies at least the following day. Date-only
            # end points are exclusive, with unknown time zone. Pad conservatively.
            if re.fullmatch(r"\d{4}-\d\d-\d\d", finish):
                try:
                    end = datetime.fromisoformat(finish).replace(tzinfo=UTC) + timedelta(hours=12)
                except ValueError:
                    end = begin + DAY
            else:
                end = begin + DAY
        events.append((begin, end if end > begin else begin + DAY, ref))
    return events


def in_zone(events, zone_name):
    """Interpret floating ICS dates in the commitment's own work timezone."""
    zone = timezone_for(zone_name)
    for begin, end, ref in events:
        if begin.tzinfo is None:
            begin = begin.replace(tzinfo=zone).astimezone(UTC)
            end = end.replace(tzinfo=zone).astimezone(UTC)
        yield begin, end, ref


def _windows(g, zone, earliest, deadline, preference):
    first = earliest.astimezone(zone).date()
    last = deadline.astimezone(zone).date()
    left = clock(g["window_start"])
    right = clock(g["window_end"])
    windows = []
    for n in range((last - first).days + 1):
        day = first + DAY * n
        midnight = datetime.combine(day, datetime.min.time(), tzinfo=zone)
        a, b = midnight + left * MINUTE, midnight + right * MINUTE
        # Treat clock transitions as unavailable, without moving a slot
        # outside its approved wall-time window.
        if a.utcoffset() != b.utcoffset() or any(
            dt.utcoffset() != dt.replace(fold=1).utcoffset() for dt in (a, b)
        ):
            continue
        start = max(a.astimezone(UTC), earliest)
        end = min(b.astimezone(UTC), deadline)
        if start >= end:
            continue
        noon = (midnight + 720 * MINUTE).astimezone(UTC)
        if preference == "morning":
            windows.append((start, min(noon, end)))
        if preference == "afternoon":
            windows.append((max(noon, start), end))
        # Prefer the desired time of day, but never postpone an entire day.
        windows.append((start, end))
    return windows


def choose(g, zone_name, now, busy, preference):
    zone = timezone_for(zone_name)
    deadline = absolute(g["deadline"])
    duration = g["minutes"] * MINUTE
    blocked = set()
    # Coalesce intervals before searching, retaining a bounded witness set.
    ends = []
    segments = []
    for a, b, key in sorted(busy):
        if ends and a < ends[-1]:
            ends[-1] = max(ends[-1], b)
            if len(segments[-1][1]) < 8:
                segments[-1][1].append(key)
        else:
            ends.append(b)
            segments.append((a, [key]))

    def fits(start):
        i = bisect_right(ends, start)
        if i < len(segments) and start + duration > segments[i][0]:
            blocked.update(segments[i][1])
            return ends[i]
        return None

    # Avoid churn on repeated ticks. Reconsider future slots only if evidence
    # changes availability or the scheduling preference changes.
    if g["start"]:
        old = absolute(g["start"])
        if now >= old + duration:
            return None, "missed", []
        conflict = fits(old)
        if now >= old and conflict:
            return None, "active_conflict", sorted(blocked)[:8]
        if not conflict and (now >= old or preference == g["preference"]):
            return old, g["reason"], None
    earliest = max(now + 5 * MINUTE, absolute(g["not_before"]))
    for a, b in _windows(g, zone, earliest, deadline, preference):
        while a + duration <= b:
            if a.second or a.microsecond:
                a = a.replace(second=0, microsecond=0) + MINUTE
            if a + duration > b:
                break
            conflict = fits(a)
            if conflict is None:
                reason = (
                    "conflict_resolved"
                    if blocked
                    else ("preference" if preference else "first_free")
                )
                return a, reason, sorted(blocked)[:8]
            a = conflict
    return None, "no_slot", sorted(blocked)[:8]
