import pytest

from contextdock.stream_advice import no_action


@pytest.mark.parametrize(
    ("reason", "step"),
    [
        ("电子材料已通过。", "确认电子件已生效，无需操作。"),
        ("", "确认电子件已生效，无需操作。"),
        (
            "订单已登记，且已通过资格审查；备选项目因未确认而被取消，但已定项目仍有效，无需复核。",
            "确认主项目已生效，无需操作。",
        ),
        ("无需再复核。", "申请已获批。"),
        ("", "No further action is required."),
        ("已确认申请有效。", "无需进一步复核。"),
        ("No review needed.", ""),
        ("The application was approved.", "NO   FOLLOW-UP IS NECESSARY!"),
        ("No need to take further action.", "No intervention required."),
    ],
)
def test_explicit_no_action(reason, step):
    assert no_action(reason, step)


@pytest.mark.parametrize(
    ("reason", "step"),
    [
        ("", ""),
        ("", "无需重新上传，但必须提交其他材料。"),
        ("无需处理。", "核对附件。"),
        ("请确认电子件已生效。", "无需操作。"),
        ("", "不一定无需操作。"),
        ("", "如果已完成，无需操作。"),
        ("无法确认是否已提交。", "无需操作。"),
        ("", "若已生效，无需操作。"),
        ("若已生效，无需操作。", "无需操作。"),
        ("核对附件，无需复核。", "无需操作。"),
        ("仍需另外缴费，但无需复核。", "无需操作。"),
        ("", "暂时无需操作。"),
        ("", "无需操作？"),
        ("", "No information available."),
        ("Check that the invoice is approved.", "No action required."),
        ("", "It is not true that no review is necessary."),
        ("No action is needed.", "Contact the organizer."),
        ("", "No action is required unless the file changes."),
        ("", "If the permit is approved, no review needed."),
        ("", "No action needed. Pay the fee."),
        ("", "No action required for existing members."),
        ("", "The file is valid."),
    ],
)
def test_do_not_erase_mixed_or_unverified_advice(reason, step):
    assert not no_action(reason, step)


@pytest.mark.parametrize(
    ("notice_text", "step", "lang"),
    [
        ("家长须在周二前重新确认演出场次。", "确认是否已经重新确认演出场次。", "zh"),
        ("Parents must confirm attendance by noon.", "Check whether you checked attendance.", "en"),
    ],
)
def test_quote_deadline_instead_of_repeating_a_question(notice_text, step, lang):
    from contextdock.stream_advice import direct_requirement

    plan = {"purpose": [1], "change": [2]}
    goal = {"id": 1, "text": "user · My goal"}
    notice = {"id": 2, "title": "Update", "text": notice_text}
    title, reason, action = direct_requirement(plan, [goal, notice], step, lang)
    assert title == "Update" and "My goal" in reason and notice_text in action
    assert not direct_requirement(plan, [goal, notice], "Prepare a schedule.", lang)
    assert not direct_requirement(plan, [goal, dict(notice, text=notice_text * 2)], step, lang)
    assert not direct_requirement(plan, [goal, dict(notice, text=notice_text[:-1])], step, lang)
    assert not direct_requirement(plan, [goal, dict(notice, cadence={})], step, lang)


@pytest.mark.parametrize(
    "notice,step",
    [
        ("甲组请更换入口。乙组须在周五前更换入口。", "按通知更换入口。"),
        ("甲组请更换入口，乙组须在周五前更换入口。", "确认是否已确认更换入口。"),
        ("家长须在周五前预约。", "确认是否已经确认缴费。"),
        ("Parents must confirm attendance by Jan. 30.", "Verify attendance."),
        ("Parents must confirm attendance by Friday. Staff should", "Verify attendance."),
    ],
)
def test_no_other_audience_deadline_or_clipped_date(notice, step):
    from contextdock.stream_advice import direct_requirement

    plan = {"purpose": [1], "change": [2]}
    cue = {"id": 1, "text": "我在甲组。"}
    fact = {"id": 2, "title": "Update", "text": notice}
    assert direct_requirement(plan, [cue, fact], step, "zh") is None


@pytest.mark.parametrize(
    "affected",
    [
        "本人需重新申请，已持证者不受影响。",
        "如果先申请，本人不受影响。",
        "本人自备的行李不受影响，但还要补票。",
        "用户可能不受影响。",
        "本人只有部分事项不受影响。",
        "Others are unaffected.",
        "If approved, the user is unaffected.",
    ],
)
def test_conditional_or_other_person_exception_is_not_a_veto(affected):
    from contextdock.stream_advice import excludes_user

    assert not excludes_user(affected)
