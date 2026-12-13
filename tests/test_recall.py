"""Only personal records from the selected SQLite journal can match."""

import json

import pytest

from contextdock import (
    assistant,
    conversations,
    goals,
    memory_lifecycle,
    personal,
    recall,
    reminders,
)
from contextdock.store import Store
from contextdock.worker import _lease


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path)


def test_empty_search_does_not_create_personal_tables_or_modify_journal(phone):
    before = phone.path.read_bytes()
    assert recall.search(phone, query="x" * 200) == {"matches": []}
    assert phone.path.read_bytes() == before


@pytest.mark.parametrize("invalid", [None, [], False, "", "  \n", "a\x00b", "x" * 201])
def test_bad_query_is_rejected(phone, invalid):
    with pytest.raises(ValueError):
        recall.search(phone, query=invalid)


def test_requires_phone_and_never_searches_other_workspaces_or_regular_tasks(phone, tmp_path):
    worker = Store(phone.root, "developer", home=phone.path.parent, isolated=True)
    other = assistant.workspace(tmp_path, tmp_path)
    assert other.path != phone.path == worker.path
    personal.remember(other, body="different space", request_id="other")
    personal.remember(phone, body="my space", request_id="personal")
    with pytest.raises(ValueError, match="phone"):
        recall.search(worker, query="space")
    phone.write("private space in a project note")
    phone.handoff("project space", to_agent="developer", task_title="check space")
    task = worker.create_task("space")
    worker.change_task(task["id"], "claim")
    worker.change_task(task["id"], "finish", "space")
    assert recall.search(phone, query="space") == {
        "matches": [{"kind": "memory", "id": 1, "text": "my space"}]
    }


def test_literal_punctuation_and_case_insensitive_english(phone):
    exact = "测试 X%_Y [tag] O'Reilly"
    personal.remember(phone, body=exact, request_id="a")
    personal.remember(phone, body="测试 XabY [tag] OReilly", request_id="b")
    before = phone.path.read_bytes()
    for term in ("  测试 x%_y ", "%", "_", "O'REILLY", "%_"):
        assert recall.search(phone, query=term) == {
            "matches": [{"kind": "memory", "id": 1, "text": exact}]
        }
    assert not recall.search(phone, query="' OR 1=1 --")["matches"]
    assert not recall.search(phone, query="Ｘ")["matches"]
    assert phone.path.read_bytes() == before


def test_deleted_todos_forgotten_memories_and_archived_goals_drop_out(phone):
    todo = reminders.add(phone, title="计划 Review", request_id="standalone")
    reminders.set_done(phone, item_id=todo["id"], done=True)
    goal = goals.create(
        phone,
        title="计划复盘",
        steps=[{"title": "计划出行", "due_at": None}],
        request_id="goal",
    )
    memory = personal.remember(phone, body="计划要精简", request_id="memory")
    assert {
        tuple(hit[key] for key in ("kind", "id", "text"))
        for hit in recall.search(phone, query="计划")["matches"]
    } == {
        ("todo", todo["id"], "计划 Review"),
        ("goal", goal["id"], "计划复盘"),
        ("todo", goal["items"][0], "计划出行"),
        ("memory", memory["id"], "计划要精简"),
    }
    goals.archive(phone, goal_id=goal["id"])
    personal.forget(phone, memory_id=memory["id"])
    reminders.remove(phone, item_id=todo["id"])
    assert recall.search(phone, query="计划") == {
        "matches": [{"kind": "todo", "id": goal["items"][0], "text": "计划出行"}]
    }


def _turn(phone, worker, rid, text, *, thread=None, answer=None, memory_ids=(), step=None):
    fields = {
        "text": text,
        "thread_id": thread,
        "agent": worker.agent,
        "lang": "en",
        "memory_ids": list(memory_ids),
        "step": step,
    }
    shown = conversations.preview(phone, **fields)
    result = conversations.send(
        phone, **fields, digest=shown["digest"], request_id=rid, device="phone"
    )
    if answer is not None:
        assert worker.claim_dispatch()["task"]["id"] == result["task_id"]
        worker.change_task(result["task_id"], "finish", answer)
    return result


