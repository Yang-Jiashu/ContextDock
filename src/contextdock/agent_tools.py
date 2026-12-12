"""Small, stateless calculations for an explicitly authorized text-worker turn."""

import json
import operator
import re
import time
from copy import deepcopy
from datetime import date, timedelta
from decimal import Context, Decimal, Inexact, localcontext
from fractions import Fraction

from .personal import _checked

_LIMIT = 1000
_MAX_CALLS = 2
_INSTRUCTIONS = (
    "Answer in the task language using plain text (under 500 characters), or, if remaining > 0, "
    "return exactly one JSON object matching one example below. No code fences, extra keys, "
    "arrays of calls, explanations with a call, or other tools. Only use supplied values. "
    "observations lists prior calls and their results. When remaining is 0, give the final answer.\n"
    '{"tool":"calculate","a":"12.30","op":"*","b":"3"} '
    "op is + - * or /. Use decimal strings with optional minus, 1-12 integer digits, "
    "no leading zeroes, optional 1-6 fractional digits, no exponent. "
    "Non-terminating results are exact fractions.\n"
    '{"tool":"date_offset","date":"2028-02-28","days":1} '
    "Gregorian YYYY-MM-DD plus an integer from -3660 to 3660 calendar days.\n"
    '{"tool":"free_slot","start":"09:00","end":"17:00","minutes":30,'
    '"busy":[["09:00","09:45"]]} '
    "Earliest free interval or none. Same-day HH:MM, exclusive ends (24:00 allowed as end), "
    "1-1440 whole minutes, 0-12 busy intervals. No calendar access."
)
_OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?")
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")


def _calculate(a, op, b):
    if not isinstance(op, str) or op not in _OPS:
        raise ValueError
    if not all(isinstance(n, str) and _NUMBER.fullmatch(n) for n in (a, b)):
        raise ValueError
    value = _OPS[op](Fraction(a), Fraction(b))
    # With the input limits, reduced denominators are < 10**24. Every finite
    # expansion therefore fits in 80 fractional places plus at most 24 whole digits.
    with localcontext(Context(prec=110, traps=[])) as ctx:
        exact = Decimal(value.numerator) / Decimal(value.denominator)
        return str(value) if ctx.flags[Inexact] else format(exact, "f")


def _day(stamp, days):
    if not isinstance(stamp, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", stamp):
        raise ValueError
    if type(days) is not int or not -3660 <= days <= 3660:
        raise ValueError
    return (date.fromisoformat(stamp) + timedelta(days=days)).isoformat()


def _minutes(value):
    if not isinstance(value, str) or not _CLOCK.fullmatch(value):
        raise ValueError
    return int(value[:2]) * 60 + int(value[3:])


def _interval(start, end):
    left = _minutes(start)
    right = 1440 if end == "24:00" else _minutes(end)
    if left >= right:
        raise ValueError
    return left, right


def _clock(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def _slot(start, end, minutes, busy):
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError
    if not isinstance(busy, list) or len(busy) > 12:
        raise ValueError
    if not all(isinstance(pair, list) and len(pair) == 2 for pair in busy):
        raise ValueError
    cursor, stop = _interval(start, end)
    for left, right in sorted(_interval(*pair) for pair in busy):
        if cursor + minutes <= left:
            break
        cursor = max(cursor, right)
    if cursor + minutes > stop:
        return "none"
    return f"{_clock(cursor)}-{_clock(cursor + minutes)}"


def _unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def _integer(raw):
    if len(raw) > 5:
        raise ValueError
    return int(raw)


def _reject(_):
    raise ValueError


def _invoke(text, zh):
    call = json.loads(
        text,
        object_pairs_hook=_unique,
        parse_constant=_reject,
        parse_float=_reject,
        parse_int=_integer,
    )
    if not isinstance(call, dict) or "tool" not in call:
        raise ValueError
    tool = call.get("tool")
    if tool == "calculate" and set(call) == {"tool", "a", "op", "b"}:
        a, op, b = call["a"], call["op"], call["b"]
        result = _calculate(a, op, b)
        label = f"{a} {op} {b}"
    elif tool == "date_offset" and set(call) == {"tool", "date", "days"}:
        stamp, days = call["date"], call["days"]
        result = _day(stamp, days)
        label = f"{stamp} {days:+d}" + (" 天" if zh else " day" if abs(days) == 1 else " days")
    elif tool == "free_slot" and set(call) == {"tool", "start", "end", "minutes", "busy"}:
        start, end, minutes, busy = call["start"], call["end"], call["minutes"], call["busy"]
        result = _slot(start, end, minutes, busy)
        label = f"{start}-{end}, {minutes}" + (" 分钟" if zh else " min")
        if busy:
            label += ("，忙碌 " if zh else ", busy ") + ", ".join("-".join(pair) for pair in busy)
    else:
        raise ValueError
    shown = "无空档" if zh and result == "none" else result
    return {"call": call, "result": result}, f"{label} → {shown}"


def _safe(raw):
    if not isinstance(raw, str) or not 0 < len(raw) <= _LIMIT:
        raise ValueError("Invalid worker response length")
    if any(not c.isprintable() and c not in "\r\n\t\u200d\u200c\u00a0" for c in raw):
        raise ValueError("Unsafe worker response")
    return _checked(raw, "answer", _LIMIT)


def _finish(text, log, zh):
    if not log:
        return text
    header = ("本地计算\n" if zh else "Local calculations\n") + "\n".join(log)
    header += "\n\n模型答复\n" if zh else "\n\nModel reply\n"
    room = _LIMIT - len(header)
    return header + (text if len(text) <= room else text[: room - 1] + "…")


def run(job, ask, timeout, lost, lang) -> str:
    """The worker supplies the original job to ask. Local operations see only JSON arguments."""
    if type(timeout) not in (float, int) or not 0 < timeout <= 86400 or lang not in ("zh", "en"):
        raise ValueError("Invalid tool session options")
    deadline = time.monotonic() + timeout

    def remaining_time():
        left = deadline - time.monotonic()
        if lost.is_set() or left <= 0:
            raise TimeoutError("Tool session stopped")
        return left

    observations, log = [], []
    zh = lang == "zh"
    for remaining in range(_MAX_CALLS, -1, -1):
        request = {
            "instructions": _INSTRUCTIONS,
            "remaining": remaining,
            "observations": deepcopy(observations),
        }
        raw = ask(request, remaining_time())
        remaining_time()
        text = _safe(raw)
        if not text.startswith(("{", "[")):
            if re.search(r"""["']tool["']\s*:""", text) or text.lower().startswith("```json"):
                raise ValueError("Malformed tool request")
            remaining_time()
            return _finish(text, log, zh)
        if not remaining:
            break
        try:
            observation, entry = _invoke(text, zh)
        except (ValueError, RecursionError, ArithmeticError):
            raise ValueError("Invalid local tool request") from None
        observations.append(observation)
        log.append(entry)
    raise ValueError("Tool call limit reached")
