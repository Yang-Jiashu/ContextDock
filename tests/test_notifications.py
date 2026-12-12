"""Real SQLite completion events with an in-memory substitute for the push service."""

import sqlite3
from threading import Event, Thread

import pytest

from contextdock import notifications
from contextdock.notifications import Notifications
from contextdock.store import Store


class Sender:
    def __init__(self):
        self.deliveries = []
        self.responses = {}
        self.arrived = Event()

    def validate(self, subscription):
        if not subscription.get("endpoint"):
            raise ValueError("Invalid endpoint")
        return {"endpoint": subscription["endpoint"]}

    def send(self, subscription, payload, *, ttl):
        assert ttl == 300
        assert set(subscription) == {"endpoint"}
        endpoint = subscription["endpoint"]
        self.deliveries.append((endpoint, payload))
        self.arrived.set()
        replies = self.responses.get(endpoint)
        if not replies:
            return "sent"
        response = replies.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def ids(self, endpoint):
        return [payload["task_id"] for name, payload in self.deliveries if name == endpoint]


@pytest.fixture
def setup(tmp_path):
    writer = Store(tmp_path, "private-agent", home=tmp_path / "home")
    phone = Store(tmp_path, "phone", home=tmp_path / "home")
    sender = Sender()
    service = Notifications(phone, sender)
    try:
        yield writer, sender, service
    finally:
        service.stop()


def finish(store):
    task_id = store.create_task("confidential-title", files=["private.py"])["id"]
    store.change_task(task_id, "claim")
    store.change_task(task_id, "finish", "confidential-summary")
    return task_id


def test_revisions_account_for_each_phone_and_exclude_journal_text(setup):
    writer, sender, service = setup
    task = writer.create_task("secret pending title")
    finish(writer)
    service.subscribe("ios", {"endpoint": "first", "extra": "ignored"}, "zh")
    writer.write("Task #333 done · fake", "progress")
    writer.change_task(task["id"], "claim")
    service.poll()
    assert sender.deliveries == []

    writer.change_task(task["id"], "finish", "secret summary")
    service.subscribe("android", {"endpoint": "second"}, "en")
    # Renewing the same subscription retains the unread completion.
    service.subscribe("ios", {"endpoint": "first"}, "zh")
    last = finish(writer)
    service.poll()
    service.poll()
    assert sender.ids("first") == [task["id"], last]
    assert sender.ids("second") == [last]
    assert sender.deliveries[0] == (
        "first",
        {
            "title": "ContextDock",
            "body": "任务 #1 已完成，点按查看结果。",
            "tag": "contextdock-task-1",
            "task_id": 1,
        },
    )
    for endpoint, payload in sender.deliveries:
        assert set(payload) == {"title", "body", "tag", "task_id"}
        assert payload["tag"] == f"contextdock-task-{payload['task_id']}"
        assert ("complete" in payload["body"]) == (endpoint == "second")
        assert all(
            text not in str(payload)
            for text in ("confidential", "private", "secret", writer.project)
        )


def test_order_by_completion_beyond_ui_page_size(setup):
    writer, sender, service = setup
    service.subscribe("phone", {"endpoint": "browser"}, "zh")
    ids = [writer.create_task(f"job {i}")["id"] for i in range(55)]
    for task_id in reversed(ids):
        writer.change_task(task_id, "claim")
        writer.change_task(task_id, "finish", "ok")
    service.poll()
    assert sender.ids("browser") == ids[::-1]


def test_shared_endpoint_and_expiration(setup):
    writer, sender, service = setup
    service.subscribe("a", {"endpoint": "browser"}, "en")
    first = finish(writer)
    service.subscribe("b", {"endpoint": "browser"}, "zh")
    service.poll()
    assert sender.ids("browser") == [first]
    service.unsubscribe("a")
    assert service.subscribed("b") and not service.subscribed("a")
    assert service.test("a") == "gone"
    second = finish(writer)
    service.poll()
    assert sender.ids("browser") == [first, second]
    service.subscribe("a", {"endpoint": "browser"}, "zh")
    sender.responses["browser"] = ["gone"]
    finish(writer)
    service.poll()
    assert not service.subscribed("a") and not service.subscribed("b")
    finish(writer)
    service.poll()
    assert len(sender.deliveries) == 3


