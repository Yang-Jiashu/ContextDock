"""Durable, explicitly approved local plans for the personal stream.

Each step runs under a short personal-store writer transaction. A crash between
publishing a file and committing its proof is recoverable by checking the bytes.
No path, executable, URL, recipient or command comes from an insight.
"""

import hashlib
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.policy import SMTP

from . import personal, reminders
from .store import clean

ACTIONS = ("brief", "calendar", "mail", "todo", "prepare")
_STEPS = {name: (name,) for name in ACTIONS[:-1]}
_STEPS["prepare"] = ("brief", "calendar", "mail", "todo")
_EXT = {"brief": "txt", "calendar": "ics", "mail": "eml"}
_SCHEMA = """
CREATE TABLE IF NOT EXISTS stream_plans (
    id INTEGER PRIMARY KEY,
    digest TEXT UNIQUE NOT NULL,
    status TEXT NOT NULL,
    next_at TEXT NOT NULL,
    data TEXT
)
"""
_LIVE = "status IN ('queued','running','retry')"
_NONCE = re.compile(r"[0-9a-f]{104}")
_MAX_FAILURES = 3


def _private(store, *, write=False):
    if not store.isolated or store.vault is not None:
        raise ValueError("Local actions require an isolated personal space without a vault")
    return personal._private(store, write=write)


def _encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _signature(store, nonce, review):
    bound = _encode(["local-actions-v1", store.workspace_id, nonce, review])
    return nonce + hashlib.sha256(bound.encode()).hexdigest()


def _review(insight, action, due_at, nonce):
    if action not in ACTIONS:
        raise ValueError("Unknown local action")
    due = reminders._canonical(due_at)
    if action in ("prepare", "calendar") and not due:
        raise ValueError("Choose an event time with a UTC offset")
    if due and action in ("brief", "mail"):
        raise ValueError("This action has no due date")
    key = clean(insight.get("key"), "insight key", 256)
    title = clean(insight.get("headline"), "headline", 240)
    reason = clean(insight.get("reason"), "reason", 2048)
    suggestion = clean(insight.get("suggestion"), "suggestion", 2048)
    evidence = insight.get("evidence")
    if not (
        isinstance(evidence, list)
        and 1 <= len(evidence) <= 256
        and all(type(i) is int and 0 < i < 2**63 for i in evidence)
    ):
        raise ValueError("Expected insight evidence")
    if len(title.splitlines()) != 1 or any(ord(ch) < 32 for ch in title):
        raise ValueError("Use one line for the title")
    steps = list(_STEPS[action])
    return {
        "key": key,
        "action": action,
        "due_at": due,
        "headline": title,
        "evidence": evidence,
        "steps": steps,
        "outputs": [f"outbox/{nonce[8:]}.{_EXT[s]}" for s in steps if s in _EXT],
        "content": f"{title}\n\n{reason}\n\n{suggestion}",
    }


def preview(store, insight, *, action, due_at=None):
    """Preview the exact text, destinations and evidence without saving an approval."""
    _private(store)
    nonce = f"{int(reminders._now().timestamp()):08x}" + secrets.token_hex(16)
    review = _review(insight, action, due_at, nonce)
    return {**review, "digest": _signature(store, nonce, review)}


def _plan(row):
    return {
        "id": row["id"],
        "status": row["status"],
        "next_at": row["next_at"] or None,
        **json.loads(row["data"]),
    }


def _save(db, plan, status, **detail):
    plan["status"] = status
    plan["events"].append({"at": reminders.now_utc(), "status": status, **detail})
    if status != "retry":
        plan["next_at"] = None
    data = {k: v for k, v in plan.items() if k not in ("id", "status", "next_at")}
    db.execute(
        "UPDATE stream_plans SET status=?,next_at=?,data=? WHERE id=?",
        (status, plan["next_at"] or "", _encode(data), plan["id"]),
    )
    return plan


