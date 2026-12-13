"""Bounded draft/review workflows with real journals and leases. No models required."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from contextdock import assistant, personal, planner, relay, worker
from contextdock import conversations as chat
from contextdock.store import Store

GOAL = {"agent": "draft", "reviewer": "critic", "text": "起草发布说明", "lang": "zh"}


@pytest.fixture
def rig(tmp_path, monkeypatch):
    clock = SimpleNamespace(elapsed=0, time=time.time)
    clock.monotonic = lambda: clock.elapsed
    monkeypatch.setattr(relay, "time", clock)
    monkeypatch.setattr(planner, "time", clock)
    store = assistant.workspace(None, tmp_path)
    plans = planner.Planner(store, deadline=4000)
    first = Store(store.root, "draft", home=store.path.parent, isolated=True)
    second = Store(store.root, "critic", home=store.path.parent, isolated=True)

    def call(op, data, device="my-phone"):
        return assistant.mutate(store, "/api/personal/" + op, data, device, planner=plans)

    def approve(**kw):
        fields = {**GOAL, **kw}
        review = call("relay_preview", fields)
        return {**fields, "digest": review["digest"], "request_id": "retry"}

    with (
        worker._lease(first, "codex") as (_, token),
        worker._lease(second, "stdio") as (_, peer),
    ):
        yield SimpleNamespace(
            clock=clock,
            store=store,
            plans=plans,
            first=first,
            second=second,
            token=token,
            peer=peer,
            call=call,
            approve=approve,
        )


def finish(agent, token, answer):
    job = agent.claim_dispatch(token=token)
    assert job and "tools_lang" not in job
    task = job["task"]
    agent.change_task(task["id"], "finish", answer, expected_revision=task["revision"])
    return job["note"]["body"]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_confirm_once_and_forward_one_exact_pair(rig, lang):
    r = rig
    personal.remember(r.store, body="UNRELATED_MEMORY", request_id="personal")
    goal = {**GOAL, "text": "A" * 2000, "lang": lang}
    preview = r.call("relay_preview", goal)
    assert preview["reviewer_engine"] == "stdio" and preview["reviewer_model"] == "critic"
    assert r.peer not in str(preview) and r.token not in str(preview)
    assert r.store.revision() == 0
    approved = {**goal, "digest": preview["digest"], "request_id": "confirm"}
    with ThreadPoolExecutor(4) as group:
        copies = list(group.map(lambda _: r.call("relay", approved), range(5)))
    item = copies[0]
    assert all(i == item for i in copies)
    assert item["status"] == "waiting" and item["task_id"] == item["thread_id"] == 1
    assert not item["review_task_id"] and r.plans.list_relays("other") == []
    assert finish(r.first, r.token, "B" * 1000) == preview["body"]
    r.plans.tick()
    r.clock.elapsed = 9
    r.plans.tick()
    assert r.second.claim_dispatch(token=r.peer) is None
    r.clock.elapsed = 10
    with ThreadPoolExecutor(4) as group:
        list(group.map(lambda _: r.plans.tick(), range(5)))
    (reviewing,) = r.plans.list_relays("my-phone")
    assert reviewing["status"] == "reviewing" and reviewing["review_task_id"] == 2
    with pytest.raises(ValueError):
        r.call("relay_cancel", {"relay_id": item["id"]})
    body = finish(r.second, r.peer, "Revision")
    assert goal["text"] in body and "B" * 1000 in body and preview["review_text"] in body
    assert "UNRELATED_MEMORY" not in body
    r.plans.tick()
    done = r.call("relay", approved)
    assert done["status"] == "done"
    state = json.loads(assistant.snapshot(r.store, {}, relays=r.plans.list_relays("my-phone"))[0])
    assert state["relays"] == [done] and preview["digest"] not in str(state)
    assert [turn["answer"] for turn in state["threads"][0]["turns"]] == ["B" * 1000, "Revision"]
    assert len(r.store.list_tasks()["tasks"]) == 2
    assert r.first.claim_dispatch() is None and r.second.claim_dispatch() is None


def test_relay_requires_scoped_approval_and_fresh_leases(rig, monkeypatch):
    r = rig
    for patch in (
        {"reviewer": "draft"},
        {"agent": "missing"},
        {"reviewer": "missing"},
        {"memory_ids": [1]},
        {"use_tools": True},
        {"thread_id": 1},
        {"step": None},
        {"text": "password: secret"},
        {"lang": []},
    ):
        with pytest.raises(ValueError):
            r.call("relay_preview", {**GOAL, **patch})
    approved = r.approve()
    for patch in (
        {"text": "different"},
        {"digest": []},
        {"digest": "0" * 88},
        {"lang": "en"},
        {"agent": "critic", "reviewer": "draft"},
        {"device": "my-phone"},
        {"use_tools": False},
    ):
        with pytest.raises(ValueError):
            r.call("relay", {**approved, **patch})
    with pytest.raises(ValueError):
        r.call("relay", approved, device="peer")
    with pytest.raises(ValueError):
        planner.Planner(r.store).start_relay(**approved, device="my-phone")
    ordinary = {**approved, "thread_id": None, "memory_ids": []}
    del ordinary["reviewer"]
    with pytest.raises(ValueError):
        r.call("send", ordinary)
    now = time.time()
    with r.store._transaction(write=True) as db:
        db.execute("UPDATE worker_leases SET expires=?", (now + 500,))
    monkeypatch.setattr(chat, "time", SimpleNamespace(time=lambda: now + 301))
    with pytest.raises(ValueError, match="expired"):
        r.call("relay", approved)
    assert not chat.history(r.store)


def test_cancellation_during_grace_and_retry_do_not_rearm(rig):
    r = rig
    approved = r.approve()
    item = r.call("relay", approved)
    finish(r.first, r.token, "Draft")
    r.plans.tick()
    cancel = {"relay_id": item["id"]}
    with pytest.raises(ValueError):
        r.call("relay_cancel", cancel, device="other")
    assert r.call("relay_cancel", cancel)["status"] == "cancelled"
    r.clock.elapsed = 60
    r.plans.tick()
    assert r.call("relay", approved)["status"] == "cancelled"
    for patch in ({"request_id": "new"}, {"text": "changed"}):
        with pytest.raises(ValueError):
            r.call("relay", {**approved, **patch})
    assert not r.second.claim_dispatch(token=r.peer)


@pytest.mark.parametrize(
    "reason",
    [
        "revoke",
        "restart",
        "session",
        "timeout",
        "changed_thread",
        "worker_replaced",
        "expiry",
        "release",
        "sensitive",
        "late_lock",
        "swap_during_send",
        "db",
    ],
)
def test_failures_do_not_dispatch_or_retry(rig, reason, monkeypatch):
    r = rig
    approved = r.approve()
    if reason == "session":
        r.plans._relays.deadline = 9
    r.call("relay", approved)
    if reason == "release":
        job = r.first.claim_dispatch(token=r.token)
        r.first.change_task(job["task"]["id"], "release")
    else:
        finish(r.first, r.token, "password: sensitive" if reason == "sensitive" else "Draft")
    r.plans.tick()
    if reason == "revoke":
        r.plans.revoke("my-phone")
    elif reason == "restart":
        r.plans = planner.Planner(r.store)
    elif reason == "changed_thread":
        fields = {
            "agent": "draft",
            "text": "Private follow-up",
            "thread_id": 1,
            "memory_ids": [],
            "lang": "en",
        }
        preview = chat.preview(r.store, **fields)
        r.plans.send(**fields, device="peer", digest=preview["digest"], request_id="different")
        finish(r.first, r.token, "Do not forward")
    elif reason in ("worker_replaced", "expiry", "db"):
        with r.store._transaction(write=True) as db:
            db.execute(
                {
                    "worker_replaced": "UPDATE worker_leases SET token='new' WHERE agent='critic'",
                    "expiry": "UPDATE worker_leases SET expires=0 WHERE agent='draft'",
                    "db": "CREATE TRIGGER stop BEFORE INSERT ON dispatches BEGIN SELECT RAISE(FAIL,'stop'); END",
                }[reason]
            )
    elif reason in ("late_lock", "swap_during_send"):
        send = chat.send

        def race(*args, **kw):
            if reason == "late_lock":
                r.clock.elapsed = 1801
            else:
                with r.store._transaction(write=True) as db:
                    db.execute("UPDATE worker_leases SET token='new' WHERE agent='draft'")
            return send(*args, **kw)

        monkeypatch.setattr(chat, "send", race)
    revision = r.store.revision()
    r.clock.elapsed = 1800 if reason == "timeout" else 10
    r.plans.tick()
    r.clock.elapsed = 12
    r.plans.tick()
    items = r.plans.list_relays("my-phone")
    if reason in ("revoke", "restart"):
        assert not items
    else:
        assert items[0]["status"] == "needs_review"
    assert r.store.revision() == revision
    assert r.second.claim_dispatch() is None


def test_schedule_request_id_cannot_be_repurposed(rig):
    r = rig
    ordinary = {
        "agent": "draft",
        "text": "Other",
        "thread_id": None,
        "memory_ids": [],
        "lang": "en",
    }
    due = datetime.fromtimestamp(time.time() + 30, UTC).isoformat()
    r.plans.schedule(
        **ordinary,
        device="my-phone",
        request_id="retry",
        run_at=due,
        digest=chat.preview(r.store, **ordinary)["digest"],
    )
    with pytest.raises(ValueError):
        r.call("relay", r.approve())
    assert not chat.history(r.store)


@pytest.mark.parametrize("stop", ["disconnect", "complete"])
def test_paired_phone_relay_visibility_and_completion_push(rig, monkeypatch, stop):
    from test_remote import Browser, remote, subscription

    from contextdock import notifications

    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    r = rig
    with remote(r.store, personal=True, edit=True) as server:
        Browser(server).api("personal/relay_preview", GOAL, expect=401)
        owner, peer = [Browser(server).pair(code) for code in server.codes.copy()]
        peer.api("push/subscribe", subscription("A"))
        preview = owner.api("personal/relay_preview", GOAL)
        approved = {**GOAL, "digest": preview["digest"], "request_id": "once"}
        peer.api("personal/relay", approved, expect=409)
        item = owner.api("personal/relay", approved)
        assert owner.api("personal")["relays"] == [item]
        peer.api("personal/relay_cancel", {"relay_id": item["id"]}, expect=409)
        assert not peer.api("personal")["relays"]
        finish(r.first, r.token, "Answer")
        server.notifications.poll()
        server.planner.tick()
        if stop == "disconnect":
            owner.api("disconnect", {})
            owner.api("personal", expect=401)
        r.clock.elapsed = 11
        server.planner.tick()
        if stop == "disconnect":
            assert not r.second.claim_dispatch()
            return
        finish(r.second, r.peer, "Reviewed")
        server.notifications.poll()
        server.planner.tick()
        assert owner.api("personal")["relays"][0]["status"] == "done"
        assert peer.api("personal")["threads"][0]["turns"][1]["answer"] == "Reviewed"
        assert [data["task_id"] for _, data in server.sender.sent] == [1, 2]
        assert "Reviewed" not in str(server.sender.sent)


def test_review_authorization_bounded_by_deadline_and_limit(rig, monkeypatch):
    r = rig
    monkeypatch.setattr(relay, "_LIMIT", 1)
    r.plans._relays.deadline = 40
    approved = r.approve()
    r.call("relay", approved)
    with pytest.raises(ValueError, match="limit"):
        r.call("relay", {**r.approve(), "request_id": "another"})
    finish(r.first, r.token, "Answer")
    r.plans.tick()
    r.clock.elapsed = 20
    r.plans.tick()
    with r.store._transaction() as db:
        expires = db.execute("SELECT expires FROM dispatches WHERE task_id=2").fetchone()[0]
        assert 0 < expires - time.time() <= 20
