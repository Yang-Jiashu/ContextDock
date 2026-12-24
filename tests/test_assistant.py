"""End-to-end personal API contracts, using localhost and a synthetic worker lease."""

import shutil
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest

from contextdock import assistant, notifications, reminders, remote
from contextdock.cli import main
from contextdock.store import Store
from contextdock.worker import _lease

API = "/api/personal"
ORIGIN = "https://assistant.example:8443"
MEMORY = {"body": "偏好中文答复", "request_id": "memory-001"}
TODO = {"title": "打电话", "due_at": None, "request_id": "todo-001"}


@contextmanager
def session(store, *, local=True, personal=True, edit=True):
    # For HTTPS, mimic a private proxy forwarding the external Host to loopback.
    with remote.make_remote_server(
        store,
        None if local else ORIGIN,
        local=local,
        personal=personal,
        edit=edit,
        sender=SimpleNamespace(public_key="test-key"),
    ) as server:
        backend = f"http://127.0.0.1:{server.server_port}"
        assert server.server_address[0] == "127.0.0.1"
        assert server.origin == (backend if local else ORIGIN)
        headers = {"Host": server.authority, "Origin": server.origin}
        if not local:
            headers.update({"X-Forwarded-Host": server.authority, "X-Forwarded-Proto": "https"})
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url=backend, headers=headers, trust_env=False) as client:
                yield server, client
        finally:
            server.shutdown()
            thread.join(timeout=3)


def pair(server, client):
    code = server.codes[0]
    reply = client.post("/api/pair", json={"code": code}).raise_for_status()
    if server.local:
        assert "set-cookie" not in reply.headers
        token = reply.json()["session"]
        assert token and reply.json()["paired"]
        wrong = {"Cookie": f"__Host-contextdock-{server.server_port}={token}"}
        client.headers["Authorization"] = "Bearer " + token
    else:
        assert reply.json() == {"paired": True}
        (cookie,) = SimpleCookie(reply.headers["set-cookie"]).values()
        assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Strict"
        assert cookie.key.startswith("__Host-") and cookie["path"] == "/" and not cookie["domain"]
        wrong = {"Authorization": "Bearer " + cookie.value}
        client.headers["Cookie"] = cookie.key + "=" + cookie.value
    with httpx.Client(base_url=client.base_url, trust_env=False) as visitor:
        wrong["Host"] = server.authority
        assert (
            visitor.get(API if server.personal else "/api/board", headers=wrong).status_code == 401
        )
        wrong["Origin"] = server.origin
        assert visitor.post("/api/pair", json={"code": code}, headers=wrong).status_code == 401


@pytest.fixture
def private(tmp_path):
    return assistant.workspace(None, tmp_path / "home")


def post(client, action, data):
    return client.post(f"{API}/{action}", json=data).raise_for_status().json()


@pytest.mark.parametrize("local", [True, False])
def test_assistant_authentication_and_revocation(private, local):
    with session(private, local=local) as (server, client):
        for path in ("/", "/personal.js", "/personal-push.js", "/personal.css"):
            asset = client.get(path).raise_for_status()
            assert asset.headers["cache-control"] == "no-store"
            assert all(code not in asset.text for code in server.codes)
            if path == "/":
                assert 'href="/frost-192.png"' in asset.text
                assert 'href="/frost-touch.png"' in asset.text
                policy = asset.headers["content-security-policy"]
                assert "'self'" in policy.split("style-src")[1].split(";")[0]
        assert client.get(API).status_code == 401
        assert client.post(API + "/add", json=TODO).status_code == 401
        wrong = {"Origin": "https://other.invalid"}
        assert (
            client.post("/api/pair", json={"code": server.codes[0]}, headers=wrong).status_code
            == 403
        )
        pair(server, client)
        state = client.get(API).raise_for_status()
        assert state.json()["phone"]["local"] is local
        assert state.json()["isolated"] and state.json()["phone"]["edit"]
        assert client.post(API + "/remember", json=MEMORY, headers=wrong).status_code == 403
        assert client.get(API, headers={"Host": "wrong.invalid"}).status_code == 403
        assert client.get("/api/board").status_code == 200
        disconnected = client.post("/api/disconnect", json={}).raise_for_status()
        assert ("set-cookie" in disconnected.headers) is not local
        assert client.get(API, headers={"If-None-Match": state.headers["etag"]}).status_code == 401
        assert client.post(API + "/remember", json=MEMORY).status_code == 401


def test_personal_data_not_exposed_in_standard_remote(private):
    with session(private) as (server, client):
        pair(server, client)
        post(client, "remember", MEMORY)
        post(client, "add", TODO)
    with session(private, local=False, personal=False) as (server, client):
        pair(server, client)
        assert client.get(API).status_code == 404
        assert client.get("/personal.js").status_code == 404
        assert client.post(API + "/add", json=TODO).status_code == 404
        board = client.get("/api/board").raise_for_status().text
        assert MEMORY["body"] not in board and TODO["title"] not in board
    with pytest.raises(ValueError):
        remote.make_remote_server(private, personal=False, local=True)
    with pytest.raises(ValueError):
        remote.make_remote_server(private, ORIGIN, personal=True, local=True)


