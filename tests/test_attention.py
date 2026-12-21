"""Personal attention decisions across deadlines, missing signals and concurrent devices."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from test_context_graph import ask as ask  # noqa: PLC0414 - shared fixture

from contextdock import assistant, attention, goals, memory_lifecycle, personal, reminders
from contextdock.store import Store

FIELDS = {
    "intent": "首次公开演示",
    "expectation": "实拍手机锁屏通知",
    "check_at": "2031-04-03T16:30:00+08:00",
    "memory": None,
    "step": None,
}


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path)


@pytest.fixture
def clock(monkeypatch):
    check = datetime(2031, 4, 3, 8, 30, tzinfo=UTC)

    def move(seconds):
        monkeypatch.setattr(reminders, "_now", lambda: check + timedelta(seconds=seconds))

    move(-60)
    return move


def save(phone, **fields):
    return attention.create(phone, **{**FIELDS, "request_id": "repeat", **fields})


def plan(phone):
    goal = goals.create(
        phone, title="拍摄", steps=[{"title": "实测手机", "due_at": None}], request_id="plan"
    )
    return {"goal_id": goal["id"], "item_id": goal["items"][0]}


def inspect(phone):
    (row,) = attention.list_watches(phone)
    return row["status"], row["alert"]


def test_attention_never_initializes_on_read_or_edits_shared_journal(phone, clock):
    assert attention.list_watches(phone) == []
    assert attention.due_since(phone, "")[1] == []
    with phone._transaction() as db:
        assert not personal._exists(db, "personal_watches")
    saved = save(phone)
    assert saved["check_at"] == "2031-04-03T08:30:00.000Z"
    assert inspect(phone) == ("waiting", False)
    clock(0)
    assert inspect(phone) == ("due", True)
    clock(301)
    assert attention.due_since(phone, "")[1] == []
    assert attention.ttl_remaining(phone, 1, 1) == 0
    assert inspect(phone) == ("due", True)
    assert not phone.read()["notes"] and not phone.list_tasks()["tasks"]
    foreign = Store(phone.root, "worker", home=phone.root, isolated=True)
    for call in [save, attention.list_watches, lambda s: attention.detail(s, watch_id=1)]:
        with pytest.raises(ValueError):
            call(foreign)


def test_step_confirmation_reopening_and_loss_of_source(phone, clock):
    step = plan(phone)
    save(phone, step=step)
    reminders.set_done(phone, item_id=step["item_id"], done=True)
    clock(0)
    assert inspect(phone) == ("covered", False)
    assert attention.due_since(phone, "")[1] == []
    reminders.set_done(phone, item_id=step["item_id"], done=False)
    assert inspect(phone) == ("due", True)
    reminders.remove(phone, item_id=step["item_id"])
    assert inspect(phone) == ("unavailable", False)
    assert attention.ttl_remaining(phone, 1, 1) == 0
    with pytest.raises(ValueError):
        save(phone, step=step, request_id="another")


def test_agent_answers_are_evidence_not_confirmation(phone, ask, clock):
    step = plan(phone)
    memory = personal.remember(phone, body="使用预览版", request_id="m")
    save(phone, step=step)
    task = ask("验收情况如何", step=step, memories=[memory["id"]], reply="真机已验证")
    assert inspect(phone) == ("review", False)
    clock(0)
    assert inspect(phone) == ("review", True)
    detail = attention.detail(phone, watch_id=1)
    assert detail["task_id"] == task
    assert any(s.get("answer") == "真机已验证" for s in detail["evidence"])
    memory_lifecycle.revise(
        phone,
        memory_id=memory["id"],
        expected_revision=1,
        kind="decision",
        body="发布版需要单独复核",
        valid_until=None,
    )
    assert inspect(phone) == ("changed", True)
    stale = attention.detail(phone, watch_id=1)
    assert stale["reason"] == "reply_stale" and stale["task_id"] is None
    assert "真机已验证" not in str(stale)
    attention.act(phone, watch_id=1, expected_revision=1, action="resolve")
    assert inspect(phone) == ("resolved", False)
    assert not goals.list_goals(phone)[0]["done"]


def test_pinned_revision_cannot_silently_move_or_revive_deleted_source(phone, clock):
    personal.remember(phone, body="旧的判断", request_id="m")
    ref = {"id": 1, "revision": 1}
    save(phone, memory=ref)
    memory_lifecycle.revise(
        phone, memory_id=1, expected_revision=1, body="新的判断", kind="decision", valid_until=None
    )
    assert inspect(phone) == ("changed", False)
    clock(1)
    assert inspect(phone) == ("changed", True)
    edit = dict(FIELDS, watch_id=1, expected_revision=1, memory=ref)
    with pytest.raises(ValueError, match="Memory"):
        attention.edit(phone, **edit)
    updated = attention.edit(phone, **dict(edit, memory={"id": 1, "revision": 2}))
    assert updated["revision"] == 2 and updated["reason"] == "missing"
    personal.forget(phone, memory_id=1, expected_revision=2)
    assert inspect(phone) == ("unavailable", False)
    assert personal.remember(phone, body="新的判断", request_id="second")["id"] != 1
    personal.forget(phone, memory_id=2, expected_revision=1)
    assert "判断" not in str(attention.detail(phone, watch_id=1))
    assert attention.ttl_remaining(phone, 1, 2) == 0


def test_watches_are_retry_safe_and_conflicting_edits_are_not_lost(phone, clock):
    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(lambda _: save(phone), range(8)))
    assert len({r["id"] for r in rows}) == 1
    with pytest.raises(ValueError):
        save(phone, expectation="不同结果")

    def pause(_):
        try:
            return attention.act(phone, watch_id=1, expected_revision=1, action="pause")["status"]
        except attention.WatchVersionConflict as exc:
            assert exc.current_revision == 2 and exc.watch_id == 1
            return "conflict"

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(pause, range(6)))
    assert results.count("paused") == 1 and results.count("conflict") == 5
    clock(0)
    assert inspect(phone) == ("paused", False)
    attention.act(phone, watch_id=1, expected_revision=2, action="delete")
    assert attention.list_watches(phone) == []
    with pytest.raises(ValueError):
        save(phone)
    assert save(phone, request_id="second")["id"] != 1
    with phone._transaction() as db:
        assert not any(
            "手机" in str(v)
            for v in db.execute("SELECT * FROM personal_watches WHERE id=1").fetchone()
        )
        attention.validate(db)


@pytest.mark.parametrize(
    "fields",
    [
        {"intent": ""},
        {"intent": "a" * 161},
        {"expectation": "a" * 301},
        {"check_at": None},
        {"check_at": "2031-01-01T00:00"},
        {"check_at": 3},
        {"step": {"goal_id": 1, "item_id": True}},
        {"step": {"goal_id": 1, "item_id": 1}},
        {"memory": {"id": 1, "revision": 1}},
        {"memory": {"id": True, "revision": 1}},
        {"memory": {"id": 1, "revision": 1, "extra": False}},
        {"memory": []},
        {"expectation": "ghp_" + "q" * 38},
    ],
)
def test_invalid_requests_leave_no_watches(phone, fields):
    with pytest.raises(ValueError):
        save(phone, **fields)
    assert attention.list_watches(phone) == []


@pytest.mark.parametrize("revision", [None, True, 0, 1.0, "1", -1, 2**63])
def test_edit_needs_explicit_revision(phone, revision):
    save(phone)
    with pytest.raises(ValueError):
        attention.act(phone, watch_id=1, expected_revision=revision, action="delete")
    assert len(attention.list_watches(phone)) == 1


@pytest.mark.parametrize("feedback", [None, "pause", "resolve", "dismiss"])
def test_no_suggestion_recycling_until_user_deletes_watch(phone, feedback):
    from contextdock import attention_links

    step = plan(phone)
    personal.remember(phone, body="实测手机时需要锁屏", request_id="first")
    assert attention_links.suggest(phone)[0]["step"] == step
    save(phone, step=step)
    if feedback:
        attention.act(phone, watch_id=1, expected_revision=1, action=feedback)
    assert not attention_links.suggest(phone)
    attention.act(phone, watch_id=1, expected_revision=2 if feedback else 1, action="delete")
    assert attention_links.suggest(phone)
