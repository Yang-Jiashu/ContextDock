"""Loopback HTTP tests for the explicit, temporary phone sharing mode."""

import json
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection, HTTPSConnection
from ipaddress import IPv4Address
from threading import Barrier, Event, Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from contextdock.phone import make_phone_server
from contextdock.store import Store


class Client:
    def __init__(self, server, trust):
        self.trust = trust
        protocol = "https" if trust else "http"
        self.port = server.server_port
        self.origin = f"{protocol}://127.0.0.1:{self.port}"
        url = urlsplit(server.pair_url)
        assert url.geturl().split("#")[0] == self.origin + "/"
        self.ticket = parse_qs(url.fragment)["pair"][0]

    def request(self, path, token=None, body=None, headers=None):
        fields = {}
        if token:
            fields["Authorization"] = "Bearer " + token
        if body is not None:
            fields.update({"Origin": self.origin, "Content-Type": "application/json"})
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        for key, value in (headers or {}).items():
            if value is None:
                fields.pop(key, None)
            else:
                fields[key] = value
        if self.trust:
            client = HTTPSConnection("127.0.0.1", self.port, context=self.trust, timeout=5)
        else:
            client = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            client.request("GET" if body is None else "POST", path, body=body, headers=fields)
            response = client.getresponse()
            return response.status, response.read(), response.headers
        finally:
            client.close()

    def ok(self, *args, **kwargs):
        status, body, _ = self.request(*args, **kwargs)
        assert 200 <= status < 300, (status, body)
        return json.loads(body) if body else None

    def denied(self, *args, **kwargs):
        status, _, _ = self.request(*args, **kwargs)
        assert 400 <= status < 500, status

    def pair(self):
        return self.ok("/api/pair", self.ticket, {})


@pytest.fixture
def desktop(tmp_path):
    return Store(tmp_path, "codex", home=tmp_path / "journals")


@contextmanager
def sharing(tmp_path, *, trust=None, **options):
    store = Store(tmp_path, "phone", home=tmp_path / "journals")
    with make_phone_server(store, "127.0.0.1", 0, **options) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            yield Client(server, trust)
        finally:
            server.shutdown()
            worker.join(timeout=3)


@pytest.fixture
def writable(tmp_path):
    with sharing(tmp_path, edit=True) as client:
        auth = client.pair()
        assert auth["edit"] is True and auth["agent"] == "phone"
        yield client, auth["session"]


def test_only_static_shell_is_public(tmp_path, desktop):
    note = desktop.write("internal-journal-content-5d25")
    with sharing(tmp_path) as client:
        status, body, headers = client.request("/")
        assert status == 200 and b"ContextDock" in body
        assert note["body"].encode() not in body and client.ticket.encode() not in body
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert "img-src 'self'" in headers["Content-Security-Policy"]
        assert b'href="/frost-192.png"' in body and b'href="/frost-touch.png"' in body
        for icon in ("/frost-192.png", "/frost-touch.png", "/favicon.ico"):
            status, image, metadata = client.request(icon)
            assert status == 200 and image.startswith(b"\x89PNG")
            assert metadata["Content-Type"] == "image/png"
            assert metadata["Cache-Control"] == "no-store"
            assert client.request(icon, headers={"Host": "wrong.invalid"})[0] == 403
        for token in (None, "invalid", client.ticket):
            client.denied("/api/board", token)
        client.denied("/api/pair", "invalid", {})
        client.denied("/api/pair", client.ticket)
        for override in (
            {"Host": "wrong.invalid"},
            {"Origin": "http://wrong.invalid"},
            {"Origin": None},
            {"Content-Type": "text/plain"},
        ):
            client.denied("/api/pair", client.ticket, {}, headers=override)
        auth = client.pair()
        token = auth["session"]
        assert token and token != client.ticket
        assert datetime.fromisoformat(auth["expires_at"]).tzinfo is not None
        client.denied("/api/board", client.ticket)
        client.denied("/api/board", token, headers={"Host": "wrong.invalid"})
        client.denied("/api/board", token, headers={"Origin": "null"})
        status, raw, headers = client.request("/api/board", token)
        assert status == 200 and "no-store" in headers["Cache-Control"]
        result = json.loads(raw)
        assert result["notes"] == [note]
        assert result["phone"]["edit"] is False
        assert result["phone"]["agent"] == "phone"
        assert token.encode() not in raw and client.ticket.encode() not in raw


