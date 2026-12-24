"""Private to-dos and transient reminder delivery with a controlled UTC clock."""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from contextdock import notifications, reminders
from contextdock.notifications import Notifications
from contextdock.store import Store


class Clock:
    def __init__(self):
        self.start = datetime(2026, 12, 13, 23, tzinfo=UTC)
        self.seconds = 0

    def now(self):
        return self.start + timedelta(seconds=self.seconds)

    def advance(self, seconds):
        self.seconds += seconds


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(reminders, "_now", clock.now)
    monkeypatch.setattr(notifications, "monotonic", lambda: clock.seconds)
    return clock


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path, "phone", home=tmp_path / "journals")


def add(store, due_at="2026-12-13T23:00:10.000Z", key="one"):
    return reminders.add(store, title="Private appointment", due_at=due_at, request_id=key)


class Sender:
    def __init__(self):
        self.messages = []
        self.replies = []

    def validate(self, subscription):
        return subscription

    def send(self, subscription, payload, *, ttl):
        self.messages.append((subscription["endpoint"], payload, ttl))
        return self.replies.pop(0) if self.replies else "sent"


def service(store, *, enabled=True):
    sender = Sender()
    push = Notifications(store, sender, reminders_enabled=enabled)
    push.subscribe("phone", {"endpoint": "browser"}, "zh")
    return push, sender


def test_private_storage_persistence_and_deletion(store, tmp_path, clock):
    assert reminders.list_items(store) == []
    untimed = add(store, None, "untimed")
    clock.advance(1)
    item = add(store, "2026-12-13T23:00:10+00:00")
    assert item == {
        "id": 2,
        "title": "Private appointment",
        "due_at": "2026-12-13T23:00:10.000Z",
        "created_at": "2026-12-13T23:00:01.000Z",
        "done": False,
    }
    restored = Store(tmp_path, "phone", home=tmp_path / "journals")
    assert reminders.list_items(restored) == [item, untimed]
    assert add(restored) == item
    done = reminders.set_done(store, item_id=item["id"], done=True)
    assert done == {**item, "done": True} and add(store) == done
    assert reminders.list_items(restored) == [untimed, done]
    for _ in range(2):
        assert reminders.remove(restored, item_id=item["id"]) == {"id": 2, "removed": True}
    assert reminders.list_items(store) == [untimed]
    with pytest.raises(ValueError):
        add(store)
    with pytest.raises(ValueError):
        reminders.set_done(store, item_id=item["id"], done=False)
    assert add(store, key="new")["id"] > item["id"]
    assert store.revision() == 0 and not store.read()["tasks"]
    assert not store.search("Private appointment")["notes"]


def test_concurrent_retries_are_idempotent(store, clock):
    with ThreadPoolExecutor(max_workers=6) as pool:
        items = list(pool.map(lambda _: add(store), range(12)))
    assert items == reminders.list_items(store) * 12
    with pytest.raises(ValueError):
        add(store, due_at=None)
    with pytest.raises(ValueError):
        reminders.add(store, request_id="one", title="Different")


@pytest.mark.parametrize(
    ("date", "expected"),
    [
        ("2026-12-14T07:00:10+08:00", "2026-12-13T23:00:10.000Z"),
        ("2026-12-13T19:30:10.123456-03:30", "2026-12-13T23:00:10.123Z"),
        ("2027-01-01T00:30+05:45", "2026-12-31T18:45:00.000Z"),
        ("2026-12-31T22:00-07:00", "2027-01-01T05:00:00.000Z"),
    ],
)
def test_explicit_offsets_storage_and_retry(store, date, expected):
    first = add(store, date)
    assert first["due_at"] == expected
    assert add(store, expected) == first
    assert reminders.list_items(store) == [first]


def test_offset_reminder_reaches_notification_index(store, clock):
    before = reminders.now_utc()
    item = add(store, "2026-12-14T07:00:10+08:00")
    clock.seconds = 9
    assert not reminders.due_since(store, before)[1]
    clock.seconds += 1
    _, due = reminders.due_since(store, before)
    assert [tuple(r) for r in due] == [(item["id"], item["due_at"])]


