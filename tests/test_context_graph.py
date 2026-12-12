"""Personal graph projections use recorded links, including outside recent history."""

import json
from contextlib import contextmanager

import pytest
from test_assistant import API, pair, post, session

from contextdock import assistant, conversations, goals, personal, reminders
from contextdock.context_graph import graph, graph_sources
from contextdock.store import Store
from contextdock.worker import _lease

EMPTY = {"query": "", "focus": ""}
NO_HITS = {"nodes": [], "edges": [], "matches": [], "limited": False, "focus": ""}


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path)


@pytest.fixture
def ask(phone):
    writer = Store(phone.root, "writer", home=phone.root, isolated=True)

    def send(text, *, reply="Answer", thread=None, memories=(), step=None):
        data = {
            "text": text,
            "agent": "writer",
            "lang": "en",
            "memory_ids": list(memories),
            "thread_id": thread,
            "step": step,
        }
        preview = conversations.preview(phone, **data)
        turn = conversations.send(
            phone, **data, device="test", digest=preview["digest"], request_id=preview["digest"]
        )
        task = turn["task_id"]
        if reply is not None:
            assert writer.claim_dispatch()["task"]["id"] == task
            writer.change_task(task, "finish", reply)
        return task

    with _lease(writer, "codex"):
        yield send


def by_id(result):
    return {node["id"]: node for node in result["nodes"]}


def edges(result):
    return [(e["source"], e["kind"], e["target"]) for e in result["edges"]]


def plan(phone):
    return goals.create(
        phone,
        title="准备会议",
        steps=[{"title": name, "due_at": None} for name in ("预约会议室", "寄出邀请")],
        request_id="plan",
    )


def test_blank_and_old_workspaces_are_read_only(phone, monkeypatch):
    before = phone.path.read_bytes()
    assert graph(phone, **EMPTY) == NO_HITS
    assert graph(phone, query="absent", focus="") == NO_HITS
    assert before == phone.path.read_bytes()
    personal.remember(phone, body="摘要", request_id="one")
    original, calls = phone._transaction, []

    @contextmanager
    def read_only(*, write=False):
        assert not write
        calls.append(True)
        with original() as db:
            db.execute("PRAGMA query_only=ON")
            yield db

    monkeypatch.setattr(phone, "_transaction", read_only)
    before = phone.path.read_bytes()
    first = graph(phone, **EMPTY)
    assert graph_sources(phone, ids=["memory:1"]) == {"nodes": first["nodes"], "edges": []}
    assert len(calls) == 2
    assert before == phone.path.read_bytes()


def test_only_real_links_with_all_historical_runs_and_stable_revisions(phone, ask):
    plan(phone)
    step = {"goal_id": 1, "item_id": 1}
    ask("first", step=step)
    personal.remember(phone, body="approved", request_id="approved", source_task_id=1)
    personal.remember(phone, body="approved", request_id="manual")
    ask("again", step=step, memories=[1])
    ask("unrelated", reply="approved")
    result = graph(phone, focus="goal:1", query="")
    nodes = by_id(result)
    assert result["focus"] == "goal:1" and not result["limited"]
    assert edges(result) == [
        ("goal:1", "step", "todo:1"),
        ("goal:1", "step", "todo:2"),
        ("todo:1", "run", "turn:1"),
        ("todo:1", "run", "turn:2"),
        ("thread:1", "turn", "turn:1"),
        ("thread:2", "turn", "turn:2"),
        ("turn:1", "source", "memory:1"),
        ("memory:1", "used", "turn:2"),
    ]
    assert "turn:3" not in nodes and "memory:2" not in nodes
    assert {"turn:3", "memory:2"} <= by_id(graph(phone, **EMPTY)).keys()
    assert nodes["turn:1"]["agent"] == "writer"
    assert nodes["todo:1"]["done"] is False
    ids = ["memory:1", "turn:2", "turn:1", "todo:1", "thread:1", "goal:1"]
    selected = graph_sources(phone, ids=ids)
    assert selected["nodes"] == [nodes[key] for key in ids]
    assert edges(selected) == [e for e in edges(result) if e[0] in ids and e[2] in ids]
    assert not graph_sources(phone, ids=["goal:1", "turn:1"])["edges"]
    reminders.set_done(phone, item_id=1, done=True)
    updated = graph_sources(phone, ids=["todo:1"])["nodes"][0]
    assert updated["done"] and updated["revision"] != nodes["todo:1"]["revision"]


