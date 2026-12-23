"""Private HTTPS remote control. All listeners stay on loopback behind the proxy."""

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta
from http.cookies import CookieError, SimpleCookie
from importlib.resources import files
from urllib.parse import urlsplit

from . import assistant
from .listener import AddressHTTPServer
from .notifications import Notifications
from .phone import PhoneRequest, _write
from .store import Store
from .webpush import PushSender

_COOKIE = "__Host-contextdock"
_SCOPE_HEADER = "X-ContextDock-Scope"
_PUBLIC = {
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "text/javascript"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}
_SESSION_ROUTES = {
    "/api/pair",
    "/api/disconnect",
    "/api/push/subscribe",
    "/api/push/unsubscribe",
    "/api/push/test",
    "/api/push/receipt",
}
_ROUTES = _SESSION_ROUTES | {
    "/api/handoff",
    "/api/task",
    "/api/assign",
    "/api/dispatch",
    "/api/preview",
    "/api/result",
}


def _document(scope, personal=False):
    def read(name):
        return files("contextdock").joinpath(name).read_text(encoding="utf-8")

    return (
        read("dashboard.html")
        .replace(
            '<div class="languages"',
            (
                '<a id="personal-link" href="/" style="color:inherit" aria-label="Personal">← Personal</a>'
                if personal
                else ""
            )
            + '<div class="languages"',
            1,
        )
        .replace("/* PHONE_STYLES */", read("phone.css") + "\n" + read("remote.css"))
        .replace(
            "/* PHONE_SCRIPT */",
            "\n".join(
                read(n) for n in ("phone-client.js", "remote-client.js", "phone.js", "remote-ui.js")
            ),
        )
        .replace(
            '<html lang="zh-CN">',
            f'<html lang="zh-CN" data-phone data-remote data-service-scope="{scope}">',
            1,
        )
        .replace(
            "<head>",
            """<head>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icon-192.png">
<meta name="theme-color" content="#141519">
<meta name="apple-mobile-web-app-capable" content="yes">""",
            1,
        )
        .encode("utf-8")
    )


def https_origin(value):
    parsed = urlsplit(value)
    if not (
        parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        and re.fullmatch(r"[a-z0-9.-]+", parsed.hostname)
        and parsed.port != 0
    ):
        raise ValueError("Expected a dedicated HTTPS origin without a path")
    canonical = "https://" + parsed.hostname
    if parsed.port and parsed.port != 443:
        canonical += f":{parsed.port}"
    if value not in (canonical, canonical + "/"):
        raise ValueError("Use a canonical HTTPS origin without credentials, path or query")
    return canonical


