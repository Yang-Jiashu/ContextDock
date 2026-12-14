"""Private memories stay out of shared data. Parsing never uses the server clock."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from contextdock import personal
from contextdock.store import Store
from contextdock.transfer import export_bundle

NOW = "2026-12-31T10:20:30.123+08:00"


@pytest.fixture
def journal(tmp_path):
    return Store(tmp_path, "phone", home=tmp_path / "state")


def test_memory_is_durable_scoped_and_excluded_from_journal(journal, tmp_path):
    assert personal.memories(journal) == []
    first = personal.remember(journal, body="  简洁一些  ", request_id="first")
    second = personal.remember(journal, body="Use metric units", request_id="second")
    reopened = Store(tmp_path, "phone", home=tmp_path / "state")
    assert personal.memories(reopened) == [
        {**second, "body": "Use metric units"},
        {**first, "body": "简洁一些"},
    ]
    assert datetime.fromisoformat(first["created_at"]).tzinfo == UTC
    other = tmp_path / "other"
    other.mkdir()
    assert personal.memories(Store(other, "phone", home=tmp_path / "state")) == []
    assert journal.read()["revision"] == 0
    assert journal.search("简洁一些")["notes"] == []
    path = tmp_path / "notes.json"
    export_bundle(journal, path)
    assert json.loads(path.read_text(encoding="utf-8"))["notes"] == []


def test_remember_retries_and_deletion_cannot_restore_text(journal):
    value = "只在个人记忆中可见"
    with ThreadPoolExecutor(4) as pool:
        replies = list(
            pool.map(lambda _: personal.remember(journal, body=value, request_id=value), range(8))
        )
    assert all(item == replies[0] for item in replies)
    identifier = replies[0]["id"]
    with pytest.raises(ValueError):
        personal.remember(journal, body="other", request_id=value)
    assert personal.forget(journal, memory_id=identifier) == {"id": identifier, "deleted": True}
    assert not personal.forget(journal, memory_id=identifier)["deleted"]
    assert personal.memories(journal) == []
    with pytest.raises(ValueError):
        personal.remember(journal, body=value, request_id=value)
    with journal._transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM personal_memories").fetchone()[0] == 0
        assert value not in "\n".join(db.iterdump())
    assert journal.revision() == 0
    assert personal.remember(journal, body="New", request_id="new")["id"] > identifier


def test_memory_writes_are_atomic(journal):
    personal.remember(journal, body="Keep", request_id="keep")
    with journal._transaction(write=True) as db:
        db.execute(
            "CREATE TRIGGER reject BEFORE INSERT ON personal_memory_requests "
            "BEGIN SELECT RAISE(FAIL,'busy'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        personal.remember(journal, body="Rolled back", request_id="retry")
    assert [row["body"] for row in personal.memories(journal)] == ["Keep"]


def test_bad_ids_and_limits(journal):
    for value in (None, "", 42, "a" * 129):
        with pytest.raises(ValueError):
            personal.remember(journal, body="short", request_id=value)
    for value in (None, " ", "xx\0", 22, "文" * 501):
        with pytest.raises(ValueError):
            personal.remember(journal, body=value, request_id="id")
    item = personal.remember(journal, body="文" * 500, request_id="id")
    for value in (None, "1", True, 2**63, 0, -1):
        with pytest.raises(ValueError):
            personal.forget(journal, memory_id=value)
    assert personal.memories(journal)[0]["id"] == item["id"]


@pytest.mark.parametrize(
    "secret",
    [
        "密码是synthetic-value",
        "API_KEY = example",
        "sk-" + "x" * 25,
        "ghp_" + "Z" * 34,
        "-----BEGIN PRIVATE KEY-----",
        "Bearer " + "x" * 20,
    ],
)
def test_credentials_not_stored_or_echoed(journal, secret):
    with pytest.raises(ValueError) as error:
        personal.remember(journal, body=secret, request_id="id")
    assert secret not in str(error.value)
    with pytest.raises(ValueError):
        personal.parse(text="记住" + secret, now=NOW)
    assert personal.memories(journal) == []


@pytest.mark.parametrize(
    ("command", "kind", "body"),
    [
        ("记住我喜欢简短回答", "memory", "我喜欢简短回答"),
        ("请帮我记住： 用中文回答", "memory", "用中文回答"),
        ("Remember that I work in London.", "memory", "I work in London."),
        ("添加待办 买牛奶", "todo", "买牛奶"),
        ("待办：整理相册", "todo", "整理相册"),
        ("Please add a to-do: Buy milk", "todo", "Buy milk"),
        ("今天有什么安排", "brief", "今天有什么安排"),
        ("今天有哪些待办？", "brief", "今天有哪些待办？"),
        ("What's on my agenda today?", "brief", "What's on my agenda today?"),
    ],
)
def test_shortcuts(command, kind, body):
    assert personal.parse(text=command, now=NOW) == {"kind": kind, "text": body, "due_at": None}


@pytest.mark.parametrize(
    ("command", "title", "due"),
    [
        ("明天下午3点提醒我取快递", "取快递", "2027-01-01T07:00:00"),
        ("试试「明天下午 3 点提醒我取快递」", "取快递", "2027-01-01T07:00:00"),
        ("「明天 下午　3 点 提醒 我 取快递」", "取快递", "2027-01-01T07:00:00"),
        ("添加待办：明天下午 3 点提醒我取快递", "取快递", "2027-01-01T07:00:00"),
        ("提醒我 明天 上午 十 点 二十 分 接电话", "接电话", "2027-01-01T02:20:00"),
        ("试试：“提醒我后天 08 : 15 出门”", "出门", "2027-01-02T00:15:00"),
        ('"10 分钟 后提醒我看「下一篇」"', "看「下一篇」", "2026-12-31T02:30:30.123"),
        ("提醒我10分钟后出门", "出门", "2026-12-31T02:30:30.123"),
        ("请半小时后提醒我喝水", "喝水", "2026-12-31T02:50:30.123"),
        ("十五分钟后提醒我休息", "休息", "2026-12-31T02:35:30.123"),
        ("今天下午三点半提醒我开会", "开会", "2026-12-31T07:30:00"),
        ("提醒我明天上午十点二十分接电话", "接电话", "2027-01-01T02:20:00"),
        ("提醒我在后天08:15出门", "出门", "2027-01-02T00:15:00"),
        ("提醒我中午12点吃饭", "吃饭", "2026-12-31T04:00:00"),
        ("Remind me tomorrow at 3 pm to call Sam", "call Sam", "2027-01-01T07:00:00"),
        (
            "Try “Remind me tomorrow at 3 pm to pick up a parcel”",
            "pick up a parcel",
            "2027-01-01T07:00:00",
        ),
        ("'Remind   me at 3 : 30 pm to call Sam'", "call Sam", "2026-12-31T07:30:00"),
        ("Remind me to get milk in 10 minutes.", "get milk", "2026-12-31T02:30:30.123"),
        ("Please remind me in an hour to leave", "leave", "2026-12-31T03:20:30.123"),
        ("Remind me to check at 12:30 AM tomorrow", "check", "2026-12-31T16:30:00"),
        ("Remind me on 2027-01-02 at 16:00 to read", "read", "2027-01-02T08:00:00"),
    ],
)
def test_suggested_due_time_uses_local_offset(command, title, due):
    result = personal.parse(text=command, now=NOW)
    assert result["kind"] == "todo" and result["text"] == title
    assert datetime.fromisoformat(result["due_at"]) == datetime.fromisoformat(due + "Z")


def test_negative_offset_and_leap_day():
    data = personal.parse(text="明天上午9点提醒我提交", now="2028-02-28T23:50:00-03:30")
    assert datetime.fromisoformat(data["due_at"]) == datetime.fromisoformat("2028-02-29T12:30Z")


def test_clock_times_and_durations_are_distinct_across_dst():
    now = "2027-03-13T15:00:00-05:00"
    # In New York, 3 pm tomorrow arrives 23 hours later. Browser drafts
    # preserve the local time, while the old Python result is still UTC.
    data = personal.parse(text="明天下午 3 点提醒我取快递", now=now, include_local=True)
    assert data["local_due"] == "2027-03-14T15:00"
    plain = personal.parse(text="明天下午 3 点提醒我取快递", now=now)
    assert plain == {k: v for k, v in data.items() if k != "local_due"}
    delay = personal.parse(text="24 小时后提醒我取快递", now=now, include_local=True)
    assert "local_due" not in delay and delay["due_at"] == "2027-03-14T20:00:00.000+00:00"


@pytest.mark.parametrize(
    "command",
    [
        "你还记得我吗？",
        "不要记住这句话",
        "明天开会",
        "今天晚饭吃什么？",
        "添加待办",
        "记住",
        "明天提醒我开会",
        "提醒我有空去邮局",
        "下周一下午5点提醒我打球",
        "每天8点提醒我签到",
        "今天早上九点提醒我去开会",
        "提醒我0分钟后出门",
        "提醒我25:00洗车",
        "提醒我12:60出门",
        "提醒我明天下午3点",
        "明天下午3点提醒我",
        "明天下午3点提醒我后天取快递",
        "试试「明天下午 3 点提醒我取快递？」",
        "试试「明天下午 3 点提醒我取快递",
        "明天下午 3 点提醒我每天取快递",
        "Try “Remind me every day at 3 pm to call Sam”",
        "remind me to take a walk",
        "Remind me at 4 to leave",
        "Remind me every day at 3pm to work",
        "Remind me on 2027-02-30 at 3pm to call",
        "Remember to call",
        "What did I ask you to remember?",
    ],
)
def test_uncertain_or_past_requests_keep_original_text(command):
    assert personal.parse(text=command, now=NOW) == {"kind": "ask", "text": command, "due_at": None}


def test_requires_explicit_offset_and_nonempty_input():
    for now in (None, 42, "", "2026-01-01T15:00", "not-a-date"):
        with pytest.raises(ValueError):
            personal.parse(text="提醒我10分钟后回家", now=now)
    with pytest.raises(ValueError):
        personal.parse(text="  ", now=NOW)


def test_unknown_date_is_never_replaced_by_a_clock_guess():
    for text in (
        "提醒我下午3点多出门",
        "提醒我2027-01-01 09:00:20出门",
        "Remind me to get tickets next Friday at 3pm",
        "Remind me to call someone every Tuesday at 4pm",
        "今天的",
        "我今天有什么",
    ):
        assert personal.parse(text=text, now=NOW)["kind"] == "ask"
    data = personal.parse(text="提醒我下午3点30出门", now=NOW)
    assert data["text"] == "出门"
    assert datetime.fromisoformat(data["due_at"]) == datetime.fromisoformat("2026-12-31T07:30Z")
