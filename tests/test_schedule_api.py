"""Exercise both personal transports on loopback. No external model or push provider."""

import time
from datetime import UTC, datetime
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest

from contextdock import assistant, notifications, planner, remote, worker
from contextdock.store import Store

API = "/api/personal"
SCHEDULE = API + "/schedule"
CANCEL = API + "/cancel"
SEND = API + "/send"


@pytest.fixture(params=[True, False], ids=["local-bearer", "private-https-cookie"])
def service(request, tmp_path, monkeypatch):
    local = request.param
    store = assistant.workspace(None, tmp_path / "home")
    agent = Store(store.root, "assistant", home=store.path.parent, isolated=True)
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    sender = SimpleNamespace(public_key="test-key", validate=lambda sub: sub)
    with (
        worker._lease(agent, "codex") as (_, token),
        remote.make_remote_server(
            store,
            None if local else "https://assistant.example:8443",
            local=local,
            personal=True,
            edit=True,
            sender=sender,
        ) as server,
    ):
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            headers = {"Host": server.authority, "Origin": server.origin}
            if not local:
                headers.update({"X-Forwarded-Host": server.authority, "X-Forwarded-Proto": "https"})
            options = {
                "base_url": f"http://127.0.0.1:{server.server_port}",
                "headers": headers,
                "trust_env": False,
            }
            with httpx.Client(**options) as owner, httpx.Client(**options) as peer:
                yield server, agent, token, owner, peer
        finally:
            server.shutdown()
            thread.join(timeout=3)


def pair(server, client):
    response = client.post("/api/pair", json={"code": server.codes[0]}).raise_for_status()
    if server.local:
        client.headers["Authorization"] = "Bearer " + response.json()["session"]
    else:
        # Simulate the proxy forwarding the Secure cookie to its loopback backend.
        client.headers["Cookie"] = response.headers["set-cookie"].split(";", 1)[0]


def approve(client, key):
    fields = {
        "agent": "assistant",
        "text": "Dinner plan " + key,
        "lang": "en",
        "thread_id": None,
        "memory_ids": [],
    }
    digest = client.post(API + "/preview", json=fields).raise_for_status().json()["digest"]
    return dict(fields, digest=digest, request_id=key)


def scheduled(fields):
    return dict(fields, run_at=datetime.fromtimestamp(time.time() + 30, UTC).isoformat())


def dispatch(server, monkeypatch):
    later = time.time() + 32
    monkeypatch.setattr(
        planner, "time", SimpleNamespace(time=lambda: later, monotonic=time.monotonic)
    )
    with server.lock:
        server.planner.tick()
        server.planner.tick()


def test_plan_visibility_cancellation_and_auth(service):
    server, agent, token, owner, peer = service
    for url in (SCHEDULE, CANCEL, SEND):
        assert owner.post(url, json={}).status_code == 401
    pair(server, owner)
    pair(server, peer)
    initial = owner.get(API).raise_for_status()
    condition = {"If-None-Match": initial.headers["etag"]}
    # The peer's snapshot now carries its own public device label.
    peer_condition = {"If-None-Match": peer.get(API).raise_for_status().headers["etag"]}
    assert initial.json()["plans"] == [] and initial.json()["phone"]["edit"]
    assert owner.get(API, headers=condition).status_code == 304
    args = approve(owner, "first")
    payload = scheduled(args)
    wrong = {"Origin": "https://wrong.invalid"}
    assert owner.post(SCHEDULE, json=payload, headers=wrong).status_code == 403
    assert owner.post(SCHEDULE, json=dict(payload, device="peer")).status_code == 409
    plan = owner.post(SCHEDULE, json=payload).raise_for_status().json()
    assert owner.post(SCHEDULE, json=payload).raise_for_status().json() == plan
    state = owner.get(API, headers=condition).raise_for_status()
    assert state.json()["plans"] == [plan] and plan["status"] == "scheduled"
    assert args["digest"] not in state.text
    assert peer.get(API, headers=peer_condition).status_code == 304
    assert peer.get(API).json()["plans"] == []
    assert args["text"] not in peer.get("/api/board").text
    for client in owner, peer:
        assert client.post(SEND, json=args).status_code == 409
        assert client.post(SEND, json=dict(args, request_id="other")).status_code == 409
    cancel = {"plan_id": plan["id"]}
    assert peer.post(CANCEL, json=cancel).status_code == 409
    assert owner.post(CANCEL, json=cancel, headers=wrong).status_code == 403
    result = owner.post(CANCEL, json=cancel).raise_for_status().json()
    assert result == {**plan, "status": "cancelled"}
    refreshed = owner.get(API, headers={"If-None-Match": state.headers["etag"]})
    assert refreshed.json()["plans"] == [result]
    assert owner.post(SEND, json=args).status_code == 409
    assert not agent.claim_dispatch(token=token)
    immediate = approve(owner, "now")
    owner.post(SEND, json=immediate).raise_for_status()
    assert owner.post(SCHEDULE, json=scheduled(immediate)).status_code == 409


def test_disconnect_revokes_only_its_plans_and_completion_alert_is_private(service, monkeypatch):
    server, agent, token, owner, peer = service
    pair(server, owner)
    pair(server, peer)
    sent = []
    server.sender.send = lambda sub, data, **kw: sent.append(data) or "sent"
    peer.post(
        "/api/push/subscribe", json={"subscription": {"endpoint": "synthetic"}, "lang": "en"}
    ).raise_for_status()
    owner.post(SCHEDULE, json=scheduled(approve(owner, "dropped"))).raise_for_status()
    args = approve(peer, "keep")
    plan = peer.post(SCHEDULE, json=scheduled(args)).raise_for_status().json()
    owner.post("/api/disconnect", json={}).raise_for_status()
    assert owner.get(API).status_code == 401
    assert owner.post(CANCEL, json={"plan_id": plan["id"]}).status_code == 401
    assert not agent.claim_dispatch(token=token)
    dispatch(server, monkeypatch)
    current = peer.get(API).raise_for_status().json()
    assert current["plans"] == [{**plan, "status": "dispatched", "thread_id": 1, "task_id": 1}]
    assert peer.post(CANCEL, json={"plan_id": plan["id"]}).status_code == 409
    assert agent.claim_dispatch(token=token)["task"]["title"] == args["text"]
    assert not agent.claim_dispatch(token=token)
    agent.change_task(1, "finish", "Private answer")
    server.notifications.poll()
    assert len(sent) == 1 and sent[0]["task_id"] == 1
    assert args["text"] not in str(sent) and "Private answer" not in str(sent)
