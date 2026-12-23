"""A month of paired history, schedule revisions, decisions and consent."""

import json
from datetime import UTC, datetime

import pytest

from contextdock.case_agenda import cancel, discover, evaluate
from contextdock.stream_sources import _calendar

NOW = "2026-05-18T17:40:00+08:00"
ROSTER = [f"person-{i}" for i in range(6)]
ROUTE = {"depart": "2026-05-18T18:09:00+08:00", "arrive": "2026-05-18T18:47:00+08:00"}
LATE = {"depart": "2026-05-18T18:39:00+08:00", "arrive": "2026-05-18T19:17:00+08:00"}
CONFIG = {
    "owner": "林",
    "topic": "乐队",
    "meeting_uid": "standup",
    "event_uid": "concert",
    "routes": [LATE, ROUTE],
    "async_allowed": True,
    "roster": ROSTER,
}
SENT = {**CONFIG, "requested_at": "2026-05-18T17:35:00+08:00", "requested_sequence": 1}
WEEKLY = """BEGIN:VEVENT
UID:standup
SUMMARY:周会
DTSTAMP:20260515T060000Z
LAST-MODIFIED:20260515T060000Z
DTSTART:20260518T100000Z
DTEND:20260518T103000Z
STATUS:CONFIRMED
SEQUENCE:1
BEGIN:VALARM
SUMMARY:提醒
TRIGGER:-PT5M
ACTION:DISPLAY
END:VALARM
END:VEVENT
"""
CONCERT = """BEGIN:VEVENT
UID:concert
SUMMARY:第
 一首歌
DTSTART:20260518T110000Z
DTEND:20260518T120000Z
END:VEVENT
"""
ICS = f"BEGIN:VCALENDAR\nVERSION:2.0\n{WEEKLY}{CONCERT}END:VCALENDAR\n"


def _msg(day, minute, sender, text):
    return {
        "at": f"2026-{day}T17:{minute}:00+08:00",
        "topic": "乐队",
        "sender": sender,
        "text": text,
    }


HISTORY = [
    _msg("04-25", "00", "言", "今晚来听排练吗？"),
    _msg("04-25", "03", "林", "在加班。下次一定。"),
    _msg("05-09", "00", "言", "这周，老地方？"),
    _msg("05-09", "10", "林", "会还没散，下次一定。"),
]
VOTES = [
    {
        "at": "2026-05-18T09:36:00Z",
        "sender": who,
        "sequence": 1,
        "kind": "confirm",
        "meeting_uid": "standup",
    }
    for who in ROSTER
]


def test_paired_declines_drive_timed_intervention():
    state = evaluate(CONFIG, ICS, reversed(HISTORY), NOW)
    json.dumps(state)
    assert state["notify"] and state["status"] == "conflict"
    assert state["can_propose"] and not state["can_cancel"]
    assert state["meeting"]["summary"] == "周会"
    assert state["event"]["summary"] == "第一首歌"
    assert state["route"] == ROUTE and state["after_meeting"] == LATE
    assert state["minutes_left"] == 29 and state["early_minutes"] == 13
    assert state["late_minutes"] == 17
    assert [r["invitation"] for r in state["missed"]] == [HISTORY[i]["text"] for i in (0, 2)]
    assert "17 分钟" in state["reason"] and "书面进展" in state["suggestion"]
    assert "04-25" in state["evidence"][0] and "05-09" in state["evidence"][1]


def test_named_time_zone_matches_utc_and_real_clock_moves():
    pytest.importorskip("zoneinfo")
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo("Asia/Shanghai")
    except ZoneInfoNotFoundError:
        pytest.skip("System tzdata unavailable")
    local = ICS.replace("DTSTART:20260518T110000Z", "DTSTART;TZID=Asia/Shanghai:20260518T190000")
    state = evaluate(CONFIG, local, HISTORY, datetime(2026, 5, 18, 9, 50, tzinfo=UTC))
    assert state["event"]["start"].endswith("19:00:00+08:00")
    assert state["minutes_left"] == 19


