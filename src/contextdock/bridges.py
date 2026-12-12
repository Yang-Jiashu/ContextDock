"""Turn user-selected text into a proposed one-time plan. Never follow references."""

import json
import re
import unicodedata
from datetime import datetime

from .personal import _checked

MAX_BYTES = 120 * 1024
KINDS = ("auto", "markdown", "ical", "longhorizon", "workplace", "docthinker")
_BAD_KIND = "Choose a supported import format."
_BAD_INPUT = "Use UTF-8 text up to 120 KiB."
_BAD_FORMAT = "Check the import format and content."
_SECRET = "Remove credentials before importing."
_EMPTY = "No open items found."
_INVALID = "Skipped invalid or oversized items."
_DUPLICATE = "Skipped duplicate items."
_FULL = "Showing the first 12 items."
_SKIP_EVENT = "Skipped recurring or cancelled events."
_UNDATED = "Set dates and local times manually."
_CONTROLS = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)


def _screen(text):
    if _CONTROLS.search(text):
        raise ValueError(_BAD_FORMAT)
    try:
        _checked(text, "import", MAX_BYTES)
    except ValueError:
        raise ValueError(_SECRET) from None


def _title(value, limit):
    if not isinstance(value, str) or not value.strip():
        return None
    _screen(value)
    title = " ".join(value.split())
    # Match the browser's maxlength, including supplementary-plane characters.
    return title if len(title.encode("utf-16-le")) <= 2 * limit else None


class _Preview:
    def __init__(self):
        self.steps = []
        self.seen = set()
        self.warnings = []

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def add(self, value, due=None):
        title = _title(value, 240)
        if not title:
            self.warn(_INVALID)
            return
        key = (unicodedata.normalize("NFC", title.casefold()), due)
        if key in self.seen:
            self.warn(_DUPLICATE)
        elif len(self.steps) == 12:
            self.warn(_FULL)
        else:
            self.seen.add(key)
            self.steps.append({"title": title, "due_at": due})


_BULLET = re.compile(r"^(?:[-*+]|[0-9]{1,9}[.)])[ \t]+(.+)$")
_BOX = re.compile(r"^\[([ xX])\](?:[ \t]+(.*))?$")


def _markdown(text, preview):
    title = "Markdown"
    fence = None
    has_boxes = False
    plain = []
    for line in text.split("\n"):
        line = line.strip()
        if fence:
            if line.startswith(fence) and not line.rstrip(fence[0]):
                fence = None
            continue
        if start := re.match(r"`{3,}|~{3,}", line):
            fence = start.group()
            continue
        if line.startswith("# ") and title == "Markdown":
            title = _title(line[2:], 80) or title
        if not (item := _BULLET.fullmatch(line)):
            continue
        body = item[1]
        if box := _BOX.fullmatch(body):
            has_boxes = True
            if box[1] == " ":
                preview.add(box[2])
        else:
            plain.append(body)
    # Once any checkbox is present, ordinary bullets are supporting notes.
    if not has_boxes:
        for body in plain:
            preview.add(body)
    return title


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError(_BAD_FORMAT)
    return values


def _reject_constant(_):
    raise ValueError(_BAD_FORMAT)