class RemoteServer(AddressHTTPServer):
    """Sessions and Web Push private keys live only in this process."""

    allow_reuse_address = False
    tls = None  # TLS is terminated by the local private HTTPS proxy.

    def __init__(
        self,
        store,
        origin,
        port,
        edit,
        hours,
        devices,
        sender,
        personal=False,
        local=False,
        lang=None,
    ):
        if store.agent != "phone":
            raise ValueError("Remote access requires the dedicated phone agent")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("Use a local port in 0..65535")
        if type(hours) is not int or not 1 <= hours <= 168:
            raise ValueError("Use a duration in 1..168 hours")
        if type(devices) is not int or not 1 <= devices <= 5:
            raise ValueError("Use 1..5 device slots")
        if type(edit) is not bool:
            raise ValueError("Choose whether to allow edits")
        self.store = store
        self.lock = threading.RLock()
        if local and (not personal or origin is not None):
            raise ValueError("Loopback-only sessions require the local personal assistant")
        self.personal = personal
        self.edit = edit
        # Project read-only mode still exposes its board. A personal observer
        # can see only the recent conversations, never their underlying journal.
        self.tasks_only = personal and not edit
        self.local = local
        self.lang = lang
        self.capture_limit = threading.BoundedSemaphore(2)
        # Public, opaque instance identity. Cookies can change underneath an open
        # tab after a restart. A task number and revision alone cannot spot that.
        self.scope = secrets.token_hex(16)
        self._scoped_sessions: set[bytes] = set()
        self.document = b"" if self.tasks_only else _document(self.scope, personal)
        self.public = {
            k: (files("contextdock").joinpath(f).read_bytes(), mime)
            for k, (f, mime) in _PUBLIC.items()
        }
        if personal:
            for name in (
                "personal.html",
                "personal.css",
                "dock.css",
                "appearance.js",
                "moonrise.webp",
                "moonrise-small.webp",
                "daybreak.webp",
                "daybreak-small.webp",
                "activity.js",
                "connect-guide.js",
                "connect-guide.css",
                "dock.js",
                "personal.js",
                "personal-push.js",
                "relay.js",
                "relay.css",
                "capture.js",
                "capture.css",
                "goals.js",
                "attention.js",
                "attention.css",
                "stream.css",
                "stream.js",
                "secretary.css",
                "secretary.js",
                "graph.css",
                "graph-pack.js",
                "graph-view.js",
                "graph.js",
                "continuity.js",
                "memory-source.js",
                "memory-library.js",
                "memory-library.css",
                "goals.css",
                "actions.js",
                "actions.css",
            ):
                mime = {
                    "html": "text/html; charset=utf-8",
                    "css": "text/css",
                    "webp": "image/webp",
                    "js": "text/javascript",
                }[name.split(".")[-1]]
                content = files("contextdock").joinpath(name).read_bytes()
                if name == "personal.html":
                    attrs = f' data-service-scope="{self.scope}"'.encode()
                    if self.tasks_only:
                        attrs += b' data-read-only="true"'
                    content = content.replace(
                        b'lang="zh-CN"',
                        b'lang="zh-CN" data-language="' + (lang or "auto").encode() + b'"' + attrs,
                        1,
                    )
                self.public["/" if name == "personal.html" else "/" + name] = (content, mime)
        self.origin = https_origin(origin) if origin else ""
        self.authority = self.origin.removeprefix("https://")
        self.nonce = secrets.token_urlsafe(24)
        self.device_limit = devices
        self.sessions = {}
        self.engine_managers = {}
        self.engine_routes = set()
        if local and personal and edit:
            from .engine_manager import ROUTES

            self.engine_routes = ROUTES
        self._devices = {}
        self._revoking = set()
        self._issued_labels = set()
        self._issued_codes = set()
        self._reconnect_until = 0
        self.codes = [self._fresh_code() for _ in range(devices)]
        self.failures = []
        self.pair_until = time.monotonic() + 600
        self.deadline = time.monotonic() + hours * 3600
        self.expiry = (datetime.now(UTC) + timedelta(hours=hours)).isoformat(
            timespec="milliseconds"
        )
        self.planner = None
        if personal and edit:
            from .planner import Planner

            self.planner = Planner(store, deadline=self.deadline)
        self.sender = sender or PushSender("https://github.com/Yang-Jiashu")
        self.notifications = Notifications(
            store,
            self.sender,
            reminders_enabled=personal and edit,
            conversations_only=self.tasks_only,
            scope=self.scope,
        )
        super().__init__(("127.0.0.1", port), RemoteRequest)
        if local:
            self.authority = f"127.0.0.1:{self.server_port}"
            self.origin = "http://" + self.authority
        self.notifications.start()

    def attach(self, origin):
        if self.origin:
            raise ValueError("Already attached")
        self.origin = https_origin(origin)
        self.authority = self.origin.removeprefix("https://")

    def finished(self):
        with self.lock:
            now = time.monotonic()
            return now >= self.deadline or (
                not self.sessions
                and (not self.codes or now >= self.pair_until)
                and now >= self._reconnect_until
            )

    def _fresh_code(self):
        # A replacement cannot bring an expired, used or rotated code back to life.
        while True:
            code = f"{secrets.randbelow(10**10):010d}"
            if code not in self._issued_codes:
                self._issued_codes.add(code)
                return code

    def new_code(self) -> str:
        """Replace all unused codes with one short-lived code from the computer."""
        with self.lock:
            if self.local or self.finished():
                raise ValueError("Start phone access first")
            if len(self.sessions) >= self.device_limit:
                raise ValueError("All device slots are occupied")
            code = self._fresh_code()
            self.codes[:] = [code]
            self.pair_until = min(self.deadline, time.monotonic() + 600)
            return code

    def device_list(self) -> list[tuple[str, str]]:
        """Pairing order, random public labels and local times. No credentials."""
        with self.lock:
            if self.local or time.monotonic() >= self.deadline:
                return []
            return list(self._devices.values())

    def revoke_device(self, display_id: str) -> bool:
        """Desktop only. A stale selection cannot revoke a replacement device."""
        with self.lock:
            if not self.local and time.monotonic() < self.deadline:
                for digest, (label, _) in self._devices.items():
                    if display_id == label:
                        # Cut off access even if SQLite cleanup must be retried.
                        self._revoking.add(digest)
                        self.forget(digest)
                        if not self.sessions:
                            # Keep the owner's workers alive briefly for re-pairing.
                            # No code is created until the owner asks for one.
                            self._reconnect_until = min(self.deadline, time.monotonic() + 600)
                        return True
            raise ValueError("Device is no longer available")

    def issue(self, code):
        with self.lock:
            return self._issue_locked(code)

    def _issue_locked(self, code):
        now = time.monotonic()
        self.failures = [t for t in self.failures if now - t < 60]
        if len(self.failures) >= 8:
            return 429, None
        if now >= self.pair_until or now >= self.deadline:
            return 410, None
        if not (
            isinstance(code, str)
            and re.fullmatch("[0-9]{10}", code)
            and len(self.sessions) < self.device_limit
            and any(secrets.compare_digest(code, c) for c in self.codes)
        ):
            self.failures.append(now)
            return 401, None
        self.codes.remove(code)
        token = secrets.token_urlsafe(32)
        digest = _digest(token)
        self.sessions[digest] = secrets.token_hex(16)
        if not self.local:
            label = "D-" + secrets.token_hex(3).upper()
            while label in self._issued_labels:
                label = "D-" + secrets.token_hex(3).upper()
            self._issued_labels.add(label)
            self._devices[digest] = (label, datetime.now().strftime("%m-%d %H:%M:%S"))
            self._reconnect_until = 0
        return 200, token

    def forget(self, digest):
        device = self.sessions.get(digest)
        if device:
            # Leave revocation retryable when SQLite is temporarily busy.
            if self.planner is not None:
                self.planner.revoke(device)
            self.notifications.unsubscribe(device)
            if self.edit:
                self.store.revoke_dispatches(device)
            manager = self.engine_managers.pop(digest, None)
            if manager:
                manager.close()
            del self.sessions[digest]
            self._devices.pop(digest, None)
            self._revoking.discard(digest)
            self._scoped_sessions.discard(digest)

    def server_close(self):
        super().server_close()
        try:
            with self.lock:
                self.deadline = 0
                self.codes.clear()
                for digest in list(self.sessions):
                    self.forget(digest)
        finally:
            try:
                for manager in self.engine_managers.values():
                    manager.close()
            finally:
                self.notifications.stop()


