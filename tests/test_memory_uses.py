"""Only confirmed selections on dispatched turns create private memory links."""

import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from contextdock import assistant, backup, conversations, personal, planner, worker
from contextdock.store import Store


@pytest.fixture
def live(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    agent = Store(phone.root, "writer", home=phone.root, isolated=True)
    for i, body in enumerate(("Use metric units", "Answer briefly", "Unselected")):
        personal.remember(phone, body=body, request_id=f"save-{i}")
    with worker._lease(agent, "codex") as (_, token):
        yield phone, agent, token


def approved(phone, ids, key="send", **options):
    ask = {
        "agent": "writer",
        "lang": "en",
        "text": "Draft the plan",
        "thread_id": None,
        "memory_ids": list(ids),
        **options,
    }
    preview = conversations.preview(phone, **ask)
    return {**ask, "device": "phone", "request_id": key, "digest": preview["digest"]}


def links(phone):
    with phone._transaction() as db:
        if not conversations._exists(db, "personal_memory_uses"):
            return []
        rows = db.execute("SELECT * FROM personal_memory_uses ORDER BY task_id,memory_id")
        return [tuple(row) for row in rows]


def test_only_explicit_selections_are_linked_once_and_without_text(live):
    phone, agent, token = live
    payload = approved(phone, [2, 1], text="Unselected", use_tools=True)
    assert links(phone) == []
    with ThreadPoolExecutor(4) as pool:
        sent = list(pool.map(lambda _: conversations.send(phone, **payload), range(6)))
    assert all(result == sent[0] for result in sent)
    task = sent[0]["task_id"]
    assert links(phone) == [(task, 1), (task, 2)]
    with phone._transaction() as db:
        columns = db.execute("PRAGMA table_info(personal_memory_uses)")
        assert [(row["name"], row["type"], row["pk"]) for row in columns] == [
            ("task_id", "INTEGER", 1),
            ("memory_id", "INTEGER", 2),
        ]
    job = agent.claim_dispatch(token=token)
    assert job["tools_lang"] == "en"
    assert "memory_id" not in job["note"]["body"]
    agent.change_task(task, "finish", "Use metric units")
    sourced = personal.remember(phone, body="Quote the plan", request_id="tip", source_task_id=task)
    # Neither a remembered reply, a repeated phrase nor a prior turn counts as a selection.
    conversations.send(
        phone, **approved(phone, [], "next", thread_id=task, text="Use metric units")
    )
    assert links(phone) == [(task, 1), (task, 2)]
    other = conversations.send(phone, **approved(phone, [sourced["id"]], "another"))
    assert links(phone)[-1] == (other["task_id"], sourced["id"])
    assert "personal_memory_uses" not in str(phone.read())


def test_tampering_and_unrelated_board_tasks_leave_no_table(live):
    phone, agent, _ = live
    payload = approved(phone, [1])
    with pytest.raises(ValueError):
        conversations.send(phone, **{**payload, "memory_ids": [2]})
    with pytest.raises(ValueError):
        conversations.send(agent, **payload)
    personal.forget(phone, memory_id=1)
    with pytest.raises(ValueError):
        conversations.send(phone, **payload)
    phone.handoff("Answer briefly", task_title="Ordinary task", to_agent="writer")
    conversations.send(phone, **approved(phone, [], text="Answer briefly"))
    with phone._transaction() as db:
        assert not conversations._exists(db, "personal_memory_uses")


def test_failed_link_rolls_back_the_entire_turn_and_can_retry(live):
    phone, _, _ = live
    conversations.send(phone, **approved(phone, [1], "seed"))
    baseline = phone.revision()
    payload = approved(phone, [1, 2])
    with phone._transaction(write=True) as db:
        db.execute(
            "CREATE TRIGGER reject_use BEFORE INSERT ON personal_memory_uses "
            "WHEN NEW.memory_id=2 BEGIN SELECT RAISE(FAIL,'busy'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        conversations.send(phone, **payload)
    assert links(phone) == [(1, 1)] and phone.revision() == baseline
    with phone._transaction(write=True) as db:
        for table in ("conversation_turns", "tasks", "dispatches"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1
        db.execute("DROP TRIGGER reject_use")
    sent = conversations.send(phone, **payload)
    assert links(phone)[1:] == [(sent["task_id"], 1), (sent["task_id"], 2)]


@pytest.mark.parametrize("outcome", ["dispatched", "cancelled", "needs_review"])
def test_scheduled_uses_begin_only_on_successful_dispatch(live, monkeypatch, outcome):
    phone, _, _ = live
    now = int(time.time())
    clock = SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
    monkeypatch.setattr(planner, "time", clock)
    monkeypatch.setattr(conversations, "time", clock)
    queue = planner.Planner(phone)
    payload = approved(phone, [1, 2])
    scheduled = queue.schedule(**payload, run_at=datetime.fromtimestamp(now + 2, UTC).isoformat())
    payload["memory_ids"].clear()
    if outcome == "cancelled":
        queue.cancel("phone", scheduled["id"])
    elif outcome == "needs_review":
        personal.forget(phone, memory_id=1)
    queue.tick()
    assert links(phone) == []
    now += 2
    queue.tick()
    queue.tick()
    result = queue.list_items("phone")[0]
    assert result["status"] == outcome
    expected = [(result["task_id"], i) for i in (1, 2)] if outcome == "dispatched" else []
    assert links(phone) == expected


def test_restore_preserves_links_index_and_cascades_without_replay(live, tmp_path):
    phone, _, _ = live
    payload = approved(phone, [1, 2])
    result = conversations.send(phone, **payload)
    personal.forget(phone, memory_id=1)
    assert conversations.send(phone, **payload) == result
    assert links(phone) == [(result["task_id"], 2)]
    file = tmp_path / "space.contextdock"
    fresh = tmp_path / "new"
    backup.create(tmp_path, file)
    backup.restore(fresh, file)
    moved = assistant.workspace(None, fresh)
    assert links(moved) == links(phone)
    with moved._transaction() as db:
        assert [row["name"] for row in db.execute("PRAGMA index_info(uses_by_memory)")] == [
            "memory_id",
            "task_id",
        ]
    personal.forget(moved, memory_id=2)
    personal.remember(moved, body="Answer briefly", request_id="again")
    assert conversations.send(moved, **payload) == result
    assert links(moved) == []
    assert conversations.history(moved)[0]["turns"][0]["status"] == "expired"


def test_legacy_backup_does_not_infer_links_from_an_old_handoff_or_retry(live, tmp_path):
    phone, _, _ = live
    payload = approved(phone, [1])
    sent = conversations.send(phone, **payload)
    file = tmp_path / "old.contextdock"
    fresh = tmp_path / "new"
    backup.create(tmp_path, file)
    with closing(sqlite3.connect(file)) as db:
        db.execute("DROP TABLE personal_memory_uses")
    backup.restore(fresh, file)
    moved = assistant.workspace(None, fresh)
    assert conversations.send(moved, **payload) == sent
    assert links(moved) == []


@pytest.mark.parametrize("bad", ["missing_memory", "ordinary_task"])
def test_restore_rejects_invalid_memory_references(live, tmp_path, bad):
    phone, _, _ = live
    conversations.send(phone, **approved(phone, [1]))
    file = tmp_path / "invalid.contextdock"
    backup.create(tmp_path, file)
    with closing(sqlite3.connect(file)) as db:
        if bad == "missing_memory":
            db.execute("UPDATE personal_memory_uses SET memory_id=1234")
        else:
            db.execute("UPDATE tasks SET created_by='writer'")
        db.commit()
    with pytest.raises(ValueError):
        backup.restore(tmp_path / "new", file)
