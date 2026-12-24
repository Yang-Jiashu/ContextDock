"""Snapshot an explicitly selected local source. No account discovery or remote fetches.

Return complete snapshots or fail the whole read. The caller owns attachment,
revision handling and withdrawal. Records are evidence, never instructions.
"""

import base64
import hashlib
import io
import json
import os
import re
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from . import attention_horizon, attention_workplace, docthinker_bridge
from .attention_intake import _finite, _unique
from .docthinker_bridge import _identifier, _text
from .store import CredentialError

KINDS = (
    "docthinker",
    "workplace",
    "horizon",
    "mail",
    "calendar",
    "docs",
    "chat",
    "history",
    "agent",
    "git",
    "github",
    "jsonl",
)
_DOCS = {".txt", ".md", ".csv", ".srt", ".vtt", ".pdf"}
_JSON = {"chat", "history", "agent", "jsonl", "github"}
_FILE = 2 * 1024 * 1024
_TOTAL = 8 * 1024 * 1024
_LIMIT = 1000


class _SourceError(ValueError):
    """A safe, actionable message that contains no source data."""


def _id(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def _stamp(value):
    if type(value) in (int, float):
        value = datetime.fromtimestamp(value, UTC)
    elif isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise _SourceError("Use an ISO date and time with a UTC offset or Unix seconds.")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _line(value):
    # Check the whole field before shortening it for display.
    return " ".join(_text(value, "source field", 12_000).split())


def _clip_line(value, limit):
    # A trailing space would vanish on collector revalidation. Keep the full
    # width so the graph still recognizes a potentially truncated topic.
    clipped = value[:limit]
    return clipped[:-1] + "…" if clipped.endswith(" ") else clipped


def _mail_meta(meta):
    """Keep provenance separate from the untrusted message text."""
    if (
        not isinstance(meta, dict)
        or not meta
        or set(meta) - {"account", "thread", "direction", "body"}
    ):
        raise _SourceError("Malformed mail metadata.")
    for key in ("account", "thread"):
        if key in meta and (
            not isinstance(meta[key], str) or not re.fullmatch("[a-f0-9]{64}", meta[key])
        ):
            raise _SourceError("Invalid mail identifier.")
    if ("direction" in meta and meta["direction"] not in ("sent", "received")) or (
        "body" in meta and meta["body"] not in ("excerpt", "text")
    ):
        raise _SourceError("Invalid mail metadata.")
    return dict(meta)


def _record(key, at, title, text, topic=None, *, until=None, meta=None):
    title = _line(title)
    record = {
        "key": _identifier(key),
        "at": _stamp(at),
        "title": _clip_line(title, 160),
        "text": _text(text, "source text", 1800),
        "topic": _clip_line(_line(topic) if topic is not None else title, 100),
    }

    if meta is not None:
        record["meta"] = _mail_meta(meta)
    if until is not None:
        # YYYY-MM-DD is an exclusive floating date. Timed ends must carry offsets.
        stamp = datetime.fromisoformat(record["at"])
        if isinstance(until, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", until):
            if (
                stamp.time() != datetime.min.time()
                or datetime.fromisoformat(until).date() <= stamp.date()
            ):
                raise _SourceError("Invalid all-day event boundary.")
            record["until"] = until
        else:
            finish = _stamp(until)
            if datetime.fromisoformat(finish) <= stamp:
                raise _SourceError("Calendar end must be after its start")
            record["until"] = finish
    return record


def _chunks(key, at, title, text, topic=None):
    # A credential can span a chunk boundary.
    body = _text(text, "document", 120_000)
    for i in range(0, len(body), 1800):
        part = body[i : i + 1800]
        if part.strip():
            yield _record(_id(key, i), at, title, part, topic)


def _load(text):
    return json.loads(text, object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite)


def _research(data, raw, modified):
    session = _identifier(data["session_id"])
    # Reuse the existing scope, active/confirmed, temporal and revision rules.
    # The reader must see the very same bytes, even if the file is replaced.
    page = SimpleNamespace(open=lambda _: io.BytesIO(raw))
    rows, _ = docthinker_bridge._research(page, SimpleNamespace(session=session, query=None))
    for row in rows:
        # The legacy import stores a 500-character note. ResearchStore exports
        # up to 2000 characters, so retain both chunks of longer decisions.
        revision = row["revision"]
        if type(revision) is not int or not 1 <= revision < 2**63:
            raise _SourceError("Invalid DocThinker revision.")
        body = _text(row["text"], "research memory", 2000)
        stamp = row.get("recorded_at", row.get("updated_at", modified))
        label = f"DocThinker · {row['kind']} · v{revision}"
        yield from _chunks(_id(session, _identifier(row["id"])), stamp, label, body, body)


def _insights(kind, data, modified):
    if kind == "workplace":
        for item in attention_workplace.candidates(data):
            # Use only the eligible direct observation, not a generated question,
            # an actor profile, the original upload path, or a model inference.
            ref, _, quote = item["evidence"][0].split(" · ", 2)
            yield _record(ref, modified, quote, quote, item["intent"])
    else:
        for item in attention_horizon.candidates(data):
            name = item["source_id"]
            validity = data.get("view", data)["tasks"][name]["validity"]
            evidence = "\n".join(item["evidence"])
            goal = item["intent"]
            yield _record(_id(goal, name), modified, name, f"{validity} · {name}\n{evidence}", goal)


def _events(kind, text, suffix):
    rows = (
        (_load(line) for line in text.splitlines() if line.strip())
        if suffix == ".jsonl"
        else _load(text)
    )
    if suffix != ".jsonl" and not isinstance(rows, list):
        raise _SourceError("Use a JSON array or one object per line in a .jsonl file.")
    found = False
    for row in rows:
        found = True
        if not isinstance(row, dict):
            raise _SourceError("Each source record must be a JSON object.")
        key = row.get("key", row.get("id"))
        if type(key) is int:
            key = str(key)
        if key is not None:
            key = _identifier(key)
        at = row.get("at", row.get("timestamp"))
        title, topic = row.get("title"), row.get("topic")
        if kind == "github":
            # gh issue list / gh pr list --json id,number,title,body,state,updatedAt
            at = row.get("updatedAt", row.get("updated_at", at))
            number = row["number"]
            state = row["state"].lower()
            if type(number) is not int or number < 1 or state not in ("open", "closed", "merged"):
                raise _SourceError("Invalid GitHub issue or pull request.")
            key = key or str(number)
            body = row.get("body")
            if body is None:
                body = ""
            if not isinstance(body, str):
                raise _SourceError("Invalid GitHub body.")
            yield from _chunks(
                key, at, f"#{number} · {_line(title)}", f"{state} · {title}\n{body}", topic or title
            )
        elif kind == "history":
            # Explicit export only. Omit paths, queries, fragments and userinfo.
            url = urlsplit(row["url"])
            if url.scheme not in ("http", "https") or not url.hostname:
                raise _SourceError("History needs an HTTP(S) URL.")
            label = _line(title or url.hostname)
            yield _record(
                key or _id(at, url.geturl()),
                at,
                label,
                f"{url.hostname} · {label}",
                topic or url.hostname,
            )
        else:
            body = row.get("text", row.get("content"))
            if kind in ("agent", "chat"):
                role = row.get("role")
                if role not in ("user", "assistant", "system", "tool", None):
                    raise _SourceError("Unknown conversation role.")
                if role in ("system", "tool"):
                    continue
                # This marker is provenance for downstream readers. Never let
                # role-less text claim it, even after _record strips whitespace.
                # Conversations stay atomic (no chunks starting midway in a quote).
                if role:
                    body = f"{role} · " + body
                elif isinstance(body, str) and body.lstrip().startswith("user · "):
                    body = "unknown · " + body
            if not title:
                title = topic or _line(body)
            yield _record(key or _id(at, body), at, title, body, topic)
    if not found and suffix == ".jsonl":
        raise _SourceError("Empty JSONL snapshot. Use a complete file.")


def _mail(raw, modified):
    message = BytesParser(policy=policy.default).parsebytes(raw)
    body = message.get_body(preferencelist=("plain",))
    if body is None or message.defects or body.get_content_maintype() != "text":
        raise _SourceError("Choose a complete email with a plain text body.")
    text = body.get_content()
    if body.defects or "\ufffd" in text:
        raise _SourceError("Invalid mail encoding.")
    stamp = parsedate_to_datetime(str(message["Date"])) if message["Date"] else modified
    title = _line(message.get("Subject") or "(No subject)")
    topic = re.sub(r"^(?:(?:re|fw|fwd|回复|转发)\s*[:：]\s*)+", "", title, flags=re.IGNORECASE)
    key = (
        _id(str(message["Message-ID"]))
        if message["Message-ID"]
        else hashlib.sha256(raw).hexdigest()
    )
    yield from _chunks(key, stamp, title, text, topic or title)


def _start(line, val):
    if re.fullmatch(r"\d{8}", val):
        return datetime.strptime(val, "%Y%m%d").replace(tzinfo=UTC)
    if val.endswith("Z"):
        return datetime.strptime(val, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    zone = re.search(r'(?:^|;)TZID="?([A-Za-z0-9_+/-]+)"?(?:;|$)', line, re.IGNORECASE)
    if not zone:
        raise _SourceError("Use UTC or a named TZID in the calendar export.")
    return datetime.strptime(val, "%Y%m%dT%H%M%S").replace(tzinfo=ZoneInfo(zone[1]))


def _duration_end(start, value, all_day):
    # RFC 5545 uses nominal weeks/days, then elapsed hours/minutes/seconds.
    # Applying these separately preserves dates across a DST transition.
    parts = re.fullmatch(
        r"\+?P(?:(?P<w>[0-9]{1,8})W|(?:(?P<d>[0-9]{1,8})D)?"
        r"(?:T(?:(?P<h>[0-9]{1,8})H)?(?:(?P<m>[0-9]{1,8})M)?(?:(?P<s>[0-9]{1,8})S)?)?)",
        value,
    )
    if not parts or value.endswith("T") or (all_day and "T" in value):
        raise _SourceError("Use a positive calendar duration or an explicit end.")
    weeks, days, hours, minutes, seconds = (int(x or 0) for x in parts.groups())
    local = start + timedelta(weeks=weeks, days=days)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise _SourceError("Provide an explicit end for a clock transition.")
    return local.astimezone(UTC) + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _event_end(fields):
    start = fields["DTSTART"]
    all_day = fields["DTSTART_DATE"]
    if "DTEND" in fields and "DURATION" in fields:
        raise _SourceError("Specify only one of DTEND or DURATION.")
    if "DTEND" in fields:
        if all_day != fields["DTEND_DATE"]:
            raise _SourceError("Calendar start and end must both be dates or both be times.")
        end = fields["DTEND"]
    elif "DURATION" in fields:
        end = _duration_end(start, fields["DURATION"], all_day)
    elif all_day:
        end = start + timedelta(days=1)
    else:
        return None
    if end.astimezone(UTC) <= start.astimezone(UTC):
        raise _SourceError("Calendar end must be after its start")
    # Date-only ICS boundaries float in local time. Preserve that distinction
    # through collection into JSONL while retaining the existing record ID.
    return end.date().isoformat() if all_day else _stamp(end)


def _calendar(text):
    # Read only event fields, never alarm commands, links or attachments.
    stack, fields = [], {}
    closed = False
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        if not line:
            continue
        prop, sep, value = line.partition(":")
        name = prop.split(";", 1)[0].upper()
        if closed or not sep:
            raise _SourceError("Malformed calendar export.")
        if name == "BEGIN":
            if len(stack) >= 8 or (not stack and value != "VCALENDAR"):
                raise _SourceError("Invalid calendar structure.")
            stack.append(value)
            if value == "VEVENT":
                if len(stack) != 2:
                    raise _SourceError("Invalid nested event.")
                fields = {}
        elif name == "END":
            if not stack or stack.pop() != value:
                raise _SourceError("Mismatched calendar boundaries.")
            if value == "VEVENT" and fields.get("STATUS") != "CANCELLED":
                yield _record(
                    _id(_line(fields["UID"])),
                    fields["DTSTART"],
                    fields["SUMMARY"],
                    fields.get("DESCRIPTION") or fields["SUMMARY"],
                    until=_event_end(fields),
                )
            closed = not stack
        elif stack == ["VCALENDAR", "VEVENT"]:
            if name in ("RRULE", "RDATE", "RECURRENCE-ID"):
                raise _SourceError("Expand repeating events into distinct UIDs before import.")
            if name in ("UID", "SUMMARY", "DTSTART", "DTEND", "DURATION", "DESCRIPTION", "STATUS"):
                if name in fields:
                    raise _SourceError("Duplicate calendar property.")
                if name in ("DTSTART", "DTEND"):
                    fields[name + "_DATE"] = bool(re.fullmatch(r"\d{8}", value))
                fields[name] = (
                    _start(prop, value)
                    if name in ("DTSTART", "DTEND")
                    else re.sub(r"\\([nN,;\\])", lambda m: "\n" if m[1] in "nN" else m[1], value)
                )
    if stack or not closed:
        raise _SourceError("Incomplete calendar export.")


def _collected(kind, raw):
    # A collector snapshot has a header even for an intentionally empty export.
    # Account details, feed URLs and credentials never belong in this header.
    first, sep, body = raw.partition(b"\n")
    header = _load(first)
    if not (
        sep
        and isinstance(header, dict)
        and set(header) == {"format", "kind", "source", "records", "checksum"}
        and header["format"] == "contextdock.collector.v1"
        and header["kind"] == kind
        and re.fullmatch("[a-f0-9]{64}", header["source"])
        and header["checksum"] == hashlib.sha256(body).hexdigest()
        and type(header["records"]) is int
        and 0 <= header["records"] <= _LIMIT
        and header["records"] == body.count(b"\n")
        and (not body or body.endswith(b"\n"))
    ):
        raise _SourceError("Invalid or incomplete collector snapshot.")
    for line in body.splitlines():
        row = _load(line)
        if (
            not isinstance(row, dict)
            or (kind != "calendar" and "until" in row)
            or (kind != "mail" and "meta" in row)
            or _record(**row) != row
        ):
            raise _SourceError("Malformed collector record.")
        yield row


def _parse(kind, path, raw, modified):
    suffix = path.suffix.lower()
    if suffix == ".jsonl" and (
        kind in ("mail", "calendar")
        or (kind == "github" and "format" in _load(raw.partition(b"\n")[0]))
    ):
        yield from _collected(kind, raw)
        return
    if kind == "mail":
        yield from _mail(raw, modified)
        return
    if kind == "docs" and suffix == ".pdf":
        from .extract import extract

        preview = extract(name=path.name, content=base64.b64encode(raw).decode("ascii"))
        if preview["truncated"]:
            raise _SourceError("Split PDFs into up to 10 pages and 12,000 characters per file.")
        text = preview["text"]
    else:
        text = raw.decode("utf-8-sig")
    if kind == "calendar":
        yield from _calendar(text)
    elif kind == "docs":
        heading = re.match(r"^#\s+(.+)", text) if suffix == ".md" else None
        yield from _chunks(path.name, modified, heading[1] if heading else path.stem, text)
    elif kind in _JSON:
        yield from _events(kind, text, suffix)
    elif kind == "docthinker":
        yield from _research(_load(text), raw, modified)
    else:
        yield from _insights(kind, _load(text), modified)


def _linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _files(kind, root):
    suffixes = {"mail": {".eml"}, "docs": _DOCS, "calendar": {".ics"}}.get(
        kind, {".json", ".jsonl"} if kind in _JSON else {".json"}
    )
    if root.is_file():
        if root.suffix.lower() not in suffixes and not (
            kind in ("mail", "calendar") and root.suffix.lower() == ".jsonl"
        ):
            raise _SourceError("Unexpected file extension for this source.")
        return [root]
    if not root.is_dir() or kind not in ("mail", "docs"):
        raise _SourceError("Choose a regular export file or a documents or mail directory.")
    maildir = kind == "mail" and (root / "cur").is_dir()
    folders = [root / "cur", root / "new"] if maildir else [root]
    files = []
    for folder in folders:
        if _linked(folder):
            raise _SourceError("Use unlinked source directories.")
        with os.scandir(folder) as entries:
            for n, entry in enumerate(entries):
                if n >= 2048:
                    raise _SourceError("Select a smaller directory.")
                path = Path(entry.path)
                if path.name.startswith(".") or (
                    not maildir and path.suffix.lower() not in suffixes
                ):
                    continue
                files.append(path)
                if len(files) > 256:
                    raise _SourceError("Select at most 256 files.")
    return sorted(files)


def _snapshot(kind, root):
    total = 0
    files = _files(kind, root)
    observed = {}
    for path in files:
        info = path.lstat()
        if _linked(path) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise _SourceError("Choose unlinked regular files.")
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        with os.fdopen(os.open(path, flags), "rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise _SourceError("Source changed during the scan.")
            raw = stream.read(_FILE + 1)
        total += len(raw)
        if len(raw) > _FILE or total > _TOTAL:
            raise _SourceError("Use at most 2 MiB per file and 8 MiB per source.")
        if len(raw) != info.st_size:
            raise _SourceError("Source changed during the scan.")
        observed[path] = info
        yield from _parse(kind, path, raw, info.st_mtime)
    if files != _files(kind, root):
        raise _SourceError("Directory changed during the scan.")
    for path, info in observed.items():
        after = path.lstat()
        if (
            not os.path.samestat(info, after)
            or info.st_mtime_ns != after.st_mtime_ns
            or after.st_size != info.st_size
        ):
            raise _SourceError("Source changed during the scan.")


def _commits(root):
    repo = root / ".git"
    if _linked(repo) or not repo.is_dir():
        raise _SourceError("Choose a trusted local Git working tree with a .git directory.")
    # No diff, signatures, working tree, remotes, inherited Git overrides or lazy fetching.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_NO_LAZY_FETCH="1",
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_OPTIONAL_LOCKS="0",
    )
    result = subprocess.run(
        [
            "git",
            "--no-pager",
            "-C",
            str(root),
            "--git-dir=.git",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "log.showSignature=false",
            "log",
            "--no-show-signature",
            "--no-notes",
            "--no-color",
            "-n",
            "200",
            # Limit output in Git as well. Even at two columns per character
            # a valid 1800-character subject fits, and padding is stripped.
            "--format=%H%x00%cI%x00%<(4096,trunc)%s",
            "HEAD",
            "--",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=8,
        check=True,
    )
    if len(result.stdout) > _TOTAL:
        raise _SourceError("Git history too large.")
    for line in result.stdout.decode().split("\n"):
        if line:
            key, stamp, title = line.split("\x00")
            yield _record(key, stamp, title, title)


def scan(kind: str, path: str) -> list[dict]:
    """Return stable per-source keys. An empty valid snapshot withdraws all earlier records."""
    if kind not in KINDS:
        raise ValueError("Unknown source kind.")
    try:
        if not path:
            raise _SourceError("Select an explicit local source.")
        root = Path(path).expanduser()
        if _linked(root):
            raise _SourceError("Choose an unlinked source.")
        rows = _commits(root) if kind == "git" else _snapshot(kind, root)
        result = {}
        for row in rows:
            if row["key"] in result:
                raise _SourceError("Duplicate source ID. Keep one current record per key.")
            if len(result) >= _LIMIT:
                raise _SourceError("Choose at most 1000 records.")
            result[row["key"]] = row
        return sorted(result.values(), key=lambda row: (row["at"], row["key"]))
    except (_SourceError, CredentialError):
        raise
    except (
        ValueError,
        TypeError,
        LookupError,
        MessageError,
        OSError,
        AttributeError,
        RecursionError,
        OverflowError,
        subprocess.SubprocessError,
    ):
        raise ValueError(
            f"Unreadable {kind} snapshot. Check its format, dates and field sizes."
        ) from None
