"""Remote HTTP contracts behind a simulated proxy. No external traffic or model calls."""

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from threading import Barrier, Thread

import pytest

from contextdock.remote import https_origin, make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease

HOST = "computer.example:8443"
ORIGIN = "https://" + HOST


class FakeSender:
    public_key = "temporary-public-key"

    def __init__(self):
        self.sent = []
        self.result = "sent"

    def validate(self, subscription):
        if not isinstance(subscription, dict) or subscription.get("endpoint") not in ("A", "B"):
            raise ValueError("Invalid test subscription")
        return {"endpoint": subscription["endpoint"]}

    def send(self, subscription, payload, *, ttl):
        assert ttl == 300
        self.sent.append((subscription["endpoint"], payload))
        return self.result


class Browser:
    """One cookie jar. Connect only to loopback, preserving the external Host."""

    def __init__(self, server):
        self.port = server.server_port
        self.host = server.authority or HOST
        self.origin = server.origin or ORIGIN
        self.cookie = ""

    def request(self, path, data=None, *, headers=None):
        fields = {"Host": self.host, "X-Forwarded-Host": self.host, "X-Forwarded-Proto": "https"}
        if self.cookie:
            fields["Cookie"] = self.cookie
        if data is not None:
            fields.update({"Origin": self.origin, "Content-Type": "application/json"})
            if not isinstance(data, bytes):
                data = json.dumps(data).encode()
        for key, value in (headers or {}).items():
            if value is None:
                fields.pop(key, None)
            else:
                fields[key] = value
        client = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            client.request("GET" if data is None else "POST", path, data, fields)
            result = client.getresponse()
            return result.status, result.read(), result.headers
        finally:
            client.close()

    def api(self, path, data=None, *, expect=200, headers=None):
        status, payload, _ = self.request("/api/" + path, data, headers=headers)
        assert status == expect, (path, status, payload)
        return json.loads(payload)

    def pair(self, code, *, headers=None):
        status, raw, headers = self.request("/api/pair", {"code": code}, headers=headers)
        assert status == 200 and json.loads(raw) == {"paired": True}
        (cookie,) = SimpleCookie(headers["Set-Cookie"]).values()
        assert cookie.key.startswith("__Host-contextdock")
        assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Strict"
        assert cookie["path"] == "/" and not cookie["domain"] and int(cookie["max-age"]) > 0
        assert cookie.value.encode() not in raw
        self.cookie = cookie.key + "=" + cookie.value
        return self


@contextmanager
def remote(store, *, origin=ORIGIN, **options):
    with make_remote_server(store, origin=origin, sender=FakeSender(), **options) as server:
        assert server.server_address[0] == "127.0.0.1"
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=3)


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "demo"
    folder.mkdir()
    return tuple(
        Store(folder, name, home=tmp_path / "state") for name in ("phone", "reviewer", "codex")
    )


@pytest.fixture
def live(project):
    with remote(project[0], edit=True, devices=2) as server:
        yield server


def ref(task):
    return {"task_id": task["id"], "revision": task["revision"]}


def subscription(endpoint):
    return {"subscription": {"endpoint": endpoint}, "lang": "zh"}


def test_board_identity_changes_even_with_matching_revisions(tmp_path):
    stores = []
    for name in ("Alpha", "Beta"):
        folder = tmp_path / name
        folder.mkdir()
        store = Store(folder, "phone", home=tmp_path / "app")
        store.create_task(name)
        stores.append(store)
    with remote(stores[0], edit=True) as old:
        first = Browser(old).pair(old.codes[0])
        previous = first.request("/api/board")[2]["ETag"]
    with remote(stores[1], edit=True) as current:
        second = Browser(current).pair(current.codes[0])
        assert old.scope != current.scope
        headers = {"If-None-Match": previous}
        board = second.api("board", headers=headers)
        assert board["tasks"][0]["title"] == "Beta"
        assert board["phone"]["scope"] == current.scope
        headers["X-ContextDock-Scope"] = old.scope
        second.api("board", headers=headers, expect=412)
        # A previously active personal app should clear even when the same
        # address now hosts the project-only board.
        second.api("personal", headers=headers, expect=412)
        second.api("personal/add", {}, headers=headers, expect=412)
        second.api(
            "task", {"action": "claim", "task_id": 1, "revision": 1}, headers=headers, expect=412
        )
        assert stores[1].get("task", 1)["task"]["status"] == "open"


