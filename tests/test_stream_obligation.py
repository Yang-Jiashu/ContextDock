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
