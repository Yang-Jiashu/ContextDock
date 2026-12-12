"""Explicit, previewed text conversations backed by ordinary handoffs and tasks."""

import hashlib
import hmac
import json
import re
import secrets
import time

from .personal import _checked
from .store import Store, clean, name

_PREVIEW_SECONDS = 300
_MAX_THREADS = 20
_MAX_TURNS = 30
_CONTEXT_PAIRS = 4
_MAX_BODY = 4000

# Only references and the user's original question belong here. The task itself
# remains the source of truth for status, answer, routing and completion pushes.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversation_turns (
    task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
    thread_id INTEGER NOT NULL REFERENCES tasks(id),
    text TEXT NOT NULL, request_hash BLOB NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL, digest TEXT NOT NULL UNIQUE
)
"""
_TURNS = """
SELECT c.task_id, c.text, COALESCE(t.owner,t.to_agent) AS agent,
    CASE WHEN t.status='open' AND d.task_id IS NULL THEN 'expired'
         ELSE t.status END AS status, t.summary AS answer
FROM conversation_turns c JOIN tasks t ON c.task_id=t.id
LEFT JOIN dispatches d ON d.task_id=t.id AND d.revision=t.revision AND d.expires>?
WHERE c.thread_id=?
"""


def _exists(db, table):
    return (
        db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        is not None
    )


def _check_phone(store):
    if store.agent != "phone":
        raise ValueError("Conversations require the phone agent")


def _fields(store, text, agent, thread_id, memory_ids, lang):
    _check_phone(store)

    def valid_id(value):
        return type(value) is int and 1 <= value < 2**63

    if thread_id is not None and not valid_id(thread_id):
        raise ValueError("Invalid conversation ID")
    if (
        not isinstance(memory_ids, list)
        or len(memory_ids) > 20
        or not all(valid_id(value) for value in memory_ids)
        or len(set(memory_ids)) != len(memory_ids)
    ):
        raise ValueError("Choose up to 20 distinct memory IDs")
    if lang not in ("zh", "en"):
        raise ValueError("Choose zh or en")
    return _checked(text, "message", 2000), name(agent), thread_id, memory_ids, lang


def _memories(db, ids):
    if not ids:
        return []
    if not _exists(db, "personal_memories"):
        raise ValueError("Selected memory is unavailable. Preview again.")
    placeholders = ",".join("?" for _ in ids)
    rows = db.execute(
        f"SELECT id,body,created_at FROM personal_memories WHERE id IN ({placeholders})", ids
    )
    selected = {i: (i, _checked(text, "memory", _MAX_BODY), created) for i, text, created in rows}
    if len(selected) != len(ids):
        raise ValueError("Selected memory is unavailable. Preview again.")
    return [selected[i] for i in ids]


def _prior(db, thread_id, now):
    if thread_id is None:
        return 0, []
    if not _exists(db, "conversation_turns"):
        raise ValueError("Conversation not found")
    revision = db.execute(
        "SELECT MAX(t.revision) FROM conversation_turns c JOIN tasks t ON t.id=c.task_id "
        "WHERE c.thread_id=?",
        (thread_id,),
    ).fetchone()[0]
    if revision is None:
        raise ValueError("Conversation not found")
    if db.execute(
        f"SELECT 1 FROM ({_TURNS}) WHERE status IN ('open','claimed') LIMIT 1", (now, thread_id)
    ).fetchone():
        raise ValueError("Wait for the current reply before sending another message")
    rows = db.execute(
        _TURNS + " AND t.status='done' ORDER BY c.task_id DESC LIMIT ?",
        (now, thread_id, _CONTEXT_PAIRS),
    )
    return revision, [dict(row) for row in rows]


def _compose(text, memories, prior, lang):
    zh = lang == "zh"
    title = " ".join(text.split())
    if len(title) > 80:
        title = title[:79] + "…"
    parts = [("当前请求" if zh else "Current request") + "\n" + text]
    if memories:
        parts.append(
            ("选中记忆" if zh else "Selected memories")
            + "\n"
            + "\n".join("- " + body for _, body, _ in memories)
        )
    body = "\n\n".join(parts)
    if len(body) > _MAX_BODY:
        raise ValueError("The selected memories and message exceed 4000 characters")
    # Keep only complete question/answer pairs. Never silently clip a memory.
    heading = "\n\n" + ("近期对话" if zh else "Recent conversation") + "\n"
    history = ""
    for turn in prior:
        entry = (
            ("我" if zh else "Me")
            + " · "
            + turn["text"]
            + "\n"
            + turn["agent"]
            + " · "
            + turn["answer"]
        )
        candidate = entry + ("\n\n" + history if history else "")
        if len(body) + len(heading) + len(candidate) > _MAX_BODY:
            break
        history = candidate
    if history:
        body += heading + history
    return clean(title, "title", 240), _checked(body, "handoff", _MAX_BODY)


def _encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _review(store, db, fields, nonce):
    text, agent, thread_id, memory_ids, lang = fields
    now = time.time()
    engine = store._engine(db, agent)
    lease = db.execute(
        "SELECT token FROM worker_leases WHERE agent=? AND expires>?", (agent, now)
    ).fetchone()
    if not lease or engine not in ("codex", "claude", "ollama"):
        raise ValueError("Worker is offline. Preview again.")
    revision, prior = _prior(db, thread_id, now)
    memories = _memories(db, memory_ids)
    title, body = _compose(text, memories, prior, lang)
    # A heartbeat extends expiry without changing the lease secret. Restarting
    # a worker (even with the same name and engine) invalidates all old previews.
    binding = [nonce, fields, engine, revision, memories, title, body]
    details = {}
    if engine == "ollama":
        from .worker import ollama_details

        details = ollama_details(db, agent)
        binding.append(details)
    encoded = _encode(binding)
    signature = hmac.new(lease[0].encode(), encoded, hashlib.sha256).hexdigest()
    return {
        "agent": agent,
        "engine": engine,
        "title": title,
        "body": body,
        "digest": nonce + signature,
        **details,
    }


def preview(store: Store, *, text, agent, thread_id, memory_ids, lang):
    """Preview exactly the title and handoff supplied to the text worker."""
    fields = _fields(store, text, agent, thread_id, memory_ids, lang)
    nonce = f"{int(time.time()):08x}" + secrets.token_hex(8)
    with store._transaction() as db:
        return _review(store, db, fields, nonce)


def send(store: Store, *, text, agent, thread_id, memory_ids, lang, digest, request_id, device):
    """Confirm and enqueue one turn. The complete preview enters the project journal."""
    fields = _fields(store, text, agent, thread_id, memory_ids, lang)
    text, agent, thread_id, memory_ids, lang = fields
    request_hash = hashlib.sha256(_checked(request_id, "request_id", 128).encode()).digest()
    device = clean(device, "device", 128)
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{88}", digest):
        raise ValueError("Invalid confirmation. Preview again.")
    fingerprint = hashlib.sha256(_encode([fields, digest])).hexdigest()
    with store._transaction(write=True) as db:
        db.execute(_SCHEMA)
        db.execute(
            "CREATE INDEX IF NOT EXISTS turns_by_thread ON conversation_turns(thread_id,task_id)"
        )
        old = db.execute(
            "SELECT task_id,thread_id,fingerprint FROM conversation_turns WHERE request_hash=?",
            (request_hash,),
        ).fetchone()
        if old:
            if old["fingerprint"] != fingerprint:
                raise ValueError("request_id has already been used with different content")
            return {"task_id": old["task_id"], "thread_id": old["thread_id"]}
        if db.execute("SELECT 1 FROM conversation_turns WHERE digest=?", (digest,)).fetchone():
            raise ValueError("This preview was already sent")
        if not 0 <= time.time() - int(digest[:8], 16) <= _PREVIEW_SECONDS:
            raise ValueError("Confirmation expired. Preview again.")
        review = _review(store, db, fields, digest[:24])
        if not secrets.compare_digest(review["digest"], digest):
            raise ValueError("Conversation, worker or memories changed. Preview again.")
        note = store._add(db, review["body"], "handoff", [], agent)
        task = store._create_task(db, review["title"], [], agent, handoff_id=note["id"])
        task_id = task["id"]
        thread_id = thread_id or task_id
        audit = (
            f"对话任务 #{task_id} 已派发给 {agent}。请求、所附对话和选中记忆已写入项目记录。"
            if lang == "zh"
            else f"Conversation task #{task_id} dispatched to {agent}. The request, included turns and selected memories are in the project journal."
        )
        event = store._add(db, audit, "progress", [], agent)
        db.execute(
            "UPDATE tasks SET updated_at=?,revision=? WHERE id=?",
            (event["created_at"], event["id"], task_id),
        )
        db.execute(
            "INSERT INTO dispatches(task_id,revision,device,expires) VALUES (?,?,?,?)",
            (task_id, event["id"], device, time.time() + 120),
        )
        db.execute(
            "INSERT INTO conversation_turns(task_id,thread_id,text,request_hash,fingerprint,digest) "
            "VALUES (?,?,?,?,?,?)",
            (task_id, thread_id, text, request_hash, fingerprint, digest),
        )
        return {"task_id": task_id, "thread_id": thread_id}


def history(store: Store):
    """Bounded recent conversations, including expired and failed dispatches."""
    _check_phone(store)
    with store._transaction() as db:
        if not _exists(db, "conversation_turns"):
            return []
        rows = db.execute(
            "SELECT c.thread_id,first.title FROM conversation_turns c "
            "JOIN tasks t ON t.id=c.task_id JOIN tasks first ON first.id=c.thread_id "
            "GROUP BY c.thread_id ORDER BY MAX(t.revision) DESC LIMIT ?",
            (_MAX_THREADS,),
        )
        result = []
        now = time.time()
        for thread_id, title in rows:
            turns = db.execute(
                _TURNS + " ORDER BY c.task_id DESC LIMIT ?", (now, thread_id, _MAX_TURNS)
            )
            result.append(
                {"id": thread_id, "title": title, "turns": [dict(turn) for turn in turns][::-1]}
            )
        return result
