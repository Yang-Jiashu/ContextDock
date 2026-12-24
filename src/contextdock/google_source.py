"""Desktop Google access with process-local OAuth consent and read-only scopes."""

import base64
import html
import json
import re
import time
import unicodedata
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from . import collector
from . import stream_sources as sources

_MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/"
_CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary"
_AUTH = "https://accounts.google.com/o/oauth2/auth"
_TOKEN = "https://oauth2.googleapis.com/token"


def _authorize(args):
    from google_auth_oauthlib.flow import InstalledAppFlow

    config = json.loads(args.client.read_text(encoding="utf-8"))["installed"]
    # Do not follow browser, token or redirect URLs from an imported file.
    if (
        config.get("auth_uri") not in (_AUTH, "https://accounts.google.com/o/oauth2/v2/auth")
        or config.get("token_uri") != _TOKEN
        or not config["client_id"].endswith(".apps.googleusercontent.com")
    ):
        raise ValueError("Use an unmodified Google Desktop app client file.")
    installed = {k: config[k] for k in ("client_id", "client_secret", "auth_uri", "token_uri")}
    installed["redirect_uris"] = ["http://127.0.0.1"]
    scopes = (
        ["gmail.readonly"]
        if args.source == "gmail"
        else ["calendar.events.readonly", "calendar.calendars.readonly"]
    )
    flow = InstalledAppFlow.from_client_config(
        {"installed": installed},
        scopes=["https://www.googleapis.com/auth/" + s for s in scopes],
        autogenerate_code_verifier=True,
    )
    flow.oauth2session.trust_env = False
    return flow.run_local_server(
        host="127.0.0.1",
        port=0,
        timeout_seconds=180,
        authorization_prompt_message="Approve read access in your browser.",
        prompt="select_account consent",
        access_type="offline",
    )


def _read(args, url, deadline):
    if time.monotonic() >= deadline or not url.startswith((_MAIL, _CALENDAR)):
        raise ValueError("Invalid selection or expired request")
    raw = collector._get(url, {"Authorization": "Bearer " + args.credentials.token}, deadline)
    return json.loads(raw)


def identify(args, deadline):
    if args.source == "gmail" and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", args.folder):
        raise ValueError("Expected a label ID")
    if not getattr(args, "credentials", None):
        args.credentials = _authorize(args)
        deadline = time.monotonic() + 60
    if not args.credentials.valid:
        import requests
        from google.auth.transport.requests import Request

        with requests.Session() as session:
            session.trust_env = False
            args.credentials.refresh(Request(session=session))
    account = (
        _read(args, _MAIL + "profile?fields=emailAddress", deadline)["emailAddress"]
        if args.source == "gmail"
        else _read(args, _CALENDAR + "?fields=id", deadline)["id"]
    )
    if not isinstance(account, str) or not account:
        raise ValueError("Missing Google mailbox or calendar")
    return account


def _headers(part):
    if not isinstance(part, dict) or not isinstance(part.get("headers"), list):
        return
    for header in part["headers"]:
        if isinstance(header, dict) and isinstance(header.get("value"), str):
            yield str(header.get("name")).lower(), header["value"]


_FILENAME = re.compile(r";\s*(?:file)?name(?:\*\d*)?\*?\s*=", re.IGNORECASE)


def _plain(part, depth=0):
    """Choose one inline plain body. Never descend into an attached message."""
    if not isinstance(part, dict) or depth > 8 or part.get("filename"):
        return None
    for name, value in _headers(part):
        if name == "content-disposition" and value.split(";")[0].strip().lower() != "inline":
            return None
        if name in ("content-type", "content-disposition") and _FILENAME.search(value):
            return None
    body = part.get("body") or {}
    mime = str(part.get("mimeType"))
    if not isinstance(body, dict) or "attachmentId" in body or _FILENAME.search(mime):
        return None
    mime = mime.lower().split(";")[0].strip()
    if mime in ("multipart/alternative", "multipart/mixed", "multipart/related") and isinstance(
        part.get("parts"), list
    ):
        for child in part["parts"]:
            text = _plain(child, depth + 1)
            if text is not None:
                return text
    data = body.get("data")
    if mime != "text/plain" or not isinstance(data, str) or not 0 < len(data) <= 160_000:
        return None
    try:
        raw = base64.b64decode(data + "=" * (-len(data) % 4), altchars=b"-_", validate=True)
        if body.get("size", len(raw)) == len(raw):
            return raw.decode("utf-8-sig")
    except ValueError:
        pass
    return None


