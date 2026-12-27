"""Extract deadline evidence from source text, anchored to its observation time."""

import re
from datetime import UTC, date, datetime, timedelta

from .secretary_clock import timezone_for

_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_HOURS = [*"零一二三四五六七八九十", "十一", "十二"]
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_WEEKDAY = r"(?:Mon|Tue(?:s)?|Wed(?:nes)?|Thu(?:rs)?|Fri|Sat(?:ur)?|Sun)(?:day)?"
_DATE = re.compile(
    r"(?<![a-z0-9])"
    rf"(?:(?:(?P<prefix>{_WEEKDAY}),?\s+)?(?:"
    r"(?P<year>\d{4})[-/](?P<month>\d{1,2})[-/](?P<day>\d{1,2})|"
    r"(?:(?P<zhyear>\d{4})年)?(?P<zhmonth>\d{1,2})月(?P<zhday>\d{1,2})[日号]?"
    r"(?:[（(](?:星期|周)(?P<suffix>[一二三四五六日天])[）)])?|"
    rf"(?:{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH})"
    r"(?:,?\s+\d{4})?)|"
    r"(?P<rel>today|tonight|tomorrow|今天|今日|今晚|明天|明日|明晚|后天)|"
    rf"(?P<week>(?:(?:this|next)\s+)?{_WEEKDAY}|[下本这]?(?:星期|周)[一二三四五六日天]))"
    r"(?!(?<=\d)\d|[a-su-z]|t(?!\d))",
    re.IGNORECASE,
)
_CLOCK = re.compile(
    r"(?<![\d:])(?:"
    r"(?P<word>\bmidnight\b|\bnoon\b|午夜|正午)|"
    r"(?:(?P<period>凌晨|早上|上午|中午|下午|傍晚|晚上)\s*)?"
    r"(?P<h>\d{1,2}|十[一二]?|[一二两三四五六七八九])(?:[:：](?P<m>\d{2})(?:[:：](?P<s>\d{2}))?|"
    r"[点时](?P<zh>半|\d{1,2}分?)?|(?=\s*[ap]\.?m))"
    r"(?:\s*(?P<ampm>[ap])\.?m\.?)?)(?![\d:])",
    re.IGNORECASE,
)
_ZONES = {
    "aoe": "AoE",
    "anywhere on earth": "AoE",
    "全球最晚时间": "AoE",
    "utc": "UTC",
    "gmt": "UTC",
    "北京时间": "Asia/Shanghai",
    "中国标准时间": "Asia/Shanghai",
    "beijing time": "Asia/Shanghai",
    "pacific time": "America/Los_Angeles",
    "pt": "America/Los_Angeles",
    "eastern time": "America/New_York",
    "et": "America/New_York",
    "eastern standard time": "-05:00",
    "eastern daylight time": "-04:00",
    "pacific standard time": "-08:00",
    "pacific daylight time": "-07:00",
    "london time": "Europe/London",
    "paris time": "Europe/Paris",
    "new york time": "America/New_York",
    "tokyo time": "Asia/Tokyo",
    "singapore time": "Asia/Singapore",
    "aedt": "+11:00",
    "aest": "+10:00",
    "pst": "-08:00",
    "pdt": "-07:00",
    "est": "-05:00",
    "edt": "-04:00",
    "cet": "+01:00",
    "cest": "+02:00",
    "jst": "+09:00",
    "cst": None,
    "ist": None,
    "bst": None,
}
_OFFSET = re.compile(r"(?:UTC|GMT)?\s*([+−-])\s*(\d{1,2})(?:(?::|(?<=\d\d))(\d\d))?", re.IGNORECASE)
_ZONE = re.compile(
    r"(?<![a-z])(?:(?:UTC|GMT)\s*[+−-]\s*[\d:]*|"
    r"(?:America|Europe|Asia|Australia|Pacific|Atlantic|Africa|Indian|Etc)/[a-z_+-]+(?:/[a-z_+-]+)?|"
    + "|".join(map(re.escape, _ZONES))
    + r")(?![a-z]|(?<=\d)\d)|(?<=\d:\d\d)(?:Z\b|\s*[+−-]\d\d:?\d\d(?!\d))",
    re.IGNORECASE,
)
_CUE = re.compile(
    r"\b(?:deadlines?|due(?!\s+to\b)|cut[- ]?off|closes?|closing date|expires?|expiry|"
    r"expiration|no later than|last day|last chance|by|before|until|valid through|rsvp|"
    r"(?:offer|sale|registration|enrollment|window|discount) ends?)\b|"
    r"截止|截至|到期|过期|最晚|最后期限|不晚于|有效期?至|限时|关闭|保留[至到]|之前|"
    r"(?:[日号点时分半钟\d]|北京时间|UTC|AoE)[）)]?\s*前",
    re.IGNORECASE,
)
_REVISION = re.compile(
    r"\b(?:extend(?:ed)?|extension|revised|updated|moved|changed|postponed|new deadline|"
    r"rescheduled|edit(?=:)|edited|correction|corrected|now due|deadline is now|was .{1,70} now)\b|"
    r"延长|延期|顺延|推迟|改为|改至|变更|调整|提前至|新的截止|更新|更正|修订|~~.+?~~",
    re.IGNORECASE,
)
_EXTENSION = re.compile(
    r"\b(?:extended|moved|postponed) (?:from|to|until)\b|延长至|延期[至到]|顺延至|推迟至",
    re.IGNORECASE,
)
_OPTIONAL = re.compile(
    r"\b(?:optional|voluntary|not required|if you (?:wish|want|choose)|you (?:can|may)|"
    r"offer|hold (?:it|this|your|the|until)|if interested)\b|"
    r"可选|选填|自愿|非必需|如有需要|如有意|如果愿意|保留[至到]|优惠",
    re.IGNORECASE,
)
_IGNORE = re.compile(
    r"\b(?:no deadline|not due|cancelled|canceled|was due|expired|previous deadline|"
    r"original deadline|due to|not by|not a deadline|(?:already|been) (?:submitted|paid)|"
    r"no longer due|closed until|unavailable until)\b|"
    r"无需|没有截止|原截止|已取消|已到期|已过期|已截止",
    re.IGNORECASE,
)
_BREAK = re.compile(r"[。!！?？;；\n]+|(?<![ap]\.m)\.(?!\s*\d)(?=\s|$)", re.IGNORECASE)
_SEAM = re.compile(r"[,，、]|\s+(?:and|but|while|then)\s+|以及|同时|而|但", re.IGNORECASE)
_EVENT = re.compile(
    r"\b(?:workshop|conference|meeting|webinar|session|show|seminar|appointment|event|"
    r"concert|flight|talk|lecture|tour|meet|unavailable|outage|office hours)\b|"
    r"会议|开会|发布会|讲座|演出|航班|研讨会",
    re.IGNORECASE,
)
_REQUEST = re.compile(
    r"\b(?:submit|apply|register|respond|reply|pay|approve|confirm|send|reserve|book|"
    r"deadline|due|expires?|registration|rsvp|applications?|submissions?|responses?)\b|"
    r"提交|确认|申请|付款|缴费|报名|截止|到期",
    re.IGNORECASE,
)