def test_read_only_and_expired_assistant(private):
    with session(private, local=False, edit=False) as (server, client):
        pair(server, client)
        assert not client.get(API).json()["phone"]["edit"]
        for path in assistant.ROUTES:
            assert client.post(path, json={}).status_code == 403
        server.deadline = 0
        assert client.get(API).status_code == 401
        assert client.post(API + "/add", json=TODO).status_code == 401


def test_snapshot_tracks_memory_and_todo_even_without_task_updates(private):
    with session(private) as (server, client):
        pair(server, client)
        initial = client.get(API).raise_for_status()
        condition = {"If-None-Match": initial.headers["etag"]}
        same = client.get(API, headers=condition)
        assert same.status_code == 304 and not same.content
        preview = post(
            client,
            "parse",
            {"text": "试试「明天下午 3 点提醒我打电话」", "now": "2026-12-13T23:00:00+08:00"},
        )
        assert preview["kind"] == "todo" and preview["text"] == TODO["title"]
        assert preview["local_due"] == "2026-12-14T15:00"
        assert client.get(API, headers=condition).status_code == 304
        memory = post(client, "remember", MEMORY)
        changed = client.get(API, headers=condition)
        assert (
            changed.status_code == 200 and changed.json()["memories"][0]["body"] == MEMORY["body"]
        )
        condition = {"If-None-Match": changed.headers["etag"]}
        data = {**TODO, "due_at": preview["due_at"]}
        added = post(client, "add", data)
        assert post(client, "add", data) == added
        assert post(client, "add", {**TODO, "due_at": "2026-12-14T15:00+08:00"}) == added
        changed = client.get(API, headers=condition)
        assert changed.status_code == 200 and changed.json()["todos"] == [added]
        assert added["due_at"] == "2026-12-14T07:00:00.000Z"
        post(client, "set_done", {"item_id": added["id"], "done": True})
        assert client.get(API).json()["todos"][0]["done"]
        post(client, "remove", {"item_id": added["id"]})
        post(client, "forget", {"memory_id": memory["id"], "expected_revision": 1})
        final = client.get(API).json()
        assert final["todos"] == final["memories"] == []
        assert private.revision() == 0


def test_remote_forget_requires_the_exact_reviewed_revision(private):
    with session(private, local=False) as (server, client):
        pair(server, client)
        target = {"memory_id": post(client, "remember", MEMORY)["id"]}
        post(
            client,
            "memory_revise",
            {
                **target,
                "body": "Answer in English",
                "kind": "note",
                "valid_until": None,
                "expected_revision": 1,
            },
        )
        for extra in [{}, *({"expected_revision": value} for value in (None, True, 0, 1))]:
            assert client.post(API + "/forget", json={**target, **extra}).status_code == 409
        history = post(client, "memory_history", target)["revisions"]
        assert [row["body"] for row in history] == ["Answer in English", MEMORY["body"]]
        post(client, "forget", {**target, "expected_revision": 2})
        assert client.get(API).json()["memories"] == []


def test_remote_reminder_arrives_without_a_page_poll(private, monkeypatch):
    now = datetime(2026, 12, 13, tzinfo=UTC)
    monkeypatch.setattr(reminders, "_now", lambda: now)
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    sent = []

    def send(subscription, payload, *, ttl):
        assert subscription == {"endpoint": "synthetic"} and ttl == 300
        sent.append(payload)
        return "sent"

    with session(private, local=False) as (server, client):
        pair(server, client)
        server.sender.validate = lambda sub: sub
        server.sender.send = send
        initial = client.get(API)
        assert not initial.json()["phone"]["subscribed"]
        client.post(
            "/api/push/subscribe", json={"subscription": {"endpoint": "synthetic"}, "lang": "zh"}
        ).raise_for_status()
        state = client.get(API, headers={"If-None-Match": initial.headers["etag"]})
        assert state.status_code == 200 and state.json()["phone"]["subscribed"]
        item = post(client, "add", {**TODO, "due_at": "2026-12-13T00:01:00Z"})
        now += timedelta(minutes=1)
        server.notifications.poll()
        assert (
            len(sent) == 1 and sent[0]["todo_id"] == item["id"] and TODO["title"] not in str(sent)
        )
        client.post("/api/push/unsubscribe", json={}).raise_for_status()
        assert not client.get(API).json()["phone"]["subscribed"]