def test_input_validation(store):
    for stamp in (
        "",
        "2026-01-01",
        "2026-12-12T10:00:00",
        "2026-02-30T00:00:00.000Z",
        "2026-01-01T12:00:00+24:00",
        "2026-01-01T12:00:00+07:60",
        "0001-01-01T01:00+08:00",
        "9999-12-31T22:30-04:00",
        5,
    ):
        with pytest.raises(ValueError):
            add(store, stamp)
    for title in ("", "a" * 241, "sk-" + "x" * 24, None):
        with pytest.raises(ValueError):
            reminders.add(store, request_id="bad", title=title)
    with pytest.raises(ValueError):
        add(store, key=" ")
    with pytest.raises(ValueError):
        reminders.remove(store, item_id=1)
    assert reminders.list_items(store) == []
    add(store)
    for value in (True, 1.0, "1", 0, 2**64, 50):
        with pytest.raises(ValueError):
            reminders.remove(store, item_id=value)
    with pytest.raises(ValueError):
        reminders.set_done(store, item_id=1, done=1)


def test_reminders_are_opt_in_and_start_at_subscription_time(store, clock):
    add(store, "2026-12-13T22:59:59Z", "past")
    add(store, None, "untimed")
    item = add(store)
    ordinary, remote_sender = service(store, enabled=False)
    push, sender = service(store)
    push.subscribe("tablet", {"endpoint": "browser"}, "zh")
    push.subscribe("android", {"endpoint": "other"}, "en")
    clock.advance(9)
    push.poll()
    assert sender.messages == []
    clock.advance(1)
    push.subscribe("late", {"endpoint": "late"}, "zh")
    push.subscribe("phone", {"endpoint": "browser"}, "zh")
    ordinary.poll()
    assert remote_sender.messages == []
    push.poll()
    push.poll()
    assert len(sender.messages) == 2
    assert sender.messages[0] == (
        "browser",
        {
            "title": "ContextDock",
            "body": "待办提醒，点按查看。",
            "tag": "contextdock-todo-3",
            "todo_id": item["id"],
        },
        300,
    )
    assert sender.messages[1][0] == "other"
    assert "Tap" in sender.messages[1][1]["body"]
    assert item["title"] not in str(sender.messages) and item["due_at"] not in str(sender.messages)


def test_due_alarms_skip_cancelled_finished_deleted_and_reopened_overdue(store, clock):
    push, sender = service(store)
    items = [add(store, key=str(i)) for i in range(5)]
    for item in items[:3]:
        reminders.set_done(store, item_id=item["id"], done=True)
    reminders.set_done(store, item_id=items[0]["id"], done=False)
    reminders.remove(store, item_id=items[3]["id"])
    clock.advance(11)
    reminders.set_done(store, item_id=items[1]["id"], done=False)
    add(store, "2026-12-13T23:00:09Z", "already-past")
    push.poll()
    assert [entry["todo_id"] for _, entry, _ in sender.messages] == [1, 5]
    assert sender.messages[0][2] == 299


def test_reminder_retry_does_not_block_completed_tasks_or_other_alarms(store, clock):
    push, sender = service(store)
    add(store)
    add(store, key="other")
    sender.replies = ["retry", "sent", "sent"]
    task_id = store.create_task("Test")["id"]
    store.change_task(task_id, "claim")
    store.change_task(task_id, "finish", "Confirmed")
    clock.advance(10)
    push.poll()
    assert [p["tag"] for _, p, _ in sender.messages] == [
        "contextdock-todo-1",
        "contextdock-todo-2",
        "contextdock-task-1",
    ]
    clock.advance(1)
    push.poll()
    assert len(sender.messages) == 3
    clock.advance(1)
    push.poll()
    assert sender.messages[-1][1]["todo_id"] == 1
    assert sender.messages[-1][2] == 298
    push.poll()
    assert len(sender.messages) == 4


@pytest.mark.parametrize("reason", ["done", "removed", "revoked", "late", "stopped"])
def test_cancel_in_retry_window(store, clock, reason):
    push, sender = service(store)
    add(store)
    sender.replies = ["retry"]
    clock.advance(10)
    push.poll()
    if reason == "done":
        reminders.set_done(store, item_id=1, done=True)
    elif reason == "removed":
        reminders.remove(store, item_id=1)
    elif reason == "revoked":
        push.unsubscribe("phone")
    elif reason == "stopped":
        push.stop()
    else:
        clock.advance(300)
    clock.advance(3)
    push.poll()
    assert len(sender.messages) == 1


