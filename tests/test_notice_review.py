"""Attribute lookup, current intent and scoped receipts under the same notice."""

import pytest

from contextdock import stream_decision as decision


def row(text, at="2026-01-02T03:00:00+00:00"):
    return {"text": text, "role": "observation", "at": at}


def resolve(facts, goal, notice, choice):
    captured = {}

    def complete(model, port, prompt, data, schema, limit):
        captured.update(prompt=prompt, data=data)
        return {"适用条件": "承租人", "本人情况": choice, "通知编号": notice}

    return decision._resolve(complete, "local", 12345, "zh", facts, goal), captured


def test_notice_gets_personal_choice_and_bounded_arithmetic():
    facts = [row("进度为三分之一"), row("录制时段09:00至10:45"), row("超过90分钟的请续租。")]
    goal = row("我要使用全部录制时段。")
    result, capture = resolve(facts, goal, 2, "录制105分钟")
    assert result is facts[-1]
    data = capture["data"]
    assert data["本人"] == goal["text"] and data["历史"] == [facts[0]["text"]]
    assert data["通知2"] == facts[-1]["text"]
    assert "[2] 09:00–10:45 = 105分钟" in str(data)


@pytest.mark.parametrize(
    "at, is_receipt",
    [
        ("2026-01-02T10:59:00+08:00", False),
        ("2026-01-02T11:00:00+08:00", False),
        ("2026-01-02T04:00:00+00:00", True),
    ],
)
def test_use_instant_and_keep_earlier_completed_choice_separate(at, is_receipt):
    notice = row("西侧场地承租人须在周四前签收西区钥匙。")
    goal = row("我已提交西区的租赁合同，等着领钥匙。", at)
    result, capture = resolve([notice], goal, 1, "已提交合同，签收钥匙仍待办理")
    assert result is notice
    assert capture["prompt"] == (decision._RECEIPT if is_receipt else decision._NOTICE)


def test_unrelated_completion_is_not_a_receipt():
    obligation = row("乙队请申领训练服。")
    other = row("我已申领甲队训练服。", "2026-01-03T00:00:00Z")
    result, _ = resolve([obligation], other, 1, "已申领甲队")
    assert result is obligation


def test_cannot_revive_superseded_notice():
    facts = [row("承租人请交门禁卡押金。"), row("前一条通知作废，门禁改为免押金。")]
    result, _ = resolve(facts, row("我要到物业交接。"), 1, "承租人")
    assert result is None