def test_pair_once_even_when_two_browsers_scan_together(tmp_path):
    with sharing(tmp_path) as client:
        barrier = Barrier(2, timeout=5)

        def pair(_):
            barrier.wait()
            return client.request("/api/pair", client.ticket, {})

        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(pair, range(2)))
        assert sum(status == 200 for status, *_ in responses) == 1
        assert sum(400 <= status < 500 for status, *_ in responses) == 1
        token = next(json.loads(body)["session"] for status, body, _ in responses if status == 200)
        client.ok("/api/board", token)
        client.denied("/api/disconnect", client.ticket, {})
        client.ok("/api/disconnect", token, {})
        client.denied("/api/board", token)
        client.denied("/api/pair", client.ticket, {})


def test_unused_pair_link_expires_before_session_lifetime(tmp_path, monkeypatch):
    now = time.monotonic
    with sharing(tmp_path, minutes=30) as client:
        monkeypatch.setattr(time, "monotonic", lambda: now() + 301)
        client.denied("/api/pair", client.ticket, {})


def test_edit_session_expires_for_reads_and_writes(writable, desktop, monkeypatch):
    client, token = writable
    now = time.monotonic
    monkeypatch.setattr(time, "monotonic", lambda: now() + 301)
    client.ok("/api/board", token)
    monkeypatch.setattr(time, "monotonic", lambda: now() + 1801)
    client.denied("/api/board", token)
    client.denied("/api/handoff", token, {"body": "too late", "request_id": "expired"})
    assert desktop.read()["revision"] == 0


def action(task, operation, **extra):
    return {"task_id": task["id"], "revision": task["revision"], "action": operation, **extra}


def test_read_only_default_forbids_edits(tmp_path, desktop):
    task = desktop.create_task("Read me")
    with sharing(tmp_path) as client:
        auth = client.pair()
        token = auth["session"]
        assert auth["edit"] is False
        client.denied("/api/handoff", token, {"body": "report", "request_id": "read-only"})
        client.denied("/api/task", token, action(task, "claim"))
        assert client.ok("/api/board", token)["tasks"] == [task]
        assert desktop.read()["revision"] == task["revision"]


def test_phone_handoff_round_trip_and_concurrent_retries(writable, desktop):
    client, token = writable
    data = {
        "body": "请检查第二页的中文搜索结果。",
        "to_agent": "codex",
        "files": ["tests/搜索.py"],
        "task_title": "添加回归测试",
        "request_id": "phone-001",
    }
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: client.ok("/api/handoff", token, data), range(2)))
    client.denied("/api/handoff", token, {**data, "body": "different"})
    state = desktop.read()
    assert state["revision"] == 2
    (task,) = state["tasks"]
    assert task["title"] == data["task_title"]
    note = desktop.get("task", task["id"])["note"]
    assert note["agent"] == "phone" and note["kind"] == "handoff"
    for field in ("to_agent", "files", "body"):
        assert note[field] == data[field]
    desktop.change_task(task["id"], "claim")
    assert client.ok("/api/board", token)["tasks"][0]["owner"] == "codex"