def test_suspended_computer_does_not_flood_stale_reminders(store, clock):
    push, sender = service(store)
    add(store)
    clock.advance(320)
    push.poll()
    assert not sender.messages
    add(store, "2026-12-13T23:05:21Z", "fresh")
    clock.advance(1)
    sender.replies = ["gone"]
    push.poll()
    assert len(sender.messages) == 1
    assert not push.subscribed("phone")


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js required to execute service worker")
def test_service_worker_only_renders_fixed_messages_and_routes_to_local_records():
    script = Path(notifications.__file__).with_name("sw.js")
    subprocess.run(
        [
            "node",
            "-e",
            """
const assert=require("node:assert/strict");
const handlers={};
let shown, url, message, tab;
global.self={
  addEventListener:(name,fn)=>handlers[name]=fn,
  location:{origin:"https://example.test"},
  clients:{
    matchAll:async()=>tab?[tab]:[],
    openWindow:async destination=>{url=destination}
  },
  registration:{showNotification:async (title,options)=>{shown={title,...options}}}
};
require(process.argv[1]);
async function check(payload, tag, hash, expected) {
  let promise;
  const waitUntil=p=>promise=p;
  handlers.push({data:{json:()=>({...payload,body:"私人提醒",url:"https://wrong.test"})},waitUntil});
  await promise;
  assert.equal(shown.tag,tag);
  assert(!JSON.stringify(shown).includes("私人提醒"));
  assert.equal(shown.title,"ContextDock");
  assert.equal(shown.icon,"/frost-192.png");
  assert.equal(shown.badge,"/frost-badge.png");
  const notification={...shown,close:()=>{}};
  tab=undefined; message=undefined;
  handlers.notificationclick({notification,waitUntil});
  await promise;
  assert.equal(url,"https://example.test/"+hash);
  tab={url,focus:async()=>{},postMessage:m=>message=m};
  handlers.notificationclick({notification,waitUntil});
  await promise;
  assert.deepEqual(message,expected);
}
(async()=>{
  const scope="8".repeat(32);
  await check({todo_id:5,scope},"contextdock-todo-5-"+scope,"#todo=5&scope="+scope,{todo:5,scope});
  await check({task_id:12,scope},"contextdock-task-12-"+scope,"#task=12&scope="+scope,{task:12,scope});
  await check({todo_id:5},"contextdock-todo-5","#todo=5",{todo:5});
  await check({task_id:12},"contextdock-task-12","#task=12",{task:12});
  await check({todo_id:"oops"},"contextdock-test","",undefined);

  // Mobile browsers may discard background windows while handling a tap.
  const target={task:7,scope};
  const click=()=> {
    let promise;
    handlers.notificationclick({
      notification:{data:target,close:()=>{}},waitUntil:p=>promise=p
    });
    return promise;
  };
  const focused=[],received=[];
  const client=url=>({url,focus:async()=>focused.push(url),postMessage:m=>received.push(m)});
  const stale={...client("https://example.test/"),focus:async()=>{throw Error("discarded")}};
  const live=client("https://example.test/board");
  let options;
  self.clients.matchAll=async args=>{
    options=args;
    return [client("https://other.test/"),client("https://example.test/icon.png"),stale,live];
  };
  url=null;
  await click();
  assert.deepEqual(options,{type:"window"});
  assert.deepEqual(focused,[live.url]);
  assert.deepEqual(received,[target]);
  assert.equal(url,null);
  for (const match of [async()=>[stale],async()=>{throw Error("unavailable")}]) {
    self.clients.matchAll=match;
    url=null;
    await click();
    assert.equal(url,"https://example.test/#task=7&scope="+scope);
  }
  assert.deepEqual(received,[target]);
})().catch(err=>{console.error(err); process.exitCode=1;});
""",
            str(script),
        ],
        check=True,
        timeout=10,
    )
