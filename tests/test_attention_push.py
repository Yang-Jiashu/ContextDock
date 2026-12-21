"""Quiet, session-scoped cues evaluated against the private store before delivery."""

import shutil
import sqlite3
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_remote import Browser, remote, subscription

from contextdock import assistant, attention, goals, notifications, personal, reminders
from contextdock.notifications import Notifications
from contextdock.store import Store

SCOPE = "8" * 32


class Sender:
    def __init__(self):
        self.messages = []
        self.replies = []

    def validate(self, subscription):
        return subscription

    def send(self, subscription, payload, *, ttl):
        self.messages.append((subscription["endpoint"], payload, ttl))
        return self.replies.pop(0) if self.replies else "sent"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    start = datetime(2026, 4, 1, tzinfo=UTC)
    now = start

    def tick(seconds):
        nonlocal now
        now = start + timedelta(seconds=seconds)

    monkeypatch.setattr(reminders, "_now", lambda: now)
    monkeypatch.setattr(notifications, "monotonic", lambda: (now - start).total_seconds())
    store = assistant.workspace(None, tmp_path)
    sender = Sender()
    push = Notifications(store, sender, reminders_enabled=True, scope=SCOPE)
    push.subscribe("phone", {"endpoint": "browser"}, "zh")
    yield store, push, sender, tick
    push.stop()


def add(store, key="first", step=None):
    return attention.create(
        store,
        intent=f"Private launch {key}",
        expectation="Record a real lock-screen test",
        check_at="2026-04-01T00:00:10Z",
        request_id=key,
        step=step,
    )


def test_one_minimal_alert_per_subscribed_endpoint_and_no_replay(setup):
    store, push, sender, tick = setup
    watch = add(store)
    add(store, "second")
    push.subscribe("laptop", {"endpoint": "other"}, "en")
    tick(9)
    push.poll()
    assert sender.messages == []
    tick(10)
    push.subscribe("same", {"endpoint": "browser"}, "zh")
    push.subscribe("late", {"endpoint": "late"}, "en")
    push.poll()
    assert len(sender.messages) == 2
    assert sender.messages[0] == (
        "browser",
        {
            "title": "ContextDock",
            "body": "你关注的事有待确认，点按查看。",
            "tag": f"contextdock-watch-{watch['id']}",
            "watch_id": watch["id"],
            "scope": SCOPE,
        },
        300,
    )
    assert sender.messages[1][0] == "other" and "watch" in sender.messages[1][1]["body"]
    assert "Private" not in str(sender.messages) and "lock-screen" not in str(sender.messages)
    push.unsubscribe("same")
    push.unsubscribe("phone")
    push.subscribe("replacement", {"endpoint": "browser"}, "zh")
    for moment in (11, 4, 15):
        tick(moment)
        push.poll()
    assert len(sender.messages) == 2


def test_no_watch_lookup_for_board_observers_or_no_subscription(setup, monkeypatch):
    store, push, sender, tick = setup
    add(store)
    board = Notifications(store, sender, scope=SCOPE)
    observer = Notifications(
        store, sender, scope=SCOPE, reminders_enabled=True, conversations_only=True
    )
    worker = Store(store.root, "writer", home=store.root, isolated=True)
    other = Notifications(worker, sender, scope=SCOPE, reminders_enabled=True)
    for server in board, observer, other:
        server.subscribe("phone", {"endpoint": "browser"}, "en")
    push.unsubscribe("phone")
    monkeypatch.setattr(attention, "due_since", lambda *a: pytest.fail("private lookup"))
    tick(10)
    for server in board, observer, other, push:
        server.poll()
    assert not sender.messages


def test_paired_phone_gets_scoped_alert_without_polling_ui(setup, monkeypatch):
    store, _, _, tick = setup
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    with remote(store, personal=True, edit=True) as server:
        client = Browser(server).pair(server.codes[0])
        client.api("push/subscribe", subscription("A"))
        watch = add(store)
        tick(10)
        server.notifications.poll()
        (delivery,) = server.sender.sent
        assert delivery[1]["watch_id"] == watch["id"] and delivery[1]["scope"] == server.scope


@pytest.mark.parametrize("action", ["resolve", "pause", "delete", "snooze", "dismiss"])
def test_cancel_stale_retry_on_feedback(setup, action):
    store, push, sender, tick = setup
    watch = add(store)
    sender.replies = ["retry"]
    tick(10)
    push.poll()
    attention.act(
        store,
        watch_id=watch["id"],
        expected_revision=watch["revision"],
        action=action,
        until="2026-04-01T01:00:00Z" if action == "snooze" else None,
    )
    tick(13)
    push.poll()
    assert len(sender.messages) == 1
    if action == "snooze":
        tick(3600)
        push.poll()
        push.poll()
        assert len(sender.messages) == 2


