"""A receipt may suppress just one matching instruction."""

import pytest

from contextdock.stream_perspective import completed_step


def settled(notice, text, **overrides):
    instruction = {
        "at": "2026-03-03T10:00:00+08:00",
        "text": notice,
        "role": "observation",
        "topic": "巡展",
    }
    receipt = {
        "at": "2026-03-03T10:01:00+08:00",
        "role": "personal",
        "text": text,
        "topic": "巡展",
    }
    return completed_step(receipt | overrides, instruction)


SETTING = "今晚试运行前，请把展柜湿度调至45%。"
FILING = "参加巡展的人须在周三前提交借展清单。"


@pytest.mark.parametrize(
    "notice, text",
    [
        (FILING, "我已提交借展清单。"),
        (FILING, "我已经递交了借展清单，收到了回执。"),
        (FILING, "user · 我刚刚把借展清单提交完毕。"),
        (FILING, "我已按通知将借展清单提交了，系统显示已受理。"),
        (FILING, "我已经在系统上提交了借展清单，主办方已确认。"),
        (FILING, "我已把借展清单提交好了，并确认无误。"),
        (SETTING, "我已将展柜湿度调整到了４５％，仪表确认生效。"),
        (SETTING, "我已经设置展柜湿度为45%并确认。"),
        ("请在今天闭馆前调整投影焦距。", "我已把投影焦距调好了，现场核对无误。"),
        ("请上传参观路线图。", "我已上传了参观路线图，并收到确认邮件。"),
        ("请重置计时器。", "我已重置了计时器。"),
        ("请把投影亮度设为60%。", "我已经把投影亮度改为60%，系统显示设置成功。"),
    ],
)
def test_identical_step_survives_changes_in_word_order_and_aspect(notice, text):
    assert settled(notice, text)


@pytest.mark.parametrize(
    "text",
    [
        "我已调整展柜湿度。",
        "我已把展柜湿度调到54%，仪表确认生效。",
        "我已把展柜湿度调高了45%。",
        "我已将仓库湿度调整到45%。",
        "我已看到管理员把展柜湿度调至45%。",
        "我已把展柜湿度调至45%，后来又改回去了。",
        "我已把展柜湿度调至45%，只是模拟操作。",
    ],
)
def test_setting_must_preserve_subject_value_and_effect(text):
    assert not settled(SETTING, text)


@pytest.mark.parametrize(
    "text",
    [
        "我已经处理好了。",
        "我已收到借展清单。",
        "我已提交借展清单的封面。",
        "我已提交借展清单样张，正式版还在写。",
        "我已提交展商清单。",
        "我已提交了借展清单的一部分。",
        "我已提交借展清单，第二页稍后补。",
        "我已提交借展清单，审核被驳回。",
        "我已提交借展清单，系统显示未成功。",
        "我已提交借展清单，等会儿再提交一遍。",
        "我已提交借展清单，能确认一下吗？",
        "我已让小周提交借展清单。",
        "我已提醒小周，提交借展清单。",
        "我已看到同事提交借展清单。",
        "我已帮同事提交借展清单。",
        "我已经决定提交借展清单。",
        "我已承诺下周三提交借展清单。",
        "我已收到通知，请提交借展清单。",
        "我已在上次巡展提交借展清单。",
        "我已提交借展清单，那是上个月的记录。",
        "我还没提交借展清单。",
        "如果我已提交借展清单，能领证吗？",
    ],
)
def test_plans_mentions_and_inconclusive_receipts_do_not_silence_a_duty(text):
    assert not settled(FILING, text)


@pytest.mark.parametrize(
    "notice, text",
    [
        ("请提交借展清单，并领取通行证。", "我已提交借展清单。"),
        ("请提交借展清单，领取通行证。", "我已提交借展清单。"),
        ("请提交借展清单。参展人还须签署协议。", "我已提交借展清单。"),
        ("请提交借展清单和租赁合同。", "我已提交借展清单。"),
        ("请重新提交借展清单。", "我已提交借展清单，那是旧回执。"),
        ("请上传展品图V2。", "我已上传展品图V1。"),
        ("西区无需提交借展清单。东区须交门票。", "我已提交借展清单。"),
        ("西区暂缓。东区须提交借展清单。", "我已在西区提交借展清单。"),
        ("西区暂缓。东区须提交借展清单。", "我已提交借展清单，西区已受理。"),
        ("请把展柜湿度设为45%。", "我已把展柜湿度设为45%，仅演示版已生效。"),
        ("请提交借展清单。", "我已提交借展清单，等管理员确认生效。"),
        ("请通过内网上传展品图。", "我已通过外网上传展品图。"),
    ],
)
def test_another_version_branch_or_unfinished_obligation_keeps_review(notice, text):
    assert not settled(notice, text)


@pytest.mark.parametrize(
    "overrides",
    [
        {"role": "observation"},
        {"topic": "秋展"},
        {"truncated": True},
        {"at": "2026-03-03T02:00:00Z"},
        {"at": "2026-03-03T01:59:00Z"},
    ],
)
def test_record_provenance_and_time_must_agree(overrides):
    assert not settled(FILING, "我已提交借展清单。", **overrides)