def test_scoped_browser_requires_the_rendered_service_even_for_an_open_dialog(project):
    phone = project[0]
    with remote(phone, edit=True, personal=True) as server:
        app = Browser(server)
        for path in ("/", "/board"):
            assert f'data-service-scope="{server.scope}"'.encode() in app.request(path)[1]
        headers = {"X-ContextDock-Scope": server.scope}
        wrong = {"X-ContextDock-Scope": "previous"}
        code = server.codes[0]
        app.api("pair", {"code": code}, headers=wrong, expect=412)
        app.pair(code, headers=headers)
        assert app.api("personal", headers=headers)["phone"]["scope"] == server.scope
        item = {"title": "Sample", "due_at": None, "request_id": "create-one"}
        for stale in (wrong, None):
            app.api("board", headers=stale, expect=412)
            app.api("personal", headers=stale, expect=412)
            app.api("handoff", {"body": "wrong project"}, headers=stale, expect=412)
            app.api("personal/add", item, headers=stale, expect=412)
            app.api("disconnect", {}, headers=stale, expect=412)
        assert not app.api("personal", headers=headers)["todos"]
        assert not app.api("board", headers=headers)["notes"]
        app.api("personal/add", item, headers=headers)
        assert len(app.api("personal", headers=headers)["todos"]) == 1
        app.api("disconnect", {}, headers=headers)
        assert not server._scoped_sessions
        replacement = Browser(server).pair(server.codes[0], headers=headers)
        label = replacement.api("personal", headers=headers)["phone"]["device_label"]
        assert server.revoke_device(label)
        replacement.api("personal", headers=headers, expect=401)
        assert not server._scoped_sessions


def test_https_origin_and_limits(project):
    assert https_origin(ORIGIN + "/") == ORIGIN
    for invalid in (
        "http://computer.example",
        "https://computer.example/path",
        "https://account@computer.example",
        ORIGIN + "?query",
        ORIGIN + "#fragment",
        "https://computer.example:0",
    ):
        with pytest.raises(ValueError):
            https_origin(invalid)
    with pytest.raises(ValueError):
        make_remote_server(project[1], ORIGIN, sender=FakeSender())
    for bad in ({"hours": 0}, {"hours": 169}, {"devices": 0}, {"devices": 6}, {"port": -1}):
        with pytest.raises(ValueError):
            make_remote_server(project[0], ORIGIN, sender=FakeSender(), **bad)


def test_service_is_inactive_until_attached_to_one_origin(project):
    with remote(project[0], origin=None) as server:
        browser = Browser(server)
        assert browser.request("/")[0] == 403
        browser.api("pair", {"code": server.codes[0]}, expect=403)
        server.attach(ORIGIN)
        assert browser.request("/")[0] == 200
        with pytest.raises(ValueError):
            server.attach("https://second.example")


def test_only_shell_and_static_assets_are_public(live, project):
    note = project[1].write("private-99e0e")
    client = Browser(live)
    for path in (
        "/",
        "/health",
        "/sw.js",
        "/manifest.webmanifest",
        "/icon-192.png",
        "/icon-512.png",
        "/frost-192.png",
        "/frost-512.png",
        "/frost-touch.png",
        "/frost-maskable.png",
        "/frost-badge.png",
        "/favicon.ico",
    ):
        status, body, headers = client.request(path)
        assert status == 200 and body
        assert note["body"].encode() not in body
        assert not any(code.encode() in body for code in live.codes)
        assert headers["Cache-Control"] == "no-store"
        assert headers["Referrer-Policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        if path.endswith((".png", ".ico")):
            assert headers["Content-Type"] == "image/png" and body.startswith(b"\x89PNG")
        if path == "/":
            assert b'href="/frost-192.png"' in body and b'href="/frost-touch.png"' in body
    client.api("board", expect=401)
    for path in ("preview", "task", "assign", "dispatch", "push/test", "push/subscribe", "handoff"):
        client.api(path, {}, expect=401)
    code = live.codes[0]
    for fields in (
        {"Origin": "null"},
        {"Origin": None},
        {"Origin": "https://computer.example"},
        {"Host": "alias.example"},
        {"X-Forwarded-Proto": "http"},
        {"X-Forwarded-Host": "alias.example"},
    ):
        client.api("pair", {"code": code}, headers=fields, expect=403)
    client.api("pair", {"code": code}, headers={"Content-Type": "text/plain"}, expect=415)
    client.api("pair", b'{"code":1,"code":2}', expect=400)
    client.api("pair", b" " * 32769, expect=413)
    client.pair(code)
    assert client.api("board")["notes"] == [note]
    client.api("board", headers={"Cookie": f"{client.cookie}; {client.cookie}"}, expect=401)
    client.api("board", headers={"Origin": "https://alias.example"}, expect=403)
    client.api(
        "handoff", {"body": "silent", "request_id": "1"}, headers={"Origin": None}, expect=403
    )
    assert project[1].revision() == note["id"]


def test_one_pairing_code_cannot_be_consumed_twice(live):
    code, second = live.codes
    barrier = Barrier(2, timeout=5)

    def pair(_):
        barrier.wait()
        return Browser(live).request("/api/pair", {"code": code})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(pair, range(2)))
    assert sorted(status for status, *_ in results) == [200, 401]
    assert len(live.sessions) == 1 and live.codes == [second]
    assert all(("Set-Cookie" in h) == (s == 200) for s, _, h in results)
    Browser(live).pair(second)


