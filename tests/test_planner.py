"""One-time dispatches on real SQLite leases, with no external model or network."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from contextdock import assistant, personal, planner, worker
from contextdock import conversations as chat
from contextdock.store import Store


class Clock:
    def __init__(self):
        self.base = int(time.time())
        self.seconds = 0

    def time(self):
        return self.base + self.seconds

    def monotonic(self):
        return 500 + self.seconds

    def after(self, seconds):
        return datetime.fromtimestamp(self.time() + seconds, UTC).isoformat()


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(planner, "time", clock)
    monkeypatch.setattr(chat, "time", clock)
    return clock


@pytest.fixture
def store(tmp_path):
    return assistant.workspace(None, tmp_path / "home")


@pytest.fixture
def plans(store, clock):
    return planner.Planner(store, deadline=clock.monotonic() + 1800)


@pytest.fixture
def agent(store):
    return Store(store.root, "assistant", home=store.path.parent, isolated=True)


@pytest.fixture
def live(agent):
    with worker._lease(agent, "codex") as (_, token):
        yield token


def approved(store, key="retry", **updates):
    args = {
        "agent": "assistant",
        "text": "制定明天的复习计划",
        "lang": "zh",
        "memory_ids": [],
        "thread_id": None,
        **updates,
    }
    preview = chat.preview(store, **args)
    return dict(args, digest=preview["digest"], request_id=key, device="phone-a")


def test_only_at_approved_time_once_even_after_preview_window(store, clock, plans, agent, live):
    personal.remember(store, body="上午九点开始", request_id="m")
    args = approved(store, memory_ids=[1])
    payload = {**args, "run_at": clock.after(601)}
    with ThreadPoolExecutor(4) as pool:
        copies = list(pool.map(lambda _: plans.schedule(**payload), range(8)))
    item = copies[0]
    assert all(x == item for x in copies)
    assert item["status"] == "scheduled" and item["task_id"] is None
    assert "上午九点" not in str(item) and args["digest"] not in str(item)
    assert plans.list_items("phone-b") == []
    item["status"] = "tampered"
    payload["memory_ids"].clear()
    assert plans.list_items("phone-a")[0]["status"] == "scheduled"
    clock.seconds = 600
    plans.tick()
    assert chat.history(store) == [] and store.revision() == 0
    assert not agent.claim_dispatch(token=live)
    # Simulate the worker's heartbeat extending the same token.
    with store._transaction(write=True) as db:
        db.execute("UPDATE worker_leases SET expires=?", (clock.time() + 40,))
    clock.seconds = 601
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: plans.tick(), range(8)))
    result = plans.list_items("phone-a")[0]
    assert result["status"] == "dispatched" and result["thread_id"] == result["task_id"] == 1
    assert len(chat.history(store)) == 1
    job = agent.claim_dispatch(token=live)
    assert job["task"]["title"] == args["text"] and "上午九点" in job["note"]["body"]
    agent.change_task(1, "finish", "已完成")
    assert not agent.claim_dispatch(token=live)
    assert plans.schedule(**{**payload, "memory_ids": [1]}) == result
    with pytest.raises(ValueError):
        plans.cancel("phone-a", result["id"])


def test_tampering_stale_retries_and_expired_previews(store, plans, clock, live):
    args = approved(store)
    for change in (
        {"digest": []},
        {"digest": "a" * 88},
        {"text": "altered"},
        {"lang": "en"},
        {"agent": "other"},
        {"request_id": []},
        {"memory_ids": [False]},
        {"device": None},
    ):
        with pytest.raises(ValueError):
            plans.schedule(**{**args, **change}, run_at=clock.after(1))
    for value in (
        None,
        {},
        "",
        "2026-01-01T12:00",
        "today",
        clock.after(-1),
        clock.after(0),
        clock.after(1800),
        clock.after(604801),
    ):
        with pytest.raises(ValueError):
            plans.schedule(**args, run_at=value)
    clock.seconds = 301
    with store._transaction(write=True) as db:
        db.execute("UPDATE worker_leases SET expires=?", (clock.time() + 40,))
    with pytest.raises(ValueError, match="expired"):
        plans.schedule(**args, run_at=clock.after(1))
    assert not plans.list_items("phone-a") and store.revision() == 0


def test_previews_single_use_across_immediate_and_scheduled(store, plans, clock, live, agent):
    args = approved(store)
    sent = plans.send(**args)
    assert sent == plans.send(**args)
    with pytest.raises(ValueError):
        plans.schedule(**args, run_at=clock.after(1))
    agent.claim_dispatch(token=live)
    agent.change_task(1, "finish", "Done")
    later = approved(store, "schedule")
    plans.schedule(**later, run_at=clock.after(2))
    other = approved(store, "schedule")
    for dup in (later, dict(later, request_id="another"), other, dict(later, device="phone-b")):
        with pytest.raises(ValueError):
            plans.send(**dup)
        with pytest.raises(ValueError):
            plans.schedule(**dup, run_at=clock.after(3))
    assert len(chat.history(store)) == 1


@pytest.mark.parametrize(
    "reason", ["overdue", "session", "worker", "memory", "thread", "race", "db"]
)
def test_failed_checks_require_new_review(store, plans, agent, clock, live, reason, monkeypatch):
    personal.remember(store, body="Remember", request_id="m")
    plans.send(**approved(store, "first"))
    agent.claim_dispatch(token=live)
    agent.change_task(1, "finish", "ok")
    args = approved(store, thread_id=1, memory_ids=[1])
    item = plans.schedule(**args, run_at=clock.after(1))
    clock.seconds = 1
    if reason == "overdue":
        clock.seconds = 62
    elif reason == "session":
        clock.seconds = 1801
    elif reason == "worker":
        # A new worker with an identical name and engine has a different lease.
        with store._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET token='new'")
    elif reason == "memory":
        personal.forget(store, memory_id=1)
    elif reason == "thread":
        plans.send(**approved(store, "second", thread_id=1))
        agent.claim_dispatch(token=live)
        agent.change_task(2, "finish", "Different context")
    elif reason == "race":
        original = chat.send

        def race(*a, **kw):
            personal.forget(store, memory_id=1)
            return original(*a, **kw)

        monkeypatch.setattr(chat, "send", race)
    else:
        with store._transaction(write=True) as db:
            db.execute(
                "CREATE TRIGGER stop BEFORE INSERT ON dispatches BEGIN SELECT RAISE(FAIL,'stop'); END"
            )
    revision = store.revision()
    plans.tick()
    assert plans.list_items("phone-a") == [{**item, "status": "needs_review"}]
    clock.seconds = 1
    plans.tick()
    assert store.revision() == revision
    assert not agent.claim_dispatch()


def test_cancel_revoke_restart_and_device_isolation(store, clock, plans, agent, live):
    a = approved(store)
    b = dict(approved(store, "b"), device="phone-b")
    x = plans.schedule(**a, run_at=clock.after(5))
    y = plans.schedule(**b, run_at=clock.after(2))
    assert plans.list_items("phone-b") == [y]
    for wrong in (x["id"], [], ""):
        with pytest.raises(ValueError):
            plans.cancel("phone-b", wrong)
    assert plans.cancel("phone-a", x["id"])["status"] == "cancelled"
    assert plans.schedule(**a, run_at=clock.after(5))["status"] == "cancelled"
    with pytest.raises(ValueError):
        plans.send(**a)
    plans.revoke("phone-b")
    assert not plans.list_items("phone-b")
    assert not store.read()["notes"] and not store.list_tasks()["tasks"]
    assert a["text"].encode() not in store.path.read_bytes()
    restored = planner.Planner(store)
    clock.seconds = 5
    restored.tick()
    plans.tick()
    assert restored.list_items("phone-a") == [] and not agent.claim_dispatch(token=live)


def test_assistant_dispatch_api(store, clock, plans, live, monkeypatch):
    monkeypatch.setattr(planner, "_MAX_PLANS", 1)

    def call(op, payload):
        return assistant.mutate(store, "/api/personal/" + op, payload, "phone-a", planner=plans)

    args = approved(store)
    del args["device"]
    first = call("schedule", dict(args, run_at=clock.after(1)))
    assert json.loads(assistant.snapshot(store, {}, plans=plans.list_items("phone-a"))[0])[
        "plans"
    ] == [first]
    with pytest.raises(ValueError):
        call("send", args)
    with pytest.raises(ValueError):
        plans.schedule(**approved(store, "two"), run_at=clock.after(1))
    with pytest.raises(ValueError):
        call("schedule", dict(args, run_at=clock.after(1), device="other"))
    result = call("cancel", {"plan_id": first["id"]})
    assert result["status"] == "cancelled"


@pytest.mark.parametrize("late_by", [2, 62], ids=["deadline", "grace"])
def test_write_lock_wait_cannot_extend_approval(store, agent, live, clock, monkeypatch, late_by):
    deadline = clock.monotonic() + (2 if late_by == 2 else 1800)
    plans = planner.Planner(store, deadline=deadline)
    item = plans.schedule(**approved(store), run_at=clock.after(1))
    clock.seconds = 1
    original = store._transaction

    def waited(*, write=False):
        if write:
            # Simulate BEGIN IMMEDIATE waiting while the worker remains online.
            clock.seconds = late_by
        return original(write=write)

    with original(write=True) as db:
        db.execute("UPDATE worker_leases SET expires=?", (clock.time() + 120,))
    monkeypatch.setattr(store, "_transaction", waited)
    plans.tick()
    assert plans.list_items("phone-a") == [{**item, "status": "needs_review"}]
    assert store.revision() == 0
    assert agent.claim_dispatch(token=live) is None