def _current(db, review):
    # Trusted local callers may supply their own observations. Once a stream
    # exists its snapshot also has to agree under this transaction's lock:
    # a concurrent disconnect, dismissal or source replacement wins.
    if not personal._exists(db, "stream_sources"):
        return True
    from . import stream

    return any(
        card["key"] == review["key"] and card["evidence"] == review["evidence"]
        for card in stream._rank(stream._snapshot(db), db=db)
    )


def approve(store, insight, *, action, digest, due_at=None):
    """Bind one persistent approval to this personal space, preview and evidence."""
    if not isinstance(digest, str) or not _NONCE.fullmatch(digest):
        raise ValueError("Invalid confirmation. Preview again.")
    review = _review(insight, action, due_at, digest[:40])
    if not secrets.compare_digest(digest, _signature(store, digest[:40], review)):
        raise ValueError("Evidence, workspace or action changed. Preview again.")
    with _private(store, write=True) as db:
        db.execute(_SCHEMA)
        old = db.execute("SELECT * FROM stream_plans WHERE digest=?", (digest,)).fetchone()
        if old:
            if old["data"] is None:
                raise ValueError("This plan was forgotten")
            return _plan(old)
        if not 0 <= reminders._now().timestamp() - int(digest[:8], 16) < 600:
            raise ValueError("Confirmation expired. Preview again.")
        if not _current(db, review):
            raise ValueError("Evidence changed or insight closed. Preview again.")
        if db.execute(f"SELECT count(*) FROM stream_plans WHERE {_LIVE}").fetchone()[0] >= 64:
            raise ValueError("At most 64 pending plans per workspace")
        cursor = db.execute(
            "INSERT INTO stream_plans(digest,status,next_at) VALUES (?,'queued','')", (digest,)
        )
        plan = {
            **review,
            "id": cursor.lastrowid,
            "digest": digest,
            "completed": 0,
            "attempts": 0,
            "failures": 0,
            "events": [],
            "todo_id": None,
        }
        return _save(db, plan, "queued")


def plans(store, *, limit=None):
    if limit is not None and (type(limit) is not int or not 0 <= limit < 2**63):
        raise ValueError("Expected a nonnegative plan limit")
    with _private(store) as db:
        if not personal._exists(db, "stream_plans"):
            return []
        return [
            _plan(row)
            for row in db.execute(
                "SELECT * FROM stream_plans WHERE data IS NOT NULL ORDER BY id DESC LIMIT ?",
                (limit if limit is not None else -1,),
            )
        ]


def _lookup(db, plan_id):
    if type(plan_id) is int and 0 < plan_id < 2**63 and personal._exists(db, "stream_plans"):
        row = db.execute(
            "SELECT * FROM stream_plans WHERE id=? AND data IS NOT NULL", (plan_id,)
        ).fetchone()
        if row is not None:
            return _plan(row)
    raise ValueError("Plan not found")


def cancel(store, plan_id):
    """Stop future steps. Never delete an artifact the user may already be editing."""
    with _private(store, write=True) as db:
        plan = _lookup(db, plan_id)
        if plan["status"] in ("queued", "running", "retry"):
            return _save(db, plan, "cancelled")
        return plan


def forget(store, plan_id):
    with _private(store, write=True) as db:
        _lookup(db, plan_id)
        db.execute(
            "UPDATE stream_plans SET status='forgotten',data=NULL,next_at='' WHERE id=?",
            (plan_id,),
        )
        return {"id": plan_id, "forgotten": True}


def _ical_line(field, text):
    # RFC 5545 TEXT escaping and folding at octet boundaries, never inside UTF-8.
    text = "\n".join(text.splitlines())
    for old, new in (("\\", "\\\\"), (";", r"\;"), (",", r"\,"), ("\n", r"\n")):
        text = text.replace(old, new)
    line = bytearray(field.encode() + b":")
    width = len(line)
    for char in text:
        data = char.encode()
        if width + len(data) > 75:
            line.extend(b"\r\n ")
            width = 1
        line.extend(data)
        width += len(data)
    return bytes(line)