def test_wrong_code_throttle_and_distinct_deadlines(live, monkeypatch):
    client = Browser(live)
    now = time.monotonic
    code, second = live.codes
    for _ in range(8):
        client.api("pair", {"code": "invalid"}, expect=401)
    client.api("pair", {"code": code}, expect=429)
    monkeypatch.setattr(time, "monotonic", lambda: now() + 61)
    client.pair(code)
    client.api("pair", {"code": second}, expect=400)
    monkeypatch.setattr(time, "monotonic", lambda: now() + 601)
    Browser(live).api("pair", {"code": second}, expect=410)
    client.api("board")
    monkeypatch.setattr(time, "monotonic", lambda: now() + 86401)
    assert live.finished()
    client.api("board", expect=401)
    client.api("handoff", {"body": "late", "request_id": "1"}, expect=401)


def test_new_project_does_not_accept_other_cookie_or_data(live, project, tmp_path):
    other = tmp_path / "other" / "demo"
    other.mkdir(parents=True)
    project[1].write("private project")
    first = Browser(live).pair(live.codes[0])
    with remote(Store(other, "phone", home=tmp_path / "state"), edit=True) as server:
        client = Browser(server)
        client.cookie = first.cookie
        client.api("board", expect=401)
        client.api("handoff", {"body": "cross-project", "request_id": "1"}, expect=401)
        client.pair(server.codes[0])
        assert client.api("board")["notes"] == []
    assert len(first.api("board")["notes"]) == 1


def test_read_only_can_manage_own_push_but_never_edit(project):
    phone, worker, _ = project
    task = worker.create_task("Check", to_agent=worker.agent)
    with remote(phone) as server, _lease(worker, "codex"):
        client = Browser(server).pair(server.codes[0])
        assert client.api("board")["phone"]["edit"] is False
        for path, data in (
            ("handoff", {"body": "new", "request_id": "1"}),
            ("task", {**ref(task), "action": "claim"}),
            ("assign", {**ref(task), "to_agent": "codex"}),
            ("preview", ref(task)),
            ("dispatch", dispatch(task)),
        ):
            client.api(path, data, expect=403)
        assert worker.claim_dispatch() is None
        assert worker.revision() == task["revision"]
        client.api("push/subscribe", subscription("A"))
        client.api("push/test", {})
        assert server.sender.sent[0][0] == "A"


def test_devices_have_independent_push_and_disconnect(live, project):
    first, second = [Browser(live).pair(code) for code in live.codes.copy()]
    assert first.cookie != second.cookie
    tag = first.request("/api/board")[2]["ETag"]
    conditional = {"If-None-Match": tag}
    assert first.request("/api/board", headers=conditional)[:2] == (304, b"")
    first.api("push/subscribe", subscription("missing"), expect=409)
    first.api("push/subscribe", subscription("A"))
    assert first.api("board", headers=conditional)["phone"]["subscribed"]
    assert not second.api("board")["phone"]["subscribed"]
    first.api("push/test", {})
    assert "测试" in live.sender.sent.pop()[1]["body"]
    first.api("push/unsubscribe", {})
    first.api("push/test", {}, expect=502)
    assert not live.sender.sent
    first.api("push/subscribe", subscription("A"))
    second.api("push/subscribe", subscription("B"))
    status, _, headers = first.request("/api/disconnect", {})
    assert status == 200 and "Max-Age=0" in headers["Set-Cookie"]
    first.api("board", expect=401, headers=conditional)
    first.api("push/test", {}, expect=401)
    second.api("board")
    worker = project[1]
    task = worker.create_task("confidential-title")
    worker.change_task(task["id"], "claim")
    worker.change_task(task["id"], "finish", "confidential-summary")
    live.notifications.poll()
    assert len(live.sender.sent) == 1
    endpoint, payload = live.sender.sent[0]
    assert endpoint == "B" and payload["task_id"] == task["id"]
    assert "confidential" not in json.dumps(payload)
    assert payload["scope"] == live.scope
    live.sender.result = "gone"
    second.api("push/test", {}, expect=502)
    assert second.api("board")["phone"]["subscribed"] is False
    second.api("disconnect", {})
    assert live.finished()


