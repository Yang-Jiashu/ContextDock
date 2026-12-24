"""One short-lived phone session for a single project on a trusted LAN."""

import json
import secrets
import socket
import sqlite3
import ssl
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from importlib.resources import files
from pathlib import Path
from threading import Lock

from .listener import AddressHTTPServer
from .store import Store
from .web_icons import web_icons

_MAX_BODY = 32 * 1024


def _document():
    assets = files("contextdock")

    def read(name):
        return assets.joinpath(name).read_text(encoding="utf-8")

    return (
        read("dashboard.html")
        .replace("/* PHONE_STYLES */", read("phone.css"))
        .replace("/* PHONE_SCRIPT */", read("phone-client.js") + "\n" + read("phone.js"))
        .replace('<html lang="zh-CN">', '<html lang="zh-CN" data-phone>', 1)
        .encode("utf-8")
    )


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate key")
    return result


def _write(store, path, data):
    if path == "/api/handoff":
        if (
            set(data) - {"body", "to_agent", "files", "task_title", "request_id"}
            or "body" not in data
            or not isinstance(data.get("request_id"), str)
        ):
            raise ValueError("Expected a handoff body and request_id")
        return store.handoff(**data)
    if path == "/api/task":
        action = data.get("action")
        fields = {"task_id", "action", "revision"}
        if action == "finish":
            fields.add("summary")
        if (
            set(data) != fields
            or action not in ("claim", "release", "finish")
            or any(
                type(data[key]) is not int or not 1 <= data[key] < 2**63
                for key in ("task_id", "revision")
            )
        ):
            raise ValueError("Invalid task operation or missing revision")
        return store.change_task(
            data["task_id"], action, data.get("summary"), expected_revision=data["revision"]
        )
    raise ValueError("Unknown operation")


def _authorized(headers, token):
    values = headers.get_all("Authorization", [])
    return (
        bool(token)
        and len(values) == 1
        and values[0].isascii()
        and secrets.compare_digest(values[0], "Bearer " + token)
    )