def _sentences(text):
    """Keep a short revision heading with its immediately following date."""
    start = 0
    for boundary in _BREAK.finditer(text):
        part = text[start : boundary.start()]
        if (
            len(part) <= 100
            and (
                _REVISION.search(part) or part.rstrip().endswith((":", "：")) and _CUE.search(part)
            )
            and not _DATE.search(part)
            and not _CLOCK.search(part)
        ):
            continue
        yield part
        start = boundary.end()
    yield text[start:]


def _clauses(text):
    """Keep the deadline, its clock and its qualifiers in one contiguous citation."""
    for sentence in _sentences(text):
        dates = list(_DATE.finditer(sentence))
        revised = _REVISION.search(sentence)
        start = 0
        for i, match in enumerate(dates):
            end = len(sentence)
            if i + 1 < len(dates):
                gap = sentence[match.end() : dates[i + 1].start()]
                if revised and re.search(
                    r"(?:\b(?:to|until|now)|[至到为]|~~)[\s*]*$", gap, re.IGNORECASE
                ):
                    continue  # Retain "from ... to ..." as evidence, date only the replacement.
                seams = list(_SEAM.finditer(gap))
                if not seams:
                    start = match.end()
                    continue
                end = match.end() + seams[-1].start()
            # Keep the date, clock and source quote together even on short review cards.
            # A distant instruction cannot establish that this particular date is due.
            start = max(start, match.start() - 180)
            end = min(end, match.end() + 140)
            # A meeting clock on the other side of a comma cannot supply a missing time.
            prefix = sentence[start : match.start()]
            suffix = sentence[match.end() : end]
            if (clock := _CLOCK.search(prefix)) and (cue := _CUE.search(prefix, clock.end())):
                before = list(_SEAM.finditer(prefix, clock.end(), cue.start()))
                if before:
                    start += before[-1].end()
            if (event := _EVENT.search(suffix)) and _CUE.search(sentence[start : match.end()]):
                after = list(_SEAM.finditer(suffix, 0, event.start()))
                if after:
                    end = match.end() + after[-1].start()
            quote = sentence[start:end].strip(" \t\r,，、")
            replacement = i > 0 and start <= dates[i - 1].start()
            if (
                (_CUE.search(quote) or _EXTENSION.search(quote) and _REQUEST.search(quote))
                and (not _IGNORE.search(quote) or replacement)
                and (not _EVENT.search(quote) or _REQUEST.search(quote))
            ):
                details = sentence[start : match.start()] + " " + sentence[match.end() : end]
                if replacement:
                    # Ignore the old clock and zone as well as the old date.
                    details = sentence[match.end() : end]
                    # Preserve a globally stated zone before a "from ... to ..." pair.
                    if not _ZONE.search(details):
                        details = sentence[start : dates[i - 1].start()] + " " + details
                yield quote, match, details
            start = end


