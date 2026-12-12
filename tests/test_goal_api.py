"""Loopback HTTP contracts for confirmed goals and linked model requests."""

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from threading import Thread
from types import SimpleNamespace

import httpx
import pytest

from contextdock import assistant, conversations, planner, remote, worker
from contextdock.store import Store

API = "/api/personal"
LINK = {"goal_id": 1, "item_id": 2}
ASK = {
    "agent": "desk",
    "text": "Draft the invitation",
    "lang": "en",
    "thread_id": None,
    "memory_ids": [],
}
GOAL = {
    "title": "Private birthday plan",
    "steps": [{"title": title, "due_at": None} for title in ("Buy gift", "Check addresses")],
    "request_id": "birthday",
}


@pytest.fixture
def browser(tmp_path):
    store = assistant.workspace(None, tmp_path / "home")
    with remote.make_remote_server(
        store, local=True, personal=True, edit=True, sender=SimpleNamespace(public_key="test-key")
    ) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            with httpx.Client(
                base_url=server.origin, headers={"Origin": server.origin}, trust_env=False
            ) as client:
                for action in ("goal", "archive", "step_runs", "import", "recall"):
                    assert client.post(f"{API}/{action}", json={}).status_code == 401
                response = client.post(
                    "/api/pair", json={"code": server.codes[0]}
                ).raise_for_status()
                client.headers["Authorization"] = "Bearer " + response.json()["session"]
                yield server, client
        finally:
            server.shutdown()
            thread.join(timeout=3)


@pytest.fixture
def flow(browser):
    server, client = browser
    assert post(client, "goal", GOAL)["items"] == [1, 2]
    store = server.store
    agent = Store(store.root, "desk", home=store.path.parent, isolated=True)
    with worker._lease(agent, "codex") as (_, token):
        yield server, client, agent, token


def post(client, action, data, status=200):
    response = client.post(f"{API}/{action}", json=data)
    assert response.status_code == status, response.text
    return response.json()


def state(client):
    return client.get(API).raise_for_status().json()


def approve(client, key):
    fields = {**ASK, "step": LINK}
    review = post(client, "preview", fields)
    assert GOAL["title"] not in review["body"] and "Check addresses" not in review["body"]
    return {**fields, "digest": review["digest"], "request_id": key}


def schedule(data):
    return {**data, "run_at": datetime.fromtimestamp(time.time() + 30, UTC).isoformat()}


def test_import_is_a_draft_until_confirmed_and_needs_no_worker(browser):
    server, client = browser
    old = client.get(API).raise_for_status()
    before = {"If-None-Match": old.headers["etag"]}
    draft = post(
        client, "import", {"kind": "auto", "text": "# Seminar\n- [ ] Invite team\n- [x] Pick room"}
    )
    assert draft["steps"] == [{"title": "Invite team", "due_at": None}]
    assert client.get(API, headers=before).status_code == 304
    data = {"title": draft["title"], "steps": draft["steps"], "request_id": "confirm"}
    post(client, "goal", dict(data, steps=[*draft["steps"], {"title": "broken"}]), 409)
    assert state(client)["todos"] == []
    result = post(client, "goal", data)
    assert result == post(client, "goal", data)
    current = client.get(API, headers=before).raise_for_status().json()
    assert current["goals"] == [result] and len(current["todos"]) == 1
    assert current["runs"] == [] and current["workers"] == []
    assert server.store.revision() == 0
    assert post(client, "recall", {"query": "Seminar"})["matches"][0]["kind"] == "goal"
    post(client, "archive", {"goal_id": 1})
    post(client, "goal", data, 409)
    assert post(client, "recall", {"query": "Seminar"}) == {"matches": []}
    assert state(client)["todos"] == current["todos"] and not state(client)["goals"]


def test_preview_is_bound_to_step_and_latest_result(flow):
    server, client, agent, token = flow
    for wrong in (True, {}, dict(LINK, item_id=True), dict(LINK, goal_id=2), dict(LINK, extra=1)):
        post(client, "preview", dict(ASK, step=wrong), 409)
    first = approve(client, "first")
    stale = approve(client, "other")
    for step in (None, dict(LINK, item_id=1)):
        post(client, "send", dict(first, step=step), 409)
        post(client, "schedule", schedule(dict(first, step=step)), 409)
    assert state(client)["runs"] == [] and server.store.revision() == 0
    result = post(client, "send", first)
    assert result == post(client, "send", first) == {"task_id": 1, "thread_id": 1}
    post(client, "send", dict(first, request_id="duplicate"), 409)
    post(client, "preview", dict(ASK, step=LINK), 409)
    assert state(client)["runs"][0]["status"] == "open"
    job = agent.claim_dispatch(token=token)
    assert job["note"]["body"] == "Current request\n" + ASK["text"]
    assert state(client)["runs"][0]["status"] == "claimed"
    agent.change_task(1, "finish", "See you on Saturday")
    current = state(client)
    assert current["goals"][0]["done"] == 0
    assert current["runs"][0]["status"] == "done" and "answer" not in current["runs"][0]
    history = post(client, "step_runs", LINK)["runs"]
    assert history[0]["text"] == ASK["text"] and history[0]["answer"] == "See you on Saturday"
    assert post(client, "step_runs", dict(LINK, goal_id=2))["runs"] == []
    post(client, "send", stale, 409)
    post(client, "schedule", schedule(stale), 409)
    assert not agent.claim_dispatch(token=token)
    assert post(client, "send", approve(client, "again"))["task_id"] == 2
    assert [r["task_id"] for r in post(client, "step_runs", LINK)["runs"]] == [2, 1]
    with server.store._transaction(write=True) as db:
        db.execute("UPDATE dispatches SET expires=0 WHERE task_id=2")
    assert state(client)["runs"][0]["status"] == "expired"
    assert not agent.claim_dispatch(token=token)

    post(client, "archive", {"goal_id": 1})
    current = state(client)
    assert not current["runs"] and current["threads"]
    assert post(client, "step_runs", LINK) == {"runs": []}