def _digest(token):
    return hashlib.sha256(token.encode("ascii")).digest()


def _dispatch_preview(store, device, task_id, revision):
    preview = store.preview_dispatch(task_id, revision)
    if preview["note"] and preview["task"]["created_by"] != "phone":
        # Older clients never reviewed agent-authored text. Require this
        # device to explicitly confirm the entire new preview. Linked notes
        # are immutable. The write rechecks task revision and model binding.
        encoded = json.dumps(preview, sort_keys=True, separators=(",", ":")).encode()
        preview["handoff_digest"] = hmac.digest(device.encode(), encoded, "sha256").hex()
    return preview


class RemoteRequest(PhoneRequest):
    server: RemoteServer

    def _same_site(self, post=False):
        if not self.server.origin or not super()._same_site(post):
            return False
        for key, value in (
            ("X-Forwarded-Proto", "https"),
            ("X-Forwarded-Host", self.server.authority),
        ):
            if key in self.headers and self.headers.get_all(key) != [value]:
                return False
        return True

    @property
    def _cookie(self):
        # Cookies are shared across ports. Keep independent project sessions on
        # separate HTTPS ports from overwriting one another on the same host.
        return _COOKIE + "-" + str(urlsplit(self.server.origin).port or 443)

    def _credential(self):
        if self.server.local:
            # Browser cookies cross port boundaries. Loopback uses a tab-scoped bearer.
            values = self.headers.get_all("Authorization", [])
            if len(values) == 1 and re.fullmatch("Bearer [A-Za-z0-9_-]{43}", values[0]):
                return _digest(values[0][7:])
            return None
        raw = self.headers.get_all("Cookie", [])
        if len(raw) != 1 or raw[0].count(self._cookie + "=") != 1:
            return None
        try:
            jar = SimpleCookie(raw[0])
            if self._cookie in jar and re.fullmatch("[A-Za-z0-9_-]{43}", jar[self._cookie].value):
                return _digest(jar[self._cookie].value)
        except CookieError:
            pass
        return None

    def _respond(self, status, data, *, mime="application/json", cookie=None, tag=None):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        sources = (
            "'self'" if self.server.personal and self.path != "/board" else "'self' 'unsafe-inline'"
        )
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src {sources}; style-src {sources}; "
            "img-src 'self'; manifest-src 'self'; worker-src 'self'; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        if tag:
            self.send_header("ETag", tag)
        if cookie is not None and not self.server.local:
            age = max(0, int(self.server.deadline - time.monotonic())) if cookie else 0
            self.send_header(
                "Set-Cookie",
                f"{self._cookie}={cookie}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=Strict",
            )
        self.end_headers()
        if status != 304:
            self.wfile.write(body)

    def _session(self, digest):
        s = self.server
        with s.lock:
            if time.monotonic() < s.deadline and digest not in s._revoking:
                return s.sessions.get(digest)
        return None

    def _matches_scope(self, digest):
        # Clients paired with a page scope must keep sending it. Native clients
        # have independent cookie jars and can still use the original protocol.
        values = self.headers.get_all(_SCOPE_HEADER)
        if values is not None:
            return values == [self.server.scope]
        with self.server.lock:
            return digest not in self.server._scoped_sessions

    def do_GET(self):
        s = self.server
        if not self._same_site():
            return self._respond(403, {"error": "Invalid origin"})
        if not s.tasks_only and self.path == ("/board" if s.personal else "/"):
            return self._respond(200, s.document, mime="text/html; charset=utf-8")
        if self.path == "/health":
            return self._respond(200, {"challenge": s.nonce})
        if self.path in s.public:
            data, mime = s.public[self.path]
            return self._respond(200, data, mime=mime)
        digest = self._credential()
        if not self._matches_scope(digest):
            return self._respond(412, {"error": "Service changed. Reload the page."})
        if self.path != "/api/board" and not (s.personal and self.path == "/api/personal"):
            return self._respond(404, {"error": "Unknown endpoint"})
        device = self._session(digest)
        if not device:
            return self._respond(401, {"error": "Pair this browser"})
        if s.tasks_only and self.path != "/api/personal":
            return self._respond(403, {"error": "Conversation access only"})
        subscribed = s.notifications.subscribed(device)
        try:
            if self.path == "/api/personal":
                with s.lock:
                    if not self._session(digest):
                        return self._respond(401, {"error": "Pair this browser"})
                    label = None if s.local else s._devices[digest][0]
                    plans = s.planner.list_items(device) if s.planner is not None else []
                    relays = s.planner.list_relays(device) if s.planner is not None else []
                body, etag = assistant.snapshot(
                    s.store,
                    {
                        "agent": "phone",
                        "scope": s.scope,
                        "edit": s.edit,
                        "read_only": s.tasks_only,
                        "device_label": label,
                        "local": s.local,
                        "expires_at": s.expiry,
                        "push_key": s.sender.public_key,
                        "subscribed": subscribed,
                        "test_delivery": s.notifications.test_status(device),
                    },
                    plans=plans,
                    relays=relays,
                    tasks_only=s.tasks_only,
                )
                if not self._session(digest):
                    return self._respond(401, {"error": "Pair this browser"})
                if self.headers.get("If-None-Match") == etag:
                    return self._respond(304, b"")
                return self._respond(200, body, tag=etag)

            def tag(key):
                return f'"{s.scope}-{key}-{int(subscribed)}"'

            if self.headers.get("If-None-Match") == tag(s.store.remote_tag()):
                return self._respond(304, b"")
            state = s.store.read(limit=300, board=True, remote=True)
        except sqlite3.Error:
            return self._respond(503, {"error": "Project temporarily unavailable"})
        if not self._session(digest):
            return self._respond(401, {"error": "Pair this browser"})
        state["phone"] = {
            "agent": "phone",
            "scope": s.scope,
            "edit": s.edit,
            "expires_at": s.expiry,
            "push_key": s.sender.public_key,
            "subscribed": subscribed,
        }
        self._respond(200, state, tag=tag(state.pop("remote_tag")))

    def do_POST(self):
        s = self.server
        if not self._same_site(post=True):
            return self._respond(403, {"error": "Invalid origin"})
        digest = self._credential()
        if not self._matches_scope(digest):
            return self._respond(412, {"error": "Service changed. Reload the page."})
        if (
            self.path not in _ROUTES
            and self.path not in s.engine_routes
            and not (s.personal and self.path in assistant.ROUTES)
        ):
            return self._respond(404, {"error": "Unknown endpoint"})
        if self.path != "/api/pair" and not self._session(digest):
            return self._respond(401, {"error": "Pair this browser"})
        # No direct task lookup by ID. The visible replies are already included
        # in the bounded personal snapshot. Deny new capabilities by default.
        if s.tasks_only and self.path not in _SESSION_ROUTES:
            return self._respond(403, {"error": "Read-only session"})
        if self.path == "/api/personal/extract":
            if not s.edit:
                return self._respond(403, {"error": "Read-only session"})
            return self._extract(digest)
        data = (
            self._read_json(limit=256 * 1024)
            if self.path == "/api/personal/import"
            else self._read_json()
        )
        if data is None:
            return
        try:
            if self.path in s.engine_routes:
                return self._engine_action(digest, data)
            if (
                s.personal
                and s.edit
                and self.path in ("/api/personal/stream_keep", "/api/personal/stream_approve")
            ):
                from . import stream

                if not self._session(digest):
                    return self._respond(401, {"error": "Pair this browser"})
                if not stream.allowed(s.store, s.local):
                    return self._respond(403, {"error": "Local access required"})
                if not s.capture_limit.acquire(blocking=False):
                    return self._respond(429, {"error": "A local check is in progress"})
                started = time.monotonic()
                try:
                    stream.sync(s.store)
                finally:
                    s.capture_limit.release()
                if time.monotonic() - started > 9:
                    return self._respond(
                        503, {"error": "Slow source. Check the connection and try again."}
                    )
            with s.lock:
                if self.path == "/api/pair":
                    if set(data) != {"code"} or self._session(digest):
                        return self._respond(400, {"error": "Expected a new pairing"})
                    status, token = s.issue(data["code"])
                    if not token:
                        return self._respond(status, {"error": "Pairing unavailable"})
                    if _SCOPE_HEADER in self.headers:
                        s._scoped_sessions.add(_digest(token))
                    if s.local:
                        return self._respond(200, {"paired": True, "session": token})
                    return self._respond(200, {"paired": True}, cookie=token)
                device = self._session(digest)
                if not device:
                    return self._respond(401, {"error": "Pair this browser"})
                if self.path == "/api/disconnect" and not data:
                    s.forget(digest)
                    return self._respond(200, {"disconnected": True}, cookie="")
                if self.path == "/api/push/subscribe" and set(data) == {"subscription", "lang"}:
                    s.notifications.subscribe(device, data["subscription"], data["lang"])
                    return self._respond(200, {"subscribed": True})
                if self.path == "/api/push/unsubscribe" and not data:
                    s.notifications.unsubscribe(device)
                    return self._respond(200, {"subscribed": False})
                if (
                    self.path == "/api/result"
                    and set(data) == {"task_id"}
                    and type(data["task_id"]) is int
                ):
                    task = s.store.get("task", data["task_id"])["task"]
                    if task["status"] != "done":
                        raise ValueError("This task has no completed result")
                    return self._respond(200, task)
                if self.path == "/api/push/receipt" and set(data) == {"probe"}:
                    s.notifications.acknowledge(device, data["probe"])
                    return self._respond(200, {"ok": True})
                probe = not s.local and set(data) == {"receipt"} and data["receipt"] is True
                if self.path != "/api/push/test" or (data and not probe):
                    if not s.edit:
                        return self._respond(403, {"error": "Read-only session"})
                    result = self._edit(data, device)
                    return self._respond(200, result)
            # Do not keep the session lock while waiting for a push provider.
            status = s.notifications.test(device, receipt=probe)
            if status != "sent":
                return self._respond(502, {"error": "Push service did not accept the test"})
            return self._respond(200, {"status": "sent"})
        except ValueError as exc:
            self._respond(409, {"error": str(exc)})
        except sqlite3.Error:
            self._respond(503, {"error": "Project temporarily unavailable"})

    def _engine_action(self, digest, data):
        from .engine_manager import EngineManager

        s = self.server
        with s.lock:
            if not self._session(digest):
                return self._respond(401, {"error": "Pair this browser"})
            if digest not in s.engine_managers:
                s.engine_managers[digest] = EngineManager(s.store)
            manager = s.engine_managers[digest]
        # A slow provider must not block pairing, previews or notifications.
        try:
            result = manager.handle(self.path.rsplit("/", 1)[-1], data)
        except (OSError, RuntimeError):
            return self._respond(503, {"error": "Check the connection and restart the worker."})
        if not self._session(digest):
            return self._respond(401, {"error": "Pair this browser"})
        return self._respond(200, result)

    def _extract(self, digest):
        s = self.server
        if not s.capture_limit.acquire(blocking=False):
            return self._respond(429, {"error": "Please wait for the other file to finish."})
        try:
            data = self._read_json(limit=6 * 1024 * 1024)
            if data is None:
                return
            device = self._session(digest)
            if not device:
                return self._respond(401, {"error": "Pair this browser"})
            try:
                result = assistant.mutate(s.store, self.path, data, device)
            except ValueError as exc:
                return self._respond(422, {"error": str(exc)})
            except (OSError, RuntimeError, EOFError):
                return self._respond(503, {"error": "Cannot read this document on the computer."})
            if not self._session(digest):
                return self._respond(401, {"error": "Pair this browser"})
            return self._respond(200, result)
        finally:
            s.capture_limit.release()

    def _edit(self, data, device):
        store = self.server.store
        if self.server.personal and self.path in assistant.ROUTES:
            return assistant.mutate(
                store, self.path, data, device, planner=self.server.planner, local=self.server.local
            )
        keys = {"task_id", "revision"}
        if self.path == "/api/preview" and set(data) == keys:
            return _dispatch_preview(store, device, **data)
        if self.path == "/api/assign" and set(data) == keys | {"to_agent"}:
            return store.route_task(**data)
        if self.path == "/api/dispatch":
            expected = keys | {"engine"}
            if "handoff_digest" in data:
                expected.add("handoff_digest")
            from .worker import ENGINES

            if data.get("engine") not in ("codex", "claude") or "model_id" in data:
                expected.add("model_id")
            if set(data) != expected or data.get("engine") not in ENGINES:
                raise ValueError("Select the current worker engine")
            preview = _dispatch_preview(store, device, data["task_id"], data["revision"])
            approved = data.pop("handoff_digest", "")
            if (
                not isinstance(approved, str)
                or not approved.isascii()
                or not hmac.compare_digest(approved, preview.get("handoff_digest", ""))
            ):
                raise ValueError("Review the linked handoff before dispatching.")
            return store.route_task(**data, device=device)
        return _write(store, self.path, data)


