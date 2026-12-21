"""Only explicit, recent signals can propose a new watch. No guesses change its state."""

from datetime import datetime

import pytest
from test_context_graph import ask as ask  # noqa: PLC0414 - re-export fixture
from test_docthinker_bridge import invoke, research, row

from contextdock import (
    assistant,
    attention,
    attention_links,
    goals,
    memory_lifecycle,
    memory_links,
    personal,
    reminders,
)
from contextdock.store import Store


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path / "private")


def _plan(phone, title="准备演示", action="实拍手机锁屏推送", key="a"):
    plan = goals.create(
        phone, title=title, steps=[{"title": action, "due_at": None}], request_id=key
    )
    return {"goal_id": plan["id"], "item_id": plan["items"][0]}


def _watch(phone, step=None, memory=None):
    return attention.create(
        phone,
        intent="过审",
        expectation="验收材料",
        step=step,
        memory=memory,
        request_id="w",
        check_at="2010-01-01T12:00:00Z",
    )


def _details(phone):
    return attention.detail(phone, watch_id=1)["evidence"]


def test_private_on_demand_discovery_uses_confirmed_docthinker_evidence(tmp_path, phone):
    path = research(tmp_path / "in.json", row("出门要在手机锁屏时收到消息"))
    invoke(path, digest=invoke(path)["digest"])
    step = _plan(phone)
    before = phone.revision()
    proposals = attention_links.suggest(phone)
    assert proposals == attention_links.suggest(phone, query="手机")
    (proposal,) = proposals
    assert proposal["intent"] == "准备演示"
    assert proposal["step"] == step
    assert proposal["memory"] == {"id": 1, "revision": 1}
    goal, memory = proposal["evidence"]
    assert goal["type"] == "goal" and goal["text"] == "实拍手机锁屏推送"
    assert memory["docthinker_id"] == "a" and memory["docthinker_scope"] == "research"
    assert memory["docthinker_version"] == 1
    assert "锁屏" in goal["terms"] and "手机" in memory["terms"]
    assert all(datetime.fromisoformat(item["at"]).tzinfo for item in proposal["evidence"])
    assert not attention_links.suggest(phone, query="payments")
    assert not attention.list_watches(phone) and not phone.list_tasks()["tasks"]
    assert phone.revision() == before
    with pytest.raises(ValueError):
        attention_links.suggest(Store(phone.root, "agent", home=phone.root, isolated=True))


def test_feedback_is_bound_to_selected_source_and_revision(phone, ask):
    ask("Are there independent payment retries?")
    personal.remember(phone, body="Limit payments retry policy", request_id="policy")
    (suggestion,) = attention_links.suggest(phone, query="payment")
    assert suggestion["memory"] == {"id": 1, "revision": 1}
    assert suggestion["evidence"][1]["agent"] == "writer"
    assert "retries" in suggestion["evidence"][1]["terms"]
    _watch(phone, memory=suggestion["memory"])
    attention.act(phone, watch_id=1, expected_revision=1, action="dismiss")
    assert not attention_links.suggest(phone)
    memory_lifecycle.revise(
        phone,
        memory_id=1,
        expected_revision=1,
        body="Payment retries changed",
        kind="decision",
        valid_until=None,
    )
    assert attention_links.suggest(phone)[0]["memory"]["revision"] == 2


def test_limited_signals_do_not_assert_progress_or_create_unwanted_connections(phone, ask):
    step = _plan(phone)
    # The assistant mentioning a topic is not another expression of user intent.
    ask("What else?", reply="手机锁屏推送已验证")
    ask("请重新验收手机锁屏", reply=None)
    assert not attention_links.suggest(phone)
    watch = _watch(phone, step)
    assert watch["status"] == "due" and watch["alert"]
    reminders.set_done(phone, item_id=step["item_id"], done=True)
    assert _details(phone)[0]["done"]
    goals.archive(phone, goal_id=step["goal_id"])
    assert not _details(phone)


def test_do_not_infer_from_own_echoes_or_stale_inputs(phone, ask):
    personal.remember(phone, body="Payment retry count", request_id="seed")
    task = ask("Can we increase payments retries?", reply="No", memories=[1])
    ask("Can we reduce payment retries?", thread=task)
    personal.remember(
        phone, body="Payment retry cannot increase", source_task_id=task, request_id="echo"
    )
    assert not attention_links.suggest(phone)
    step = _plan(phone, title="Payment retry", action="Check latest payment retry policy")
    assert attention_links.suggest(phone)
    memory_lifecycle.archive(phone, memory_id=1, expected_revision=1, archived=True)
    assert not attention_links.suggest(phone)
    with phone._transaction() as db:
        found = attention_links.evidence(
            db, intent="payment retry", expectation="pull", memory=None, step=step
        )
    assert [item["type"] for item in found] == ["goal"]


def test_multiple_sources_coalesce_with_a_readable_intent_and_terms(phone, ask):
    ask("Can I review the cellular push behavior?")
    personal.remember(phone, body="I need cellular push daily", request_id="m")
    (proposal,) = attention_links.suggest(phone)
    assert proposal["intent"] == "cellular · push"
    step = _plan(phone, title="Prepare film", action="Check cellular push coverage")
    before = phone.revision()
    (proposal,) = attention_links.suggest(phone)
    assert proposal["intent"] == "Prepare film"
    assert proposal["step"] == step and proposal["memory"] == {"id": 1, "revision": 1}
    assert [e["type"] for e in proposal["evidence"]] == ["goal", "memory", "turn"]
    assert all(e["terms"] == ["cellular", "push"] for e in proposal["evidence"])
    assert phone.revision() == before
    _watch(phone, step, proposal["memory"])
    attention.act(phone, watch_id=1, expected_revision=1, action="dismiss")
    assert not any(p["step"] == step for p in attention_links.suggest(phone))


