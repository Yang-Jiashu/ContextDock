"""Transient Web Push subscriptions. Lock-screen messages omit user-provided text."""

import secrets
import sqlite3
from dataclasses import dataclass, field
from threading import Event, Lock, Thread, current_thread
from time import monotonic

from . import reminders, stream_alerts
from .store import Store

_INTERVAL = 2
_BACKOFF = (2, 4, 8, 16, 32, 64)


@dataclass(eq=False, repr=False)
class _Destination:
    subscription: dict
    lang: str
    cursor: int
    probe: str | None = None
    expires: float = 0
    status: str | None = None
    retries: int = 0
    due: float = 0
    reminder_after: str = field(default_factory=reminders.now_utc)
    # Each alarm retries independently of task completions and other alarms.
    alarms: dict[int, tuple[int, float]] = field(default_factory=dict)
    # Watches share one quiet alert per endpoint. Keep only IDs and revisions.
    watch_after: str = field(default_factory=reminders.now_utc)
    watches: dict[tuple[int, int], tuple[int, float]] = field(default_factory=dict)
    insight: tuple[stream_alerts.Ticket, int, float] | None = None


def _payload(
    lang: str, task_id: int | None = None, todo_id: int | None = None, watch_id: int | None = None
) -> dict:
    if watch_id is not None:
        return {
            "title": "ContextDock",
            "body": "你关注的事有待确认，点按查看。"
            if lang == "zh"
            else "A watch needs your attention. Tap to review.",
            "tag": f"contextdock-watch-{watch_id}",
            "watch_id": watch_id,
        }
    if todo_id is not None:
        return {
            "title": "ContextDock",
            "body": "待办提醒，点按查看。"
            if lang == "zh"
            else "A reminder is due. Tap to view it.",
            "tag": f"contextdock-todo-{todo_id}",
            "todo_id": todo_id,
        }
    if task_id is None:
        return {
            "title": "ContextDock",
            "body": "测试通知已送达。" if lang == "zh" else "Test notification received.",
            "tag": "contextdock-test",
        }
    return {
        "title": "ContextDock",
        "body": (
            f"任务 #{task_id} 已完成，点按查看结果。"
            if lang == "zh"
            else f"Task #{task_id} is complete. Tap to see the result."
        ),
        "tag": f"contextdock-task-{task_id}",
        "task_id": task_id,
    }