def test_finished_evidence_withdraws_retry_without_needing_browser_refresh(setup):
    store, push, sender, tick = setup
    goal = goals.create(
        store,
        title="Phone acceptance",
        request_id="go",
        steps=[{"title": "Record the test", "due_at": None}],
    )
    item = goal["items"][0]
    add(store, step={"goal_id": goal["id"], "item_id": item})
    sender.replies = ["retry"]
    tick(10)
    push.poll()
    reminders.set_done(store, item_id=item, done=True)
    tick(13)
    push.poll()
    assert len(sender.messages) == 1


def test_lost_memory_withdraws_retry(setup):
    store, push, sender, tick = setup
    memory = personal.remember(store, body="Use cellular data", request_id="secret")
    attention.create(
        store,
        intent="Record a demo",
        expectation="Cellular test",
        memory={"id": memory["id"], "revision": 1},
        check_at="2026-04-01T00:00:10Z",
        request_id="record",
    )
    sender.replies = ["retry"]
    tick(10)
    push.poll()
    personal.forget(store, memory_id=memory["id"], expected_revision=1)
    tick(12)
    push.poll()
    assert len(sender.messages) == 1


def test_sensitive_delivery_rechecked_between_destinations(setup, monkeypatch):
    store, push, sender, tick = setup
    watch = add(store)
    push.subscribe("laptop", {"endpoint": "other"}, "en")
    send = sender.send

    def first(*args, **kwargs):
        attention.act(
            store, watch_id=watch["id"], expected_revision=watch["revision"], action="resolve"
        )
        return send(*args, **kwargs)

    monkeypatch.setattr(sender, "send", first)
    tick(10)
    push.poll()
    assert len(sender.messages) == 1


def test_watch_retries_independently_of_other_notifications(setup):
    store, push, sender, tick = setup
    watch = add(store)
    task = store.create_task("Ship")["id"]
    store.change_task(task, "claim")
    store.change_task(task, "finish", "Verified")
    sender.replies = ["retry", "sent", "gone"]
    tick(10)
    push.poll()
    tick(11)
    push.poll()
    assert [p["tag"] for _, p, _ in sender.messages] == [
        f"contextdock-watch-{watch['id']}",
        f"contextdock-task-{task}",
    ]
    tick(12)
    push.poll()
    assert sender.messages[-1][2] == 298
    assert not push.subscribed("phone")


def test_stale_watches_and_retry_limit(setup):
    store, push, sender, tick = setup
    add(store)
    count = len(notifications._BACKOFF) + 1
    sender.replies = ["retry"] * count
    for when in [10, 12, 16, 24, 40, 72, 136, 201, 250]:
        tick(when)
        push.poll()
    assert len(sender.messages) == count


def test_sleep_skips_stale_watch(setup):
    store, push, sender, tick = setup
    add(store)
    tick(315)
    push.poll()
    assert sender.messages == []


def test_cursor_does_not_lose_watch_on_transient_recheck_failure(setup, monkeypatch):
    store, push, sender, tick = setup
    add(store)
    tick(10)

    def locked(*args):
        raise sqlite3.OperationalError("locked")

    with monkeypatch.context() as m:
        m.setattr(attention, "ttl_remaining", locked)
        with pytest.raises(sqlite3.OperationalError):
            push.poll()
    tick(11)
    push.poll()
    assert len(sender.messages) == 1


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js required to execute service worker")
def test_worker_uses_only_valid_scoped_targets_and_fixed_text():
    script = Path(notifications.__file__).with_name("sw.js")
    subprocess.run(
        [
            "node",
            "-e",
            """
const assert=require("node:assert/strict");
const handlers={};
let shown, opened, message, tab, promise;
const waitUntil=p=>promise=p;
global.self={
  addEventListener:(name,fn)=>handlers[name]=fn,
  location:{origin:"https://local.test"},
  clients:{
    matchAll:async()=>tab?[tab]:[],
    openWindow:async url=>{opened=url}
  },
  registration:{showNotification:async (title,options)=>{shown={title,...options}}}
};
require(process.argv[1]);
const scope="c".repeat(32);
async function check(payload, valid){
  const json=()=>({...payload,body:"秘密",url:"https://bad.test"});
  handlers.push({data:{json},waitUntil});
  await promise;
  assert.equal(shown.tag,valid?"contextdock-watch-12-"+scope:"contextdock-test");
  assert(!JSON.stringify(shown).includes("秘密"));
  const notification={...shown,close:()=>{}};
  tab=undefined; message=undefined;
  handlers.notificationclick({notification,waitUntil});
  await promise;
  assert.equal(opened,"https://local.test/"+(valid?"#watch=12&scope="+scope:""));
  tab={url:opened,focus:async()=>{},postMessage:m=>message=m};
  handlers.notificationclick({notification,waitUntil});
  await promise;
  assert.deepEqual(message, valid?{watch:12,scope}:undefined);
}
(async()=>{
  await check({watch_id:12,scope},true);
  for(const watch_id of [-1,0,1.2,"secret",Number.MAX_SAFE_INTEGER+1]) {
    await check({watch_id,scope},false);
  }
  await check({watch_id:12},false);
  await check({watch_id:12,scope:"other"},false);
})().catch(e=>{ console.error(e);process.exitCode=1; });
""",
            str(script),
        ],
        check=True,
        timeout=10,
    )