def test_invalid_registration_and_test_notification(setup):
    writer, sender, service = setup
    service.subscribe("a", {"endpoint": "one"}, "zh")
    with pytest.raises(ValueError):
        service.subscribe("a", {}, "en")
    with pytest.raises(ValueError):
        service.subscribe("a", {"endpoint": "bad"}, "xx")
    task = finish(writer)
    assert service.test("a") == "sent"
    endpoint, payload = sender.deliveries.pop()
    assert endpoint == "one" and "task_id" not in payload and "测试" in payload["body"]
    service.poll()
    assert sender.ids("one") == [task]
    sender.responses["one"] = ["gone"]
    assert service.test("a") == "gone" and not service.subscribed("a")


def test_retry_preserves_order_without_blocking_healthy_destination(setup, monkeypatch):
    writer, sender, service = setup
    now = 100
    monkeypatch.setattr(notifications, "monotonic", lambda: now)
    service.subscribe("a", {"endpoint": "delayed"}, "zh")
    service.subscribe("b", {"endpoint": "healthy"}, "en")
    sender.responses["delayed"] = ["retry", TimeoutError(), "sent", "failed", "sent"]
    tasks = [finish(writer) for _ in range(3)]
    service.poll()
    service.subscribe("a", {"endpoint": "delayed"}, "zh")
    service.poll()
    assert sender.ids("healthy") == tasks
    assert sender.ids("delayed") == [tasks[0]]
    now += 2
    service.poll()
    now += 3
    service.poll()
    assert sender.ids("delayed") == [tasks[0]] * 2
    now += 1
    service.poll()
    assert sender.ids("delayed") == [tasks[0]] * 2 + tasks
    assert sender.ids("healthy") == tasks


def test_retry_budget_and_device_replacement(setup, monkeypatch):
    writer, sender, service = setup
    now = 10
    monkeypatch.setattr(notifications, "monotonic", lambda: now)
    service.subscribe("a", {"endpoint": "old"}, "zh")
    service.subscribe("a", {"endpoint": "new"}, "en")
    count = len(notifications._BACKOFF) + 1
    sender.responses["new"] = ["retry"] * count
    first, second = finish(writer), finish(writer)
    for _ in range(count):
        service.poll()
        now += 100
    assert sender.ids("old") == []
    assert sender.ids("new") == [first] * count + [second]


def test_revoking_during_delivery_cancels_the_rest(setup, monkeypatch):
    writer, sender, service = setup
    started, resume = Event(), Event()
    original = sender.send

    def slow(*args, **kwargs):
        started.set()
        assert resume.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(sender, "send", slow)
    service.subscribe("a", {"endpoint": "phone"}, "zh")
    first = finish(writer)
    finish(writer)
    worker = Thread(target=service.poll, daemon=True)
    worker.start()
    try:
        assert started.wait(5)
        # Neither the registry lock nor a SQLite reader should be held here.
        service.unsubscribe("a")
        finish(writer)
        service.poll()
        assert not service.subscribed("a")
    finally:
        resume.set()
        worker.join(timeout=5)
    assert not worker.is_alive()
    assert sender.ids("phone") == [first]


def test_background_recovers_after_database_lock_and_stops(setup, monkeypatch):
    writer, sender, service = setup
    service.subscribe("a", {"endpoint": "browser"}, "en")
    original = service._store._transaction
    failed = Event()

    def flaky():
        if not failed.is_set():
            failed.set()
            raise sqlite3.OperationalError("locked")
        return original()

    monkeypatch.setattr(service._store, "_transaction", flaky)
    monkeypatch.setattr(notifications, "_INTERVAL", 0.02)
    first = finish(writer)
    service.start()
    service.start()
    assert failed.wait(3)
    assert sender.arrived.wait(3)
    service.stop()
    assert not service.subscribed("a")
    assert service.test("a") == "gone"
    with pytest.raises(ValueError):
        service.subscribe("other", {"endpoint": "new"}, "en")
    finish(writer)
    service.poll()
    assert sender.ids("browser") == [first]
