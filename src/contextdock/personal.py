"""Private memory and deterministic suggestions. Parsing never performs an action."""

import hashlib
import re
from datetime import UTC, datetime, timedelta

from .store import Store, _now, clean

_MEMORY = """
CREATE TABLE IF NOT EXISTS personal_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, created_at TEXT NOT NULL
)
"""
# Keep only an opaque retry key after deletion. A request delivered late must
# never restore a forgotten memory, even if the device reused its original text.
_RETRIES = """
CREATE TABLE IF NOT EXISTS personal_memory_requests (
    request_hash BLOB PRIMARY KEY NOT NULL,
    memory_id INTEGER REFERENCES personal_memories(id) ON DELETE SET NULL
)
"""
# Link to a completed assistant turn without copying a question or answer into memory.
_SOURCES = """
CREATE TABLE IF NOT EXISTS personal_memory_sources (
    memory_id INTEGER PRIMARY KEY REFERENCES personal_memories(id) ON DELETE CASCADE,
    source_task_id INTEGER NOT NULL REFERENCES conversation_turns(task_id)
)
"""
_SOURCE_INDEX = """
CREATE INDEX IF NOT EXISTS memories_by_source ON personal_memory_sources(source_task_id)
"""
_DOCTHINKER = """
CREATE TABLE IF NOT EXISTS personal_docthinker_sources (
    memory_id INTEGER PRIMARY KEY REFERENCES personal_memories(id) ON DELETE CASCADE,
    origin TEXT NOT NULL UNIQUE, scope TEXT NOT NULL, source_id TEXT NOT NULL,
    source_version INTEGER NOT NULL, digest TEXT NOT NULL
)
"""
_REPLY = """
SELECT c.task_id,c.text,t.summary AS answer,COALESCE(t.owner,t.to_agent) AS agent
FROM conversation_turns c JOIN tasks t ON t.id=c.task_id
WHERE t.created_by='phone' AND t.status='done' AND t.summary IS NOT NULL
"""
_NO_SOURCE = "Original conversation unavailable"


def _checked(text, field, limit):
    return clean(text, field, limit)


def _exists(db, table):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        is not None
    )


def _private(store, *, write=False):
    if store.agent != "phone":
        raise ValueError("Private memories require the phone agent")
    return store._transaction(write=write)


def memories(store: Store) -> list[dict]:
    from .memory_lifecycle import active

    with _private(store) as db:
        rows = active(db)
    # Keep the original API shape on plain v1 entries, including references.
    for item in rows:
        if (
            item["revision"] == 1
            and item["kind"] == "note"
            and item["valid_until"] is None
            and "docthinker_id" not in item
        ):
            for field in ("revision", "kind", "valid_until", "status", "archived", "updated_at"):
                del item[field]
    return rows


def memory_source(store: Store, *, memory_id: int) -> dict:
    """Resolve a saved link even outside the list of recent conversations."""
    if type(memory_id) is not int or not 1 <= memory_id < 2**63:
        raise ValueError("Invalid memory ID")
    with _private(store) as db:
        if _exists(db, "personal_memory_sources"):
            row = db.execute(
                _REPLY + " AND c.task_id=(SELECT source_task_id FROM personal_memory_sources "
                "WHERE memory_id=?)",
                (memory_id,),
            ).fetchone()
            if row:
                return dict(row)
    raise ValueError(_NO_SOURCE)


def remember(
    store: Store,
    *,
    body: str,
    request_id: str,
    source_task_id: int | None = None,
    kind: str = "note",
    valid_until: str | None = None,
) -> dict:
    with _private(store, write=True) as db:
        return _remember(
            db,
            body=body,
            request_id=request_id,
            source_task_id=source_task_id,
            kind=kind,
            valid_until=valid_until,
        )


