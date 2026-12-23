"""Explicit, local-only approval of a single SMTP envelope. No automatic retries.

The caller rebuilds the proposed mail from current evidence before sending.
Only commitments and delivery states survive, never the envelope or credentials.
"""

import os
import re
import secrets
import smtplib
import ssl
from contextlib import suppress
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import format_datetime

from . import personal, reminders, stream
from .store import clean

_SCHEMA = """CREATE TABLE IF NOT EXISTS case_deliveries(
    action TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, digest TEXT NOT NULL,
    status TEXT NOT NULL, at TEXT NOT NULL, recipients INTEGER NOT NULL)"""
_TTL = timedelta(minutes=10)
_HOST = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", re.ASCII | re.IGNORECASE
)
_TYPES = {"txt": "plain", "md": "markdown", "csv": "csv", "ics": "calendar"}


def _single(text, field, limit):
    if clean(text, field, limit) != text or not text.isprintable() or "=?" in text:
        raise ValueError(f"Invalid {field}")
    return text


def _address(value, loopback):
    local, _, domain = _single(value, "mailbox", 254).partition("@")
    if (
        not re.fullmatch(r"[a-zA-Z0-9_+-]+(?:\.[a-zA-Z0-9_+-]+)*", local)
        or len(local) > 64
        or not _HOST.fullmatch(domain)
    ):
        raise ValueError("Use a single bare mailbox address.")
    if loopback and not (
        domain.lower().endswith((".test", ".invalid", ".example"))
        or domain.lower() in ("example.com", "example.org", "example.net")
    ):
        raise ValueError("Use reserved example addresses for loopback tests.")
    return value


def _target(transport):
    if not isinstance(transport, dict) or set(transport) != {"host", "port", "mode"}:
        raise ValueError("Specify only SMTP host, port and mode.")
    host, port, mode = transport["host"], transport["port"], transport["mode"]
    if type(port) is not int or not 1 <= port <= 65535 or not isinstance(host, str):
        raise ValueError("Invalid SMTP target.")
    if mode == "loopback" and host in ("127.0.0.1", "::1"):
        return None
    if (
        mode not in ("ssl", "starttls")
        or not _HOST.fullmatch(host)
        or os.getenv("CONTEXTDOCK_SMTP_HOST") != host
    ):
        raise ValueError("Use SSL or STARTTLS with the configured CONTEXTDOCK_SMTP_HOST.")
    username = os.getenv("CONTEXTDOCK_SMTP_USERNAME")
    password = os.getenv("CONTEXTDOCK_SMTP_PASSWORD")
    if not username or not password:
        raise ValueError("Set CONTEXTDOCK_SMTP_USERNAME and CONTEXTDOCK_SMTP_PASSWORD.")
    return username, password


def _prepare(store, mail, transport):
    auth = _target(transport)
    fields = {"sender", "to", "action_id", "evidence", "subject", "body"}
    if not isinstance(mail, dict) or set(mail) - {"attachments"} != fields:
        raise ValueError("Invalid message fields.")
    mail = {"attachments": {}, **mail}
    _single(mail["action_id"], "action ID", 256)
    if not isinstance(mail["evidence"], str) or not re.fullmatch("[a-f0-9]{64}", mail["evidence"]):
        raise ValueError("Provide the current SHA-256 evidence fingerprint.")
    _single(mail["subject"], "subject", 250)
    clean(mail["body"], "body", 32000)
    if len(mail["body"]) > 32000:
        raise ValueError("Mail body too large.")
    _address(mail["sender"], auth is None)
    recipients = mail["to"]
    if not isinstance(recipients, list) or not 1 <= len(recipients) <= 32:
        raise ValueError("Specify 1–32 recipients.")
    mail["to"] = [_address(address, auth is None) for address in recipients]
    if len({address.lower() for address in mail["to"]}) != len(recipients):
        raise ValueError("Duplicate recipient.")
    files = mail["attachments"]
    if not isinstance(files, dict) or len(files) > 8:
        raise ValueError("Provide up to eight text attachments.")
    mail["attachments"] = files.copy()
    for name, text in mail["attachments"].items():
        if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,100}\.(txt|md|csv|ics)", name):
            raise ValueError("Use a simple .txt, .md, .csv or .ics filename.")
        clean(text, "attachment", 128000)
        if len(text) > 128000:
            raise ValueError("Attachment too large.")
    mail["transport"] = transport.copy()
    if auth:
        mail["account"] = _single(auth[0], "SMTP username", 254)
    return mail, stream._hash([store.workspace_id, mail]), auth


def _locked(row):
    if row and row["status"] not in ("preview", "rejected"):
        raise ValueError(f"Action already {row['status']}. Check its receipt before proceeding.")