def test_distinct_ideas_have_a_hard_limit_and_deterministic_order(phone):
    for label in ("garden", "office", "library", "device", "cafe"):
        step = _plan(phone, title=label, action=f"Confirm {label} renovation", key=label)
        personal.remember(phone, body=f"Schedule {label} renovation", request_id=label)
    found = attention_links.suggest(phone)
    assert len(found) == 3 and found[0]["step"] == step
    assert attention_links.suggest(phone) == found
    assert attention_links.suggest(phone, query="office")[0]["intent"] == "office"


@pytest.mark.parametrize("link", ["memory", "step"])
def test_linked_turn_outside_discovery_window_still_blocks_followup_echo(
    phone, ask, monkeypatch, link
):
    if link == "memory":
        personal.remember(phone, body="Cellular push test old policy", request_id="m")
        task = ask("Does cellular push work?", memories=[1])
    else:
        step = _plan(phone, "Cellular push", "Test coverage")
        task = ask("Does cellular push work?", step=step)
    ask("Finally receive cellular push?", thread=task)
    monkeypatch.setattr(attention_links, "_WINDOW", 1)
    assert not attention_links.suggest(phone)


def test_many_independent_mentions_make_one_bounded_proposal(phone):
    for label in "abcdefghijklmnop":
        personal.remember(phone, body=f"Agent timeline channel{label}", request_id=label)
    (suggestion,) = attention_links.suggest(phone)
    assert len(suggestion["evidence"]) == 6
    assert suggestion["intent"] == "agent · timeline"


def test_goal_title_alone_cannot_select_between_multiple_open_steps(phone, monkeypatch):
    goals.create(
        phone,
        title="拍摄手机通知演示",
        steps=[{"title": "在户外实测", "due_at": None}, {"title": "去租三脚架", "due_at": None}],
        request_id="g",
    )
    personal.remember(phone, body="希望出门后收到手机通知", request_id="m1")
    assert not attention_links.suggest(phone)
    with monkeypatch.context() as scoped:
        scoped.setattr(attention_links, "_WINDOW", 1)
        assert not attention_links.suggest(phone)
    personal.remember(phone, body="户外收到手机通知", request_id="m2")
    (proposal,) = attention_links.suggest(phone)
    assert proposal["step"] == {"goal_id": 1, "item_id": 1}


def test_attached_workspace_ignores_project_material_even_with_shared_terms(tmp_path):
    project = tmp_path / "scope"
    project.mkdir()
    home = tmp_path / "data"
    phone = assistant.workspace(project, home)
    worker = Store(project, "reviewer", home=home)
    worker.write("Hotel reservation approved in public journal")
    personal.remember(phone, body="Hotel reservation preference", request_id="m")
    assert not attention_links.suggest(phone)
    with phone._transaction() as db:
        hits = attention_links.evidence(
            db, intent="Hotel reservation", expectation="Details", memory=None, step=None
        )
    assert [hit["type"] for hit in hits] == ["memory"]


def test_pinned_step_latest_answer_and_graph_survive_discovery_limit(phone, ask, monkeypatch):
    step = _plan(phone)
    personal.remember(phone, body="Desk", request_id="a")
    personal.remember(phone, body="Tripod", request_id="b")
    memory_links.link(
        phone, source=2, target=1, kind="supports", source_revision=1, target_revision=1
    )
    ask("First?", step=step)
    latest = ask("Again?", step=step, reply="Ready", memories=[1])
    _watch(phone, step, {"id": 1, "revision": 1})
    ask("Unrelated")
    personal.remember(phone, body="Others", request_id="c")
    _plan(phone, title="Empty", action="Unrelated", key="b")
    monkeypatch.setattr(attention_links, "_WINDOW", 1)
    items = _details(phone)
    assert [(e["type"], e["reason"]) for e in items] == [
        ("goal", "linked"),
        ("memory", "linked"),
        ("turn", "linked"),
        ("memory", "supports"),
    ]
    assert items[2]["id"] == latest and items[2]["answer"] == "Ready"
    assert items[3]["source"] == 2 and items[3]["target"] == 1
    memory_lifecycle.revise(
        phone, memory_id=1, expected_revision=1, body="Studio", kind="note", valid_until=None
    )
    goal, changed = _details(phone)
    assert goal["id"] == 1
    assert changed["reason"] == "changed" and changed["revision"] == 2
    assert changed["text"] == "Studio"
    personal.forget(phone, memory_id=1)
    assert _details(phone) == [goal]
    reminders.remove(phone, item_id=1)
    assert not _details(phone)


def test_same_goal_repetition_and_an_expired_memory_do_not_count_twice(phone):
    goals.create(
        phone,
        title="支付重试",
        steps=[
            {"title": "准备支付重试", "due_at": None},
            {"title": "验证支付重试", "due_at": None},
        ],
        request_id="g",
    )
    personal.remember(phone, body="原支付重试", valid_until="2010-01-01T00:00:00Z", request_id="m")
    personal.remember(phone, body="支付方式", request_id="one-term")
    assert attention_links.suggest(phone) == []


def test_empty_store_filters_and_request_boundaries(phone):
    before = phone.path.read_bytes()
    assert attention_links.suggest(phone) == []
    assert attention_links.suggest(phone, query="a") == []
    for query in [None, False, "x" * 501, "password=example123"]:
        with pytest.raises(ValueError):
            attention_links.suggest(phone, query=query)
    assert before == phone.path.read_bytes()
