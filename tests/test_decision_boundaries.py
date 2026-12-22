"""Regression boundaries for receipt scope, contract terms and decision scoring."""

import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from contextdock import stream_decision, stream_model, stream_perspective, stream_review


def entry(i, text, source=1):
    return {
        "id": i,
        "version": 1,
        "kind": "jsonl",
        "source": source,
        "title": "安排",
        "topic": "山海",
        "text": text,
        "at": f"2026-05-{i:02d}T10:00:00Z",
    }


@pytest.mark.parametrize(
    "notice, receipt",
    [
        ("乙组必须在周五前提交车位登记表。", "我已经提交甲组车位登记表。"),
        ("青少年入营前必须提交体能评估表。", "我已下载体能评估表模板，明天提交。"),
    ],
)
def test_another_group_or_a_future_step_cannot_close_the_current_duty(notice, receipt):
    assert not stream_perspective.completed_step(entry(2, receipt), entry(1, notice, 2))


def test_a_cancelled_commitment_does_not_silence_a_later_independent_obligation():
    records = [
        entry(1, "我负责软件续约和办公楼续租。"),
        entry(2, "软件年约不可退款。", 2),
        entry(3, "我决定取消软件年约。"),
        entry(4, "办公楼续租必须在周五前签字。", 3),
    ]
    batch = stream_model.selection(records, now=datetime(2026, 5, 5, tzinfo=UTC))
    plan, rows = stream_review.prepare(batch)
    requests = []

    def complete(model, port, prompt, data, schema, limit):
        requests.append(data)
        return {
            "适用条件": "办公楼续租",
            "本人情况": "办公楼续租",
            "裁定": "须办",
            "办理原文": "周五前签字",
            "通知编号": 2,
        }

    verdict = stream_decision.assess(rows, plan, "zh", "fixture", 18900, complete)
    assert requests and records[-1]["text"] in str(requests[0])
    assert verdict["decision"] == "review"
    assert records[-1]["id"] in verdict["evidence"]


@pytest.mark.parametrize(
    "clause",
    [
        "学费不可退款，未获得奖学金者不可按月支付。",
        "学费不可退款，仅获得奖学金者可按月支付。",
    ],
)
def test_monthly_option_requires_affirmative_unconditional_terms(clause):
    goal = entry(1, "我希望控制培训费用。")
    goal["trends"] = [{"kind": "metric", "summary": "每周课时 8→3。"}]
    terms = entry(2, clause, 2)
    latest = entry(3, "每周课时 3 小时。", 2)
    card = stream_decision._risk_card(goal, terms, latest, None, "zh")
    # A faithful quotation may itself contain the words “按月”.
    recommendation = card["next_step"].replace(clause, "")
    assert "按月方案" not in recommendation


@pytest.mark.parametrize("cited, expected", [(2, True), (3, False)])
def test_benchmark_credit_depends_on_the_affirmative_notice(cited, expected):
    script = Path(__file__).resolve().parents[1] / "examples" / "personas" / "evaluate.py"
    grade = runpy.run_path(str(script))["grade"]
    case = {
        "topic": "山海",
        "active": "我要报名乙组研学。",
        "passive": "我要报名甲组研学。",
        "updates": [
            "请在周三前补交乙组家长授权书。",
            "甲组无需补交乙组家长授权书，甲组费用不变。",
        ],
        "action": "补交乙组家长授权书",
    }
    sources = [
        entry(1, case["active"]),
        entry(2, case["updates"][0], 2),
        entry(3, case["updates"][1], 2),
    ]
    row = {
        "arm": "active",
        "initial_calls": 1,
        "calls": [
            {
                "input": {
                    "topic": case["topic"],
                    "相关资料（由早到晚）": case["updates"],
                    "当事人自述（待核实）": case["active"],
                },
                "output": {"required": True},
            }
        ],
        "card": {
            "cited_ids": [1, cited],
            "evidence": [1, 2, 3],
            "reason": "目标线索 · " + case["active"],
            "suggestion": "通知原文 · " + sources[cited - 1]["text"],
        },
        "sources": sources,
        "unchanged": True,
        "retired": True,
        "after": None,
        "repeat_after": True,
    }
    assert grade(case, row)["match"] is expected