def make_remote_server(
    store: Store,
    origin: str | None = None,
    port: int = 0,
    *,
    edit: bool = False,
    hours: int = 24,
    devices: int = 2,
    sender=None,
    personal=False,
    local=False,
    lang=None,
):
    return RemoteServer(store, origin, port, edit, hours, devices, sender, personal, local, lang)


def _check_route(server, alive, lang):
    """Check that the HTTPS proxy actually reaches this process before pairing."""
    import httpx

    from .language import language

    end = time.monotonic() + 35
    ca = os.getenv("SSL_CERT_FILE")
    verify = ssl.create_default_context(cafile=ca) if ca else True
    with httpx.Client(timeout=3, verify=verify, trust_env=False, follow_redirects=False) as client:
        while alive() and time.monotonic() < end:
            try:
                reply = client.get(server.origin + "/health")
                if reply.status_code == 200 and reply.json() == {"challenge": server.nonce}:
                    return
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(1)
    raise ValueError(
        "电脑无法通过 HTTPS 访问自己的配对页面。请检查 Tailscale 的 MagicDNS、HTTPS 证书和 Serve 转发。"
        if language(lang) == "zh"
        else "The HTTPS check failed. Verify the computer's DNS, TLS certificate and proxy route."
    )


def _print_access(server, hours, lang):
    from .language import language
    from .pairing import _can_print, _terminal_qr

    zh = language(lang) == "zh" and _can_print("手机远程配对")
    codes = list(server.codes)
    if zh:
        mode = "允许编辑与派发" if server.edit else "只读"
        print(f"ContextDock 远程连接 · {mode} · 最多 {hours} 小时")
        if server.tasks_only:
            print("所有配对设备都能查看最近的提问和回复，其中可能含有隐私。请在电脑端派发任务。")
        elif server.personal:
            print("配对设备可读写整个空间。只想查看最近对话和接收通知时，请改用 --read-only。")
        print("保持电脑唤醒和此窗口运行，Ctrl+C 停止。用手机打开私网地址。")
        print("iPhone 请先用 Safari 添加到主屏幕，从图标启动后再配对。安卓可用 Chrome。")
        print("每台设备使用一个不同的配对码，10 分钟内有效。请勿分享配对码或终端截图。")
    else:
        mode = "edit and dispatch" if server.edit else "read only"
        print(f"ContextDock remote | {mode} | up to {hours} h")
        if server.tasks_only:
            print(
                "All paired devices can see recent requests and replies, including sensitive text."
            )
            print("Send tasks from your computer.")
        elif server.personal:
            print(
                "Paired devices can edit the whole space. For recent chats and alerts, use --read-only."
            )
        print("Keep this computer awake and the command running. Ctrl+C stops sharing.")
        print(
            "On iPhone add the page to the Home Screen, then pair from the icon. On Android use Chrome."
        )
        print(
            "Use a different code per device within 10 minutes. Keep codes and screenshots private."
        )
    print(server.origin + "/", flush=True)
    qr = _terminal_qr(server.origin + "/")
    if qr:
        print(qr)
    for i, code in enumerate(codes, 1):
        print(("设备" if zh else "Device") + f" {i}    {code[:5]} {code[5:]}", flush=True)
    print(
        "配对后开启完成通知并发送测试通知。"
        if zh
        else "Enable task notifications and send a test after pairing.",
        flush=True,
    )