def test_task_revision_prevents_stale_actions(writable, desktop):
    client, token = writable
    task = desktop.create_task("Check settings")
    client.ok("/api/task", token, action(task, "claim"))
    first = desktop.get("task", task["id"])["task"]
    assert first["owner"] == "phone"
    client.ok("/api/task", token, action(first, "release"))
    reopened = desktop.get("task", task["id"])["task"]
    client.denied("/api/task", token, action(task, "claim"))
    client.ok("/api/task", token, action(reopened, "claim"))
    # Even though the same actor owns this task again, its old form is stale.
    client.denied("/api/task", token, action(first, "finish", summary="obsolete"))
    current = desktop.get("task", task["id"])["task"]
    client.denied("/api/task", token, action(current, "finish"))
    client.ok("/api/task", token, action(current, "finish", summary="已通过"))
    done = desktop.get("task", task["id"])["task"]
    assert done["status"] == "done" and done["summary"] == "已通过"


def test_phone_cannot_take_over_or_override_overlap(writable, desktop):
    client, token = writable
    first = desktop.create_task("API", files=["api.py"])
    owned = desktop.change_task(first["id"], "claim")
    other = desktop.create_task("Docs", files=["api.py"])
    for data in (
        action(owned, "release"),
        action(owned, "finish", summary="fake"),
        action(owned, "release", agent="codex"),
        action(other, "claim"),
        action(other, "claim", allow_overlap=True),
    ):
        client.denied("/api/task", token, data)
    assert desktop.read()["revision"] == other["revision"]


def test_invalid_requests_never_touch_the_journal(writable, desktop):
    client, token = writable
    task = desktop.create_task("Review")
    valid = {"body": "ready", "request_id": "phone-002"}
    for body in (
        b'{"body":"a","body":"b","request_id":"repeated"}',
        b"not-json",
        b"[]",
        b"\xff",
        json.dumps(valid).encode() + b" " * 32769,
        {"body": "no retry identifier"},
        {**valid, "request_id": None},
        {**valid, "agent": "codex"},
        {**valid, "files": ["../outside"]},
        {**valid, "body": "   "},
    ):
        client.denied("/api/handoff", token, body)
    client.denied("/api/handoff", None, valid)
    client.denied("/api/handoff", client.ticket, valid)
    client.denied("/api/handoff", token, valid, headers={"Origin": None})
    client.denied("/api/handoff", token, valid, headers={"Origin": "http://wrong.invalid"})
    for body in (
        {"action": "claim", "task_id": task["id"]},
        action(task, "delete"),
        action(task, "claim", revision=True),
        action(task, "claim", task_id=True),
        action(task, "claim", task_id=2**65),
        action(task, "claim", agent="claude"),
    ):
        client.denied("/api/task", token, body)
    assert desktop.read()["revision"] == task["revision"]


def test_new_share_does_not_accept_credentials_from_earlier_session(tmp_path, desktop):
    with sharing(tmp_path, edit=True) as previous:
        old = previous.pair()["session"]
        previous.ok("/api/disconnect", old, {})
        previous.denied("/api/handoff", old, {"body": "revoked", "request_id": "old"})
    with sharing(tmp_path, edit=True) as current:
        current.denied("/api/pair", previous.ticket, {})
        current.pair()
        current.denied("/api/board", old)
        current.denied("/api/handoff", old, {"body": "revoked", "request_id": "old"})
        assert desktop.read()["revision"] == 0


def test_conditional_refresh_requires_valid_session_and_sees_task_changes(writable, desktop):
    client, token = writable
    task = desktop.create_task("Refresh me")
    status, _, headers = client.request("/api/board", token)
    assert status == 200 and headers["ETag"]
    conditional = {"If-None-Match": headers["ETag"]}
    client.denied("/api/board", headers=conditional)
    assert client.request("/api/board", token, headers=conditional)[:2] == (304, b"")
    updated = desktop.change_task(task["id"], "claim")
    status, body, fresh = client.request("/api/board", token, headers=conditional)
    assert status == 200 and fresh["ETag"] != headers["ETag"]
    assert json.loads(body)["tasks"] == [updated]
    client.ok("/api/disconnect", token, {})
    client.denied("/api/board", token, headers={"If-None-Match": fresh["ETag"]})


