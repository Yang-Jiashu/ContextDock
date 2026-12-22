"""Contract checks for scoped notices and positive and negative examples."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from contextdock import stream_model


def fake_row(i, text, role, day, source):
    return {
        "id": i,
        "text": text,
        "at": f"2026-03-{day:02d}T12:00:00Z",
        "topic": "Badge",
        "title": "Badge",
        "version": 1,
        "role": role,
        "source": source,
    }


def check(
    notices,
    current,
    choice,
    quote,
    *,
    lang="zh",
    n=None,
    verdict=None,
    prior=None,
    condition=None,
    capture=None,
    reported=False,
    mixed_sources=False,
):
    """Infer from chronological records with same-topic evidence and a single controlled answer."""
    en = lang == "en"
    role = "reported" if reported else "personal"
    rows = []
    if prior:
        rows.append(fake_row(1, prior, role, 1, 44 if mixed_sources else 1))
    rows += [fake_row(i + 10, text, "observation", i + 4, 2) for i, text in enumerate(notices)]
    cue = fake_row(97, current, role, 9 if prior else 2, 1)
    cue["perspective"] = {
        "anchors": [],
        "cross_source": True,
        "prior": [1] if prior else [],
        "origin": role,
        "facets": [],
    }
    rows.append(cue)
    rows.sort(key=lambda r: r["at"])
    if reported:
        # Exercise the real lower-authority source gate and the wire representation.
        rows = stream_model.selection(
            [row | {"kind": "jsonl", "key": str(row["id"])} for row in rows],
            now=datetime(2026, 3, 11, tzinfo=UTC),
        )
    if n is None:
        n = len(notices)
    if verdict is None:
        verdict = "required" if en else "须办"
    if condition is None:
        condition = "Visitor badge" if en else "访客须申请通行证"
    fields = (
        ["condition", "choice", "verdict", "notice", "action_quote"]
        if en
        else ["适用条件", "本人情况", "裁定", "通知编号", "办理原文"]
    )
    answer = dict(zip(fields, (condition, choice, verdict, n, quote)))

    def stub(model, port, prompt, data, schema, limit):
        if capture is not None:
            capture.update(prompt=prompt, data=data, schema=schema)
        assert set(fields) == set(schema["required"])
        return answer

    with patch.object(stream_model, "_complete", stub):
        return stream_model.infer(rows, "fixture", 12345, lang)


POLICY = "访客须申请通行证。员工凭工牌直接进入。"
EN_POLICY = "Visitors must apply for a badge. Staff can enter as usual."


@pytest.mark.parametrize(
    "verdict,n,quote",
    [
        ("照旧", 1, "申请通行证"),
        ("已办", 1, "申请通行证"),
        ("不明", 1, "申请通行证"),
        ("须办", 0, "申请通行证"),
        ("须办", 1, ""),
        ("须办", 1, "申请通行卡"),
    ],
)
def test_fail_closed_controls(verdict, n, quote):
    assert not check([POLICY], "我是员工。", "员工", quote, n=n, verdict=verdict)


def test_wrong_notice_rejected():
    assert not check(["参会地点在主楼。", POLICY], "我是访客。", "访客", "申请通行证", n=1)


def test_positive_controls():
    assert check([POLICY], "我是访客。", "访客", "申请通行证")
    assert check([EN_POLICY], "I am a visitor.", "Visitor", "apply for a badge", lang="en")


def test_first_notice_kept_if_it_has_action():
    card = check([POLICY, "入口已改为北门。"], "我是访客。", "访客", "申请通行证", n=1)
    assert card and POLICY in card["suggestion"]


def test_replacement_duty_survives():
    news = "旧通知作废。访客改为须提交照片。"
    card = check([POLICY, news], "我是访客。", "访客", "提交照片")
    assert card and news in card["suggestion"]


def test_preliminary_announcement_is_not_an_action():
    assert not check(["开放日安排已经公布。", POLICY], "我是员工。", "员工", "开放日", n=1)


def test_quote_must_not_select_an_exemption():
    assert not check([POLICY], "我是员工。", "员工凭工牌直接进入。", "凭工牌直接进入")


def test_negative_prefix_control():
    assert not check(["访客无需申请通行证。"], "我是访客。", "访客", "申请通行证")


def test_negative_after_quote():
    assert not check(
        ["申请通行证的要求已取消，访客凭身份证即可。"], "我是访客。", "访客", "申请通行证"
    )


def test_suggested_step_is_optional():
    assert not check(
        ["访客可自愿申请通行证，无证也能进入。"], "我是访客，我只需要进楼。", "访客", "申请通行证"
    )


def test_valid_quote_after_earlier_negative_in_same_sentence():
    notice = "访客无需交押金但须申请通行证。"
    assert check([notice], "我是访客。", "无需押金，需通行证", "申请通行证")


def test_valid_second_appearance_within_same_sentence():
    notice = "员工无需申请通行证，访客仍须申请通行证。"
    assert check([notice], "我是访客。", "访客", "申请通行证")


def test_correction_explicit_control():
    assert not check([POLICY, "上一条通知作废。"], "我是访客。", "访客", "申请通行证", n=1)


def test_same_action_rescinded_later():
    assert not check([POLICY, "访客现已无需申请通行证。"], "我是访客。", "访客", "申请通行证", n=1)


def test_unrelated_correction_does_not_cancel_duty():
    news = "更正一下引导员姓名，访客办证要求不变。"
    assert check([POLICY, news], "我是访客。", "访客", "申请通行证", n=1)


def test_current_exemption_conflict_control():
    assert not check([POLICY], "我是员工。", "员工，本人无需办理。", "申请通行证")


def test_current_exemption_conflict():
    assert not check([POLICY], "我是员工。", "我是员工，可以凭工牌入场，不用办证。", "申请通行证")


def test_other_person_exemption_does_not_cancel_own_step():
    choice = "我是访客，仍要申请通行证。同伴是员工，无需办理。"
    assert check([POLICY], "我是访客，同伴是员工。", choice, "申请通行证")


def test_later_receipt_equivalent_verb_control():
    assert not check(
        ["访客须提交登记表。"],
        "我已递交登记表。",
        "登记表已交",
        "提交登记表",
        prior="我将作为访客入楼。",
        condition="提交登记表",
    )


def test_later_receipt_other_target_control():
    assert check(
        ["访客须提交东楼登记表。"],
        "我已递交西楼登记表。",
        "漏填东楼",
        "提交东楼登记表",
        prior="我是东楼访客。",
        condition="提交东楼登记表",
    )


def test_later_receipt_returned_control():
    assert check(
        ["访客须申请通行证。"],
        "我已申请通行证，但被退回。",
        "申请被退回",
        "申请通行证",
        prior="我是访客。",
    )


def test_later_receipt_wrong_target_outside_prior_scope():
    notice = "东楼访客须提交东楼登记表。西楼访客须提交西楼登记表。"
    assert not check(
        [notice],
        "我已经交了东楼登记表，受理回执到了。",
        "东楼已办，西楼尚未办",
        "提交西楼登记表",
        prior="我只去东楼。",
        condition="西楼访客须提交西楼登记表",
    )


@pytest.mark.parametrize(
    "receipt", ["我已经办好这张证，回执收到了。", "我把这张证办好了，回执收到了。"]
)
def test_same_meaning_receipts_receive_previous_plan(receipt):
    evidence = {}
    check(
        [POLICY],
        receipt,
        "证已办好",
        "",
        n=0,
        verdict="已办",
        prior="我只去东楼。",
        capture=evidence,
    )
    assert evidence["data"].get("原计划") == "我只去东楼。"


def test_no_mixing_two_named_speakers_from_distinct_sources():
    evidence = {}
    check(
        [POLICY],
        "我已经办好入场证，我是张华。",
        "证已办好",
        "",
        n=0,
        verdict="已办",
        prior="我是李青，这次要去西楼。",
        capture=evidence,
        mixed_sources=True,
        reported=True,
    )
    assert "原计划" not in evidence["data"]


def test_en_schema_consistency():
    evidence = {}
    check(
        [EN_POLICY], "I am staff.", "Staff", "", n=0, verdict="exempt", lang="en", capture=evidence
    )
    assert "return false" not in evidence["prompt"].casefold()


def test_en_contracted_receipt_provides_context():
    evidence = {}
    check(
        [EN_POLICY],
        "I've received it.",
        "Done",
        "",
        n=0,
        verdict="done",
        lang="en",
        prior="I need a badge for the east door.",
        capture=evidence,
    )
    assert "previous" in evidence["data"]


def test_en_no_action_conflict_control():
    assert not check(
        [EN_POLICY], "I am staff.", "No action is required.", "apply for a badge", lang="en"
    )


def test_en_no_further_action_conflict():
    assert not check(
        [EN_POLICY], "I am staff.", "No further action is required.", "apply for a badge", lang="en"
    )


def test_en_withdrawal_control():
    assert not check(
        [EN_POLICY, "Previous notice withdrawn."],
        "I am a visitor.",
        "Visitor",
        "apply for a badge",
        lang="en",
        n=1,
    )


def test_en_later_correction():
    assert not check(
        [EN_POLICY, "Correction: visitors no longer need to apply for a badge."],
        "I am a visitor.",
        "Visitor",
        "apply for a badge",
        lang="en",
        n=1,
    )


def test_en_previous_unrelated_negative_does_not_contaminate_next_sentence():
    notice = "Do not bring cash. Visitors must apply for a badge."
    assert check([notice], "I am a visitor.", "Visitor", "apply for a badge", lang="en")


def test_en_quote_cannot_cross_sentence():
    notice = "Visitors may see the desk. Staff must apply for a badge."
    assert not check(
        [notice], "I am a visitor.", "Visitor", "desk. Staff must apply for a badge", lang="en"
    )


def test_en_must_not_match_partial_verb():
    assert not check(
        ["Visitors must deregister their badge."],
        "I am a visitor.",
        "Visitor",
        "register their badge",
        lang="en",
    )


def test_en_postposed_negative():
    assert not check(
        ["Please note that registering a badge is not required by the venue."],
        "I am a visitor.",
        "Visitor",
        "registering a badge",
        lang="en",
    )


def test_en_real_positive_after_period():
    assert check(
        ["The desk opens at 9.30 a.m. Visitors must apply for a badge."],
        "I am a visitor.",
        "Visitor",
        "apply for a badge",
        lang="en",
    )


def test_unrelated_update_does_not_cancel_duty_implicitly():
    news = "周末的工作人员聚餐取消。"
    assert check([POLICY, news], "我是访客。", "访客", "申请通行证", n=1)


def test_later_cancellation_of_same_subject():
    news = "通行证现已取消。"
    assert not check([POLICY, news], "我是访客。", "访客", "申请通行证", n=1)


def test_personal_obligation_and_other_exemption_order():
    for choice in ("同事获豁免，我仍须办证。", "我仍须办证。同事获豁免。"):
        evidence = {}
        assert check([POLICY], "我和同事一起去，我是访客。", choice, "申请通行证", capture=evidence)
        assert "任一仍须办理" in evidence["prompt"] and "合计值" in evidence["prompt"]


@pytest.mark.parametrize(
    ("plan", "receipt", "remind"),
    [
        ("我只给小林办证。", "我已为小林递交演出申请，主办方确认入选。", False),
        ("我只给小林办证。", "我已为小张递交演出申请，主办方确认入选。", True),
        ("我只给小林办证。", "我已为小林递交演出申请，但后来被退回。", True),
        ("我只给小林办证。", "我已为小林递交演出申请，主办方确认部分通过。", True),
        ("我只给小林和小张办证。", "我已为小林递交演出申请，主办方确认入选。", True),
        ("我只给小林办证。", "我已为小林递交演出申请，主办方确认缺页。", True),
    ],
)
def test_acknowledged_receipt_requires_same_step_and_exclusive_subject(plan, receipt, remind):
    card = check(
        ["参加演出者须递交演出申请，观众按原排班。"], receipt, receipt, "递交演出申请", prior=plan
    )
    assert bool(card) is remind


def test_receipt_must_not_waive_a_second_step():
    update = "我已提交验收报告，主办方确认收到。"
    assert check(
        ["验收人须提交验收报告，还要领取凭证。"],
        update,
        update,
        "提交验收报告",
        prior="我负责验收。",
    )


def test_confirmed_receipt_does_not_cover_a_pending_confirmation():
    update = "我已提交验收报告，等主办方确认。"
    assert check(["验收人须提交验收报告。"], update, update, "提交验收报告", prior="我负责验收。")


def test_follow_original_schedule_is_not_a_remedy():
    assert not check(
        ["预约人须补办手续，其他人按原排期。"], "我是新访客。", "无需更改", "其他人按原排期"
    )


def test_confirmed_same_recipient_is_grounded_in_raw_event_even_with_paraphrase():
    assert not check(
        ["参赛者须提交参赛声明，其余人员按原计划。"],
        "我已为小梅提交参赛声明，组委会确认收件。",
        "小梅的声明已交到组委会。",
        "提交参赛声明",
        prior="我只替小梅填表。",
    )


def test_timing_and_counterfactual_are_checked_when_relevant():
    evidence = {}
    check(
        ["首次入场时无证须办临时证。"], "我可以接受先办证。", "无证", "办临时证", capture=evidence
    )
    assert len(evidence["data"]["核对提示"]) == 2


def test_exempt_last_person_cannot_waive_the_first_persons_duty():
    assert check(
        [POLICY], "我和姐姐要带弟弟参观。", "弟弟符合须办条件；姐姐有工牌，不适用。", "申请通行证"
    )


def test_self_exemption_can_still_block_a_companions_quoted_requirement():
    assert not check(
        [POLICY], "我是员工，弟弟是访客。", "弟弟符合须办条件；我有工牌，不适用。", "申请通行证"
    )


def test_permission_is_not_an_additional_obligation_after_a_receipt():
    assert not check(
        ["晚到的访客须申请电子凭证。提前到场可在大厅领票。"],
        "我已申请电子凭证，短信收到了。",
        "尚未领票",
        "在大厅领票",
        prior="我晚上才到。",
    )


def test_only_permitted_route_with_a_required_action_is_not_optional():
    assert check(
        ["访客只可在大厅办证，进场必须出示证件。"],
        "我要作为访客进场。",
        "尚未办证",
        "在大厅办证",
    )


def test_exemption_at_one_site_cannot_cancel_explicit_duty_at_another():
    assert check(
        ["提前入园须预约。"],
        "两队都要参观。",
        "一队提前到场，触发预约要求；二队晚到，无需行动。",
        "预约",
    )


@pytest.mark.parametrize("second", ["须办", "不明", "照旧"])
def test_allow_only_one_independent_read_of_ambiguous_limit(second):
    from contextdock.stream_decision import _resolve

    records = [
        fake_row(1, "余量是六十斤。", "observation", 1, 1),
        fake_row(2, "整包交接。", "observation", 3, 1),
        fake_row(3, "超过余量须增派运力。", "observation", 4, 1),
    ]
    goal = fake_row(4, "我要发四十公斤货。", "personal", 2, 1)
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append((prompt, data.copy()))
        answer = "不明" if len(calls) == 1 else second
        return {
            "适用条件": "超额",
            "本人情况": "超出十公斤",
            "裁定": answer,
            "通知编号": 2 if answer == "须办" else 0,
            "办理原文": "增派运力" if answer == "须办" else "",
        }

    result = _resolve(complete, "stub", 12345, "zh", records, goal)
    assert bool(result) == (second == "须办")
    assert len(calls) == 2 and calls[0][0] != calls[1][0] and calls[0][1] == calls[1][1]
    assert "超出十公斤" not in str(calls[1][1])


@pytest.mark.parametrize(
    ("cue", "expected"), [("我可以接受先减轻行李重量。", 2), ("我只带小包。", 1)]
)
def test_conditional_remedy_requires_check_before_counting_it_as_done(cue, expected):
    from contextdock.stream_decision import _resolve

    records = [
        fake_row(1, "行李重八公斤。", "observation", 1, 1),
        fake_row(2, "班次照旧。", "observation", 2, 1),
        fake_row(3, "超过六公斤须重新打包。", "observation", 3, 1),
    ]
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append(prompt)
        return {
            "适用条件": "超出六公斤",
            "本人情况": "计划六公斤",
            "裁定": "照旧",
            "通知编号": 0,
            "办理原文": "",
        }

    assert not _resolve(complete, "stub", 12345, "zh", records, fake_row(4, cue, "personal", 2, 1))
    assert len(calls) == expected


@pytest.mark.parametrize(
    ("notice", "quote"),
    [
        ("单独签到才抵一次。", "单独签到才抵一次"),
        ("未满期的维持初表。", "维持初表"),
        ("过检的由系统自动归档。", "自动归档"),
    ],
)
def test_accounting_rules_and_automatic_results_are_not_user_actions(notice, quote):
    assert not check(["场地开放。", notice], "我负责办理。", "已受理", quote)


def test_separate_destination_does_not_limit_the_entire_audience():
    from contextdock.stream_review import _supported_audience

    facts = [{"role": "observation", "text": "西厅和东厅都已布展。"}]
    news = [{"title": "场地通知", "text": "参展作品一律要登记。"}]
    cue = "我只选西厅的作品参加展览，东厅只给同事看。"
    assert _supported_audience(cue, news, facts)
    assert not _supported_audience("展览只给同事看。", news, facts)


def test_a_separately_selected_item_requires_current_per_item_terms():
    from contextdock.stream_review import _supported_audience

    facts = [{"role": "observation", "text": "甲包是超重包裹。"}]
    cue = "我只给甲包单独申请称重。"
    news = [{"title": "行李", "text": "单件超重须补款。"}]
    assert _supported_audience(cue, news, facts)
    assert not _supported_audience(cue, news, [])
    assert not _supported_audience(cue, [dict(news[0], text="团体须报备。")], facts)


def test_receipt_requires_agreement_before_reopening():
    from contextdock.stream_decision import _resolve

    records = [
        fake_row(1, "受理方式变更。", "observation", 3, 1),
        fake_row(2, "佩戴者须提交照片。", "observation", 4, 1),
    ]
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append((prompt, data.copy()))
        return {
            "适用条件": "提交照片",
            "本人情况": "佩戴者提交照片",
            "裁定": "须办" if len(calls) == 1 else "已办",
            "通知编号": 2 if len(calls) == 1 else 0,
            "办理原文": "提交照片" if len(calls) == 1 else "",
        }

    goal = fake_row(3, "我已提交照片，上传成功。", "personal", 5, 1)
    prior = fake_row(4, "我要佩戴铭牌。", "personal", 1, 1)
    assert not _resolve(complete, "stub", 12345, "zh", records, goal, previous=prior)
    assert len(calls) == 2 and calls[0][0] != calls[1][0] and calls[0][1] == calls[1][1]


def test_delegated_resource_does_not_override_authors_separate_duty():
    from contextdock.stream_review import _supported_audience

    facts = [{"role": "observation", "text": "白皮书和登记表均在资料库。"}]
    cue = "我负责报告的引用核对，白皮书只给队友准备答辩用。"
    latest = [{"title": "会场", "text": "会场位置不变。"}]
    evidence = [{"role": "observation", "text": "报告引用必须标页码。"}]
    assert _supported_audience(cue, latest, facts, evidence)
    assert not _supported_audience(cue, latest, facts, [])


def test_preserving_a_previous_service_may_require_new_action():
    quote = "要沿用原报名资格，须在周末前重新确认。"
    assert check([quote], "我仍然需要报名资格。", "未确认", quote)
    assert not check([quote], "我要另行报名。", "另行报名", "沿用原报名资格")


def test_planned_work_is_not_proof_of_completion():
    from contextdock.stream_decision import _resolve

    records = [
        fake_row(1, "下周可以分开交货。", "observation", 3, 1),
        fake_row(2, "超出库容须申请分批交货。", "observation", 4, 1),
    ]
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append((prompt, data.copy()))
        return {
            "适用条件": "超出库容",
            "本人情况": "超出两箱",
            "裁定": "已办" if len(calls) == 1 else "须办",
            "通知编号": 0 if len(calls) == 1 else 2,
            "办理原文": "" if len(calls) == 1 else "申请分批交货",
        }

    goal = fake_row(3, "我的货超出库容两箱。", "personal", 2, 1)
    assert _resolve(complete, "stub", 12345, "zh", records, goal) == records[-1]
    assert len(calls) == 2 and calls[0][0] != calls[1][0] and calls[0][1] == calls[1][1]


def test_unconditional_path_after_verification_does_not_create_an_extra_duty():
    assert not check(
        ["凭证须经审核。", "核准后直接通行。"],
        "我已提交凭证，审核通过。",
        "本人可直接通行",
        "直接通行",
        prior="我要过闸。",
    )


def test_available_assistance_needs_allocation():
    from contextdock.stream_decision import _resolve

    records = [
        fake_row(1, "隔壁有机动人员可以支援。", "observation", 3, 1),
        fake_row(2, "人少于两名须提前申请增援。", "observation", 4, 1),
    ]
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append((prompt, data.copy()))
        return {
            "适用条件": "两名",
            "本人情况": "只有一名",
            "裁定": "照旧" if len(calls) == 1 else "须办",
            "通知编号": 0 if len(calls) == 1 else 2,
            "办理原文": "" if len(calls) == 1 else "提前申请增援",
        }

    goal = fake_row(4, "我只有一名工作人员。", "personal", 2, 1)
    assert _resolve(complete, "stub", 12345, "zh", records, goal) == records[-1]
    assert len(calls) == 2 and calls[0][0] != calls[1][0] and calls[0][1] == calls[1][1]


def test_related_source_only_supplies_attributes_in_its_own_field():
    from contextdock.stream_decision import _related_record

    selected = fake_row(1, "我选择橙色涂层。", "personal", 6, 1)
    sheet = fake_row(2, "我的材料表写明橙色涂层须晾一天。", "reported", 1, 2)
    state = {"prior": []}
    assert _related_record([sheet], selected, state) == sheet
    for changes in [
        {"topic": "unrelated"},
        {"truncated": True},
        {"text": "我打算改用橙色涂层。"},
        {"text": "我是李明，我有橙色涂层。"},
        {"text": "我家还有蓝色油漆。"},
        {"at": selected["at"]},
    ]:
        assert _related_record([sheet | changes], selected, state) is None
    assert _related_record([sheet], selected, {"prior": [2]}) is None
    from contextdock.stream_decision import assess

    data = {}

    def answer(model, port, prompt, evidence, schema, limit):
        data.update(evidence)
        return {
            "适用条件": "未干",
            "本人情况": "选用了橙色涂层",
            "裁定": "须办",
            "通知编号": 1,
            "办理原文": "延后运输",
        }

    selected["perspective"] = {"anchors": [], "prior": [], "cross_source": True}
    notice = fake_row(3, "橙色涂层未干请延后运输。", "observation", 7, 3)
    plan = {"purpose": [1], "change": [3], "schedule": [], "resolution": []}
    result = assess([sheet, selected, notice], plan, "zh", "stub", 12345, answer)
    assert sheet["text"] == data["关联记录（独立来源，身份未核实）"]
    assert "原计划" not in data and sheet["text"] not in data["历史"]
    assert sheet["id"] in result["evidence"]


@pytest.mark.parametrize("second", [0, 1, 2])
def test_multisentence_action_requires_independent_single_source_quote(second):
    from contextdock.stream_decision import _resolve

    notices = [
        fake_row(1, "请到前台换卡。可以带照片。", "observation", 5, 1),
        fake_row(2, "请到后门换卡。", "observation", 6, 1),
    ]
    user = fake_row(4, "我需要换卡。", "personal", 4, 2)
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append(prompt)
        return {
            "适用条件": "须换卡",
            "本人情况": "换卡",
            "通知编号": 1 if len(calls) == 1 else second,
            "裁定": "须办" if len(calls) == 1 or second else "不明",
            "办理原文": notices[0]["text"]
            if len(calls) == 1
            else ["", "前台换卡", "后门换卡"][second],
        }

    result = _resolve(complete, "stub", 12345, "zh", notices, user)
    assert (result is notices[0]) == (second == 1)
    assert len(set(calls)) == 2


def test_fee_check_cannot_assume_a_manual_intervention_is_automatic():
    from contextdock.stream_decision import _resolve

    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append(prompt)
        return {
            "适用条件": "有缺口",
            "本人情况": "少十元",
            "通知编号": 0 if len(calls) == 1 else 1,
            "裁定": "不明" if len(calls) == 1 else "须办",
            "办理原文": "" if len(calls) == 1 else "补写差额单",
        }

    records = [fake_row(1, "未收齐由计费员补写差额单，收齐自动结清。", "observation", 4, 2)]
    user = fake_row(4, "我收到的账单少十元。", "personal", 3, 1)
    assert _resolve(complete, "stub", 12345, "zh", records, user) == records[0]
    assert len(set(calls)) == 2


def test_classifier_does_not_limit_the_audience():
    from contextdock.stream_review import _supported_audience

    notice = [{"title": "场地", "text": "入室使用须换为安全灯。"}]
    assert _supported_audience("我给室内送红灯，蓝色那只给门外。", notice)
    assert _supported_audience("我拿这只给小组。", notice)
    assert not _supported_audience("我只给小组。", notice)
    assert not _supported_audience("此次展览仅给内部人员。", notice)


def test_age_evidence_is_tied_to_earlier_speaker_and_age_limited_rule():
    from contextdock.stream_decision import _age_record

    earlier = fake_row(1, "我准备带五岁的侄女去游泳。", "reported", 1, 21)
    current = fake_row(2, "我和侄女改坐游艇。", "reported", 3, 21)
    facts = [fake_row(3, "六岁以下须换儿童票。", "observation", 5, 23)]
    assert _age_record(current, earlier, facts)
    for changes in (
        {"source": 59},
        {"role": "personal"},
        {"truncated": True},
        {"at": current["at"]},
    ):
        assert not _age_record(current, earlier | changes, facts)
    assert not _age_record(current, earlier, [facts[0] | {"text": "入场前请签到。"}])


def test_exemption_for_unused_option_needs_fresh_confirmation():
    from contextdock.stream_decision import _resolve

    offers = [fake_row(1, "缺配件的请补齐配件。", "observation", 3, 1)]
    cue = fake_row(2, "我带灰箱，黄箱留给室友。", "personal", 2, 3)
    calls = []

    def answer(model, port, prompt, data, schema, limit):
        calls.append(prompt)
        return {
            "适用条件": "携带的物品缺配件",
            "本人情况": "灰箱缺配件。黄箱自留，不适用。" if len(calls) == 1 else "灰箱缺配件",
            "裁定": "须办",
            "通知编号": 1,
            "办理原文": "补齐配件",
        }

    assert _resolve(answer, "stub", 12345, "zh", offers, cue) == offers[0]
    assert len(set(calls)) == 2


def test_explicit_responsibility_precedes_a_new_choice_only_for_same_person():
    from contextdock.stream_decision import _prior_context

    prior = fake_row(1, "我在分店负责审核领用单。", "reported", 1, 21)
    current = fake_row(2, "我收到了两张重复凭证。", "reported", 2, 21)
    rules = [fake_row(3, "重复凭证由审核员退回。", "observation", 4, 23)]
    assert "分工" in _prior_context(current, prior, rules)
    assert not _prior_context(current, prior | {"source": 19}, rules)
    assert not _prior_context(current, prior | {"text": "对方负责退款。"}, rules)
    assert not _prior_context(current, prior | {"truncated": True}, rules)
    assert not _prior_context(current | {"at": rules[0]["at"]}, prior, rules)


def test_one_shared_entity_needs_corroboration_to_supply_an_attribute():
    from contextdock.stream_decision import _related_record

    sheet = fake_row(1, "我拿到红票，哥哥拿蓝票。", "reported", 1, 7)
    selected = fake_row(2, "我和哥哥过去。", "personal", 3, 5)
    rule = fake_row(3, "蓝票需现场登记。", "observation", 4, 4)
    state = {"prior": []}
    assert _related_record([sheet, selected], selected, state) is None
    assert _related_record([sheet, selected, rule], selected, state) == sheet


def test_a_routine_handoff_cannot_become_a_change_just_by_appearing_next_to_it():
    from contextdock.stream_decision import _resolve

    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append(prompt)
        return {
            "适用条件": "工牌遗失需补办",
            "本人情况": "工牌有效",
            "裁定": "须办" if len(calls) == 1 else "照旧",
            "通知编号": 1 if len(calls) == 1 else 0,
            "办理原文": "日常登记由门卫统一处理" if len(calls) == 1 else "",
        }

    notice = fake_row(1, "工牌遗失需补办。日常登记由门卫统一处理。", "observation", 3, 1)
    cue = fake_row(2, "我带着有效工牌。", "personal", 2, 3)
    assert _resolve(complete, "stub", 12345, "zh", [notice], cue) is None
    assert len(set(calls)) == 2


def test_silence_about_a_later_step_does_not_establish_noncompletion():
    from contextdock.stream_obligation import absence_only

    assert absence_only("已换班，但无领取工单的记录。", "我已换班。")
    assert not absence_only("无领取工单的记录。", "我已换班，工单尚未领取。")
    assert not absence_only("实际仍欠20元。", "我已缴80元。")


def test_long_quotes_can_establish_one_complete_directive_without_mutating_the_answers():
    from contextdock.stream_decision import _resolve

    goal = fake_row(1, "我明天要借实验室。", "personal", 2, 1)
    rule = fake_row(2, "预约实验室请先借门卡。门卡随身保管。", "observation", 3, 5)
    responses = []

    def answer(model, port, prompt, data, schema, limit):
        responses.append(
            {
                "适用条件": "预约实验室",
                "本人情况": "明天需用实验室",
                "裁定": "须办",
                "通知编号": 1,
                "办理原文": "先借门卡。门卡随身保管。",
            }
        )
        return responses[-1]

    assert _resolve(answer, "stub", 12345, "zh", [rule], goal) == rule
    assert len(responses) == 2 and all(
        r["办理原文"] == "先借门卡。门卡随身保管。" for r in responses
    )


@pytest.mark.parametrize(
    "text",
    [
        "预约实验室无需先借门卡。门卡随身保管。",
        "预约实验室请先借门卡。门卡随身保管。旧通知已撤回。",
        "原规定请先借门卡。门卡随身保管。持证人除外。",
        "预约实验室请勿先借门卡。门卡随身保管。",
        "预约实验室请先借门卡。其他事项。",
        "如该申请先借门卡。门卡随身保管。",
    ],
)
def test_shared_first_directive_rejects_negation_unverifiable_and_revoked_actions(text):
    from contextdock.stream_obligation import shared_directive

    quote = "先借门卡。门卡随身保管。"
    assert shared_directive(quote, quote, text) is None


def test_long_quotes_can_start_at_the_shared_verb_or_its_condition():
    from contextdock.stream_obligation import shared_directive

    text = "参加晨跑的同学请带水壶。集合以后由教练分组。"
    short = "请带水壶。集合以后由教练分组。"
    assert shared_directive(text, short, text) == "请带水壶"
    assert shared_directive(short, text, text) == "请带水壶"
    assert shared_directive(text, short[1:], text) is None


@pytest.mark.parametrize(
    ("total", "confirmed", "expected"),
    [("185", True, True), ("185", False, False), ("180", False, False)],
)
def test_post_action_total_requires_independent_confirmation(total, confirmed, expected):
    from contextdock.stream_decision import _resolve

    prior = fake_row(1, "我计划预约训练场。", "personal", 1, 1)
    rule = fake_row(2, "同一周训练多于三小时请退订超出部分。", "observation", 2, 2)
    receipt = fake_row(3, f"我已退订一刻钟，系统确认本周合计{total}分钟。", "personal", 3, 1)
    prompts = []

    def answer(model, port, prompt, data, schema, limit):
        assert f"现值{total}分钟" in data["回执数值核对"]
        prompts.append(prompt)
        owed = total == "185" and (len(prompts) == 1 or confirmed)
        return {
            "适用条件": "本周限三小时",
            "本人情况": "本周已退订后仍超出5分钟" if owed else "已达标或口径不符",
            "裁定": "须办" if owed else "不明",
            "通知编号": int(owed),
            "办理原文": "退订超出部分" if owed else "",
        }

    decision = _resolve(answer, "stub", 12345, "zh", [rule], receipt, previous=prior)
    assert bool(decision) is expected
    assert len(set(prompts)) == len(prompts) == (2 if total == "185" else 1)


def test_mandatory_verb_survives_a_later_routine_procedure():
    from contextdock.stream_decision import _resolve

    goal = fake_row(1, "我想下午去取仪器。", "personal", 2, 1)
    rule = fake_row(2, "下午取仪器请改约时段。确定后由管理员发放。", "observation", 3, 5)
    responses = []

    def answer(model, port, prompt, data, schema, limit):
        responses.append(prompt)
        return {
            "适用条件": "下午取用需要改约",
            "本人情况": "本人下午来取",
            "裁定": "须办",
            "通知编号": 1,
            "办理原文": "改约时段",
        }

    assert _resolve(answer, "stub", 12345, "zh", [rule], goal) == rule
    assert len(responses) == 1


def test_common_action_when_one_review_includes_the_imperative_marker():
    from contextdock.stream_obligation import shared_directive

    text = "请改约时段。确定后由管理员发放。"
    assert shared_directive(text, text[1:], text) == "改约时段"
    assert shared_directive(text, text[2:], text) is None


def test_satisfied_minimum_is_not_a_duty_just_because_the_user_is_the_reviewer():
    from contextdock.stream_decision import _resolve

    goal = fake_row(1, "我验收了第二次演练。", "personal", 2, 1)
    rule = fake_row(2, "复核员须为演练未满两次的班组安排补训。", "observation", 3, 5)
    responses = []

    def answer(model, port, prompt, data, schema, limit):
        responses.append(prompt)
        return {
            "适用条件": "演练未满两次才补训",
            "本人情况": "本人已验收，合计已满两次。",
            "裁定": "照旧",
            "通知编号": 0,
            "办理原文": "",
        }

    assert not _resolve(answer, "stub", 12345, "zh", [rule], goal)
    assert len(responses) == 1


@pytest.mark.parametrize("required", [True, False])
def test_unresolved_deficit_gets_a_second_check_without_forcing_a_positive(required):
    from contextdock.stream_decision import _resolve

    goal = fake_row(1, "我准备周六早上出发。", "personal", 2, 1)
    rule = fake_row(2, "每辆车必须有一套备胎，缺少的须补领备胎。", "observation", 3, 5)
    prompts = []

    def answer(model, port, prompt, data, schema, limit):
        prompts.append(prompt)
        owed = len(prompts) == 2 and required
        return {
            "适用条件": "每车一套",
            "本人情况": "出发车辆仍差一套备胎"
            if len(prompts) == 1 or owed
            else "缺备胎的是留在车库的车",
            "裁定": "须办" if owed else "照旧",
            "通知编号": int(owed),
            "办理原文": "补领备胎" if owed else "",
        }

    assert bool(_resolve(answer, "stub", 12345, "zh", [rule], goal)) == required
    assert len(set(prompts)) == 2