def test_all_turns_are_searchable_even_after_they_leave_recent_history(phone):
    writer = Store(phone.root, "writer", home=phone.path.parent, isolated=phone.isolated)
    with _lease(writer, "codex"):
        first = _turn(phone, writer, "first", "original", answer="yes")
        question = "老问题 \n" + "A" * 145 + " Boundary"
        old = _turn(
            phone, writer, "second", question, thread=first["thread_id"], answer="Boundary Answer"
        )
        for index in range(31):
            _turn(phone, writer, f"turn-{index}", "more", thread=first["thread_id"], answer="reply")
        assert old["task_id"] not in [
            t["task_id"] for t in conversations.history(phone)[0]["turns"]
        ]
        for index in range(20):
            _turn(phone, writer, f"thread-{index}", "new", answer="more")
        pending = _turn(phone, writer, "pending", "waiting")
        assert first["thread_id"] not in [t["id"] for t in conversations.history(phone)]
        assert recall.search(phone, query="waiting") == {
            "matches": [
                {
                    "kind": "conversation",
                    "text": "waiting",
                    "id": pending["task_id"],
                    "thread_id": pending["thread_id"],
                    "agent": "writer",
                    "answer": None,
                }
            ]
        }
    before = phone.path.read_bytes()
    for term in ("老问题", "boundary", "answer"):
        assert recall.search(phone, query=term) == {
            "matches": [
                {
                    "kind": "conversation",
                    "text": question,
                    "id": old["task_id"],
                    "thread_id": first["thread_id"],
                    "agent": "writer",
                    "answer": "Boundary Answer",
                }
            ]
        }
    assert phone.path.read_bytes() == before


def test_global_limit_is_thirty_most_recent_across_kinds(phone, monkeypatch):
    for i in range(38):
        personal.remember(phone, body=f"item {i}", request_id=str(i))
    monkeypatch.setattr(reminders, "now_utc", lambda: "2999-01-01T00:00:00.000Z")
    reminders.add(phone, title="newest item", request_id="last")
    hits = recall.search(phone, query="item")["matches"]
    assert len(hits) == 30
    assert hits[0] == {"kind": "todo", "text": "newest item", "id": 1}
    assert [h["id"] for h in hits[1:]] == list(range(38, 9, -1))


def test_personal_route_accepts_only_the_search_text(phone):
    path = "/api/personal/recall"
    personal.remember(phone, body="工作旅行安排", request_id="travel")
    data = {"query": "旅行"}
    before = phone.path.read_bytes()
    assert assistant.mutate(phone, path, data, "device") == {
        "matches": [{"kind": "memory", "id": 1, "text": "工作旅行安排"}]
    }
    for extra in ({"project": "/other"}, {"limit": 999}, {"agent": "writer"}):
        with pytest.raises(ValueError):
            assistant.mutate(phone, path, {**data, **extra}, "device")
    assert phone.path.read_bytes() == before


def test_withdrawn_reply_history_is_flagged_for_editors_but_invisible_to_observers(
    phone, monkeypatch
):
    writer = Store(phone.root, "writer", home=phone.path.parent, isolated=True)
    memory = personal.remember(phone, body="Sensitive context", request_id="save")
    goal = goals.create(
        phone, title="Plan", steps=[{"title": "Draft", "due_at": None}], request_id="plan"
    )
    step = {"goal_id": goal["id"], "item_id": goal["items"][0]}
    with _lease(writer, "codex"):
        first = _turn(
            phone, writer, "a", "initial", memory_ids=[memory["id"]], answer="First reply"
        )
        _turn(
            phone, writer, "b", "next", thread=first["thread_id"], step=step, answer="Derived reply"
        )
        _turn(phone, writer, "c", "separate", answer="Independent reply")
    before = assistant.snapshot(phone, {}, tasks_only=True)
    assert b'"stale"' not in before[0]
    assert not any(hit.get("stale") for hit in recall.search(phone, query="reply")["matches"])
    personal.forget(phone, memory_id=memory["id"])
    hits = recall.search(phone, query="reply")["matches"]
    assert {hit["answer"] for hit in hits if hit.get("stale")} == {"First reply", "Derived reply"}
    (run,) = conversations.step_runs(phone, **step)["runs"]
    assert run["stale"] and run["answer"] == "Derived reply"
    editor = json.loads(assistant.snapshot(phone, {})[0])
    turns = [t for thread in editor["threads"] for t in thread["turns"]]
    assert {t["answer"] for t in turns if t.get("stale")} == {"First reply", "Derived reply"}
    monkeypatch.setattr(
        memory_lifecycle, "stale_turns", lambda db: pytest.fail("observer read dependencies")
    )
    assert assistant.snapshot(phone, {}, tasks_only=True) == before