def dispatch(task, engine="codex"):
    return {**ref(task), "engine": engine}


def test_assignment_is_not_execution_and_dispatch_is_claimed_once(live, project):
    _, worker, other = project
    client = Browser(live).pair(live.codes[0])
    body = {
        "body": "需要核对第 2 页。",
        "request_id": "handoff-1",
        "task_title": "检查分页",
        "files": ["src/index.py"],
    }
    message = client.api("handoff", body)
    assert client.api("handoff", body) == message
    task = message["task"]
    assigned = client.api("assign", {**ref(task), "to_agent": worker.agent})
    assert assigned["to_agent"] == worker.agent
    client.api("dispatch", dispatch(assigned), expect=409)
    tag = client.request("/api/board")[2]["ETag"]
    with _lease(worker, "codex"), _lease(other, "claude"):
        board = client.api("board", headers={"If-None-Match": tag})
        assert any(a["name"] == worker.agent and a["worker"] for a in board["agents"])
        assert worker.claim_dispatch() is None
        client.api("assign", {**ref(task), "to_agent": other.agent}, expect=409)
        preview = client.api("preview", ref(assigned))
        assert preview["task"] == assigned and preview["note"] == message["note"]
        assert preview["engine"] == "codex"
        client.api("dispatch", ref(assigned), expect=409)
        client.api("dispatch", dispatch(assigned, None), expect=409)
        client.api("dispatch", dispatch(assigned, "claude"), expect=409)
        client.api("dispatch", {**dispatch(assigned), "device": "another"}, expect=409)
        assert worker.claim_dispatch() is None
        sent = client.api("dispatch", dispatch(assigned))
        assert client.api("board")["tasks"][0]["dispatched"]
        client.api("dispatch", dispatch(assigned), expect=409)
        client.api("dispatch", dispatch(sent), expect=409)
        assert other.claim_dispatch() is None
        with ThreadPoolExecutor(2) as pool:
            jobs = list(pool.map(lambda _: worker.claim_dispatch(), range(2)))
        assert jobs.count(None) == 1
        claimed = next(job for job in jobs if job)
        assert claimed["task"]["owner"] == worker.agent
        assert claimed["note"] == message["note"]
        client.api("assign", {**ref(claimed["task"]), "to_agent": other.agent}, expect=409)
        client.api("task", {**ref(claimed["task"]), "action": "release"}, expect=409)


def test_device_revocation_leaves_other_device_queue_intact(live, project):
    _, worker, _ = project
    first, second = [Browser(live).pair(code) for code in live.codes.copy()]
    with _lease(worker, "codex"):
        for browser in (first, second):
            task = worker.create_task("Review", to_agent=worker.agent)
            browser.api("dispatch", dispatch(task))
        before = second.request("/api/board")[2]["ETag"]
        first.api("disconnect", {})
        state = second.api("board", headers={"If-None-Match": before})
        assert [t["id"] for t in state["tasks"] if t["dispatched"]] == [task["id"]]
        assert worker.claim_dispatch()["task"]["id"] == task["id"]
        assert worker.claim_dispatch() is None


def test_reassigning_or_claiming_cancels_pending_dispatch(live, project):
    _, worker, other = project
    client = Browser(live).pair(live.codes[0])
    with _lease(worker, "codex"), _lease(other, "claude"):
        task = worker.create_task("Queued", to_agent=worker.agent)
        queued = client.api("dispatch", dispatch(task))
        changed = client.api("assign", {**ref(queued), "to_agent": other.agent})
        assert worker.claim_dispatch() is None
        assert other.claim_dispatch() is None
        redirected = client.api("dispatch", dispatch(changed, "claude"))
        claimed = client.api("task", {**ref(redirected), "action": "claim"})
        assert claimed["owner"] == "phone"
        client.api("task", {**ref(claimed), "action": "release"})
        assert other.claim_dispatch() is None


