"""Private recall, explicit dispatch and transitive retirement across sessions."""

import pytest
from test_conversations import finish, review

from contextdock import assistant, conversations, memory_lifecycle, personal, project_memory
from contextdock.memory_rank import rank, suggest
from contextdock.store import Store
from contextdock.worker import _lease


def test_cross_language_ranking_and_retirement():
    rows = [
        {"id": 1, "body": "支付API最多重试三次", "kind": "decision"},
        {"id": 2, "body": "支付接口由财务维护", "kind": "note"},
        {"id": 3, "body": "ＡＰＩ最多重试", "kind": "note", "status": "expired"},
        {"id": 4, "body": "邮箱", "kind": "preference"},
    ]
    match = rank("API最多重试", rows)
    assert [row["id"] for row in match] == [1]
    assert rank("ＡＰＩ", rows)[0]["id"] == 1
    assert rank("下一步", rows)[0]["reason"] == "recent"
    assert rank("我的偏好", rows)[0]["id"] == 4
    assert not rank("banana", rows) and not rank(" ", rows)


def test_one_home_two_scopes_no_implicit_dispatch(tmp_path):
    project = tmp_path / "work"
    project.mkdir()
    home = tmp_path / "data"
    local = assistant.workspace(None, home)
    phone = assistant.workspace(project, home)
    agent = Store(project, "writer", home=home)
    personal.remember(local, body="支付后给我短信", kind="preference", request_id="private")
    personal.remember(phone, body="我的支付提醒", request_id="in-project")
    project_memory.publish(agent, "支付最多重试三次", kind="decision")
    rev = phone.revision()
    matches = suggest(assistant.workspace(project, home), query="支付")
    assert [r["body"] for r in matches["memories"]] == ["我的支付提醒"]
    assert [r["body"] for r in matches["project_memories"]] == ["支付最多重试三次"]
    assert "project_memories" not in suggest(local, query="支付")
    assert "我的支付提醒" not in str(agent.read())
    assert rev == phone.revision() and not phone.list_tasks()["tasks"]
    with pytest.raises(ValueError):
        suggest(agent, query="支付")
    for query in ("", "A" * 2001, "password=secretsecret123456"):
        with pytest.raises(ValueError):
            suggest(phone, query=query)


def test_reopen_old_episodes_and_revoke_dependent_answers(tmp_path):
    home = tmp_path / "data"
    phone = assistant.workspace(None, home)
    worker = Store(phone.root, "planner", home=phone.path.parent, isolated=True)
    personal.remember(phone, body="退款限时七天", request_id="one")
    for i in range(55):
        personal.remember(phone, body=f"无关信息 {i}", request_id=f"other-{i}")
    matches = suggest(assistant.workspace(None, home), query="退款限时")
    assert [r["id"] for r in matches["memories"]] == [1]
    with _lease(worker, "codex"):
        shown, first = review(phone, memory_ids=[1], text="退款规则")
        assert "退款限时七天" in shown["body"]
        sent = conversations.send(phone, **first)
        finish(worker, sent, "七天内受理。")
        thread = sent["thread_id"]
        _, second = review(phone, rid="next", thread_id=thread, text="细节呢")
        finish(worker, conversations.send(phone, **second), "第八天超时。")
        assert suggest(assistant.workspace(None, home), query="第八天")["episodes"]
        _, pending = review(phone, rid="later", memory_ids=[1])
        memory_lifecycle.revise(
            phone,
            memory_id=1,
            expected_revision=1,
            body="退款限时十四天",
            kind="decision",
            valid_until=None,
        )
        assert not suggest(phone, query="第八天")["episodes"]
        shown, _ = review(phone, rid="check", thread_id=thread)
        assert "七天内" not in shown["body"] and "第八天" not in shown["body"]
        memory_lifecycle.restore(phone, memory_id=1, expected_revision=2, revision=1)
        with pytest.raises(ValueError):
            conversations.send(phone, **pending)
        assert not suggest(phone, query="七天内")["episodes"]
        assert "七天内" in str(conversations.history(phone))