def _remember(
    db, *, body, request_id, source_task_id=None, kind="note", valid_until=None, imported=False
):
    from . import memory_lifecycle as life

    body, kind, valid_until = life.attributes(body, kind, valid_until)
    key = hashlib.sha256(_checked(request_id, "request_id", 128).encode()).digest()
    db.execute(_MEMORY)
    db.execute(_RETRIES)
    if source_task_id is not None:
        if (
            type(source_task_id) is not int
            or not 1 <= source_task_id < 2**63
            or not _exists(db, "conversation_turns")
            or not db.execute(_REPLY + " AND c.task_id=?", (source_task_id,)).fetchone()
            or life.turn_stale(db, source_task_id)
        ):
            raise ValueError(_NO_SOURCE)
        db.execute(_SOURCES)
        db.execute(_SOURCE_INDEX)

    def equivalent(row):
        return (
            row["body"] == body
            and row["kind"] == kind
            and row["valid_until"] == valid_until
            and row.get("source_task_id") == source_task_id
            and ("docthinker_id" in row) == imported
        )

    old = db.execute(
        "SELECT memory_id FROM personal_memory_requests WHERE request_hash=?", (key,)
    ).fetchone()
    if old is not None:
        rows = life.library_db(db, [old[0]]) if old[0] is not None else []
        if not rows or not equivalent(rows[0]):
            raise ValueError("request_id has already been used for a different or deleted memory")
        return {"id": rows[0]["id"], "created_at": rows[0]["created_at"]}

    # Imported records belong to distinct source IDs even if their text is identical.
    match = None
    if not imported:
        db.execute("CREATE INDEX IF NOT EXISTS memory_by_body ON personal_memories(body)")
        candidates = [
            row[0] for row in db.execute("SELECT id FROM personal_memories WHERE body=?", (body,))
        ]
        if candidates:
            match = next((r for r in life.active(db, candidates) if equivalent(r)), None)
    if match:
        ident, created = match["id"], match["created_at"]
    else:
        created = _now()
        ident = db.execute(
            "INSERT INTO personal_memories(body,created_at) VALUES (?,?)", (body, created)
        ).lastrowid
        if source_task_id is not None:
            db.execute(
                "INSERT INTO personal_memory_sources(memory_id,source_task_id) VALUES (?,?)",
                (ident, source_task_id),
            )
        if kind != "note" or valid_until is not None:
            life._snapshot(
                db,
                {
                    "id": ident,
                    "revision": 1,
                    "body": body,
                    "kind": kind,
                    "valid_until": valid_until,
                    "archived": False,
                    "updated_at": created,
                },
            )
    db.execute(
        "INSERT INTO personal_memory_requests(request_hash,memory_id) VALUES (?,?)", (key, ident)
    )
    return {"id": ident, "created_at": created}


def forget(store: Store, *, memory_id: int, expected_revision: int | None = None) -> dict:
    from . import memory_lifecycle as life

    life._number(memory_id)
    with _private(store, write=True) as db:
        if expected_revision is not None:
            life._head(db, memory_id, life._number(expected_revision))
        if not _exists(db, "personal_memories"):
            return {"id": memory_id, "deleted": False}
        if _exists(db, "personal_memory_uses"):
            life._track(db)
        db.execute("PRAGMA secure_delete=ON")
        deleted = db.execute("DELETE FROM personal_memories WHERE id=?", (memory_id,)).rowcount
        return {"id": memory_id, "deleted": bool(deleted)}


# Recognize only explicit requests. Unsupported dates, repeated reminders and
# past times fall through to a question with the original wording intact.
_BRIEF = re.compile(
    r"(?:(?:我?今天|今日)我?(?:(?:有(?:什么|哪些)|的|要做哪些)?"
    r"(?:安排|日程|计划|待办(?:事项)?|任务)|要做什么)|(?:查看)?(?:今日|今天|每日)简报|"
    r"(?:show(?: me)? |what(?:'s| is| are) (?:on )?)?(?:my )?"
    r"(?:today['’]s |daily )?(?:agenda|schedule|tasks|brief|to-?dos?)(?: for today| today)?|"
    r"what (?:do i have|should i do) today)[?？。.!！]?",
    re.IGNORECASE,
)
_MEMORY_PREFIX = re.compile(r"^(?:记住|remember(?:\s+that)?\b)[\s:：,，]*", re.IGNORECASE)
_TODO_PREFIX = re.compile(
    r"^(?:(?:添加|新建|新增|创建)(?:一[个条项])?(?:待办(?:事项)?|任务)|待办(?=[\s:：])|"
    r"(?:add|create)\s+(?:(?:a|new|a new)\s+)?(?:to-?do|task)\b|to-?do(?=[\s:]))[\s:：,，]*",
    re.IGNORECASE,
)

