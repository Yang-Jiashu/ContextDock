"""Explicit, previewed text conversations backed by ordinary handoffs and tasks."""

import hashlib
import hmac
import json
import re
import secrets
import time

from . import memory_lifecycle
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
# Only IDs explicitly selected for this turn belong here. Earlier turns and
# matching text are not evidence that a memory was attached.
_MEMORY_USES = """
CREATE TABLE IF NOT EXISTS personal_memory_uses (
    task_id INTEGER NOT NULL REFERENCES conversation_turns(task_id),
    memory_id INTEGER NOT NULL REFERENCES personal_memories(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, memory_id)
) WITHOUT ROWID
"""
_MEMORY_USE_INDEX = """
CREATE INDEX IF NOT EXISTS uses_by_memory ON personal_memory_uses(memory_id,task_id)
"""
_TURNS = """
SELECT c.task_id, c.text, t.updated_at, COALESCE(t.owner,t.to_agent) AS agent,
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


def _fields(store, text, agent, thread_id, memory_ids, lang, step=None, use_tools=False):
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
    if type(use_tools) is not bool:
        raise ValueError("Invalid local tool approval")
    if step is not None:
        if (
            not isinstance(step, dict)
            or set(step) != {"goal_id", "item_id"}
            or not all(valid_id(x) for x in step.values())
        ):
            raise ValueError("Invalid goal step")
        step = (step["goal_id"], step["item_id"])
    return (
        _checked(text, "message", 2000),
        name(agent),
        thread_id,
        tuple(memory_ids),
        lang,
        step,
        use_tools,
    )


def _memories(db, ids):
    if not ids:
        return []
    # Bind the revision even for an edit that restores the same visible text.
    selected = {
        row["id"]: (
            row["id"],
            _checked(row["body"], "memory", _MAX_BODY),
            (row["created_at"], row["revision"]),
        )
        for row in memory_lifecycle.active(db, ids)
    }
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
    # Retain old answers for audit, but never silently reuse withdrawn context.
    stale = memory_lifecycle.stale_turns(db)
    return revision, [dict(row) for row in rows if row["task_id"] not in stale]


def _compose(text, memories, prior, lang, *, require_all=False, included=None):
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
            if require_all:
                raise ValueError("The reply and selected memories exceed the context budget")
            break
        if included is not None:
            included.append(turn["task_id"])
        history = candidate
    if history:
        history = heading + history
    if memories:
        from .thresholds import hint

        # Compute only from the present selection. The user sees and signs the
        # same calculation the worker receives, with no implicit memory reads.
        extra = hint(text, [record for _, record, _ in memories])
        if not extra and len(memories) == 1:
            from .references import citation

            reference = citation(text, memories[0][1])
            if reference:
                extra = ("本轮引用原文" if zh else "Current reference") + "\n" + reference
        if extra and len(body) + len(history) + 2 + len(extra) <= _MAX_BODY:
            body += "\n\n" + extra
    body += history
    return clean(title, "title", 240), _checked(body, "handoff", _MAX_BODY)


def conflicting_count(store, task_id, handoff, answer):
    """Only a real, previewed conversation with explicit selections is eligible."""
    from .thresholds import conflicting_gap

    if not conflicting_gap(handoff, answer):
        return False
    with store._transaction() as db:
        if not (_exists(db, "conversation_turns") and _exists(db, "personal_memory_uses")):
            return False
        row = db.execute(
            "SELECT c.text FROM conversation_turns c JOIN personal_memory_uses m "
            "ON c.task_id=m.task_id WHERE c.task_id=? LIMIT 1",
            (task_id,),
        ).fetchone()
    if not row:
        return False
    # An ordinary project note or a pasted calculation is not a generated check.
    return handoff.startswith(
        (
            "当前请求\n" + row[0] + "\n\n选中记忆\n",
            "Current request\n" + row[0] + "\n\nSelected memories\n",
        )
    )


def _encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _review(store, db, fields, nonce, *, included=None):
    text, agent, thread_id, memory_ids, lang, link, use_tools = fields
    now = time.time()
    engine = store._engine(db, agent)
    lease = db.execute(
        "SELECT token FROM worker_leases WHERE agent=? AND expires>?", (agent, now)
    ).fetchone()
    from .worker import ENGINES, worker_details

    if not lease or engine not in ENGINES:
        raise ValueError("Worker is offline. Preview again.")
    revision, prior = _prior(db, thread_id, now)
    memories = _memories(db, memory_ids)
    title, body = _compose(text, memories, prior, lang, included=included)
    # A heartbeat extends expiry without changing the lease secret. Restarting
    # a worker (even with the same name and engine) invalidates all old previews.
    # Preserve the original fingerprint of ordinary 0.7 conversations.
    binding = [
        nonce,
        fields if (link or use_tools) else fields[:5],
        engine,
        revision,
        memories,
        title,
        body,
    ]
    if link:
        binding.append(_step_revision(db, *link, now))
    details = {"use_tools": True} if use_tools else {}
    model = worker_details(db, agent, engine)
    if model:
        details.update(model)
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


def preview(store: Store, *, text, agent, thread_id, memory_ids, lang, step=None, use_tools=False):
    """Preview exactly the title and handoff supplied to the text worker."""
    fields = _fields(store, text, agent, thread_id, memory_ids, lang, step, use_tools)
    nonce = f"{int(time.time()):08x}" + secrets.token_hex(8)
    with store._transaction() as db:
        return _review(store, db, fields, nonce)


def send(
    store: Store,
    *,
    text,
    agent,
    thread_id,
    memory_ids,
    lang,
    digest,
    request_id,
    device,
    step=None,
    use_tools=False,
    _in_time=None,
    _relay_guard=None,
):
    """Confirm and enqueue one turn. The complete preview enters the project journal."""
    fields = _fields(store, text, agent, thread_id, memory_ids, lang, step, use_tools)
    text, agent, thread_id, memory_ids, lang, link, use_tools = fields
    request_hash = hashlib.sha256(_checked(request_id, "request_id", 128).encode()).digest()
    device = clean(device, "device", 128)
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{88}", digest):
        raise ValueError("Invalid confirmation. Preview again.")
    fingerprint = hashlib.sha256(
        _encode([fields if (link or use_tools) else fields[:5], digest])
    ).hexdigest()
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
            # A relay handles retries in the live device session only. Never re-arm
            # automatic review from a previous conversation or after a restart.
            if _relay_guard is not None or old["fingerprint"] != fingerprint:
                raise ValueError("request_id has already been used with different content")
            return {"task_id": old["task_id"], "thread_id": old["thread_id"]}
        if db.execute("SELECT 1 FROM conversation_turns WHERE digest=?", (digest,)).fetchone():
            raise ValueError("This preview was already sent")
        if not 0 <= time.time() - int(digest[:8], 16) <= _PREVIEW_SECONDS:
            raise ValueError("Confirmation expired. Preview again.")
        included = []
        review = _review(store, db, fields, digest[:24], included=included)
        if not secrets.compare_digest(review["digest"], digest):
            raise ValueError("Conversation, worker or memories changed. Preview again.")
        # A competing writer may have held the SQLite lock through the session
        # deadline or grace window. The scheduler supplies this guard locally.
        if _in_time is not None and not _in_time():
            raise ValueError("Missed the approved dispatch time")
        # Check the second worker and authorized conversation under the same write lock.
        expires = time.time() + 120
        if _relay_guard is not None:
            expires = min(expires, _relay_guard(db))
            if expires <= time.time():
                raise ValueError("Review authorization expired")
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
            (task_id, event["id"], device, expires),
        )
        db.execute(
            "INSERT INTO conversation_turns(task_id,thread_id,text,request_hash,fingerprint,digest) "
            "VALUES (?,?,?,?,?,?)",
            (task_id, thread_id, text, request_hash, fingerprint, digest),
        )
        memory_lifecycle.record_parents(db, task_id, included)
        if memory_ids:
            db.execute(_MEMORY_USES)
            db.execute(_MEMORY_USE_INDEX)
            db.executemany(
                "INSERT INTO personal_memory_uses(task_id,memory_id) VALUES (?,?)",
                ((task_id, memory_id) for memory_id in memory_ids),
            )
            memory_lifecycle.record_uses(db, task_id, memory_ids)
        if use_tools:
            db.execute(
                "CREATE TABLE IF NOT EXISTS personal_tool_grants ("
                "task_id INTEGER PRIMARY KEY REFERENCES dispatches(task_id) ON DELETE CASCADE,"
                "lang TEXT NOT NULL)"
            )
            db.execute(
                "INSERT INTO personal_tool_grants(task_id,lang) VALUES (?,?)", (task_id, lang)
            )
        if link:
            db.execute(_RUN_SCHEMA)
            db.execute(
                "CREATE INDEX IF NOT EXISTS step_tasks ON personal_step_runs(item_id,task_id)"
            )
            db.execute(
                "INSERT INTO personal_step_runs(task_id,item_id) VALUES (?,?)", (task_id, link[1])
            )
        return {"task_id": task_id, "thread_id": thread_id}


def _reviewable(rows, stale):
    """Preserve historical replies for audit but flag those unfit for reuse."""
    turns = [dict(row) for row in rows]
    for turn in turns:
        if turn["task_id"] in stale:
            turn["stale"] = True
    return turns


def history(store: Store, *, include_stale_flags=True):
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
        # Observers must not be able to infer private changes from a flag or ETag.
        stale = memory_lifecycle.stale_turns(db) if include_stale_flags else set()
        result = []
        now = time.time()
        for thread_id, title in rows:
            turns = db.execute(
                _TURNS + " ORDER BY c.task_id DESC LIMIT ?", (now, thread_id, _MAX_TURNS)
            )
            result.append(
                {"id": thread_id, "title": title, "turns": _reviewable(turns, stale)[::-1]}
            )
        return result


_RUN_SCHEMA = """
CREATE TABLE IF NOT EXISTS personal_step_runs (
    task_id INTEGER PRIMARY KEY REFERENCES conversation_turns(task_id),
    item_id INTEGER NOT NULL REFERENCES personal_goal_steps(item_id)
)
"""
_RUNS = """
SELECT r.item_id,r.task_id,c.thread_id,t.revision,COALESCE(t.owner,t.to_agent) AS agent,
    CASE WHEN t.status='open' AND d.task_id IS NULL THEN 'expired'
         ELSE t.status END AS status
    {detail}