def preview(store, mail, *, transport):
    """Display all fields for local review. A new review revokes the previous one."""
    review, fingerprint, _ = _prepare(store, mail, transport)
    key = stream._hash(review["action_id"])
    with stream.transaction(store, write=True) as db:
        db.execute(_SCHEMA)
        _locked(db.execute("SELECT status FROM case_deliveries WHERE action=?", (key,)).fetchone())
        now = reminders._now()
        digest = stream._hash([fingerprint, secrets.token_hex(32)])
        db.execute(
            "INSERT OR REPLACE INTO case_deliveries VALUES(?,?,?,'preview',?,?)",
            (key, fingerprint, digest, reminders._stamp(now), len(review["to"])),
        )
    return dict(review, status="preview", digest=digest, expires_at=reminders._stamp(now + _TTL))


def _message_id(digest):
    return f"<{stream._hash(digest)[:40]}@contextdock.invalid>"


def status(store, action_id):
    """Look up the attempt without exposing the approval token or private mail."""
    key = stream._hash(_single(action_id, "action ID", 256))
    with stream.transaction(store) as db:
        if not personal._exists(db, "case_deliveries"):
            return None
        row = db.execute("SELECT * FROM case_deliveries WHERE action=?", (key,)).fetchone()
    if not row:
        return None
    return {
        "action_id": action_id,
        "status": row["status"],
        "message_id": _message_id(row["digest"]),
        "recipient_count": row["recipients"],
        "accepted_at": row["at"] if row["status"] == "smtp_accepted" else None,
    }


def _wire(review, digest):
    message = EmailMessage(policy=SMTP)
    message["From"] = review["sender"]
    message["To"] = ", ".join(review["to"])
    message["Subject"] = review["subject"]
    message["Date"] = format_datetime(reminders._now())
    message["Message-ID"] = _message_id(digest)
    message.set_content(
        review["body"].encode(), maintype="text", subtype="plain", params={"charset": "utf-8"}
    )
    for filename, text in sorted(review["attachments"].items()):
        subtype = _TYPES[filename.rsplit(".", 1)[1]]
        params = {"charset": "utf-8"}
        if subtype == "calendar":
            method = re.search(r"(?im)^METHOD:([A-Z]+)\r?$", text)
            if method:
                params["method"] = method[1].upper()
        message.add_attachment(
            text.encode(), maintype="text", subtype=subtype, filename=filename, params=params
        )
    return message.as_bytes()


def _deliver(review, auth, raw):
    target = review["transport"]
    mode = target["mode"]
    args = {
        "host": target["host"],
        "port": target["port"],
        "timeout": 10,
        "local_hostname": "localhost",
    }
    client = None
    in_data = False
    try:
        if mode == "ssl":
            client = smtplib.SMTP_SSL(**args, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(**args)
        client.ehlo_or_helo_if_needed()
        if mode == "starttls":
            client.starttls(context=ssl.create_default_context())
        if auth:
            client.login(*auth)
        if client.mail(review["sender"])[0] != 250:
            return "rejected"
        # smtplib.sendmail may silently accept just a subset of the approved envelope.
        for recipient in review["to"]:
            if client.rcpt(recipient)[0] != 250:
                return "rejected"
        in_data = True
        code, _ = client.data(raw)
        return "smtp_accepted" if code == 250 else "uncertain"
    except (OSError, ValueError):
        # An interrupted DATA reply can mean the server has already queued it.
        return "uncertain" if in_data else "rejected"
    finally:
        if client is not None:
            with suppress(OSError):
                client.close()


def send(store, mail, *, transport, digest):
    """Claim once before network I/O. A crash leaves 'sending' blocked for reconciliation."""
    review, fingerprint, auth = _prepare(store, mail, transport)
    key = stream._hash(review["action_id"])
    with stream.transaction(store, write=True) as db:
        db.execute(_SCHEMA)
        row = db.execute("SELECT * FROM case_deliveries WHERE action=?", (key,)).fetchone()
        _locked(row)
        if (
            not row
            or row["status"] != "preview"
            or not isinstance(digest, str)
            or not digest.isascii()
            or not secrets.compare_digest(row["digest"], digest)
            or row["fingerprint"] != fingerprint
            or not timedelta() <= reminders._now() - datetime.fromisoformat(row["at"]) < _TTL
        ):
            raise ValueError("Preview missing, stale or expired. Review the current message.")
        raw = _wire(review, digest)
        db.execute("UPDATE case_deliveries SET status='sending' WHERE action=?", (key,))
    result = _deliver(review, auth, raw)
    with stream.transaction(store, write=True) as db:
        db.execute(
            "UPDATE case_deliveries SET status=?, at=? WHERE action=?",
            (result, reminders.now_utc(), key),
        )
    if result == "uncertain":
        raise ValueError("Delivery uncertain. Check server records. Do not resend.")
    if result != "smtp_accepted":
        raise ValueError("SMTP rejected before message submission. Review again to retry.")
    return dict(status(store, review["action_id"]), digest=digest)