def test_removed_archived_or_forgotten_records_are_not_resurrected(phone, ask):
    plan(phone)
    ask("question", step={"goal_id": 1, "item_id": 1})
    personal.remember(phone, body="private detail", source_task_id=1, request_id="saved")
    ask("follow up", memories=[1])
    personal.forget(phone, memory_id=1)
    reminders.remove(phone, item_id=1)
    goals.archive(phone, goal_id=1)
    result = graph(phone, **EMPTY)
    assert "todo:2" in by_id(result)  # Archiving keeps ordinary reminders.
    assert {e[1] for e in edges(result)} == {"turn"}
    assert "private detail" not in str(result)  # Ignore handoffs containing previously sent text.
    for missing in ("memory:1", "todo:1", "goal:1"):
        assert missing not in by_id(result)
        with pytest.raises(ValueError, match="unavailable"):
            graph(phone, focus=missing, query="question")
        with pytest.raises(ValueError, match="unavailable"):
            graph_sources(phone, ids=["turn:1", missing])


def test_project_notes_and_nonconversation_tasks_are_never_visible(phone, tmp_path):
    worker = Store(phone.root, "developer", home=phone.root, isolated=True)
    personal.remember(assistant.workspace(tmp_path, tmp_path), body="private", request_id="else")
    phone.write("private project note")
    phone.handoff("private handoff", to_agent="developer", task_title="private project task")
    worker.create_task("private ordinary task")
    assert graph(phone, query="private", focus="") == graph(phone, **EMPTY) == NO_HITS
    with pytest.raises(ValueError, match="unavailable"):
        graph_sources(phone, ids=["turn:1"])
    with pytest.raises(ValueError, match="phone"):
        graph(worker, **EMPTY)
    with pytest.raises(ValueError, match="phone"):
        graph_sources(worker, ids=["goal:1"])


def test_literal_search_and_focus_find_old_threads_without_unrelated_records(phone, ask):
    first = ask("initial")
    old = ask("旧问题", thread=first, reply="X%_Y O'Reilly")
    for i in range(32):
        ask(f"follow-up {i}", thread=first)
    for i in range(21):
        ask(f"recent {i}")
    assert first not in [t["id"] for t in conversations.history(phone)]
    focus = f"turn:{old}"
    result = graph(phone, query="x%_y O'REILLY", focus="")
    assert result["matches"] == [focus]
    assert result["limited"] and result["focus"] == focus
    assert ("thread:1", "turn", focus) in edges(result)
    assert by_id(result)[focus]["text"] == "旧问题"
    assert len(result["nodes"]) <= 26  # 24 recent turns, thread, original match
    assert graph(phone, query="' OR 1=1 --", focus="") == NO_HITS
    assert len(graph(phone, query="recent", focus="")["matches"]) == 12
    both = graph(phone, query="recent", focus=focus)
    assert both["focus"] == focus and ("thread:1", "turn", focus) in edges(both)
    assert graph(phone, **EMPTY)["limited"]


def test_status_is_current_and_old_tables_need_no_migration(phone, ask):
    ask("waiting", reply=None)
    before = by_id(graph(phone, **EMPTY))["turn:1"]
    assert before["status"] == "open" and before["answer"] is None
    with phone._transaction(write=True) as db:
        db.execute("UPDATE dispatches SET expires=0")
    after = by_id(graph_sources(phone, ids=["turn:1"]))["turn:1"]
    assert after["status"] == "expired" and before["revision"] != after["revision"]


def test_focus_stops_after_four_hops_and_can_be_recentered(phone, ask):
    previous = []
    for i in range(1, 5):
        task = ask(f"question {i}", memories=previous)
        memory = personal.remember(
            phone, body=f"sample {i}", request_id=str(i), source_task_id=task
        )
        previous = [memory["id"]]
    first = graph(phone, query="", focus="turn:1")
    assert first["limited"]
    assert "turn:3" in by_id(first) and "memory:3" not in by_id(first)
    assert "turn:4" in by_id(graph(phone, query="", focus="turn:3"))
    with phone._transaction(write=True) as db:
        db.execute("DROP TABLE personal_memory_uses")  # Simulate the older journal.
    legacy = graph(phone, query="", focus="turn:1")
    assert not legacy["limited"]
    assert set(by_id(legacy)) == {"turn:1", "thread:1", "memory:1"}