def test_expired_review_and_broken_step_link_cannot_dispatch(flow, monkeypatch):
    server, client, agent, token = flow
    with monkeypatch.context() as clock:
        clock.setattr(conversations, "time", SimpleNamespace(time=lambda: time.time() - 310))
        stale = approve(client, "expired")
    post(client, "send", stale, 409)
    post(client, "schedule", schedule(stale), 409)
    args = approve(client, "retry")
    with server.store._transaction(write=True) as db:
        db.execute(conversations._SCHEMA)
        db.execute(conversations._RUN_SCHEMA)
        db.execute(
            "CREATE TRIGGER reject_link BEFORE INSERT ON personal_step_runs "
            "BEGIN SELECT RAISE(FAIL,'link failed'); END"
        )
    post(client, "send", args, 503)
    assert not agent.claim_dispatch(token=token)
    assert server.store.revision() == 0 and state(client)["threads"] == []
    with server.store._transaction(write=True) as db:
        db.execute("DROP TRIGGER reject_link")
    assert post(client, "send", args)["task_id"] == 1


@pytest.mark.parametrize(
    "change", ["none", "archive", "remove", "complete", "reopen", "answer", "worker"]
)
def test_scheduled_step_is_checked_again_at_dispatch(flow, monkeypatch, change):
    server, client, agent, token = flow
    pending = approve(client, "old")
    args = schedule(approve(client, "later"))
    plan = post(client, "schedule", args)
    assert plan["step"] == LINK and plan["status"] == "scheduled"
    assert not agent.claim_dispatch(token=token)
    if change == "archive":
        post(client, "archive", {"goal_id": 1})
    elif change == "remove":
        post(client, "remove", {"item_id": 2})
    elif change in ("complete", "reopen"):
        post(client, "set_done", {"item_id": 2, "done": True})
        if change == "reopen":
            post(client, "set_done", {"item_id": 2, "done": False})
    elif change == "answer":
        post(client, "send", approve(client, "another"))
        assert agent.claim_dispatch(token=token)
        agent.change_task(1, "finish", "Already answered")
    elif change == "worker":
        with server.store._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET token='replacement'")
    if change != "none":
        post(client, "send", pending, 409)
    revision = server.store.revision()
    later = time.time() + 32
    monkeypatch.setattr(
        planner, "time", SimpleNamespace(time=lambda: later, monotonic=time.monotonic)
    )
    with server.lock:
        server.planner.tick()
        server.planner.tick()
    current = state(client)
    if change == "none":
        assert current["plans"][0]["status"] == "dispatched"
        assert current["runs"][0]["item_id"] == LINK["item_id"]
        assert agent.claim_dispatch(token=token)["task"]["id"] == 1
    else:
        assert current["plans"] == [{**plan, "status": "needs_review"}]
        assert server.store.revision() == revision
    assert not agent.claim_dispatch()


def test_legacy_unlinked_approval_and_retry_still_match_zero_seven(flow):
    server, client, agent, token = flow

    # Construct the 0.7 wire signature and retry fingerprint independently of the current code.
    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()

    fields = [ASK[key] for key in ("text", "agent", "thread_id", "memory_ids", "lang")]
    nonce = f"{int(time.time()):08x}" + "a" * 16
    signed = [nonce, fields, "codex", 0, [], ASK["text"], "Current request\n" + ASK["text"]]
    digest = nonce + hmac.new(token.encode(), encode(signed), hashlib.sha256).hexdigest()
    args = {**ASK, "request_id": "legacy", "digest": digest}
    post(client, "send", dict(args, step=LINK), 409)
    sent = post(client, "send", args)
    with server.store._transaction() as db:
        actual = db.execute("SELECT fingerprint FROM conversation_turns").fetchone()[0]
    assert actual == hashlib.sha256(encode([fields, digest])).hexdigest()
    assert post(client, "send", args) == sent == {"task_id": 1, "thread_id": 1}
    assert agent.claim_dispatch(token=token) and not agent.claim_dispatch(token=token)
    assert state(client)["runs"] == []