def test_https_pairing_verifies_certificate_and_scheme(tmp_path, desktop):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    # A test certificate trusted only by this client in this temporary project.
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Local test")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .serial_number(x509.random_serial_number())
        .public_key(key.public_key())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(minutes=5))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(IPv4Address("127.0.0.1"))]), False
        )
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    certificate, private = tmp_path / "test.crt", tmp_path / "test.key"
    certificate.write_bytes(cert.public_bytes(pem))
    private.write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(certificate, private)
    trust = ssl.create_default_context(cafile=certificate)
    with sharing(tmp_path, tls=server, trust=trust) as client:
        wrong = {"Origin": client.origin.replace("https:", "http:")}
        client.denied("/api/pair", client.ticket, {}, headers=wrong)
        token = client.pair()["session"]
        message = desktop.write("Both devices use HTTPS")
        assert client.ok("/api/board", token)["notes"] == [message]


def test_phone_server_requires_dedicated_agent_and_limited_lifetime(tmp_path, desktop):
    with pytest.raises(ValueError):
        make_phone_server(desktop, edit=True)
    phone = Store(tmp_path, "phone", home=tmp_path / "journals")
    for minutes in (4, 241):
        with pytest.raises(ValueError):
            make_phone_server(phone, minutes=minutes)


def test_cli_phone_uses_fixed_agent_and_defaults(monkeypatch, tmp_path):
    import contextdock.phone as module
    from contextdock.cli import main

    calls = []

    def capture(store, **options):
        calls.append((store.agent, options))

    monkeypatch.setattr(module, "serve_phone", capture)
    flags = ["--project", str(tmp_path), "--home", str(tmp_path / "journals"), "--agent", "codex"]
    assert main([*flags, "phone"]) == 0
    assert calls[0][0] == "phone"
    options = calls[0][1]
    assert options["minutes"] == 30 and options["port"] == 0 and not options["edit"]
    assert main([*flags, "--lang", "zh", "phone", "--minutes", "45", "--edit"]) == 0
    options = calls[1][1]
    assert options["edit"] and options["minutes"] == 45 and options["lang"] == "zh"


def test_invalid_phone_cli_never_starts_server(tmp_path, capsys):
    from contextdock.cli import main

    flags = ["--project", str(tmp_path), "--home", str(tmp_path / "journals"), "phone"]
    for args in (
        ["--host", "0.0.0.0"],
        ["--cert", "test.crt"],
        ["--key", "test.key"],
        ["--host", "192.168.1.15", "--minutes", "241"],
    ):
        assert main([*flags, *args]) == 1
        output = capsys.readouterr()
        assert "contextdock:" in output.err and not output.out


def test_foreground_command_waits_for_disconnect_acknowledgement(tmp_path, monkeypatch):
    from contextdock.phone import PhoneRequest

    entered, release = Event(), Event()
    response = PhoneRequest._respond

    def slow_response(handler, status, data, **options):
        if handler.path == "/api/disconnect":
            entered.set()
            assert release.wait(5)
        return response(handler, status, data, **options)

    monkeypatch.setattr(PhoneRequest, "_respond", slow_response)
    store = Store(tmp_path, "phone", home=tmp_path / "journals")
    with make_phone_server(store) as server:
        server.timeout = 0.02

        def foreground():
            while not server.finished() and not release.is_set():
                server.handle_request()

        worker = Thread(target=foreground, daemon=True)
        worker.start()
        client = Client(server, None)
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                token = client.pair()["session"]
                ack = pool.submit(client.ok, "/api/disconnect", token, {})
                assert entered.wait(5)
                assert not server.finished()
                client.denied("/api/board", token)
            finally:
                release.set()
                worker.join(timeout=3)
            assert ack.result(timeout=3) == {"disconnected": True}