_HISTORY = re.compile(
    r"^[ \t]*(?:[>＞]|--[ \t]*$|_{5,}|from\s*:|发件人[：:]|begin forwarded message:)|"
    r"(?<!-)-{2,}\s*(?:original message|forwarded message|原始邮件|转发的邮件)|"
    r"^[ \t]*on[ \t].{1,500}(?:\n(?![ \t]*on\s).{0,200})?\bwrote\s*:|"
    r"^.{1,500}写道[：:]",
    re.IGNORECASE | re.MULTILINE,
)
_SENSITIVE = re.compile(
    r"\b(?:otp|passcode|password|one[- ]time (?:code|pin|password)|verification code|security code|"
    r"sign[- ]?in code|login code|reset link|recovery code|cvv|ssn|social security number)\b|"
    r"\b(?:code|pin)\s*(?:is|[=:])?\s*\d{4,}|\b\d{4,8}\s+is your\b|"
    r"验证码|校验码|动态码|登录码|安全码|认证码|密码|口令|身份证号|银行卡号",
    re.IGNORECASE,
)
_CONTACT = re.compile(
    r"(?P<link>(?:https?://|www\.)[^\s<>，。]+)|(?<![^\s<>，。])[^\s<>，。]+@[^\s<>，。]+|"
    # Keep an explicit date and time together. The date and hour otherwise
    # look like ten phone digits, and the minutes can absorb the next number.
    r"(?P<timestamp>(?<![+\d])[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}(?!\d))|"
    r"(?<!\d)\+?\d(?:[ -]?\d){9,}|\(\d{3}\)\s*\d{3}-\d{4}",
    re.IGNORECASE,
)


def _redact(match):
    from .operations import run_link

    raw = match[0]
    if match["timestamp"]:
        try:
            datetime.fromisoformat(raw)
        except ValueError:
            return "[…]"
        return raw
    value = raw.rstrip(".,;:!?)]}'\"")
    # Keep only an exact Actions run reference. No tracking URL, query or fragment.
    reference = run_link(value) if match["link"] else ""
    return (reference or "[…]") + raw[len(value) :]


def _filtered(value):
    # Validate the entire passage before taking a window. A cut through a
    # credential could otherwise hide it from the normal source validation.
    value = sources._text(value.replace("\xa0", " "), "mail", 120_000)
    if _SENSITIVE.search(unicodedata.normalize("NFKC", value)):
        raise ValueError("Sensitive mail.")
    return _CONTACT.sub(_redact, value)


def _window(text):
    """Keep contiguous context, including qualifications around a request."""
    if len(text) <= 1800:
        return text
    anchor = re.search(
        r"\b(?:deadline|due|no later than|by (?:\d|monday|tuesday|wednesday|thursday|friday|"
        r"saturday|sunday|tomorrow))|截止|截至|到期|最迟|[日号点]前",
        text,
        re.IGNORECASE,
    ) or re.search(
        r"\b(?:must|required|please|need to|action needed|can you|could you|i will)\b|"
        r"务必|必须|请|需要|应当|我会",
        text,
        re.IGNORECASE,
    )
    start = min(len(text) - 1798, max(0, anchor.start() - 800)) if anchor else 0
    end = start + 1798
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _context(message, account, title):
    meta = {"body": "excerpt"}
    if isinstance(account, str) and account.strip():
        meta["account"] = sources._id("gmail-account", account.strip().casefold())
        thread = message.get("threadId")
        if isinstance(thread, str) and thread.strip():
            meta["thread"] = sources._id("gmail-thread", meta["account"], thread)
    labels = message.get("labelIds")
    if (
        isinstance(labels, list)
        and labels
        and all(isinstance(label, str) and label for label in labels)
        and "DRAFT" not in labels
    ):
        meta["direction"] = "sent" if "SENT" in labels else "received"

    try:
        title = _filtered(title)
        if len(title) > 12_000:
            raise ValueError("Oversized subject.")
    except ValueError:
        return "(No subject)", "(Content withheld)", meta
    plain = _plain(message.get("payload"))
    snippet = message.get("snippet")
    text = (
        plain if plain is not None else html.unescape(snippet if isinstance(snippet, str) else "")
    )
    if plain is None:
        # Gmail can flatten a reply into a one-line snippet, losing the quote boundary.
        text = re.split(r"\bon\s.{1,500}?\bwrote\s*:|\s[>＞]\s", text, 1, re.IGNORECASE)[0]
    # Some clients flatten quotations even in a text/plain MIME part. Cut
    # before selecting a window so an old deadline cannot displace the reply.
    text = re.split(
        r"(?i)\bon\s.{1,500}?\bwrote\s*:(?=\s*[>＞])|\b(?:wrote|replied)\s*:\s*(?=[>＞])|(?:写道|回复)\s*[：:]\s*(?=[>＞])|\s[>＞](?:\s*[>＞])+\s",
        text,
        1,
    )[0]
    text = _HISTORY.split(text.replace("\r\n", "\n").replace("\r", "\n"), 1)[0]
    try:
        text = _filtered(text)
    except ValueError:
        # A snippet can repeat the very credential or quoted history omitted above.
        return title, title[:1800], meta
    if plain is not None and len(text) <= 1800:
        meta["body"] = "text"
    return title, _window(text), meta


