"""Conservative abstention against concrete counterexamples in the same window."""

import pytest

from contextdock.stream_constraints import unchanged_option

LISTING = "参展人可选现场展示，也可以提交设计图纸。"
CHANGE = "现场展示已取消。原选现场展示者须周五前补交设计图纸。此前提交过图纸的人沿用原文件。"
GOAL = "user · 我报名时就把整套设计传上去了，已经核对过。"


def batch(cue=GOAL, listing=LISTING, news=CHANGE):
    return [
        {"id": n, "text": text, "at": n, "topic": "summer expo", "title": "example", "role": role}
        for n, (role, text) in enumerate(
            [("reported", cue), ("observation", listing), ("observation", news)], 1
        )
    ]


def check(cue=GOAL, listing=LISTING, news=CHANGE):
    return unchanged_option(batch(cue, listing, news), cue, [1, 3])


def test_prior_listing_links_a_shortened_object_in_the_completion_and_exception():
    assert check()
    assert check("我已经上传了设计图纸。")
    assert not check(listing="参展人可选现场展示，也可以提交其他资料。")
    assert not check(news=CHANGE.replace("设计图纸", "施工图纸"))
    assert not check(news=CHANGE.replace("图纸的人", "照片的人"))


@pytest.mark.parametrize(
    "cue",
    [
        "我这次选择了现场展示。",
        "我打算提交设计图纸。",
        "我还没有提交设计图纸。",
        "我已提交了照片。明天再交图纸。",
        "我看到别人已提交图纸。",
        "我已上传设计图纸，系统提示失败。",
        "我已上传了设计图纸。现场展示也报名了。",
        "我已支付设计图纸。",
    ],
)
def test_incomplete_or_ambiguous_user_statements_are_not_exempt(cue):
    assert not check(cue)


@pytest.mark.parametrize(
    "extra",
    [
        "全员须领取胸牌。",
        "所有人请在周五前到场。",
        "另需缴纳报名费。",
        "如果审核通过。",
    ],
)
def test_another_condition_or_action_keeps_the_review(extra):
    assert not check(news=CHANGE + extra)


def test_citations_and_timestamps_cannot_be_borrowed_from_other_tasks():
    data = batch()
    assert not unchanged_option(data, GOAL, [1, 2])
    assert not unchanged_option(data, GOAL, [2, 3])
    assert not unchanged_option(data, "我已上传设计图纸。", [1, 2, 3])
    for override in ({"topic": "winter expo"}, {"at": 3}, {"role": "scheduled"}):
        changed = [data[0], data[1] | override, data[2]]
        assert not unchanged_option(changed, GOAL, [1, 3])
    assert not unchanged_option(data + [data[2] | {"id": 4, "role": "scheduled"}], GOAL, [1, 3, 4])


def test_english_submission_needs_a_completed_action_and_matching_object():
    listing = "Exhibitors may choose installation or posters."
    news = (
        "Installation cancelled. Installation teams must provide posters. "
        "Previously submitted posters remain valid."
    )
    cue = "I have already uploaded my poster."
    assert check(cue, listing, news)
    assert not check("I intend to upload my poster.", listing, news)
    assert not check("I submitted my poster. I also need installation.", listing, news)
    assert not check("My colleague submitted a poster.", listing, news)
    assert not check("I submitted my essay.", listing, news)
    assert not check(cue, listing, news.replace("submitted posters", "submitted signed posters"))
    assert not check(cue, listing, news + " Everyone must check in.")


def test_no_silent_rejection_for_a_distinct_or_conditional_requirement():
    cue = "My booking is for ceramics."
    listing = "Ceramics or collage."
    news = "Collage postponed. Ceramics as scheduled."
    assert check(cue, listing, news)
    assert not check(cue, listing, news.replace("Collage", "Ballet"))
    assert not check(cue, listing, news + " Ceramics students must collect their materials.")
    assert not check(cue, listing, news.replace("scheduled", "scheduled for members only"))
    assert not check("My booking is for collage and ceramics.", listing, news)


def test_an_existing_payment_is_distinct_from_filing_a_document():
    listing = "The options are sponsorship or a deposit."
    news = (
        "Sponsorship unavailable. Applicants without sponsorship must pay a deposit. "
        "Previously paid deposits remain valid."
    )
    assert check("I paid my deposit.", listing, news)
    assert not check("I submitted my deposit.", listing, news)
    assert not check("I paid my deposit.", listing, news.replace("pay a", "file proof of a"))
    assert not check("I paid my deposit.", listing, news + " The permit deadline has changed.")
    assert not check("I paid my deposit.", listing, news[:-1] + " until Friday.")


def test_shared_suffix_does_not_establish_that_an_unrelated_file_was_submitted():
    assert not check("我已经提交了商标设计。")
    assert not check("我已上传了旧版图纸。")