def _artifact(plan, step):
    body = plan["content"] + "\n"
    if step == "brief":
        return body.encode()
    if step == "mail":
        msg = EmailMessage(policy=SMTP)
        msg["X-Unsent"] = "1"
        msg["Subject"] = plan["headline"]
        msg.set_content(body, charset="utf-8", cte="base64")
        return msg.as_bytes()
    stamp = datetime.fromtimestamp(int(plan["digest"][:8], 16), UTC)
    start = datetime.fromisoformat(plan["due_at"])
    return b"\r\n".join(
        (
            b"BEGIN:VCALENDAR",
            b"VERSION:2.0",
            b"PRODID:-//ContextDock//Personal Agent//EN",
            b"BEGIN:VEVENT",
            f"UID:{plan['digest'][8:40]}@contextdock.invalid".encode(),
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}".encode(),
            f"DTSTART:{start:%Y%m%dT%H%M%SZ}".encode(),
            b"DURATION:PT30M",
            _ical_line("SUMMARY", plan["headline"]),
            _ical_line("DESCRIPTION", body),
            b"END:VEVENT",
            b"END:VCALENDAR",
            b"",
        )
    )


class _Conflict(Exception):
    """Unsafe destination or changed evidence. Never retry by overwriting the file."""


def _plain(st):
    return not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


@contextmanager
def _destination(store, name, verify_only):
    outbox = store.path.parent / "outbox"
    try:
        if not verify_only:
            outbox.mkdir(mode=0o700, exist_ok=True)
        info = outbox.lstat()
    except (FileNotFoundError, FileExistsError):
        raise _Conflict from None
    if not stat.S_ISDIR(info.st_mode) or not _plain(info) or outbox.resolve() != outbox:
        raise _Conflict
    # Anchor the entire write to an opened directory on POSIX, including cleanup.
    # Windows has no dir_fd. Refuse reparse points and verify directory identity.
    fd = None
    if os.name == "posix":
        fd = os.open(outbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if fd is not None and not os.path.samestat(info, os.fstat(fd)):
            raise _Conflict
        yield fd, name if fd is not None else outbox / name
        if not os.path.samestat(info, outbox.lstat()):
            raise _Conflict
    finally:
        if fd is not None:
            os.close(fd)


def _check_file(directory, path, expected):
    st = os.stat(path, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(st.st_mode) or st.st_size != len(expected) or not _plain(st):
        raise _Conflict
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    if directory is not None:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, dir_fd=directory), "rb") as handle:
        if (
            not os.path.samestat(st, os.fstat(handle.fileno()))
            or handle.read(len(expected) + 1) != expected
            or not os.path.samestat(st, os.stat(path, dir_fd=directory, follow_symlinks=False))
        ):
            raise _Conflict