@pytest.mark.parametrize(
    "records",
    [
        [],
        HISTORY[:2] * 2,
        HISTORY[::2] * 5,
        HISTORY[:3] + [{**HISTORY[-1], "text": "下次一定是什么意思？"}],
        HISTORY[:3] + [{**HISTORY[-1], "at": "2026-05-20T12:00:00Z"}],
        HISTORY[:3] + [{**HISTORY[-1], "topic": "项目进度"}],
        HISTORY[:3] + [{**HISTORY[-1], "sender": "其他人"}],
        HISTORY[:2] + [{**HISTORY[2], "sender": "同事"}, HISTORY[-1]],
        HISTORY[:2] + [HISTORY[2], {**HISTORY[-1], "at": "2026-05-14T12:00:00Z"}],
    ],
)
def test_mentions_wrong_thread_old_future_and_duplicate_evidence_stay_quiet(records):
    state = evaluate(CONFIG, ICS, records, NOW)
    assert not state["notify"] and not state["can_propose"]


def test_user_goal_is_a_separate_signal_and_async_requires_explicit_enablement():
    goal = "想听到高中一起写的歌"
    state = evaluate({**CONFIG, "goal": goal, "async_allowed": False}, ICS, [], NOW)
    assert state["notify"] and goal in state["reason"] and not state["missed"]
    assert not state["suggestion"] and not state["can_propose"]


def test_notice_window_and_journey_constraints():
    assert not evaluate(CONFIG, ICS, HISTORY, "2026-05-18T04:30:00Z")["notify"]
    assert evaluate(CONFIG, ICS, HISTORY, "2026-05-18T10:09:01Z")["status"] == "too_late"
    assert evaluate({**CONFIG, "routes": [ROUTE]}, ICS, HISTORY, NOW)["status"] == "unknown_route"
    express = {"depart": "2026-05-18T10:41:00Z", "arrive": "2026-05-18T10:59:00Z"}
    schedule = {**CONFIG, "routes": [ROUTE, LATE, express]}
    assert not evaluate(schedule, ICS, HISTORY, NOW)["notify"]
    extra = {"depart": "2026-05-18T10:13:00Z", "arrive": "2026-05-18T10:58:00Z"}
    schedule = {**CONFIG, "routes": [extra, ROUTE, LATE]}
    state = evaluate(schedule, ICS, HISTORY, NOW)
    assert state["route"] == ROUTE and state["last_departure"] == extra["depart"]
    assert state["minutes_left"] == 33


@pytest.mark.parametrize(
    "change",
    [
        {"sequence": True},
        {"sequence": 2},
        {"meeting_uid": "other"},
        {"sender": "intruder"},
        {"sender": ROSTER[1]},
        {"kind": "message", "text": "确认"},
        {"at": "2026-05-18T09:34:59Z"},
        {"at": "2026-05-18T09:41:00Z"},
    ],
)
def test_five_plus_invalid_sixth_never_suffices(change):
    records = HISTORY + VOTES[1:] + [{**VOTES[0], **change}]
    state = evaluate(SENT, ICS, records, NOW)
    assert state["status"] == "awaiting" and state["pending"] == ROSTER[:1]
    assert not state["can_cancel"] and not state["notify"]
    with pytest.raises(ValueError):
        cancel(SENT, ICS, records, NOW, approved_sequence=1)


def test_rejection_tie_and_later_correction():
    reject = {**VOTES[0], "kind": "reject"}
    records = HISTORY + [reject] + VOTES
    assert not evaluate(SENT, ICS, records, NOW)["can_cancel"]
    records.append({**VOTES[0], "at": "2026-05-18T09:38:00Z"})
    assert evaluate(SENT, ICS, reversed(records), NOW)["can_cancel"]