def mail_record(message, *, account=None, context=False):
    """Convert either a live Gmail response or an offline response with the same shape."""
    headers = dict(_headers(message.get("payload") or {}))
    title = headers.get("subject") or "(No subject)"
    text = message.get("snippet") or title
    meta = None
    if context:
        title, text, meta = _context(message, account, title)
    topic = re.sub(r"^(?:(?:re|fw|fwd|回复|转发)\s*[:：]\s*)+", "", title, flags=re.IGNORECASE)
    return sources._record(
        sources._id("gmail", message["id"]),
        int(message["internalDate"]) / 1000,
        title,
        text,
        topic or title,
        meta=meta,
    )


def _timed(endpoint):
    # Calendar also permits an offset-free dateTime with an explicit IANA
    # zone. Don't guess a clock shift at a DST gap or ambiguous local hour.
    stamp = datetime.fromisoformat(endpoint["dateTime"])
    if stamp.utcoffset() is None:
        if not endpoint.get("timeZone"):
            raise ValueError("Missing calendar event time zone")
        stamp = stamp.replace(tzinfo=ZoneInfo(endpoint["timeZone"]))
        if stamp.utcoffset() != stamp.replace(fold=1).utcoffset():
            raise ValueError("Ambiguous or nonexistent calendar time")
        return stamp.isoformat()
    return endpoint["dateTime"]


def calendar_record(item, timezone):
    start = item["start"]
    if "dateTime" in start:
        at = _timed(start)
    else:
        at = datetime.fromisoformat(start["date"]).replace(tzinfo=ZoneInfo(timezone))
    title = item.get("summary") or "(Busy)"
    end = item["end"]
    finish = _timed(end) if "dateTime" in end else end["date"]
    return sources._record(
        sources._id("google-calendar", item["id"]),
        at,
        title,
        title + " · " + sources._stamp(at) + " → " + finish,
        until=finish
        if "dateTime" in end
        else datetime.fromisoformat(finish).replace(tzinfo=ZoneInfo(timezone)),
    )


def fetch(args, deadline):
    if args.source == "gmail":
        context = getattr(args, "context", False)
        fields = "id,internalDate,snippet" + (",threadId,labelIds" if context else "")
        metadata = "?format=metadata&metadataHeaders=Subject&fields=" + fields + ",payload(headers)"
        full = "?format=full&fields=" + fields + ",payload(mimeType,filename,headers,body,parts)"
        url = (
            _MAIL
            + f"messages?labelIds={args.folder}&maxResults={args.limit}&fields=messages(id),resultSizeEstimate"
        )
        page = _read(args, url, deadline)
        if not page.get("messages") and page.get("resultSizeEstimate") != 0:
            raise ValueError("Incomplete mail listing")
        for item in page.get("messages", []):
            ident = item["id"]
            if not re.fullmatch("[a-zA-Z0-9_-]{1,128}", ident):
                raise ValueError("Invalid message ID")
            endpoint = _MAIL + "messages/" + ident
            try:
                msg = _read(args, endpoint + (full if context else metadata), deadline)
            except collector._ResponseTooLarge:
                if not context:
                    raise
                msg = _read(args, endpoint + metadata, deadline)
            if msg["id"] != ident or (
                context
                and (
                    not isinstance(msg.get("labelIds"), list) or args.folder not in msg["labelIds"]
                )
            ):
                raise ValueError("Mail changed during fetch")
            yield mail_record(msg, account=args.account if context else None, context=context)
        return
    today = datetime.now(UTC).date()
    begin = today - timedelta(days=60)
    end = today + timedelta(days=91)
    url = (
        _CALENDAR + f"/events?timeMin={begin}T00:00:00Z&timeMax={end}T00:00:00Z"
        "&singleEvents=true&orderBy=startTime&maxResults=1000&showDeleted=false"
        "&fields=items(id,start,end,status,summary),timeZone,nextPageToken"
    )
    events = _read(args, url, deadline)
    if events.get("nextPageToken"):
        raise ValueError("Calendar window exceeds snapshot capacity")
    for item in events["items"]:
        if item.get("status") != "cancelled":
            yield calendar_record(item, events["timeZone"])
