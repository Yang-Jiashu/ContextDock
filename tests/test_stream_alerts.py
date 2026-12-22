"""Workspace budget, device-specific retries and privacy for proactive web push."""

import json
import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from contextdock import assistant, notifications, reminders, stream, stream_alerts
from contextdock.notifications import Notifications

SCOPE = "b" * 32


class Sender:
    def __init__(self):
        self.messages = []
        self.results = []

    def validate(self, subscription):
        return subscription

    def send(self, subscription, payload, *, ttl):
        self.messages.append((subscription["endpoint"], payload, ttl))
        return self.results.pop(0) if self.results else "sent"


def link(store, source, topic, now):
    source.write_text(
        json.dumps(
            [
                {
                    "key": str(i),
                    "at": (now - timedelta(days=2 - i)).isoformat(),
                    "topic": topic,
                    "title": "Private decision",
                    "text": text,
                }
                for i, text in enumerate(["允许模拟推送", "禁止模拟推送"])
            ]
        ),
        encoding="utf-8",
    )
    digest = stream.connect(store, "jsonl", source)["digest"]
    return stream.connect(store, "jsonl", source, digest)["id"]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    start = datetime.now(UTC).replace(microsecond=0)
    now = start

    def tick(seconds):
        nonlocal now
        now = start + timedelta(seconds=seconds)

    monkeypatch.setattr(reminders, "_now", lambda: now)
    monkeypatch.setattr(notifications, "monotonic", lambda: (now - start).total_seconds())
    store = assistant.workspace(None, tmp_path)
    link(store, tmp_path / "example.json", "private topic", start)
    stream.configure(store, mobile="on", alerts="on")
    sender = Sender()
    service = Notifications(store, sender, scope=SCOPE, reminders_enabled=True)
    service.subscribe("first", {"endpoint": "phone"}, "zh")
    yield store, service, sender, tick
    service.stop()
    store.close()


def test_one_batch_with_per_endpoint_retries_and_no_persistent_address(setup):
    store, service, sender, tick = setup
    service.subscribe("duplicate", {"endpoint": "phone"}, "zh")
    service.subscribe("second", {"endpoint": "tablet"}, "en")
    sender.results = ["sent", "retry", "sent"]
    service.poll()
    tick(1)
    service.poll()
    assert len(sender.messages) == 2
    tick(2)
    service.poll()
    tick(86400)
    service.poll()
    assert [(endpoint, ttl) for endpoint, _, ttl in sender.messages] == [
        ("phone", 300),
        ("tablet", 300),
        ("tablet", 298),
    ]
    assert sender.messages[0][1] == {
        "title": "ContextDock",
        "body": "有一处变化值得确认。",
        "insight": True,
        "tag": "contextdock-insight",
        "scope": SCOPE,
    }
    assert sender.messages[1][1]["body"] == "One change to review."
    assert "private" not in str(sender.messages)
    with stream.transaction(store) as db:
        saved = str(stream._settings(db))
    assert "tablet" not in saved and "phone" not in saved and SCOPE not in saved


def test_next_eligible_card_after_cooldown_persists_across_restart(setup, tmp_path):
    store, service, sender, tick = setup
    link(store, tmp_path / "other.json", "other topic", reminders._now())
    first, second = stream.insights(store)
    sender.results = ["retry", "sent"]
    service.poll()
    tick(2)
    service.poll()
    service.stop()
    other = Notifications(store, sender, scope="d" * 32, reminders_enabled=True)
    other.subscribe("new", {"endpoint": "new"}, "en")
    tick(86401)
    other.poll()
    assert len(sender.messages) == 2
    tick(86402)
    other.poll()
    assert len(sender.messages) == 3
    with stream.transaction(store) as db:
        assert stream._settings(db)["alert_seen"].split() == [first["key"], second["key"]]
    tick(172802)
    other.poll()
    assert len(sender.messages) == 3