FROM personal_step_runs r
JOIN personal_goal_steps s ON s.item_id=r.item_id
JOIN personal_goals g ON g.id=s.goal_id
JOIN personal_todos p ON p.id=s.item_id
JOIN conversation_turns c ON c.task_id=r.task_id
JOIN tasks t ON t.id=r.task_id
LEFT JOIN dispatches d ON d.task_id=t.id AND d.revision=t.revision AND d.expires>?
WHERE g.archived=0 AND p.title IS NOT NULL
"""


def _step_revision(db, goal_id, item_id, now):
    from .goals import step_revision

    version = step_revision(db, goal_id, item_id)
    if _exists(db, "personal_step_runs"):
        latest = db.execute(
            _RUNS.format(detail="") + " AND r.item_id=? ORDER BY r.task_id DESC LIMIT 1",
            (now, item_id),
        ).fetchone()
        if latest:
            if latest["status"] in ("claimed", "open"):
                raise ValueError("Wait for the current reply before sending another message")
            return version, latest["revision"]
    return version, 0


def latest_runs(store: Store):
    """Only delivery metadata is needed on the goals screen."""
    _check_phone(store)
    with store._transaction() as db:
        if not _exists(db, "personal_step_runs"):
            return []
        rows = db.execute(
            _RUNS.format(detail="")
            + " AND r.task_id=(SELECT MAX(a.task_id) FROM personal_step_runs a WHERE a.item_id=r.item_id) ORDER BY r.task_id DESC",
            (time.time(),),
        )
        return [dict(row) for row in rows]


def step_runs(store: Store, *, goal_id, item_id):
    """Fetch replies even after the linked conversation ages out of the recent list."""
    _check_phone(store)
    if any(type(n) is not int or not 1 <= n < 2**63 for n in (goal_id, item_id)):
        raise ValueError("Invalid step")
    with store._transaction() as db:
        if not _exists(db, "personal_step_runs"):
            return {"runs": []}
        rows = db.execute(
            _RUNS.format(detail=", c.text, t.summary AS answer")
            + " AND g.id=? AND r.item_id=? ORDER BY r.task_id DESC LIMIT 30",
            (time.time(), goal_id, item_id),
        )
        return {"runs": _reviewable(rows, memory_lifecycle.stale_turns(db))}