_DIGIT = "零一二三四五六七八九"
_NUMBER = r"(?:[0-9]{1,6}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九])"
_ZH = re.compile(
    rf"(?P<count>{_NUMBER}|半)\s*(?:个\s*)?(?P<unit>分钟|小时|天|秒)\s*(?:之|以)?后|"
    r"(?:在\s*)?(?:(?P<day>今天|明天|后天|\d{4}-\d{2}-\d{2})\s*)?"
    r"(?:(?P<period>凌晨|早上|早晨|上午|中午|下午|傍晚|晚上)\s*)?"
    rf"(?P<hour>{_NUMBER})\s*(?:[:：]\s*(?P<colon>\d{{2}})|"
    rf"[点时](?:\s*(?:钟|(?P<minute>半|{_NUMBER}\s*分|[0-9]{{2}})))?)"
)
_EN = (
    r"in\s+(?P<count>[0-9]{1,6}|half an|an?|one)\s*(?P<unit>hours?|hrs?|minutes?|mins?|days?|seconds?)|"
    r"(?:(?P<day>today|tomorrow|(?:on )?\d{4}-\d{2}-\d{2})\s+)?(?:at\s+)?"
    r"(?P<hour>\d{1,2})(?:\s*:\s*(?P<minute>\d{2}))?(?:\s*(?P<period>am|pm))?"
    r"(?:\s+(?P<after>today|tomorrow))?"
)
_EN_SUFFIX = re.compile(r"\s+(?:" + _EN + r")$", re.IGNORECASE)
_UNITS = {
    "分钟": 60,
    "小时": 3600,
    "天": 86400,
    "秒": 1,
    "minute": 60,
    "min": 60,
    "hour": 3600,
    "hr": 3600,
    "day": 86400,
    "second": 1,
}


def _number(value):
    if value.isdecimal():
        return int(value)
    if value in ("a", "an", "one"):
        return 1
    if value in ("半", "half an"):
        return 0.5
    value = value.replace("两", "二")
    if "十" in value:
        tens, ones = value.split("十")
        return 10 * _DIGIT.index(tens or "一") + _DIGIT.index(ones or "零")
    return _DIGIT.index(value)


def _due(match, now):
    if match["count"]:
        count = _number(match["count"].lower())
        seconds = _UNITS[match["unit"].lower().removesuffix("s")]
        return now + timedelta(seconds=count * seconds)
    parts = match.groupdict()
    if parts.get("after") and match["day"]:
        raise ValueError
    day = (match["day"] or parts.get("after") or "today").lower().removeprefix("on ")
    if "-" in day:
        date = datetime.strptime(day, "%Y-%m-%d").date()
    else:
        date = now.date() + timedelta(days={"明天": 1, "tomorrow": 1, "后天": 2}.get(day, 0))
    hour = _number(match["hour"])
    minute = match["minute"] or parts.get("colon") or "0"
    minute = 30 if minute == "半" else _number(minute.removesuffix("分").strip())
    period = (match["period"] or "").lower()
    if period in ("am", "pm", "下午", "晚上", "傍晚", "中午"):
        if (
            not 1 <= hour <= 12
            or (period in ("下午", "晚上", "傍晚") and hour == 12)
            or (period == "中午" and hour not in (1, 12))
        ):
            raise ValueError
        hour = hour % 12 + (0 if period == "am" else 12)
    elif (period and hour >= 12) or ("after" in parts and not period and not match["minute"]):
        raise ValueError
    return now.replace(
        year=date.year,
        month=date.month,
        day=date.day,
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )


_QUOTES = {"「": "」", "『": "』", "“": "”", "‘": "’", '"': '"', "'": "'"}


def _unwrap_example(text):
    """Accept a copied prompt, but only remove a balanced outer pair."""
    value = re.sub(r"^(?:试(?:一)?试\s*|try\s+)[：:]?\s*", "", text, flags=re.IGNORECASE)
    if len(value) >= 2 and _QUOTES.get(value[0]) == value[-1]:
        return value[1:-1].strip()
    return text


