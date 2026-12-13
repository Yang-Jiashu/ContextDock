"""One-time approvals for delayed text dispatches in a running personal session.

No persistent grants. The server calls revoke() on device sign-out, and calls
tick() from its foreground loop. The original, time-limited preview must be
confirmed while valid. Execution additionally requires a matching fresh preview.
"""

import hashlib
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from threading import RLock

from . import conversations as chat
from . import relay
from .personal import _checked
from .reminders import _canonical
from .store import Store, clean

_MAX_PLANS = 64
_MAX_DELAY = 7 * 86400
_GRACE = 60


@dataclass(repr=False)
class _Plan:
    device: str
    run_at: float
    digest: str
    request_hash: bytes
    fingerprint: bytes
    item: dict
    payload: dict | None

    def stop(self, status):
        self.payload = None
        self.item["status"] = status


def _key(request_id):
    return hashlib.sha256(_checked(request_id, "request_id", 128).encode()).digest()


def _verify(store, db, fields, digest, request_hash):
    """Match the exact signed payload, including the lease and thread revision."""
    if (
        chat._exists(db, "conversation_turns")
        and db.execute(
            "SELECT 1 FROM conversation_turns WHERE request_hash=? OR digest=?",
            (request_hash, digest),
        ).fetchone()
    ):
        raise ValueError("This request or preview has already been sent")
    review = chat._review(store, db, fields, digest[:24])
    if not secrets.compare_digest(review["digest"], digest):
        raise ValueError("Conversation, worker or memories changed. Preview again.")
    return review