@pytest.mark.parametrize(
    "reason", ["gone", "disconnect", "feedback", "mobile", "alerts", "expired", "unsubscribe"]
)
def test_drop_retry_when_context_expires_or_permission_changes(setup, reason):
    store, service, sender, tick = setup
    sender.results = ["gone" if reason == "gone" else "retry"]
    service.poll()
    if reason in ("mobile", "alerts"):
        stream.configure(store, **{reason: "off"})
        stream.configure(store, **{reason: "on"})
    elif reason == "disconnect":
        stream.disconnect(store, 1)
    elif reason == "feedback":
        stream.feedback(store, stream.insights(store)[0]["key"], "reject")
    elif reason == "unsubscribe":
        service.unsubscribe("first")
        service.subscribe("replacement", {"endpoint": "new"}, "zh")
    elif reason == "gone":
        assert not service.subscribed("first")
    tick(301 if reason == "expired" else 3)
    service.poll()
    assert len(sender.messages) == 1
    with stream.transaction(store) as db:
        assert "alert_seen" not in stream._settings(db)


def test_cooldown_is_atomic_across_services(setup):
    store, _, _, _ = setup
    with ThreadPoolExecutor(max_workers=4) as pool:
        tickets = list(pool.map(stream_alerts.reserve, [store] * 4))
    assert sum(bool(t) for t in tickets) == 1


def test_cue_is_rechecked_after_first_network_call(setup, monkeypatch):
    store, service, sender, _ = setup
    service.subscribe("second", {"endpoint": "laptop"}, "en")
    deliver = sender.send

    def revoke(*args, **kwargs):
        stream.disconnect(store, 1)
        return deliver(*args, **kwargs)

    monkeypatch.setattr(sender, "send", revoke)
    service.poll()
    assert len(sender.messages) == 1


def test_failed_attempts_are_bounded_and_not_marked_seen(setup):
    _, service, sender, tick = setup
    sender.results = ["retry"] * 7
    for t in (0, 2, 6, 14, 30, 62, 126, 200, 301, 86399):
        tick(t)
        service.poll()
    assert len(sender.messages) == 7
    tick(86400)
    service.poll()
    assert len(sender.messages) == 8


def test_db_busy_after_acceptance_only_retries_receipt(setup, monkeypatch):
    _, service, sender, _ = setup

    def busy(*args):
        raise sqlite3.OperationalError("busy")

    with monkeypatch.context() as m:
        m.setattr(stream_alerts, "accepted", busy)
        with pytest.raises(sqlite3.OperationalError):
            service.poll()
    service.poll()
    assert len(sender.messages) == 1


def test_nonpersonal_and_observer_sessions_never_reserve(setup):
    store, _, sender, _ = setup
    for scope, enabled, observer in (
        (None, True, False),
        (SCOPE, False, False),
        (SCOPE, True, True),
    ):
        push = Notifications(
            store, sender, scope=scope, reminders_enabled=enabled, conversations_only=observer
        )
        push.subscribe("phone", {"endpoint": "A"}, "zh")
        push.poll()
    assert not sender.messages
    with stream.transaction(store) as db:
        assert "alert_ticket" not in stream._settings(db)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js required to execute service worker")
def test_service_worker_uses_fixed_text_and_scoped_deep_link():
    script = Path(notifications.__file__).with_name("sw.js")
    subprocess.run(
        [
            "node",
            "-e",
            """
const assert=require("node:assert/strict");
const handlers={};
let pending,shown,opened;
const waitUntil=p=>{pending=p;};
global.self={
  addEventListener:(name,f)=>handlers[name]=f,
  location:{origin:"https://private.test"},
  clients:{matchAll:async()=>[],openWindow:async url=>{opened=url;}},
  registration:{showNotification:async (title,args)=>{shown={title,...args};}}
};
require(process.argv[1]);
const scope="b".repeat(32);
async function deliver(value,valid) {
  handlers.push({data:{json:()=>({scope:value,insight:true,body:"private",reason:"personal"})},waitUntil});
  await pending;
  assert.equal(shown.body,valid?"One change to review.":"Test notification received.");
  assert(!JSON.stringify(shown).includes("personal"));
  assert(!JSON.stringify(shown).includes("private"));
  handlers.notificationclick({notification:{...shown,close:()=>{}},waitUntil});
  await pending;
  assert.equal(opened,"https://private.test/"+(valid?"#insight=1&scope="+scope:""));
}
(async()=>{
  await deliver(scope,true);
  await deliver(null,false);
  await deliver("invalid",false);
})().catch(e=>{console.error(e);process.exitCode=1;});
""",
            str(script),
        ],
        check=True,
        timeout=10,
    )
