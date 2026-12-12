"""Transient Web Push subscriptions. Only task IDs leave the local journal."""

import sqlite3
from dataclasses import dataclass
from threading import Event, Lock, Thread, current_thread
from time import monotonic

from .store import Store

_INTERVAL = 2
_BACKOFF = (2, 4, 8, 16, 32, 64)


@dataclass(eq=False, repr=False)
class _Destination:
    subscription: dict
    lang: str
    cursor: int
    retries: int = 0
    due: float = 0


def _payload(lang: str, task_id: int | None = None) -> dict:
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

    def __init__(self, store: Store, sender):
        self._store = store
        self._sender = sender
        self._devices: dict[str, _Destination] = {}
        self._lock = Lock()
        self._polling = Lock()
        self._stop = Event()
        self._thread = None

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

    def test(self, device_id: str) -> str:
        with self._lock:
            target = self._devices.get(device_id)
        return self._send(target) if target else "gone"

    def _send(self, target: _Destination, task_id: int | None = None) -> str:
        # Never hold the registry lock or a SQLite transaction during network I/O.
        with self._lock:
            if target not in self._devices.values():
                return "gone"
            subscription = target.subscription
            payload = _payload(target.lang, task_id)
        try:
            result = self._sender.send(subscription, payload, ttl=300)
        except OSError:
            return "retry"
        except ValueError:
            return "failed"
        if result == "gone":
            with self._lock:
                if target.subscription == subscription:
                    self._devices = {k: v for k, v in self._devices.items() if v is not target}
        return result

    def poll(self) -> None:
        """Deliver in revision order. A retry stalls only the affected endpoint."""
        if not self._polling.acquire(blocking=False):
            return
        try:
            with self._lock:
                now = monotonic()
                targets = list(dict.fromkeys(t for t in self._devices.values() if t.due <= now))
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
            for task_id, revision in rows:
                if not targets:
                    break
                for target in targets.copy():
                    if revision <= target.cursor:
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