def _reminder(command, now):
    zh = re.split(r"提醒\s*我", command, maxsplit=2)
    if len(zh) == 2:
        before, after = (x.strip().strip("，,").strip() for x in zh)
        when = _ZH.fullmatch(before) if before else _ZH.match(after)
        if not when:
            return None
        body = after if before else after[when.end() :].lstrip().lstrip("，,").lstrip()
        if re.match(
            r"(?:[点时:：多后\d]|到\d|每[天周月]|下[周月]|[今明后]天|上午|下午|晚上)", body
        ):
            return None
    elif re.search(r"\bremind\s+me\b", command, re.IGNORECASE):
        before, after = (
            x.strip().strip(",").strip()
            for x in re.split(r"\bremind\s+me\b", command, maxsplit=1, flags=re.IGNORECASE)
        )
        if before:
            when = re.fullmatch(_EN, before, re.IGNORECASE)
            body = re.sub(r"^to\s+", "", after, flags=re.IGNORECASE)
        elif re.match(r"^to\s+", after, re.IGNORECASE):
            when = _EN_SUFFIX.search(after.rstrip(".!"))
            body = after[3 : when.start()].strip() if when else ""
        else:
            marker = re.fullmatch(r"(.+?)\s+to\s+(.+)", after, re.IGNORECASE)
            if not marker:
                return None
            when = re.fullmatch(_EN, marker[1], re.IGNORECASE)
            body = marker[2]
        if not when or re.search(
            r"\b(?:every|tomorrow|today|remind\s+me|next|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b",
            body,
            re.IGNORECASE,
        ):
            return None
    else:
        return None
    if not body or len(body) > 240:
        return None
    due = _due(when, now)
    if due > now:
        return body, due, when["count"] is None
    return None


def parse(*, text: str, now: str, include_local: bool = False) -> dict:
    """Propose one action using the supplied clock and its fixed UTC offset."""
    text = _checked(text, "text", 2000)
    if (
        not isinstance(now, str)
        or len(now) > 50
        or not re.search(r"(?:Z|[+-][0-9]{2}:?[0-5][0-9])$", now)
    ):
        raise ValueError("Expected an ISO time with UTC offset")
    try:
        local = datetime.fromisoformat(now)
    except ValueError:
        raise ValueError("Expected an ISO time with UTC offset") from None
    if local.tzinfo is None:
        raise ValueError("Expected an ISO time with UTC offset")

    def suggestion(kind, body, due=None):
        return {"kind": kind, "text": body, "due_at": due}

    command = re.sub(
        r"^(?:请(?:帮我)?|帮我|please\s+)\s*", "", _unwrap_example(text), flags=re.IGNORECASE
    )
    if _BRIEF.fullmatch(command):
        return suggestion("brief", text)
    if not command.endswith(("?", "？")):
        explicit_title = None
        for pattern, kind, limit in ((_MEMORY_PREFIX, "memory", 500), (_TODO_PREFIX, "todo", 240)):
            match = pattern.match(command)
            if match:
                body = command[match.end() :].strip()
                if kind == "todo" and body and len(body) <= limit:
                    explicit_title = body
                    command = _unwrap_example(body)
                    break
                if (
                    body
                    and len(body) <= limit
                    and not re.match(r"^(?:to\s+|提醒我|了吗)", body, re.IGNORECASE)
                ):
                    return suggestion(kind, body)
                return suggestion("ask", text)
        try:
            task = _reminder(command, local)
            if task:
                title, due, wall_clock = task
                result = suggestion(
                    "todo", title, due.astimezone(UTC).isoformat(timespec="milliseconds")
                )
                if include_local and wall_clock:
                    # The device knows the offset on the target date, including
                    # DST changes. Relative durations must keep their exact instant.
                    result["local_due"] = due.replace(tzinfo=None).isoformat(timespec="minutes")
                return result
        except (ValueError, OverflowError):
            pass
        if explicit_title and not re.match(
            r"^(?:to\s+|提醒我|了吗)", explicit_title, re.IGNORECASE
        ):
            return suggestion("todo", explicit_title)
    return suggestion("ask", text)