def _project(text, kind, preview):
    try:
        data = json.loads(text, object_pairs_hook=_unique, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ValueError(_BAD_FORMAT) from None
    if not isinstance(data, dict) or not data:
        raise ValueError(_BAD_FORMAT)

    metadata = data.get("metadata")
    actions = metadata.get("action_items") if isinstance(metadata, dict) else None
    sources = {
        "longhorizon": data.get("nodes") if isinstance(data.get("goal"), str) else None,
        "workplace": data.get("recommended_questions"),
        "docthinker": actions if actions is not None else data.get("action_items"),
    }
    if kind == "auto":
        matches = [key for key, items in sources.items() if isinstance(items, list)]
        if len(matches) != 1:
            raise ValueError(_BAD_FORMAT)
        kind = matches[0]
    items = sources[kind]
    if not isinstance(items, list) or len(items) > 4096:
        raise ValueError(_BAD_FORMAT)
    if kind == "longhorizon":
        # Read task definitions only. Metadata, commands and artifacts are inert.
        for node in items:
            if not isinstance(node, dict):
                preview.warn(_INVALID)
            elif (
                node.get("kind") == "subtask"
                and node.get("schedulable", True) is True
                and node.get("state", "pending") in ("pending", "ready", "waiting")
            ):
                preview.add(node.get("title"))
        return _title(data["goal"], 80) or "LongHorizonOS"

    for item in items:
        preview.add(item)
    return "WorkplaceThinker" if kind == "workplace" else "DocThinker"


def _event_time(header, value):
    """Return a UTC instant or a visible wall-clock label. Never load a supplied TZID."""
    params = {}
    for pair in header.split(";")[1:]:
        key, _, arg = pair.partition("=")
        key = key.upper()
        if key not in ("VALUE", "TZID") or key in params or not arg:
            raise ValueError
        if '"' in arg:
            if len(arg) < 3 or not (arg.startswith('"') and arg.endswith('"')):
                raise ValueError
            arg = arg[1:-1]
        params[key] = arg
    zone = params.get("TZID")
    if zone and not re.fullmatch(r"[A-Za-z0-9_+-]{1,48}(?:/[A-Za-z0-9_+-]{1,48}){0,3}", zone):
        raise ValueError
    if params.get("VALUE", "DATE-TIME").upper() == "DATE":
        if zone or not re.fullmatch("[0-9]{8}", value):
            raise ValueError
        return None, datetime.fromisoformat(value).date().isoformat()
    if (
        params.get("VALUE", "DATE-TIME").upper() != "DATE-TIME"
        or not re.fullmatch("[0-9]{8}T[0-9]{6}Z?", value)
        or (zone and value.endswith("Z"))
    ):
        raise ValueError
    when = datetime.fromisoformat(value.removesuffix("Z"))
    if value.endswith("Z") or zone in ("UTC", "Etc/UTC", "GMT"):
        return when.isoformat(timespec="milliseconds") + "Z", ""
    label = when.isoformat(" ", timespec="seconds" if when.second else "minutes")
    return None, label + (" " + zone if zone else "")


def _event(fields, preview):
    if (
        fields.keys() & {"RRULE", "RDATE", "EXRULE", "EXDATE", "RECURRENCE-ID"}
        or fields.get("STATUS", ("", ""))[1].strip().upper() == "CANCELLED"
    ):
        preview.warn(_SKIP_EVENT)
        return
    try:
        head, summary = fields["SUMMARY"]
        if not re.fullmatch(
            r"SUMMARY(?:;(?:LANGUAGE=[a-z0-9-]+|VALUE=TEXT))*", head, re.IGNORECASE
        ):
            raise ValueError
        summary = re.sub(r"\\([nN,;\\])", lambda m: " " if m[1] in "nN" else m[1], summary)
        if not summary.strip():
            raise ValueError
        due, label = _event_time(*fields["DTSTART"])
    except (KeyError, ValueError):
        preview.warn(_INVALID)
        return
    if label:
        preview.warn(_UNDATED)
        summary += f" [{label}]"
    preview.add(summary, due)


def _ical(text, preview):
    # Only direct VEVENT properties count. Ignore nested alarms, attachments and links.
    stack = []
    fields = {}
    for line in re.sub(r"\n[ \t]", "", text).split("\n"):
        if not line:
            continue
        header, sep, value = line.partition(":")
        if not sep or not header:
            raise ValueError(_BAD_FORMAT)
        key = header.partition(";")[0].upper()
        if key == "BEGIN":
            component = value.upper()
            if len(stack) >= 8 or not re.fullmatch("[A-Z0-9-]+", component):
                raise ValueError(_BAD_FORMAT)
            if component == "VEVENT":
                if stack and stack != ["VCALENDAR"]:
                    raise ValueError(_BAD_FORMAT)
                fields = {}
            stack.append(component)
        elif key == "END":
            if not stack or stack.pop() != value.upper():
                raise ValueError(_BAD_FORMAT)
            if value.upper() == "VEVENT":
                _event(fields, preview)
        elif not stack:
            raise ValueError(_BAD_FORMAT)
        elif stack == ["VCALENDAR"] and key == "METHOD" and value.upper() == "CANCEL":
            raise ValueError(_EMPTY)
        elif stack[-1] == "VEVENT" and key in (
            "SUMMARY",
            "DTSTART",
            "STATUS",
            "RRULE",
            "RDATE",
            "EXRULE",
            "EXDATE",
            "RECURRENCE-ID",
        ):
            if key in fields and key in ("SUMMARY", "DTSTART", "STATUS"):
                raise ValueError(_BAD_FORMAT)
            fields[key] = header, value
    if stack:
        raise ValueError(_BAD_FORMAT)
    return "iCalendar"


def parse_import(*, text: str, kind: str) -> dict:
    """Parse local UTF-8 text, returning editable titles and optional UTC reminders."""
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError(_BAD_KIND)
    if (
        not isinstance(text, str)
        or len(text) > MAX_BYTES
        or len(text.encode("utf-8", "surrogatepass")) > MAX_BYTES
    ):
        raise ValueError(_BAD_INPUT)
    text = text.removeprefix("\ufeff").strip()
    if not text:
        raise ValueError(_EMPTY)
    _screen(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if kind == "auto":
        if text[:15].upper().startswith(("BEGIN:VCALENDAR", "BEGIN:VEVENT")):
            kind = "ical"
        elif not text.startswith(("{", "[")):
            kind = "markdown"
    preview = _Preview()
    if kind == "markdown":
        title = _markdown(text, preview)
    elif kind == "ical":
        title = _ical(text, preview)
    else:
        title = _project(text, kind, preview)
    if not preview.steps:
        raise ValueError(_EMPTY)
    return {"title": title, "steps": preview.steps, "warnings": preview.warnings}
