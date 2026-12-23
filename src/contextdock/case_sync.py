"""Explicit, one-way sync of a cancelled meeting to one private WebDAV .ics file.

Set CONTEXTDOCK_CALENDAR_URL, CONTEXTDOCK_CALENDAR_USER and
CONTEXTDOCK_CALENDAR_PASSWORD in the command environment. Use HTTPS and
a pre-existing, byte-identical calendar. HTTP is for literal 127.0.0.1 tests only.
The resource must support strong ETags and conditional PUT. This does not
send invitations, subscribe a phone or enumerate a CalDAV collection.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import time
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from . import stream


def _endpoint():
    url, user, password = (
        os.getenv("CONTEXTDOCK_CALENDAR_" + key, "") for key in ("URL", "USER", "PASSWORD")
    )
    if not url or not user or not password:
        raise ValueError(
            "Set CONTEXTDOCK_CALENDAR_URL, CONTEXTDOCK_CALENDAR_USER and CONTEXTDOCK_CALENDAR_PASSWORD"
        )
    endpoint = urlsplit(url)
    if (
        not endpoint.hostname
        or endpoint.username is not None
        or endpoint.port == 0
        or (
            endpoint.scheme != "https"
            and (endpoint.scheme, endpoint.hostname) != ("http", "127.0.0.1")
        )
        or not re.fullmatch(r"/(?!/).+\.ics", endpoint.path, re.IGNORECASE)
        or not re.fullmatch(r"[!-~]+", url)
        or any(c in url for c in "\\?#")
        or ":" in user
        or not (user + password).isprintable()
    ):
        raise ValueError(
            "Use a private HTTPS .ics file URL without embedded credentials, query or fragment"
        )
    basic = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
    return endpoint, "Basic " + basic, stream._hash([url, user])


def _request(endpoint, auth, *, body=None, etag=None):
    """One request only. Never follow redirects or forward credentials to proxies."""
    transport = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
    headers = {
        "Authorization": auth,
        "Cache-Control": "no-cache",
        "Accept-Encoding": "identity",
    }
    if body is not None:
        headers.update({"Content-Type": "text/calendar; charset=utf-8", "If-Match": etag})
    conn = transport(endpoint.hostname, endpoint.port, timeout=10)
    try:
        conn.request("GET" if body is None else "PUT", endpoint.path, body=body, headers=headers)
        response = conn.getresponse()
        if response.status == 412:
            raise ValueError("Remote calendar changed. Reconcile changes before trying again.")
        if body is not None and response.status in (200, 204):
            return None
        if response.status != 200:
            raise ValueError(
                f"Calendar request refused (HTTP {response.status}). No redirects or retries."
            )
        version = response.getheader("ETag", "")
        if not re.fullmatch(r'"[!#-~]{1,255}"', version):
            raise ValueError("Remote calendar requires a strong ETag")
        declared = response.getheader("Content-Length")
        if (
            response.getheader("Content-Range") is not None
            or response.getheader("Content-Encoding", "identity").lower() != "identity"
            or declared is not None
            and not re.fullmatch(r"[0-9]{1,9}", declared)
        ):
            raise ValueError("Expected a complete, unencoded calendar resource")
        data = response.read(2_000_001)
        if declared is not None and len(data) != int(declared):
            raise ValueError("Incomplete remote calendar. Sync blocked.")
        if len(data) > 2_000_000:
            raise ValueError("Remote calendar exceeds 2 MB")
        return hashlib.sha256(data).hexdigest(), version
    except (OSError, HTTPException) as exc:
        raise ValueError(
            "Calendar request failed. Check the remote state before retrying."
        ) from exc
    finally:
        conn.close()


def _get(db, scope, key):
    row = db.execute("SELECT v FROM case_state WHERE scope=? AND k=?", (scope, key)).fetchone()
    return json.loads(row[0]) if row else None


def sync(private, scope, root, confirm=None):
    """Preview first, then supply its one-use digest within ten minutes."""
    from .case_flow import _read

    endpoint, auth, target = _endpoint()
    with stream.transaction(private) as db:
        change = _get(db, scope, "local_change")
    if not change or change["before"] == change["after"]:
        raise ValueError("No approved local cancellation to sync")
    path = root / "calendar.ics"
    local = _read(path)
    if hashlib.sha256(local).hexdigest() != change["after"]:
        raise ValueError("Local calendar changed since cancellation. Sync blocked.")
    remote, etag = _request(endpoint, auth)
    result = {"host": endpoint.hostname, "resource_id": target, "bytes": len(local), **change}
    if remote == change["after"]:
        return {"status": "already_synced", **result}
    if remote != change["before"]:
        raise ValueError("Remote calendar differs from the prior local snapshot. Sync blocked.")
    binding = stream._hash([scope, target, change, etag])
    with stream.transaction(private, write=True) as db:
        if _get(db, scope, "local_change") != change or _read(path) != local:
            raise ValueError("Local calendar changed during review. Sync blocked.")
        if confirm is None:
            token = secrets.token_hex(32)
            record = [binding, stream._hash(token), time.time()]
            db.execute(
                "INSERT OR REPLACE INTO case_state VALUES(?,?,?)",
                (scope, "sync_review", json.dumps(record)),
            )
            return {"status": "preview", "digest": token, **result}
        review = _get(db, scope, "sync_review")
        if (
            not review
            or review[0] != binding
            or not secrets.compare_digest(review[1], stream._hash(confirm))
            or not 0 <= time.time() - review[2] < 600
        ):
            raise ValueError("Calendar approval expired or changed. Preview again.")
        db.execute("DELETE FROM case_state WHERE scope=? AND k='sync_review'", (scope,))
    _request(endpoint, auth, body=local, etag=etag)
    observed, _ = _request(endpoint, auth)
    if observed != change["after"]:
        raise ValueError("Calendar PUT accepted but read-back differs. Check the remote calendar.")
    return {"status": "synced", **result}
