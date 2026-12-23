"""Calendar arithmetic anchored to the original local appointment."""

import calendar
import re
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .store import clean

CADENCES = ("hour", "day", "week", "month", "year")


def timezone_for(name):
    name = clean(name, "zone", 80)
    if name == "UTC":
        return UTC
    if re.fullmatch(r"[+-](?:[01]\d|2[0-3]):[0-5]\d", name):
        return timezone(
            (1 if name[0] == "+" else -1) * timedelta(hours=int(name[1:3]), minutes=int(name[4:]))
        )
    if not re.fullmatch("[A-Za-z0-9_+/.-]+", name) or "." in name:
        raise ValueError("Use an IANA zone or an offset like +08:00")
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise ValueError("Unknown zone. Install tzdata or specify a fixed offset.") from exc


def _utc(local, zone):
    # One check in the first fold. A nonexistent wall time advances by the
    # size of the clock jump instead of firing before the intended appointment.
    return local.replace(tzinfo=zone, fold=0).astimezone(UTC)


def schedule(at, zone, every):
    if every not in CADENCES:
        raise ValueError("Choose hour, day, week, month or year")
    if not isinstance(at, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d", at):
        raise ValueError("Use YYYY-MM-DDTHH:MM in the selected time zone")
    anchor = datetime.fromisoformat(at)
    if not 1900 <= anchor.year <= 9900:
        raise ValueError("Use a starting year in 1900–9900")
    return _utc(anchor, timezone_for(zone))


def advance(intent, now):
    """Coalesce many missed reviews without a loop over skipped years."""
    anchor = datetime.fromisoformat(intent["at"])
    zone = timezone_for(intent["zone"])
    local = now.astimezone(zone).replace(tzinfo=None)
    period = intent["every"]
    if period in ("month", "year"):
        size = 1 if period == "month" else 12
        steps = ((local.year - anchor.year) * 12 + local.month - anchor.month) // size

        def wall(n):
            year, m = divmod(anchor.month - 1 + size * n, 12)
            year += anchor.year
            return anchor.replace(
                year=year, month=m + 1, day=min(anchor.day, calendar.monthrange(year, m + 1)[1])
            )
    else:
        size = {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}[
            period
        ]
        steps = (local - anchor) // size

        def wall(n):
            return anchor + n * size

    # Start with this period (it may not yet be due). Strictly later than
    # now avoids issuing another reminder in the repeated autumn hour.
    n = max(0, steps)
    while _utc(wall(n), zone) <= now:
        n += 1
    return n, _utc(wall(n), zone)