def _publish(directory, path, payload):
    stage = secrets.token_hex(16) + ".part"
    if directory is None:
        stage = path.parent / stage
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    fd = os.open(stage, flags, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        # Same-volume no-replace publication. Never clobber an existing file.
        try:
            if directory is None:
                os.rename(stage, path)  # Windows rename fails if the target exists.
            else:
                os.link(stage, path, src_dir_fd=directory, dst_dir_fd=directory)
        except FileExistsError:
            pass
    finally:
        try:
            os.unlink(stage, dir_fd=directory)
        except FileNotFoundError:
            pass


def _file(store, plan, step, *, verify_only=False):
    name = f"{plan['digest'][8:40]}.{_EXT[step]}"
    payload = _artifact(plan, step)
    with _destination(store, name, verify_only) as (directory, path):
        try:
            _check_file(directory, path, payload)
        except FileNotFoundError:
            if verify_only:
                raise _Conflict from None
            _publish(directory, path, payload)
            _check_file(directory, path, payload)
    return hashlib.sha256(payload).hexdigest()


def _todo(db, plan):
    # Use the same retry schema as reminders.add, committing progress atomically.
    db.execute(reminders._SCHEMA)
    db.execute("CREATE INDEX IF NOT EXISTS personal_todos_due ON personal_todos(done,due_at)")
    key = hashlib.sha256(("stream-" + plan["digest"]).encode()).digest()
    now = reminders.now_utc()
    db.execute(
        "INSERT INTO personal_todos(request_hash,title,due_at,created_at,active_at) "
        "VALUES (?,?,?,?,?) ON CONFLICT(request_hash) DO NOTHING",
        (key, plan["headline"], plan["due_at"], now, now),
    )
    row = db.execute(
        "SELECT id,title,due_at FROM personal_todos WHERE request_hash=?", (key,)
    ).fetchone()
    if row["title"] != plan["headline"] or row["due_at"] != plan["due_at"]:
        raise _Conflict
    return {"todo_id": row["id"]}


def _advance(store, db, row, keys):
    plan = _plan(row)
    digest = row["digest"]
    review = {
        field: plan[field]
        for field in (
            "key",
            "action",
            "due_at",
            "headline",
            "evidence",
            "steps",
            "outputs",
            "content",
        )
    }
    if (
        not _NONCE.fullmatch(digest)
        or plan["digest"] != digest
        or not secrets.compare_digest(digest, _signature(store, digest[:40], review))
        or plan["key"] not in keys
        or not _current(db, review)
    ):
        return _save(db, plan, "stale")
    if plan["next_at"] and plan["next_at"] > reminders.now_utc():
        return None
    index = plan["completed"]
    step = plan["steps"][index]
    plan["attempts"] += 1

    # A verified predecessor can disappear or be edited between steps. Recheck
    # against both the approved bytes and the recorded proof, before and after.
    def verify_dependencies():
        for predecessor in plan["steps"][:index]:
            proof_hash = _file(store, plan, predecessor, verify_only=True)
            if not any(
                e.get("step") == predecessor and e.get("sha256") == proof_hash
                for e in plan["events"]
            ):
                raise _Conflict

    db.execute("SAVEPOINT stream_step")
    try:
        verify_dependencies()
        proof = _todo(db, plan) if step == "todo" else {"sha256": _file(store, plan, step)}
        verify_dependencies()
    except (_Conflict, OSError) as error:
        db.execute("ROLLBACK TO stream_step")
        db.execute("RELEASE stream_step")
        if isinstance(error, _Conflict):
            return _save(db, plan, "failed", step=step, error="artifact_conflict")
        plan["failures"] += 1
        if plan["failures"] >= _MAX_FAILURES:
            return _save(db, plan, "failed", step=step, error="local_io")
        delay = timedelta(seconds=5 * 2 ** (plan["failures"] - 1))
        plan["next_at"] = reminders._stamp(reminders._now() + delay)
        return _save(db, plan, "retry", step=step, error="local_io")
    db.execute("RELEASE stream_step")
    if "todo_id" in proof:
        plan["todo_id"] = proof["todo_id"]
    plan["failures"] = 0
    plan["completed"] += 1
    status = "done" if plan["completed"] == len(plan["steps"]) else "running"
    return _save(db, plan, status, step=step, **proof)


def tick(store, keys: set[str]):
    """Reconcile only against a fresh, authoritative set of still-current insights."""
    if not isinstance(keys, (set, frozenset)) or not all(isinstance(k, str) for k in keys):
        raise ValueError("Expected current insight keys")
    with _private(store) as db:
        if not personal._exists(db, "stream_plans"):
            return []
        pending = db.execute(
            f"SELECT id FROM stream_plans WHERE {_LIVE} ORDER BY next_at,id LIMIT 8"
        ).fetchall()
    changes = []
    for item in pending:
        with _private(store, write=True) as db:
            row = db.execute(
                f"SELECT * FROM stream_plans WHERE id=? AND {_LIVE}", (item["id"],)
            ).fetchone()
            if row:
                result = _advance(store, db, row, keys)
                if result:
                    changes.append(result)
    return changes
