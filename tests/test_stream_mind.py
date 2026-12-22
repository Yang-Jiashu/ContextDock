"""Positive and negative evidence contracts, independent of UI/provider behavior."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from contextdock.stream_mind import analyze

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def row(i, age, text="例行会议", *, kind="jsonl", topic="澄海", source=1, version=1):
    return {
        "id": i,
        "key": str(i),
        "source": source,
        "topic": topic,
        "version": version,
        "kind": kind,
        "at": (NOW - timedelta(days=age)).isoformat().replace("+00:00", "Z"),
        "title": "Entry",
        "text": text,
    }


def vote(card, action, at=NOW):
    return {
        "key": card["key"],
        "topic": card["topic"],
        "kind": card["kind"],
        "action": action,
        "at": at.isoformat(),
    }


def test_conflict_comes_before_personal_leads_and_never_turns_a_quote_into_fact():
    data = [
        row(1, 3, "我想周五发布澄海版本，担心锁屏推送验收延误。"),
        row(2, 2, "旧标准「允许模拟推送」"),
        row(3, 1, "新标准「必须真机验收，禁止模拟推送」", source=2),
    ]
    saved = deepcopy(data)
    conflict, concern, goal = analyze(data, [], NOW)
    assert conflict["kind"] == "conflict"
    assert conflict["evidence"] == [2, 3] and "模拟推送" in conflict["reason"]
    assert concern["kind"] == "concern" and "需确认" in concern["reason"]
    assert goal["kind"] == "goal" and goal["evidence"] == [1, 3]
    assert data == saved
    assert analyze(reversed(data), [], NOW) == [conflict, concern, goal]
    eng = analyze(data, [], NOW, lang="en")[0]
    assert eng["key"] == conflict["key"] and "disagree" in eng["reason"]
    assert analyze(data[1:] + [row(3, 1, "允许模拟推送", source=2, version=2)], [], NOW) == []
    assert not analyze(data[1:2] + [row(3, -1, "禁止模拟推送")], [], NOW)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("允许模拟推送", "必须真机验收"),
        ("允许模拟推送", "是否禁止模拟推送？"),
        ("真机测试已通过", "模拟测试未通过"),
        ("需要真机验收", "如果无需真机验收，提前上线"),
        ("simulation is allowed", "hardware is not allowed"),
    ],
)
def test_different_criteria_and_questions_do_not_conflict(first, second):
    assert not analyze([row(1, 2, first), row(2, 0, second)], [], NOW)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("真机测试已通过", "真机测试未通过"),
        ("需要真机验收", "无需真机验收"),
        ("Simulation is allowed", "simulation is not allowed"),
    ],
)
def test_opposite_positions_require_a_common_object(first, second):
    assert analyze([row(1, 2, first), row(2, 0, second)], [], NOW)[0]["kind"] == "conflict"


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("mail", "我在等客户的确认"),
        ("personal", "我想知道现在是几点？"),
        ("chat", "我在等客户的确认"),
        ("agent", "assistant · 我担心验收失败"),
        ("docs", "客户说：我想提高预算"),
        ("personal", "DocThinker · Inference / 推断\n我打算增加预算"),
        ("workplace", "我在等客户的确认"),
        ("jsonl", "> I am worried about liquidity"),
    ],
)
def test_third_party_text_cannot_create_a_user_belief(kind, text):
    assert not analyze([row(1, 0, text, kind=kind)], [], NOW)


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("I suspect SaaS budgets are moving to APIs", "hypothesis"),
        ("我正在验证 SaaS 预算是否转向 API", "hypothesis"),
        ("I promised an update on Friday", "commitment"),
        ("我在等审批结果", "commitment"),
        ("My top priority is shipping on Friday", "priority"),
        ("我最关心手机推送", "priority"),
    ],
)
def test_provisional_interpretation_with_retraction(text, kind):
    seed = row(1, 4, "user · " + text, kind="agent")
    (card,) = analyze([seed], [], NOW)
    assert card["kind"] == kind and card["confidence"] < 0.75
    assert not analyze([seed, row(2, 2, "我不再关注此事")], [], NOW)


def test_link_private_notes_and_accepted_snapshots_by_unique_mentioned_project():
    rows = [
        row(1, 2, "澄海发布", topic="", kind="personal") | {"key": "goal-3", "title": "Goal"},
        row(2, 1, "澄海旧标准，允许模拟推送", topic="澄海旧标准", kind="docthinker", source=2),
        row(3, 0, "澄海新标准，禁止模拟推送", topic="核对验收结果", kind="workplace", source=3),
        row(4, 0, "stale · notify", kind="horizon", source=4),
    ]
    conflict, check, goal = analyze(rows, [], NOW)
    assert [conflict["kind"], check["kind"], goal["kind"]] == ["conflict", "verification", "goal"]
    assert all(r["topic"] == "澄海" for r in (conflict, check, goal))
    assert check["evidence"] == [4, 2, 3] and "stale" in check["reason"]
    # Ambiguous ownership must not merge the two projects.
    rows.append(row(5, 0, "Other", topic="新标准"))
    assert not any(c["kind"] == "conflict" for c in analyze(rows, [], NOW))


def test_trend_has_two_real_windows_unique_support_and_coverage_caveat():
    rows = [
        row(i, age, str(i), source=1 + i % 2)
        for i, age in enumerate([92, 76, 41, 26, 13, 6, 2, 1], 1)
    ]
    (trend,) = analyze(rows, [], NOW)
    assert trend["kind"] == "trend"
    assert "最近 56 天有 6 条" in trend["reason"] and "此前 56 天有 2 条" in trend["reason"]
    assert trend["evidence"] == list(range(1, 9)) and "覆盖" in trend["reason"]
    assert not analyze([r | {"source": 1} for r in rows], [], NOW)
    assert not analyze(rows[2:], [], NOW)
    duplicate = rows[-1] | {"id": 99, "source": 3}
    assert analyze(rows + [duplicate], [], NOW) == [trend]
    assert analyze(rows, [], NOW + timedelta(days=1)) == [trend]


def test_decline_and_evidence_sampling_include_every_contributing_source():
    rows = [row(i, 90 - i, str(i), source=3 if i == 8 else i % 2 + 1) for i in range(1, 18)]
    rows += [row(18, 0, "No more API purchases")]
    card = next(c for c in analyze(rows, [], NOW) if c["kind"] == "trend")
    assert "下降" in card["headline"] and 8 in card["evidence"] and 18 in card["evidence"]
    assert len(card["evidence"]) < len(rows)


def test_negative_trigger_and_resumption_even_with_weekly_identical_messages():
    rows = [row(i, age, kind="mail", topic="CEO sync") for i, age in enumerate((36, 29, 22, 15), 1)]
    (card,) = analyze(rows, [], NOW)
    assert card["kind"] == "absence"
    assert "7 天" in card["reason"] and "15 天" in card["reason"]
    assert "线下情况未知" in card["reason"] and "同步" in card["suggestion"]
    assert not analyze(rows + [row(5, 0, kind="mail", topic="CEO sync")], [], NOW)
    assert not analyze(rows[1:], [], NOW)
    assert not analyze(rows[:3] + [row(4, 20, kind="mail", topic="CEO sync")], [], NOW)
    assert not analyze([x | {"source": x["id"] % 2} for x in rows], [], NOW)


def test_stated_priority_and_unexpected_focus_are_compared_without_claiming_time_spent():
    rows = [row(1, 28, "我的首要任务是无线测试")]
    rows += [
        row(i, age, str(i), topic="设计", source=i % 2 + 1) for i, age in enumerate([9, 5, 2, 1], 2)
    ]
    lead = analyze(rows, [], NOW)[0]
    assert lead["kind"] == "priority" and "改变" in lead["headline"]
    assert "设计" in lead["reason"] and "不能代表" in lead["reason"]
    assert lead["evidence"] == [1, 2, 3, 4, 5]
    assert all("改变" not in c["headline"] for c in analyze(rows + [row(7, 2)], [], NOW))


@pytest.mark.parametrize("action", ["done", "reject", "dismiss", "confirm"])
def test_feedback_suppression_and_resurfacing_only_with_new_version(action):
    rows = [row(1, 0, "我在等客户回复")]
    (item,) = analyze(rows, [], NOW)
    events = [vote(item, action)]
    assert not analyze(rows, events, NOW)
    updated = [rows[0] | {"version": 2, "text": "我在等重新报价"}]
    (card,) = analyze(updated, events, NOW)
    assert card["key"] != item["key"]
    if action in ("reject", "dismiss"):
        assert card["score"] < item["score"]
    assert card["confidence"] == item["confidence"]


def test_snooze_and_preference_do_not_change_truth_or_leak_across_topics():
    rows = [row(1, 1, "我最关心手机通知")]
    (item,) = analyze(rows, [], NOW)
    assert not analyze(rows, [vote(item, "snooze")], NOW + timedelta(minutes=59))
    assert analyze(rows, [vote(item, "snooze")], NOW + timedelta(hours=1)) == [item]
    assert analyze(rows, [vote(item, "reject", NOW + timedelta(days=1))], NOW) == [item]
    votes = [vote(item, "useful")] * 10
    (useful,) = analyze(rows, votes, NOW)
    assert useful["score"] == item["score"] + 6 and useful["confidence"] == item["confidence"]
    assert analyze(rows, [vote(item, "useful", NOW - timedelta(days=60))], NOW) == [item]
    other = [row(2, 1, "我优先考虑无障碍适配", topic="界面")]
    assert analyze(other, votes, NOW) == analyze(other, [], NOW)


def test_naive_time_is_not_interpreted_as_local_time():
    with pytest.raises(ValueError, match="aware"):
        analyze([], [], NOW.replace(tzinfo=None))


def test_irregular_monthly_contact_has_a_gap_even_without_a_fixed_schedule():
    # A CEO used to offer two or three product updates each month.
    updates = [
        row(i, age, kind="mail", topic="CEO product sync")
        for i, age in enumerate([139, 128, 116, 102, 95, 73, 63], 1)
    ]
    (gap,) = analyze(updates, [], NOW)
    assert gap["kind"] == "absence"
    assert "2 / 3 / 2" in gap["reason"] and "63 天" in gap["reason"]
    assert gap["confidence"] < 1
    # Weak coverage in the oldest window or a recent contact both remove the lead.
    assert not analyze(updates[1:], [], NOW)
    assert not analyze(updates + [row(8, 1, kind="mail", topic="CEO product sync")], [], NOW)