def test_dispatch_expires_without_changing_task(live, project, monkeypatch):
    _, worker, _ = project
    client = Browser(live).pair(live.codes[0])
    now = time.time
    with _lease(worker, "codex"):
        task = worker.create_task("Expire", to_agent=worker.agent)
        queued = client.api("dispatch", dispatch(task))
        tag = client.request("/api/board")[2]["ETag"]
        monkeypatch.setattr(time, "time", lambda: now() + 121)
        board = client.api("board", headers={"If-None-Match": tag})
        assert not board["tasks"][0]["dispatched"]
        assert worker.claim_dispatch() is None
        assert worker.get("task", task["id"])["task"] == queued


def test_shutdown_cancels_unclaimed_dispatches(project):
    phone, worker, _ = project
    with _lease(worker, "codex"):
        with remote(phone, edit=True) as server:
            client = Browser(server).pair(server.codes[0])
            task = worker.create_task("Review", to_agent=worker.agent)
            client.api("dispatch", dispatch(task))
        assert worker.claim_dispatch() is None


def test_worker_engine_change_requires_new_confirmation(live, project):
    _, worker, _ = project
    client = Browser(live).pair(live.codes[0])
    handoff = worker.handoff("Private context", to_agent=worker.agent, task_title="Task title")
    task = handoff["task"]
    with _lease(worker, "codex"):
        preview = client.api("preview", ref(task))
        assert preview["engine"] == "codex" and preview["note"] == handoff["note"]
        client.api("dispatch", dispatch(task), expect=409)
    with _lease(worker, "claude"):
        request = dispatch(task, "claude")
        client.api("dispatch", {**request, "handoff_digest": preview["handoff_digest"]}, expect=409)
        assert worker.claim_dispatch() is None
        shown = client.api("preview", ref(task))
        client.api("dispatch", {**request, "handoff_digest": shown["handoff_digest"]})
    with _lease(worker, "codex"):
        assert worker.claim_dispatch() is None


def test_completed_result_requires_session_and_survives_read_only_mode(project):
    phone, worker, _ = project
    task = worker.create_task("Check board")
    data = {"task_id": task["id"]}
    with remote(phone) as server:
        client = Browser(server)
        client.api("result", data, expect=401)
        client.pair(server.codes[0])
        client.api("result", data, expect=409)
        worker.change_task(task["id"], "claim")
        result = worker.change_task(task["id"], "finish", "已验证")
        assert client.api("result", data) == result
        client.api("disconnect", {})
        client.api("result", data, expect=401)


def test_conflicting_files_cannot_be_forced_or_claimed_after_revocation(live, project):
    _, worker, other = project
    client = Browser(live).pair(live.codes[0])
    task = worker.create_task("Review", files=["docs/readme.md"], to_agent=worker.agent)
    active = other.create_task("Update docs", files=["./docs/readme.md"])
    other.change_task(active["id"], "claim")
    with _lease(worker, "codex"):
        client.api("dispatch", {**dispatch(task), "allow_overlap": True}, expect=409)
        client.api("dispatch", dispatch(task))
        assert worker.claim_dispatch() is None
        client.api("disconnect", {})
        other.change_task(active["id"], "release")
        assert worker.claim_dispatch() is None
        assert worker.get("task", task["id"])["task"]["status"] == "open"


def test_same_hostname_distinct_ports_can_share_one_browser(live, project, tmp_path):
    other = tmp_path / "second"
    other.mkdir()
    second_store = Store(other, "phone", home=tmp_path / "state")
    project[1].write("Project one")
    second_store.write("Project two")
    with remote(second_store, origin="https://computer.example:9443") as server:
        first = Browser(live).pair(live.codes[0])
        second = Browser(server).pair(server.codes[0])
        assert first.cookie.split("=")[0] != second.cookie.split("=")[0]
        # Cookies are sent for the whole host. A browser can send both on either port.
        jar = {"Cookie": first.cookie + "; " + second.cookie}
        assert first.api("board", headers=jar)["notes"][0]["body"] == "Project one"
        assert second.api("board", headers=jar)["notes"][0]["body"] == "Project two"
        first.api("disconnect", {}, headers=jar)
        first.api("board", headers=jar, expect=401)
        assert second.api("board", headers=jar)["notes"][0]["body"] == "Project two"