class Planner:
    """Hold only the current server's device-scoped plans, bounded by its lifetime."""

    def __init__(self, store: Store, deadline=None):
        self._store = store
        self._deadline = deadline if deadline is not None else time.monotonic() + _MAX_DELAY
        self._lock = RLock()
        self._plans: dict[str, _Plan] = {}
        # Keep consumed preview and retry keys even after their device disconnects.
        self._reserved: set[str] = set()
        self._keys: set[bytes] = set()
        self._relays = relay.Reviews(store, self._deadline)

    def relay_preview(self, **fields):
        with self._lock:
            return self._relays.preview(**fields)

    def start_relay(self, *, request_id, **fields):
        with self._lock:
            key = _key(request_id)
            item = self._relays.start(
                request_id=request_id, key=key, reserved=key in self._keys, **fields
            )
            self._keys.add(key)
            return item

    def list_relays(self, device):
        with self._lock:
            return self._relays.items(device)

    def cancel_relay(self, device, relay_id):
        with self._lock:
            return self._relays.cancel(device, relay_id)

    def schedule(
        self,
        *,
        device,
        run_at,
        text,
        agent,
        thread_id,
        memory_ids,
        lang,
        digest,
        request_id,
        step=None,
        use_tools=False,
    ) -> dict:
        """Approve this preview for exactly one future dispatch."""
        device = clean(device, "device", 128)
        stamp = _canonical(run_at)
        if not stamp:
            raise ValueError("Choose a UTC dispatch time")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{88}", digest):
            raise ValueError("Invalid confirmation. Preview again.")
        fields = chat._fields(
            self._store, text, agent, thread_id, memory_ids, lang, step, use_tools
        )
        request_hash = _key(request_id)
        fingerprint = hashlib.sha256(chat._encode([fields, digest, stamp])).digest()
        at = datetime.fromisoformat(stamp).timestamp()
        with self._lock:
            owned = [p for p in self._plans.values() if p.device == device]
            for plan in owned:
                if plan.request_hash == request_hash and plan.fingerprint == fingerprint:
                    return dict(plan.item)
            if request_hash in self._keys or digest in self._reserved:
                raise ValueError("This request or preview has already been used")
            if len(owned) >= _MAX_PLANS:
                raise ValueError("Reached the limit of 64 plans per device and session")
            with self._store._transaction() as db:
                review = _verify(self._store, db, fields, digest, request_hash)
            now = time.time()
            if not 0 <= now - int(digest[:8], 16) <= chat._PREVIEW_SECONDS:
                raise ValueError("Confirmation expired. Preview again.")
            if not 0 < at - now <= _MAX_DELAY or at - now >= self._deadline - time.monotonic():
                raise ValueError("Choose a future time before the session expires")
            item = {
                "id": secrets.token_hex(16),
                "title": review["title"],
                "agent": review["agent"],
                "engine": review["engine"],
                "run_at": stamp,
                "status": "scheduled",
                "thread_id": thread_id,
                "task_id": None,
            }
            if "model" in review:
                item["model"] = review["model"]
            payload = {
                "text": text,
                "agent": agent,
                "thread_id": thread_id,
                "memory_ids": list(memory_ids),
                "lang": lang,
                "request_id": request_id,
            }
            if use_tools:
                payload["use_tools"] = item["use_tools"] = True
            if step is not None:
                payload["step"] = dict(step)
                item["step"] = dict(step)
            self._plans[item["id"]] = _Plan(
                device, at, digest, request_hash, fingerprint, item, payload
            )
            self._reserved.add(digest)
            self._keys.add(request_hash)
            return dict(item)

    def send(self, *, device, digest, request_id, **kwargs):
        """Keep scheduled previews mutually exclusive with immediate sends."""
        with self._lock:
            if (
                not isinstance(digest, str)
                or digest in self._reserved
                or _key(request_id) in self._keys
            ):
                raise ValueError("Invalid or scheduled confirmation. Preview again.")
            return chat.send(
                self._store, device=device, digest=digest, request_id=request_id, **kwargs
            )

    def list_items(self, device):
        with self._lock:
            plans = [plan for plan in self._plans.values() if plan.device == device]
            plans.sort(key=lambda plan: (plan.payload is None, plan.run_at))
            return [dict(plan.item) for plan in plans]

    def cancel(self, device, plan_id):
        """Cancellation may win the lock before dispatch, never undo a submitted call."""
        with self._lock:
            plan = self._plans.get(plan_id) if isinstance(plan_id, str) else None
            if not plan or plan.device != device:
                raise ValueError("Unknown scheduled request")
            if plan.item["status"] == "dispatched":
                raise ValueError("Already dispatched. Check the conversation.")
            plan.stop("cancelled")
            return dict(plan.item)

    def revoke(self, device):
        with self._lock:
            self._relays.revoke(device)
            for key, plan in list(self._plans.items()):
                if plan.device == device:
                    del self._plans[key]

    def _dispatch(self, plan):
        payload = dict(plan.payload)
        request_id = payload.pop("request_id")
        # Never pass an expired digest to send(). Check BOTH signatures against
        # one SQLite snapshot. A concurrent change after this read is caught by
        # send() revalidating the fresh signature inside its write transaction.
        fresh = chat.preview(self._store, **payload)
        fields = chat._fields(self._store, **payload)
        with self._store._transaction() as db:
            _verify(self._store, db, fields, plan.digest, plan.request_hash)
            _verify(self._store, db, fields, fresh["digest"], plan.request_hash)
        if not self._in_time(plan):
            raise ValueError("Missed the approved dispatch time")
        result = chat.send(
            self._store,
            device=plan.device,
            digest=fresh["digest"],
            _in_time=lambda: self._in_time(plan),
            request_id=request_id,
            **payload,
        )
        plan.item.update(result)
        plan.stop("dispatched")

    def _in_time(self, plan):
        return time.monotonic() < self._deadline and 0 <= time.time() - plan.run_at <= _GRACE

    def tick(self):
        """Fail closed. Late or uncertain approvals require review and never auto-retry."""
        with self._lock:
            self._relays.tick()
            for plan in sorted(self._plans.values(), key=lambda p: p.run_at):
                if not plan.payload:
                    continue
                if time.monotonic() < self._deadline and time.time() < plan.run_at:
                    continue
                if not self._in_time(plan):
                    plan.stop("needs_review")
                    continue
                try:
                    self._dispatch(plan)
                except (ValueError, sqlite3.Error):
                    plan.stop("needs_review")