class Notifications:
    """Track one completion cursor per endpoint for the life of a remote server."""

    def __init__(
        self,
        store: Store,
        sender,
        *,
        reminders_enabled: bool = False,
        conversations_only=False,
        scope: str | None = None,
    ):
        self._store = store
        self._sender = sender
        self._scope = scope
        self._conversations_only = conversations_only
        self._reminders_enabled = reminders_enabled and not conversations_only
        self._devices: dict[str, _Destination] = {}
        self._lock = Lock()
        self._polling = Lock()
        self._stop = Event()
        self._thread = None
        self._receipt = None

    def subscribe(self, device_id: str, subscription: dict, lang: str) -> None:
        if lang not in ("zh", "en"):
            raise ValueError("Choose zh or en for notifications.")
        clean = self._sender.validate(subscription)
        baseline = self._store.revision()
        with self._lock:
            if self._stop.is_set():
                raise ValueError("The notification service has stopped.")
            for target in self._devices.values():
                if target.subscription["endpoint"] == clean["endpoint"]:
                    # Multiple tabs or paired sessions may share the same browser.
                    # Retain unread completions and retry state on resubscription.
                    target.subscription = clean
                    target.lang = lang
                    break
            else:
                target = _Destination(clean, lang, baseline)
            self._devices[device_id] = target

    def unsubscribe(self, device_id: str) -> None:
        with self._lock:
            self._devices.pop(device_id, None)

    def subscribed(self, device_id: str) -> bool:
        with self._lock:
            return device_id in self._devices

    def test(self, device_id: str, *, receipt=False) -> str:
        with self._lock:
            target = self._devices.get(device_id)
            if target is None:
                return "gone"
            probe = secrets.token_hex(16) if receipt and self._scope else None
            target.probe = probe
            target.expires = monotonic() + 300
            target.status = None
        result = self._send(target, probe=probe)
        with self._lock:
            # The worker can reply before the gateway returns.
            if probe and target.probe == probe and not target.status:
                if result == "sent":
                    target.status = "accepted"
                else:
                    target.probe = None
        return result

    def acknowledge(self, device_id: str, probe: str) -> None:
        with self._lock:
            target = self._devices.get(device_id)
            if (
                not target
                or not target.probe
                or target.expires <= monotonic()
                or not isinstance(probe, str)
                or not probe.isascii()
                or not secrets.compare_digest(target.probe, probe)
            ):
                raise ValueError("Test receipt expired or unknown")
            target.probe = None
            target.status = "browser"

    def test_status(self, device_id: str) -> str | None:
        with self._lock:
            target = self._devices.get(device_id)
            if target and target.status == "accepted" and target.expires <= monotonic():
                return "unconfirmed"
            return target.status if target else None

    def _send(
        self,
        target: _Destination,
        task_id: int | None = None,
        *,
        todo_id: int | None = None,
        watch_id: int | None = None,
        insight: bool = False,
        ttl: int = 300,
        probe: str | None = None,
    ) -> str:
        # Never hold the registry lock or a SQLite transaction during network I/O.
        with self._lock:
            if target not in self._devices.values():
                return "gone"
            subscription = target.subscription
            payload = _payload(target.lang, task_id, todo_id, watch_id)
            if probe:
                payload.update(probe=probe, scope=self._scope)
            if insight:
                payload = {
                    "title": "ContextDock",
                    "insight": True,
                    "tag": "contextdock-insight",
                    "body": "有一处变化值得确认。"
                    if target.lang == "zh"
                    else "One change to review.",
                }
            if self._scope and (
                insight or any(value is not None for value in (task_id, todo_id, watch_id))
            ):
                payload["scope"] = self._scope
        try:
            result = self._sender.send(subscription, payload, ttl=ttl)
        except OSError:
            return "retry"
        except ValueError:
            return "failed"
        if result == "gone":
            with self._lock:
                if target.subscription == subscription:
                    self._devices = {k: v for k, v in self._devices.items() if v is not target}
        return result

    def _remind(self, targets: list[_Destination]) -> None:
        through, rows = reminders.due_since(self._store, min(t.reminder_after for t in targets))
        for target in targets:
            for item_id, due_at in rows:
                if due_at > target.reminder_after:
                    target.alarms[item_id] = (0, 0)
            target.reminder_after = max(through, target.reminder_after)
            for item_id, (retries, due) in list(target.alarms.items()):
                if due > monotonic():
                    continue
                ttl = reminders.ttl_remaining(self._store, item_id)
                if ttl:
                    result = self._send(target, todo_id=item_id, ttl=ttl)
                    if result == "gone":
                        break
                    if result == "retry" and retries < len(_BACKOFF):
                        target.alarms[item_id] = (retries + 1, monotonic() + _BACKOFF[retries])
                        continue
                del target.alarms[item_id]

    def _attend(self, targets: list[_Destination]) -> None:
        from . import attention

        through, rows = attention.due_since(self._store, min(t.watch_after for t in targets))
        for target in targets:
            for watch_id, revision, check_at in rows:
                if check_at > target.watch_after:
                    target.watches.setdefault((watch_id, revision), (0, 0))
            # Never rewind the cursor on a wall-clock correction. The pending
            # batch survives a database lock between discovery and delivery.
            target.watch_after = max(through, target.watch_after)
            # Recheck each destination after earlier network calls. A completed
            # step, lost source or edit invalidates even an already queued cue.
            for key, (retries, due) in list(target.watches.items()):
                if due > monotonic():
                    continue
                ttl = attention.ttl_remaining(self._store, *key)
                if not ttl:
                    del target.watches[key]
                    continue
                result = self._send(target, watch_id=key[0], ttl=ttl)
                if result == "retry" and retries < len(_BACKOFF):
                    target.watches[key] = (retries + 1, monotonic() + _BACKOFF[retries])
                elif result in ("sent", "gone"):
                    # Leave the other cues in the app. Don't ring for every
                    # item that became due while the user was away.
                    target.watches.clear()
                else:
                    del target.watches[key]
                break

    def _insights(self, targets: list[_Destination]) -> None:
        # A transient database lock after provider acceptance must not
        # trigger another send. Retry only the outstanding receipt write.
        if self._receipt is not None:
            stream_alerts.accepted(self._store, *self._receipt)
            self._receipt = None
        if not any(target.insight for target in targets):
            ticket = stream_alerts.reserve(self._store)
            if ticket is None:
                return
            for target in targets:
                target.insight = (ticket, 0, 0)
        for target in targets:
            if not target.insight:
                continue
            ticket, retries, due = target.insight
            if due > monotonic():
                continue
            ttl = stream_alerts.remaining(self._store, ticket)
            if not ttl:
                target.insight = None
                continue
            outcome = self._send(target, insight=True, ttl=ttl)
            if outcome == "retry" and retries < len(_BACKOFF):
                target.insight = (ticket, retries + 1, monotonic() + _BACKOFF[retries])
                continue
            target.insight = None
            if outcome == "sent":
                self._receipt = (ticket, reminders._now())
                stream_alerts.accepted(self._store, *self._receipt)
                self._receipt = None

    def poll(self) -> None:
        """Deliver in revision order. A retry stalls only the affected endpoint."""
        if not self._polling.acquire(blocking=False):
            return
        try:
            with self._lock:
                targets = list(dict.fromkeys(self._devices.values()))
            if targets and self._reminders_enabled:
                self._remind(targets)
                if self._store.agent == "phone":
                    self._attend(targets)
                    if self._scope:
                        self._insights(targets)
            now = monotonic()
            targets = [t for t in targets if t.due <= now]
            if not targets:
                return
            # A completed task's revision is its unique, immutable completion
            # event. Handwritten/imported progress notes cannot trigger a push.
            with self._store._transaction() as db:
                rows = db.execute(
                    "SELECT id,revision FROM tasks WHERE status='done' AND revision>? "
                    "ORDER BY revision",
                    (min(t.cursor for t in targets),),
                ).fetchall()
            visible = None
            if self._conversations_only and rows:
                from .conversations import history

                # Apply the same history limits as the read-only page. Even a
                # title-free alert would disclose a private board task ID.
                visible = {
                    turn["task_id"] for thread in history(self._store) for turn in thread["turns"]
                }
            for task_id, revision in rows:
                if not targets:
                    break
                for target in targets.copy():
                    if revision <= target.cursor:
                        continue
                    if visible is not None and task_id not in visible:
                        target.cursor = revision
                        continue
                    result = self._send(target, task_id)
                    if result == "gone":
                        targets.remove(target)
                    elif result == "retry" and target.retries < len(_BACKOFF):
                        target.due = monotonic() + _BACKOFF[target.retries]
                        target.retries += 1
                        targets.remove(target)
                    else:
                        # A permanent failure must not block later completions.
                        target.cursor = revision
                        target.retries = 0
                        target.due = 0
        finally:
            self._polling.release()

    def _run(self) -> None:
        while not self._stop.wait(_INTERVAL):
            try:
                self.poll()
            except sqlite3.Error:
                # A temporary database lock leaves the cursors unchanged.
                continue

    def start(self) -> None:
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = Thread(target=self._run, name="contextdock-push", daemon=True)
                self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            self._devices.clear()
            worker = self._thread
        if worker and worker is not current_thread():
            worker.join(timeout=1)