def test_disconnect_retries_dispatch_cleanup_after_database_lock(live, project, monkeypatch):
    phone, worker, _ = project
    client = Browser(live).pair(live.codes[0])

    def busy(device):
        raise sqlite3.OperationalError("busy")

    with _lease(worker, "codex"):
        task = worker.create_task("Queued before disconnect", to_agent=worker.agent)
        client.api("dispatch", dispatch(task))
        with monkeypatch.context() as patch:
            patch.setattr(phone, "revoke_dispatches", busy)
            client.api("disconnect", {}, expect=503)
        # Releasing the lock lets the same device complete the interrupted operation.
        client.api("disconnect", {})
        client.api("board", expect=401)
        assert worker.claim_dispatch() is None


def test_stdio_dispatch_requires_exact_instance_and_rejects_remote_commands(live, project):
    phone, reviewer, _ = project
    browser = Browser(live).pair(live.codes[0])
    task = phone.create_task("Review the specification", to_agent=reviewer.agent)
    with _lease(reviewer, "stdio"):
        old = browser.api("preview", ref(task))
    with _lease(reviewer, "stdio"):
        preview = browser.api("preview", ref(task))
        assert preview["model"] == reviewer.agent and preview["engine"] == "stdio"
        request = dispatch(task, "stdio")
        browser.api("dispatch", request, expect=409)
        browser.api("dispatch", {**request, "model_id": old["model_id"]}, expect=409)
        request["model_id"] = preview["model_id"]
        browser.api("dispatch", {**request, "adapter": "/tmp/agent.py"}, expect=409)
        assert reviewer.claim_dispatch() is None
        browser.api("dispatch", request)
        assert reviewer.claim_dispatch()["task"]["id"] == task["id"]


def test_codex_gateway_requires_current_endpoint_and_device_review(live, project, monkeypatch):
    from contextdock import codex_gateway, conversations

    phone, worker, author = project
    monkeypatch.setenv("CONTEXTDOCK_CODEX_BASE_URL", "http://127.0.0.1:1234/private/v1")
    monkeypatch.setenv("CONTEXTDOCK_CODEX_MODEL", "fixture-model")
    monkeypatch.setenv("CONTEXTDOCK_CODEX_API_KEY", "test-token-only")
    command = codex_gateway.configured(["codex"])
    clients = [Browser(live).pair(code) for code in live.codes[:2]]
    task = author.handoff("Reference text", to_agent=worker.agent, task_title="Review")["task"]
    fields = {
        "text": "Check",
        "agent": worker.agent,
        "thread_id": None,
        "memory_ids": [],
        "lang": "en",
    }
    with _lease(worker, "codex", model=command):
        shown = clients[0].api("preview", ref(task))
        assert shown["model"] == "127.0.0.1:1234 · fixture-model"
        assert "test-token-only" not in str(shown) and "private/v1" not in str(shown)
        chat = conversations.preview(phone, **fields)
        assert chat["model"] == shown["model"] and chat["model_id"] == shown["model_id"]
        request = {**dispatch(task), "handoff_digest": shown["handoff_digest"]}
        clients[0].api("dispatch", request, expect=409)
        request["model_id"] = shown["model_id"]
        clients[1].api("dispatch", request, expect=409)
        clients[0].api("dispatch", {**request, "base_url": "http://example.invalid"}, expect=409)
        assert worker.claim_dispatch() is None
        clients[0].api("dispatch", request)
        assert worker.claim_dispatch()["note"]["body"] == "Reference text"
    with _lease(worker, "codex"), pytest.raises(ValueError, match="changed"):
        conversations.send(
            phone, **fields, digest=chat["digest"], device="phone", request_id="send"
        )


def test_web_push_receipt_bound_to_latest_test_and_subscription(live):
    a, b = [Browser(live).pair(code) for code in live.codes.copy()]
    a.api("push/subscribe", subscription("A"))
    b.api("push/subscribe", subscription("B"))
    a.api("push/test", {"receipt": True})
    stale = live.sender.sent[-1][1]["probe"]
    a.api("push/test", {"receipt": True})
    payload = live.sender.sent[-1][1]
    assert payload["scope"] == live.scope
    probe = {"probe": payload["probe"]}
    a.api("push/receipt", {"probe": stale}, expect=409)
    b.api("push/receipt", probe, expect=409)
    a.api("push/receipt", probe)
    a.api("push/receipt", probe, expect=409)
    a.api("push/unsubscribe", {})
    a.api("push/receipt", probe, expect=409)
