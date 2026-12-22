from contextdock.stream_restoration import restored

GOAL = "我报名了北区的体操课。"
LISTING = "北区、南区的课程原定周末。"
NOTICE = (
    "北区原时段已全部恢复，按原单上门。南区的周日订单暂时挂起，不自动分配新时段。"
    "南区住户请在周四晚前用原订单号重新选日期。"
)


def window(cue=GOAL, listing=LISTING, notice=NOTICE):
    return [
        {"id": i, "at": i, "role": role, "topic": "example", "text": text}
        for i, (text, role) in enumerate(
            [(cue, "personal"), (listing, "observation"), (notice, "observation")], 1
        )
    ]


def check(cue=GOAL, listing=LISTING, notice=NOTICE):
    return restored(window(cue, listing, notice), cue, [1, 3])


def test_restored_for_only_one_group():
    assert check()
    assert not check("我报名了南区的体操课。")
    assert not check("我报名了东区的体操课。")
    assert not check("我报名了北区和南区的体操课。")
    assert not check("我没有报名北区的体操课。")
    assert not check(listing="其他班课程原定周末。")
    assert not check(notice=NOTICE.replace("已全部恢复", "可能恢复"))
    assert not check(notice=NOTICE + "所有人须到场核验。")
    assert not check(notice=NOTICE.replace("按原单", "须按原单"))
    assert not check(notice=NOTICE.replace("请在", "挂起，所有人请在"))
    assert not check(notice=NOTICE.replace("南区住户请在", "周日请在"))
    assert not check(notice=NOTICE.replace("南区住户", "东区住户"))


def test_restoration_needs_citations_and_a_distinct_baseline():
    data = window()
    assert not restored(data, GOAL, [1, 2])
    assert not restored(data, GOAL, [2, 3])
    assert not restored([data[0], data[2]], GOAL, [1, 3])
    for override in ({"at": 3}, {"topic": "other"}, {"role": "scheduled"}):
        assert not restored([data[0], data[1] | override, data[2]], GOAL, [1, 3])


def test_latest_explicit_correction_can_override_a_previous_choice():
    assert check("我原来报南区，现在改成北区。", "新安排见下文。")
    assert not check("我原来报北区，现在改成南区。", "新安排见下文。")
    cue = "我换到北区了。"
    data = window(cue, "其他通知。")
    original = data[0] | {"id": 0, "at": 0, "text": "我当时报了南区。"}
    assert restored([original] + data, cue, [0, 1, 3])
    assert not restored(data, cue, [1, 3])


def test_english_with_deadline_and_mixed_plans():
    cue = "My subscription is for Alpine."
    listing = "Alpine or Seaside."
    notice = "Alpine service has been restored. Seaside members must rebook by Friday."
    assert check(cue, listing, notice)
    assert not check("My plan is for Alpine and Seaside.", listing, notice)
    assert not check("I use Seaside.", listing, notice)
    assert not check(cue, listing, notice + " Everyone must pay a fee.")
    assert not check(cue, listing, notice.replace("has been", "may be"))
    assert not check(cue, listing, notice.replace("Alpine service", "Alpine Heights service"))