def test_malformed_assistant_requests_do_not_mutate(private):
    with session(private) as (server, client):
        pair(server, client)
        old = client.get(API).json()
        for route, fields in (
            ("add", {"title": "Missing request ID"}),
            ("add", {**TODO, "due_at": "no timezone"}),
            ("remember", {**MEMORY, "device": "not-a-real-session"}),
            ("forget", {"memory_id": True}),
            ("set_done", {"item_id": 1, "done": 1}),
            ("remove", {"item_id": 2**80}),
            ("send", {"text": "未经确认"}),
        ):
            assert client.post(f"{API}/{route}", json=fields).status_code in (400, 409)
        assert client.post(API + "/unknown", json={}).status_code == 404
        assert client.get(API).json() == old


def test_chat_confirmation_and_real_worker_claim(private):
    worker = Store(private.root, "reviewer", home=private.path.parent, isolated=True)
    with session(private, local=False) as (server, client), _lease(worker, "codex") as (_, token):
        pair(server, client)
        state = client.get(API).json()
        assert state["workers"] == [{"name": "reviewer", "engine": "codex"}]
        selected = post(client, "remember", MEMORY)
        post(client, "remember", {"body": "不发送的记忆", "request_id": "other"})
        ask = {
            "text": "如何安排今天？",
            "agent": "reviewer",
            "lang": "zh",
            "memory_ids": [selected["id"]],
            "thread_id": None,
        }
        review = post(client, "preview", ask)
        assert MEMORY["body"] in review["body"] and "不发送的记忆" not in review["body"]
        assert worker.claim_dispatch(token=token) is None
        send = {**ask, "digest": review["digest"], "request_id": "turn-1"}
        assert client.post(API + "/send", json={**send, "text": "篡改后的请求"}).status_code == 409
        result = post(client, "send", send)
        assert result == post(client, "send", send)
        job = worker.claim_dispatch(token=token)
        assert job["note"]["body"] == review["body"]
        assert job["task"]["id"] == result["task_id"]
        assert worker.claim_dispatch(token=token) is None
        answer = "先列出今日关键任务。"
        worker.change_task(result["task_id"], "finish", answer)
        thread = client.get(API).json()["threads"][0]
        assert thread["id"] == result["thread_id"]
        assert thread["turns"][0]["answer"] == answer
        assert thread["turns"][0]["status"] == "done"
        # Disconnecting before a second dispatch is claimed revokes it.
        ask.update(thread_id=thread["id"], text="还有呢？")
        review = post(client, "preview", ask)
        assert answer in review["body"]
        post(client, "send", {**ask, "digest": review["digest"], "request_id": "turn-2"})
        client.post("/api/disconnect", json={}).raise_for_status()
        assert worker.claim_dispatch(token=token) is None


@pytest.mark.skipif(not shutil.which("git"), reason="Requires Git")
def test_cli_personal_defaults_to_isolation_inside_git_home(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    home = tmp_path / "config"
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(home))
    captured = []
    monkeypatch.setattr(
        remote, "serve_remote", lambda store, **options: captured.append((store, options))
    )
    assert main(["personal"]) == 0
    assert main(["--project", ".", "personal", "--remote", "--worker", "codex"]) == 0
    private, local = captured[0]
    shared, remote_settings = captured[1]
    assert private.isolated and private.root == home.resolve() / "personal"
    assert private.path == assistant.workspace(None, home).path
    assert local["personal"] and local["local"] and local["devices"] == 1
    assert not shared.isolated and shared.path == Store(tmp_path, "codex", home=home).path
    assert shared.path != private.path
    assert remote_settings["personal"] and not remote_settings["local"]
    assert remote_settings["workers"] == ["codex"]
    Store(tmp_path, "codex", home=home).write("only in project")
    assert private.revision() == 0
    with session(shared) as (server, client):
        pair(server, client)
        assert not client.get(API).json()["isolated"]
        notes = client.get("/api/board").json()["notes"]
        assert len(notes) == 1 and notes[0]["body"] == "only in project"
        post(client, "remember", MEMORY)
    with session(private) as (server, client):
        pair(server, client)
        assert client.get("/api/board").json()["notes"] == []
        assert client.get(API).json()["memories"] == []
    assert main(["personal", "--remote", "--open"]) == 1
    assert main(["personal", "--origin", ORIGIN]) == 1
    assert len(captured) == 2


def test_workspace_ids_are_stable_and_separate_same_named_projects(tmp_path):
    data = tmp_path / "data"
    ids = []
    for parent in ("a", "b"):
        root = tmp_path / parent / "demo"
        root.mkdir(parents=True)
        store = assistant.workspace(root, data)
        assert store.project == "demo"
        assert store.workspace_id == assistant.workspace(root / ".", data).workspace_id
        assert store.workspace_id != assistant.workspace(root, tmp_path / "alternate").workspace_id
        with session(store) as (server, client):
            pair(server, client)
            item = client.get(API).raise_for_status().json()
            assert item["workspace_id"] == store.workspace_id
            assert len(store.workspace_id) == 32 and root.name not in store.workspace_id
        ids.append(store.workspace_id)
    assert ids[0] != ids[1]
