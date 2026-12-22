"""A narrow headcount exception should abstain on every ambiguous input."""

import pytest

from contextdock.stream_limits import within_limit

PARTY = "我这边七位同事的名字都登记好了，算上我正好八人。"
RULE = (
    "实际不超过八人的直接使用原订单。超过八人的团队需要在周四中午前电话申请打开相邻区域，"
    "否则只能放行八人。申请按实际人数办理，不看订单名额数。"
)
STEP = "确认是否已在周四中午前提交申请打开相邻区域"
BOOKING = (
    "Groups of up to twelve people may proceed as usual. "
    "Only groups of more than 12 people must make an additional booking."
)


def test_headcount_is_inclusive_and_requires_matching_action():
    assert within_limit(PARTY, RULE, STEP)
    assert within_limit("user · 我们实际有８人。", RULE, STEP)
    assert within_limit("总共7人", RULE, STEP)
    assert not within_limit("总共九人。", RULE, STEP)
    assert not within_limit(PARTY, RULE, "请确认订单人数。")
    assert not within_limit(PARTY, RULE, STEP.replace("相邻", "其他"))
    assert not within_limit(PARTY, RULE, STEP + "，并提交名单")


@pytest.mark.parametrize(
    "cue",
    [
        "预计一共八人。",
        "我们不是八人。",
        "我们一共八人吗？",
        "订单一共八人。",
        "我订了八人桌。",
        "总共八人，另有一位待定。",
        "总共7 8人。",
        "总共八十十人。",
        PARTY.replace("七位", "八位"),
        " " * 600 + PARTY,
    ],
)
def test_unknown_totals_never_mute(cue):
    assert not within_limit(cue, RULE, STEP)


@pytest.mark.parametrize(
    "rule",
    [
        RULE.replace("超过八人的团队", "达到八人的团队"),
        RULE.replace("超过八人的团队", "超过九人的团队"),
        RULE.replace("放行八人", "放行七人"),
        RULE.replace("八人", "八桌"),
        RULE.replace("不超过", "少于"),
        RULE.replace("电话申请", "先登记再申请"),
        RULE + "全员都要提交身份证明。",
        RULE.split("。", 1)[1],
    ],
)
def test_unproved_or_mixed_policy_never_mutes(rule):
    assert not within_limit(PARTY, rule, STEP)


def test_another_threshold_and_action():
    change = "不超过二十一人的可照常入场，只有超过21人的团队才需加订。"
    assert within_limit("我们一共二十一人。", change, "请确认是否需要加订。")
    assert not within_limit("我们一共二十二人。", change, "请加订。")


def test_action_and_totals_are_bound_inside_longer_context():
    cue = "我负责现场接待。登记了三位老师，加上我本人正好四人。周五一起去参观。"
    change = (
        "新规定。不超过四人的，直接入场。超过四人的团队需要在周三前申请团体参观，"
        "否则现场只能放行四人。"
    )
    step = "确认是否已在周三前提交申请团体参观"
    assert within_limit(cue, change, step)
    assert not within_limit(cue, change, step.replace("参观", "参赛"))
    assert not within_limit(cue, change + "所有人必须携带证件。", step)
    assert not within_limit("实际到场五人。合计四人。", change, step)


def test_concrete_count_and_literal_action():
    rule = "实际到场不超过十人的，直接刷原订单入场。超过10人的团队需要补办通行证。"
    assert within_limit("实际到场十人。", rule, "请补办通行证。")
    assert within_limit("实际到场十人。", "场馆整理。整场" + rule, "请补办通行证。")
    assert not within_limit("实际到场十人。", "预约成功且整场" + rule, "请补办通行证。")
    assert not within_limit("实际到场十一人。", rule, "请补办通行证。")
    assert not within_limit("一共八人。另有一组。", rule, "请补办通行证。")
    assert not within_limit("原定十人，实际到场九人。", rule, "请补办通行证。")


def test_english_counts_and_policy():
    assert within_limit(
        "Our actual headcount is 12 people.", BOOKING, "Make an additional booking."
    )
    assert within_limit("We are ten people in total.", BOOKING, "Make an additional booking")
    assert not within_limit("We are thirteen people.", BOOKING, "Make an additional booking")
    rule = "No more than 8 people can proceed as usual. Only above eight people must apply."
    assert within_limit("We are exactly eight people.", rule, "Confirm whether we need to apply.")
    assert not within_limit("We are eight people.", rule, "Make an additional booking.")


@pytest.mark.parametrize(
    "cue",
    [
        "We expect eight people.",
        "Our room fits eight people.",
        "We are not eight people.",
        "We have eight people and another three guests.",
        "We are 8.5 people.",
        "We are eight groups.",
    ],
)
def test_unclear_population_or_unit(cue):
    assert not within_limit(cue, BOOKING, "Make an additional booking")
