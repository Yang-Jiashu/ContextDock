"""Desktop Google access with process-local OAuth consent and read-only scopes."""

import json
import re
import time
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


def mail_record(message):
    headers = {h["name"].lower(): h["value"] for h in message.get("payload", {}).get("headers", [])}
    title = headers.get("subject") or "(No subject)"
    topic = re.sub(r"^(?:(?:re|fw|fwd|回复|转发)\s*[:：]\s*)+", "", title, flags=re.IGNORECASE)
    return sources._record(
        sources._id("gmail", message["id"]),
        int(message["internalDate"]) / 1000,
        title,
        message.get("snippet") or title,
        topic or title,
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
            msg = _read(
                args,
                _MAIL
                + "messages/"
                + ident
                + "?format=metadata&metadataHeaders=Subject&fields=id,internalDate,snippet,payload(headers)",
                deadline,
            )
            if msg["id"] != ident:
                raise ValueError("Mail changed during fetch")
            yield mail_record(msg)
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
