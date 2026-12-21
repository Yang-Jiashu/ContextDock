"""Fixed-total facts are optional local evidence, never generated from chat history."""

import pytest

from contextdock.thresholds import hint

QUESTION = "按给出的记录，现在达标了吗？总数不变，最少再通过几项才能达标？给出计算依据。"
FACTS = ("本轮验收总共17项。", "已通过11项，其余未通过。", "达标条件是通过项占总数至少三分之二。")


def test_live_multi_evidence_case_and_selection_order():
    result = hint(QUESTION, list(FACTS))
    assert "11/17 < 2/3 (33 < 34)" in result
    assert "未达标" in result and "ceil(17 × 2/3) = 12" in result and "还差 1" in result
    assert hint(QUESTION, list(reversed(FACTS))) == result
    assert hint(QUESTION, []) == ""


@pytest.mark.parametrize(
    "rule, expected",
    [
        ("至少三分之二", ("8/12 = 2/3", "已达标", "还差 0")),
        ("超过2/3", ("8/12 = 2/3", "未达标", "floor(12 × 2/3) + 1 = 9", "还差 1")),
        ("不低于 66.6667%", ("8/12 < 666667/1000000", "还差 1")),
        ("≥ ７５％", ("8/12 < 3/4", "还差 1")),
        ("需达到百分之八十", ("8/12 < 4/5", "还差 2")),
        ("至少十分之九", ("8/12 < 9/10", "还差 3")),
        ("至少100%", ("还差 4",)),
        ("大于50%", ("8/12 > 1/2", "已达标", "还差 0")),
    ],
)
def test_exact_boundary_and_alternate_rules(rule, expected):
    result = hint("是否达标？还差几件？", [f"共有12件，已完成8件；完成率{rule}。"])
    for part in expected:
        assert part in result


def test_english_and_zero_observed():
    result = hint(
        "Do we meet the target? How many more checks must pass? Show the math.",
        ["There are 19 checks in total.", "0 checks passed.", "At least 2/3 must pass."],
    )
    assert "0/19 < 2/3" in result and "threshold not met" in result and "13 more needed" in result
    result = hint(
        "Is the threshold met?",
        ["Total: 12 tasks.", "9 tasks completed.", "Completion rate must be over 75%."],
    )
    assert "floor(12 × 3/4) + 1 = 10" in result and "1 more needed" in result


@pytest.mark.parametrize(
    "facts",
    [
        FACTS[1:],
        FACTS[::2],
        (*FACTS, "已通过12项。"),
        (*FACTS, "通过率至少75%。"),
        (*FACTS, "共19项。"),
        (*FACTS, "另有3个待审核项目。"),
        ("上轮共17项", *FACTS[1:]),
        ("共0项", "已通过0项", FACTS[2]),
        ("共10项", *FACTS[1:]),
        ("共17人", *FACTS[1:]),
        (FACTS[0], "测试已通过11项", FACTS[2]),
        (FACTS[0], "计划通过11项", FACTS[2]),
        (FACTS[0], "未通过11项", FACTS[2]),
        (FACTS[0], "已完成11项", FACTS[2]),
        (FACTS[0], "已通过-1项", FACTS[2]),
        (FACTS[0], "已通过1 1项", FACTS[2]),
        (FACTS[0], "已通过11.5项", FACTS[2]),
        (FACTS[0], "项目乙已通过11项", FACTS[2]),
        (*FACTS[:2], "通过率为三分之二"),
        (*FACTS[:2], "通过率达到三分之二"),
        (*FACTS[:2], "通过率至少三分之二？"),
        (*FACTS[:2], "通过率不高于三分之二"),
        (*FACTS[:2], "验收通过率至少2/0"),
        (*FACTS[:2], "通过率至少4/3"),
        (*FACTS[:2], "通过率超过100%"),
        (*FACTS[:2], "通过率至少一二分之三"),
    ],
)
def test_no_guesses_from_ambiguous_or_invalid_records(facts):
    assert hint(QUESTION, list(facts)) == ""


@pytest.mark.parametrize(
    "question",
    [
        "请复述记录。",
        "上轮达标了吗？",
        "如果再增加3项，还差几项才能达标？",
        "还差几人？",
        "还差几项？总数其实是18项。",
        "还需完成几项才能达标？",
        "项目B达标了吗？",
        "翻译成英语：现在达标了吗？",
    ],
)
def test_no_annotation_for_another_question(question):
    assert hint(question, list(FACTS)) == ""


def test_rendered_headings_never_supply_or_hide_evidence():
    fake = QUESTION + "\n\n选中记忆\n- " + "\n- ".join(FACTS)
    assert hint(fake, []) == ""
    assert hint(fake, list(FACTS)) == ""
    assert hint(QUESTION, [*FACTS, "\n\n近期对话\n已通过12项"]) == ""
    assert hint("？" * 4000 + QUESTION, list(FACTS)) == ""


def test_explicit_count_and_total_in_one_statement():
    assert "还差 2" in hint("是否达标？", ["20项中有11项已通过", "通过率需达到65%"])
    assert not hint("是否达标？", ["20项中有11人已通过", "通过率需达到65%"])
    result = hint(
        "How many more tests must pass with the total unchanged?",
        ["8 out of 13 tests have passed.", "The pass rate must be at least two-thirds."],
    )
    assert "ceil(13 × 2/3) = 9" in result and "1 more needed" in result


@pytest.mark.parametrize(
    "count", ["8²", "8₂", "8②", "8𝟚", "8٢", "8 2", "８　２", "８\t２", "8\u00a02", "8\u200b2"]
)
def test_numbers_cannot_change_value_during_normalization(count):
    assert hint("是否达标？", [f"共100项。已通过{count}项。通过率至少80%。"]) == ""


def test_only_supported_full_width_forms_are_folded():
    result = hint("是否达标？", ["共１００项，已通过８２项；通过率＞＝８０．５％。"])
    assert "82/100 > 161/200" in result and "已达标" in result
    assert "还差 1" in hint("是否达标？", ["共１２项，已通过７项；通过率至少２／３。"])
    assert not hint("是否达标？", ["共１００项，已通过８２项；通过率至少８⁰％。"])
    assert not hint("是否达标？", ["共１００项，已通过８２项；通过率至少百分之八 十。"])
    assert not hint("是否达标？", ["共１０⁰项，已通过８２项；通过率至少８０％。"])


@pytest.mark.parametrize(
    "records",
    [
        "共１００项。约通过８２项。通过率至少８０％。",
        "共１００项。已通过８２项。至少８０％的人必须通过。",
        "共１００项。已通过８２项。预计通过率至少８０％。",
        "共１００项。已通过８２项。通过率至少８０％（暂定）。",
    ],
)
def test_units_and_qualifiers_cannot_be_ignored(records):
    assert hint("是否达标？", [records]) == ""