class PhoneServer(AddressHTTPServer):
    """The application never accepts a project or agent name from a web client."""

    allow_reuse_address = False

    def __init__(self, store, host, port, edit, minutes, tls):
        if store.agent != "phone":
            raise ValueError("Phone access requires the dedicated phone agent")
        if type(minutes) is not int or not 5 <= minutes <= 240:
            raise ValueError("Phone duration must be in 5..240 minutes")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Port must be in 0..65535")
        if host != "127.0.0.1":
            from .pairing import choose_host

            host = choose_host(host)
        self.store = store
        self.tls = tls
        self.document = _document()
        self.icons = web_icons()
        self.lock = Lock()
        self.code = secrets.token_urlsafe(32)
        self.session = None
        self.revoked = False
        now = time.monotonic()
        self.pair_until = now + 300
        self.deadline = now + 60 * minutes
        self.settings = {
            "edit": edit,
            "agent": store.agent,
            "expires_at": (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat(
                timespec="milliseconds"
            ),
        }
        super().__init__((host, port), PhoneRequest)
        self.authority = host
        if self.server_port != (443 if tls else 80):
            self.authority += f":{self.server_port}"
        self.origin = ("https://" if tls else "http://") + self.authority
        self.pair_url = self.origin + "/#pair=" + self.code
        self.timeout = 0.5

    def finished(self):
        now = time.monotonic()
        return (
            self.revoked
            or now >= self.deadline
            or (self.code is not None and now >= self.pair_until)
        )

    def handle_error(self, request, client_address):
        import sys

        if not isinstance(sys.exception(), (ConnectionError, TimeoutError, ssl.SSLError)):
            super().handle_error(request, client_address)


class PhoneRequest(BaseHTTPRequestHandler):
    server: PhoneServer
    disconnecting = False
    _body_read = False

    def setup(self):
        self.request.settimeout(8)
        if self.server.tls:
            self.request = self.server.tls.wrap_socket(self.request, server_side=True)
        super().setup()

    def _body_size(self):
        headers = getattr(self, "headers", None)
        if headers is None or "Transfer-Encoding" in headers:
            return None
        sizes = headers.get_all("Content-Length", [])
        if len(sizes) != 1 or len(sizes[0]) > 9 or not sizes[0].isascii() or not sizes[0].isdigit():
            return None
        return int(sizes[0])

    def _discard_rejected_post(self):
        # HTTP/1.0 closes the socket after a response. Windows can reset the
        # connection if the body of an early 401/403 is still in flight.
        # The response has already been sent, outside the session lock.
        if self._body_read or getattr(self, "command", None) != "POST":
            return
        remaining = min(self._body_size() or 0, 64 * 1024)
        deadline = time.monotonic() + 0.25
        while remaining:
            timeout = deadline - time.monotonic()
            if timeout <= 0:
                break
            self.connection.settimeout(timeout)
            # read1 performs at most one socket read, so a slow sender cannot
            # extend the total deadline. Never interpret or save these bytes.
            chunk = self.rfile.read1(min(remaining, 8192))
            if not chunk:
                break
            remaining -= len(chunk)

    def finish(self):
        try:
            self._discard_rejected_post()
        except OSError:
            pass
        try:
            super().finish()
        finally:
            # Give TLS clients the complete response, including when a request
            # was refused before its body arrived.
            if self.server.tls:
                try:
                    self.connection.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                self.connection.close()
            if self.disconnecting:
                # The foreground command may exit as soon as it sees this flag.
                # Let the request thread flush the confirmation first.
                self.server.revoked = True

    def log_message(self, *args):
        # Never log incoming URLs, headers or submitted notes.
        pass

    def _respond(self, status, data, *, mime="application/json; charset=utf-8", tag=None):
        payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        if status == 304:
            payload = b""
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if status != 304:
            self.send_header("Content-Length", str(len(payload)))
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def _same_site(self, post=False):
        origins = self.headers.get_all("Origin", [])
        return self.headers.get_all("Host") == [self.server.authority] and (
            origins == [self.server.origin] or (not post and not origins)
        )

    def _active(self):
        return not self.server.finished() and _authorized(self.headers, self.server.session)

    def do_GET(self):
        server = self.server
        if not self._same_site():
            return self._respond(403, {"error": "Invalid origin"})
        if self.path == "/":
            return self._respond(200, server.document, mime="text/html; charset=utf-8")
        if self.path in server.icons:
            data, mime = server.icons[self.path]
            return self._respond(200, data, mime=mime)
        if self.path != "/api/board":
            return self._respond(404, {"error": "Unknown endpoint"})
        if not self._active():
            return self._respond(401, {"error": "Pair again"})
        try:
            # Every journal change, including task mutations, advances the note ID.
            if self.headers.get("If-None-Match") == f'"{server.store.revision()}"':
                return self._respond(304, None)
            state = server.store.read(limit=300, board=True)
        except sqlite3.Error:
            return self._respond(503, {"error": "Project temporarily unavailable"})
        if not self._active():
            return self._respond(401, {"error": "Pair again"})
        self._respond(200, {**state, "phone": server.settings}, tag=f'"{state["revision"]}"')

    def _read_json(self, limit=_MAX_BODY):
        if (
            self.headers.get_content_type() != "application/json"
            or len(self.headers.get_all("Content-Type", [])) != 1
        ):
            return self._respond(415, {"error": "Send a JSON object"})
        size = self._body_size()
        if size is None:
            return self._respond(400, {"error": "Invalid content length"})
        if size > limit:
            return self._respond(413, {"error": "Request too large"})
        try:
            raw = self.rfile.read(size)
            self._body_read = True
            if len(raw) != size:
                raise ValueError
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if not isinstance(data, dict):
                return self._respond(400, {"error": "Invalid JSON object"})
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, RecursionError):
            return self._respond(400, {"error": "Invalid JSON object"})
        return data

    def do_POST(self):
        server = self.server
        if not self._same_site(post=True):
            return self._respond(403, {"error": "Invalid origin"})
        pair = self.path == "/api/pair"
        if self.path not in ("/api/pair", "/api/disconnect", "/api/handoff", "/api/task"):
            return self._respond(404, {"error": "Unknown endpoint"})
        token = server.code if pair else server.session
        if server.finished() or not _authorized(self.headers, token):
            return self._respond(401, {"error": "Pair again"})
        data = self._read_json()
        if data is None:
            return
        # Recheck credentials after receiving the body. Concurrent scans can
        # only exchange a pairing code once, even on a threaded HTTP server.
        with server.lock:
            if pair and not server.finished() and _authorized(self.headers, server.code):
                if data:
                    return self._respond(400, {"error": "Unexpected parameters"})
                server.session = secrets.token_urlsafe(32)
                server.code = None
                result = {**server.settings, "session": server.session}
            elif pair or not self._active():
                return self._respond(401, {"error": "Pair again"})
            elif self.path == "/api/disconnect":
                if data:
                    return self._respond(400, {"error": "Unexpected parameters"})
                self.disconnecting = True
                server.session = None
                result = {"disconnected": True}
            elif not server.settings["edit"]:
                return self._respond(403, {"error": "Read-only session"})
            else:
                try:
                    result = _write(server.store, self.path, data)
                except ValueError as exc:
                    return self._respond(409, {"error": str(exc)})
                except sqlite3.Error:
                    return self._respond(503, {"error": "Project temporarily unavailable"})
        self._respond(200, result)


def make_phone_server(
    store: Store,
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    edit: bool = False,
    minutes: int = 30,
    tls: ssl.SSLContext | None = None,
):
    return PhoneServer(store, host, port, edit, minutes, tls)


def serve_phone(
    store: Store,
    *,
    host: str | None,
    port: int,
    edit: bool,
    minutes: int,
    cert: Path | None,
    key: Path | None,
    lang: str | None,
):
    from .pairing import choose_host, print_pairing

    if bool(cert) != bool(key):
        raise ValueError("Use both --cert and --key for HTTPS")
    tls = None
    if cert:
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(cert, key)
    with make_phone_server(
        store, choose_host(host), port, edit=edit, minutes=minutes, tls=tls
    ) as server:
        print_pairing(server.pair_url, edit=edit, minutes=minutes, lang=lang)
        try:
            while not server.finished():
                server.handle_request()
        except KeyboardInterrupt:
            pass