def _calendar_day(match, today, utc_year):
    if relative := match["rel"]:
        days = (
            2
            if relative == "后天"
            else int(relative.casefold() in ("tomorrow", "明天", "明日", "明晚"))
        )
        return today + timedelta(days=days)
    if week := match["week"]:
        if week.isascii():
            weekday = _WEEKDAYS.index(week.lower().split()[-1][:3])
        else:
            weekday = "一二三四五六日".index(week[-1].replace("天", "日"))
        gap = weekday - today.weekday()
        if week.lower().startswith(("next", "下")):
            gap += 7
        elif not week.lower().startswith(("this", "本", "这")):
            gap %= 7
        return today + timedelta(days=gap)
    if match["month"] or match["zhmonth"]:
        year = match["year"] or match["zhyear"]
        month = int(match["month"] or match["zhmonth"])
        day = int(match["day"] or match["zhday"])
    else:
        month = _MONTHS.index(re.search(_MONTH, match[0], re.IGNORECASE)[0][:3].lower()) + 1
        day_text, *years = re.findall(r"\d+", match[0])
        day, year = int(day_text), years[0] if years else None
    # Do not silently roll yesterday's deadline a year into the future.
    inferred = today.year + int(today.month == 12 and month == 1)
    if (month, day) < (today.month, today.day):
        # During New Year's morning UTC an AoE notice still has a December timestamp.
        inferred = max(inferred, utc_year)
    result = date(int(year) if year else inferred, month, day)
    if match["prefix"] and _WEEKDAYS[result.weekday()] != match["prefix"][:3].lower():
        raise ValueError("Inconsistent weekday")
    if match["suffix"] and "一二三四五六日"[result.weekday()] != match["suffix"].replace(
        "天", "日"
    ):
        raise ValueError("Inconsistent weekday")
    return result


def _zone_name(name):
    if not name:
        return None
    name = name.strip()
    if name.upper() == "Z":
        return "UTC"
    if offset := _OFFSET.fullmatch(name):
        sign = "+" if offset[1] == "+" else "-"
        hours, minutes = int(offset[2]), int(offset[3] or 0)
        if hours > 14 or minutes > 59 or (hours == 14 and minutes):
            return None
        return f"{sign}{hours:02}:{minutes:02}"
    return _ZONES.get(name.lower(), name)


def _zone(details, fallback):
    names = {_zone_name(m[0]) for m in _ZONE.finditer(details)}
    if "AoE" in names:
        names.discard("-12:00")
    if "Asia/Shanghai" in names:
        names.discard("+08:00")
    if len(names) > 1:
        return None
    if not names and fallback:
        # Don't substitute the user's local zone for an unfamiliar zone on a clock.
        for clock in _CLOCK.finditer(details):
            if re.match(r"\s*\(?[A-Z]{2,5}T\b|\s+[A-Z][a-z]+ time\b", details[clock.end() :]):
                return None
    return names.pop() if names else _zone_name(fallback)