def test_recent_preserves_linked_and_disconnected_records_amid_many_new_memories(phone, ask):
    plan(phone)
    task = ask("work", step={"goal_id": 1, "item_id": 2})
    personal.remember(phone, body="from reply", request_id="save", source_task_id=task)
    goals.create(
        phone, title="Another goal", steps=[{"title": "Call", "due_at": None}], request_id="new"
    )
    for i in range(90):
        personal.remember(phone, body=f"sample {i}", request_id=str(i))
    result = graph(phone, **EMPTY)
    assert result["limited"] and len(result["nodes"]) == 80
    assert {"goal:1", "goal:2", "todo:3", "turn:1", "memory:1", "memory:91"} <= by_id(result).keys()
    assert ("turn:1", "source", "memory:1") in edges(result)
    assert graph(phone, **EMPTY) == result


def test_dense_history_limits_edges_and_includes_only_known_endpoints(phone, ask):
    for i in range(20):
        personal.remember(phone, body=f"tag {i}", request_id=str(i))
    for i in range(12):
        ask(f"turn {i}", memories=range(1, 21))
    result = graph(phone, **EMPTY)
    assert result["limited"] and len(result["edges"]) == 160
    ids = by_id(result)
    assert len(ids) == len(result["nodes"]) <= 80
    assert all(a in ids and b in ids for a, _, b in edges(result))
    # A six-record review uses only the induced links, unaffected by the cap.
    chosen = graph_sources(phone, ids=["turn:12", "memory:20", "memory:19"])
    assert len(chosen["edges"]) == 2


def test_dense_thread_preserves_focus_links_and_other_nodes_reachability(phone, ask):
    for i in range(20):
        personal.remember(phone, body=f"Preference {i}", request_id=str(i))
    for i in range(10):
        ask(f"Question {i}", thread=1 if i else None, memories=range(1, 21))
    focus = "memory:20"
    result = graph(phone, focus=focus, query="")
    assert result["limited"] and len(result["edges"]) == 160
    assert [b for a, _, b in edges(result) if a == focus] == [f"turn:{i}" for i in range(1, 11)]
    expected = set(by_id(result))
    assert len(expected) == 31
    seen = {focus}
    for _ in range(2):
        seen |= {v for a, _, b in edges(result) if {a, b} & seen for v in (a, b)}
    assert seen == expected
    assert graph(phone, focus=focus, query="") == result


def test_full_text_or_no_record_within_actual_wire_size(phone, ask):
    question, answer = "🍃" * 2000, "花" * 1000
    for _ in range(42):
        ask(question, reply=answer)
    result = graph(phone, **EMPTY)
    assert len(json.dumps(result, ensure_ascii=False).encode()) <= 256 * 1024
    turns = [n for n in result["nodes"] if n["kind"] == "turn"]
    assert result["limited"] and 0 < len(turns) < 42
    assert all(n["text"] == question and n["answer"] == answer for n in turns)


@pytest.mark.parametrize(
    "bad",
    [None, [], 0, False, "turn:0", "todo:01", "goal:２", "task:1", "turn:9223372036854775808"],
)
def test_only_canonical_graph_ids(phone, bad):
    with pytest.raises(ValueError):
        graph(phone, query="", focus=bad)
    with pytest.raises(ValueError):
        graph_sources(phone, ids=[bad])


def test_http_requires_exact_fields_and_paired_personal_editor(phone):
    plan(phone)
    review = {"ids": ["goal:1"]}
    with session(phone) as (server, client):
        for route, data in (("graph", EMPTY), ("graph_sources", review)):
            assert client.post(f"{API}/{route}", json=data).status_code == 401
        pair(server, client)
        result = post(client, "graph", EMPTY)
        assert post(client, "graph_sources", review)["nodes"] == result["nodes"][:1]
        for data in (
            {"query": ""},
            {**EMPTY, "extra": 1},
            *({**EMPTY, "query": value} for value in (None, {}, False, "x" * 201, "a\0b")),
        ):
            assert client.post(API + "/graph", json=data).status_code == 409
        for ids in (None, [], "goal:1", ["goal:1"] * 2, [f"todo:{i + 1}" for i in range(7)]):
            assert client.post(API + "/graph_sources", json={"ids": ids}).status_code == 409
    for enabled, code in ((False, 404), (True, 403)):
        with session(phone, local=False, personal=enabled, edit=False) as (server, client):
            pair(server, client)
            for route, data in (("graph", EMPTY), ("graph_sources", review)):
                assert client.post(f"{API}/{route}", json=data).status_code == code