def test_cancel_revalidates_latest_revision_and_consent():
    records = HISTORY + VOTES
    for approval in (None, True, 0, 2):
        with pytest.raises(ValueError):
            cancel(SENT, ICS, records, NOW, approved_sequence=approval)
    for config in [CONFIG, {**SENT, "async_allowed": False}, {**SENT, "requested_sequence": 0}]:
        with pytest.raises(ValueError):
            cancel(config, ICS, records, NOW, approved_sequence=1)
    changed = ICS.replace("SEQUENCE:1", "SEQUENCE:2")
    with pytest.raises(ValueError):
        cancel(SENT, changed, records, NOW, approved_sequence=1)
    with pytest.raises(ValueError):
        cancel(SENT, ICS, records, "2026-05-18T10:00:00Z", approved_sequence=1)
    older = WEEKLY.replace("SEQUENCE:1", "SEQUENCE:0")
    snapshot = ICS.replace(WEEKLY, WEEKLY + older)
    edited = cancel(SENT, snapshot, records, NOW, approved_sequence=1)
    assert "SEQUENCE:2\r\n" in edited and "STATUS:CANCELLED\r\n" in edited
    assert edited.count("UID:standup") == 1 and "SUMMARY:提醒" in edited
    assert "DTSTAMP:20260518T094000Z" in edited and "LAST-MODIFIED:20260518T094000Z" in edited
    assert CONCERT.replace("\n", "\r\n") in edited
    state = evaluate(SENT, edited, records, NOW)
    assert state["status"] == "cancelled" and state["route"] == ROUTE
    assert not state["can_cancel"] and not state["notify"]
    assert len(list(_calendar(edited))) == 1
    with pytest.raises(ValueError):
        cancel(SENT, edited, records, NOW, approved_sequence=2)


def test_calendar_change_clears_a_previously_ready_action():
    tombstone = "BEGIN:VEVENT\nUID:concert\nSEQUENCE:1\nSTATUS:CANCELLED\nEND:VEVENT\n"
    updated = ICS.replace(CONCERT, tombstone + CONCERT)
    assert not evaluate(SENT, updated, HISTORY + VOTES, NOW)["can_cancel"]
    delayed = ICS.replace("T110000Z", "T113000Z")
    assert not evaluate(SENT, delayed, HISTORY + VOTES, NOW)["notify"]
    assert not evaluate(SENT, delayed, HISTORY + VOTES, NOW)["can_cancel"]


@pytest.mark.parametrize(
    "bad",
    [
        ICS.replace("T110000Z", "T110000"),
        ICS.replace("T100000Z", "T110000Z"),
        ICS.replace("SEQUENCE:1", "SEQUENCE:1\nRRULE:FREQ=WEEKLY"),
        ICS.replace("SEQUENCE:1", "SEQUENCE:1\nSEQUENCE:2"),
        ICS.replace(WEEKLY, WEEKLY * 2),
        ICS.replace("END:VCALENDAR", ""),
        ICS.replace(CONCERT, ""),
    ],
)
def test_ambiguous_snapshots_fail_closed(bad):
    with pytest.raises(ValueError):
        cancel(SENT, bad, HISTORY + VOTES, NOW, approved_sequence=1)


def test_discover_matches_topic_across_sources_and_respects_latest_revision():
    config = CONFIG.copy()
    del config["event_uid"]
    schedule = ICS.replace("SUMMARY:第", "SUMMARY:乐队演出 · 第")
    assert discover(config, schedule, HISTORY, NOW) == CONFIG
    assert "event_uid" not in config
    assert discover(CONFIG, ICS, [], NOW) == CONFIG
    assert discover(CONFIG, ICS, HISTORY, NOW, inferred_topic=True) is None
    assert discover(CONFIG, schedule, HISTORY, NOW, inferred_topic=True) == CONFIG
    other = {**CONFIG, "event_uid": "unrelated"}
    assert discover(other, schedule, HISTORY, NOW, inferred_topic=True) is None
    assert discover(config, schedule, HISTORY[:2], NOW) is None
    assert discover(config, schedule, HISTORY, "2026-05-09T02:00:00Z") is None
    assert discover(config, ICS.replace("SUMMARY:提醒", "SUMMARY:乐队"), HISTORY, NOW) is None
    assert discover(config, schedule.replace("T110000Z", "T090100Z"), HISTORY, NOW) is None
    for replacement in (
        "STATUS:CANCELLED",
        "SUMMARY:开始其他活动\nDTSTART:20260518T110000Z\nDTEND:20260518T120000Z",
    ):
        revised = f"BEGIN:VEVENT\nUID:concert\nSEQUENCE:1\n{replacement}\nEND:VEVENT\n"
        assert discover(config, schedule.replace(WEEKLY, WEEKLY + revised), HISTORY, NOW) is None
    second = CONCERT.replace("UID:concert", "UID:second").replace("SUMMARY:第", "SUMMARY:乐队 · 第")
    assert discover(config, schedule.replace(WEEKLY, WEEKLY + second), HISTORY, NOW) is None