def _wall_time(day, details, name, relative):
    details = _ZONE.sub(" ", details)
    if re.search(r"\d\s*[-–]\s*\d", details):
        return None
    clocks = list(_CLOCK.finditer(details))
    if (
        not clocks
        and name == "AoE"
        and not re.search(r"\d[:：]|(?:at|by)\s+\d", details, re.IGNORECASE)
    ):
        # A date labeled Anywhere on Earth includes the whole date at UTC-12.
        return datetime.combine(day + timedelta(days=1), datetime.min.time())
    if len(clocks) != 1:
        return None
    clock = clocks[0]
    if word := clock["word"]:
        if word.lower() in ("noon", "正午"):
            return datetime(day.year, day.month, day.day, 12)
        # A midnight AoE cutoff closes the stated day. Bare midnight is ambiguous.
        return (
            datetime.combine(day + timedelta(days=1), datetime.min.time())
            if name in ("AoE", "-12:00")
            else None
        )
    h = clock["h"].replace("两", "二")
    hour = int(h) if h.isdigit() else _HOURS.index(h)
    minute = 30 if clock["zh"] == "半" else int((clock["zh"] or clock["m"] or "0").rstrip("分"))
    second = int(clock["s"] or 0)
    if period := clock["ampm"] or clock["period"]:
        if not 1 <= hour <= 12:
            return None
        afternoon = period.lower() in ("p", "下午", "晚上", "傍晚", "中午")
        hour = hour % 12 + (12 if afternoon else 0)
    elif relative in ("今晚", "明晚") and 1 <= hour < 12:
        hour += 12
    if (hour, minute, second) == (24, 0, 0):
        return datetime.combine(day + timedelta(days=1), datetime.min.time())
    return datetime(day.year, day.month, day.day, hour, minute, second)


def _instant(wall, tz):
    # A gap or a repeated wall time can't substantiate a unique instant.
    possible = set()
    for fold in (0, 1):
        instant = wall.replace(tzinfo=tz, fold=fold).astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == wall:
            possible.add(instant)
    return possible.pop() if len(possible) == 1 else None


def day_has_passed(proof, now):
    """Retire a tentative check without inventing a time for scheduling."""
    name = proof["zone"]
    # A relative date depends on the sender's local day at receipt.
    if not proof["day"] or (not name and proof["relative"]):
        return False
    # Without a zone, wait until the stated date has ended everywhere.
    tz = timezone_for("-12:00" if not name or name == "AoE" else name)
    return date.fromisoformat(proof["day"]) < now.astimezone(tz).date()


def deadlines(text: str, at: datetime, *, zone: str | None = None) -> list[dict]:
    """Resolve future deadlines using only an explicit zone or the supplied local zone.

    `at` is the record's timestamp. Its offset is not evidence of the sender's zone.
    """
    if at.utcoffset() is None:
        raise ValueError("An aware observation timestamp is required")
    at = at.astimezone(UTC)
    found = []
    for quote, match, details in _clauses(text):
        name = _zone(details, zone)
        try:
            tz = timezone_for("-12:00" if name == "AoE" else name) if name else None
        except ValueError:
            name = tz = None
        due = day = None
        try:
            today = at.astimezone(tz or UTC).date()
            day = _calendar_day(match, today, at.year)
            if day < today:
                continue
            if tz and (wall := _wall_time(day, details, name, match["rel"])):
                due = _instant(wall, tz)
                if due is not None and due < at:
                    continue
        except (OverflowError, ValueError):
            pass  # Keep the original evidence. Never repair malformed dates or times.
        found.append(
            {
                "quote": quote,
                "due": due.isoformat() if due else None,
                # Calendar day for grouping and expiry, never a scheduled instant.
                "day": day.isoformat() if day else None,
                "relative": bool(match["rel"] or match["week"]),
                "zone": name,
                "optional": bool(_OPTIONAL.search(quote)),
                "revised": bool(_REVISION.search(quote)),
                "confidence": "verified" if due else "tentative",
            }
        )
    return found