def _print_local(server, hours, zh, launch):
    print(
        f"ContextDock · 个人助理 · 仅限本机 · {hours} 小时"
        if zh
        else f"ContextDock · Personal assistant · Local only · {hours} hours"
    )
    print(
        "请在这台电脑打开一次性链接。10 分钟内有效，勿转发。Ctrl+C 结束。"
        if zh
        else "Open a one-use link on this computer within 10 minutes. Keep it private. Ctrl+C to stop."
    )
    urls = [server.origin + "/#pair=" + code for code in server.codes]
    for url in urls:
        print(url, flush=True)
    if launch and urls:
        import webbrowser

        if not webbrowser.open(urls[0]):
            print("请手动打开上面的链接。" if zh else "Open the link above manually.", flush=True)


def serve_remote(
    store,
    *,
    origin=None,
    port=None,
    https_port=8443,
    edit=False,
    hours=24,
    devices=2,
    lang=None,
    workers=None,
    adapters=None,
    personal=False,
    local=False,
    launch=False,
    stop_event=None,
    on_ready=None,
    ollama_model=None,
    provider_connections=None,
    sender=None,
):
    """Keep the loopback backend and the private proxy in the same foreground lifetime."""
    from contextlib import nullcontext

    from .language import language
    from .tailnet import private_https

    if (workers or adapters) and not edit:
        raise ValueError("Use --edit to enable remote workers")

    if origin is not None and (not origin or port == 0 or https_port != 8443):
        raise ValueError("For --origin use a fixed local --port and omit --https-port")
    if port is None:
        port = 8766 if origin else 0
    zh = language(lang) == "zh"
    with make_remote_server(
        store,
        origin,
        port,
        edit=edit,
        hours=hours,
        devices=devices,
        sender=sender,
        personal=personal,
        local=local,
        lang=lang,
    ) as server:
        if personal and on_ready is None:
            print(
                ("个人空间" if store.isolated else "共享项目，派发内容将写入项目记录")
                if zh
                else (
                    "Personal space"
                    if store.isolated
                    else "Shared project. Dispatches enter the project journal."
                ),
                flush=True,
            )
        if not origin and not local and on_ready is None:
            print(
                "正在检查 Tailscale 私网 HTTPS。证书的主机名会进入公开证书透明度日志。"
                if zh
                else "Checking private Tailscale HTTPS. The certificate hostname appears in public CT logs.",
                flush=True,
            )
        proxy = (
            nullcontext((server.origin, lambda: True))
            if origin or local
            else private_https(server.server_port, https_port, lang=lang)
        )
        with proxy as (external, alive):
            if not origin and not local:
                server.attach(external)
            thread = threading.Thread(target=server.serve_forever, args=(0.2,), daemon=True)
            thread.start()
            try:

                def stopped():
                    return stop_event is not None and stop_event.is_set()

                if not local:
                    try:
                        _check_route(server, lambda: alive() and not stopped(), lang)
                    except ValueError:
                        if stopped():
                            return
                        raise
                if stopped():
                    return
                from .stream import running as stream_session
                from .worker import worker_group

                with (
                    stream_session(store, personal and edit),
                    worker_group(
                        store,
                        workers or [],
                        adapters=adapters,
                        ollama_model=ollama_model,
                        provider_connections=provider_connections,
                    ) as running,
                ):
                    if on_ready is not None:
                        on_ready(server)
                    elif local:
                        _print_local(server, hours, zh, launch)
                    else:
                        _print_access(server, hours, lang)
                    next_plan_check = 0.0
                    while not stopped() and not server.finished():
                        if not alive() or not thread.is_alive() or not running():
                            raise ValueError(
                                "远程转发或执行器已停止，请检查后重新运行。"
                                if zh
                                else "Remote proxy or worker stopped. Check the computer and start a new session."
                            )
                        if server.planner is not None and time.monotonic() >= next_plan_check:
                            with server.lock:
                                if not stopped() and not server.finished():
                                    server.planner.tick()
                            next_plan_check = time.monotonic() + 1
                        if stop_event is None:
                            time.sleep(0.5)
                        else:
                            stop_event.wait(0.5)
            except KeyboardInterrupt:
                pass
            finally:
                server.shutdown()
                thread.join()
