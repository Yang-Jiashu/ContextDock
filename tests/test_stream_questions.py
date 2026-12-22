"""Evidence planning must not silently promote a quote, a plan, or a stale goal."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from contextdock.stream_focus import select
from contextdock.stream_questions import decompose


def row(i, role="observation", topic="海星", **extra):
    return {"id": i, "role": role, "topic": topic, **extra}


def test_correction_is_current_and_report_cannot_overwrite_it():
    batch = [
        row(91, "personal", text="我计划签全年合同。"),
        row(53, text="年租优惠。"),
        row(9, "personal", text="更正，我只想按月租。"),
        row(99, "reported", text="user · 我想签年租。"),
        row(2, text="最新报价取消月租。"),
        row(1, "scheduled", text="签字完成"),
    ]
    original = deepcopy(batch)
    assert decompose(batch) == {
        "purpose": [9],
        "baseline": [91, 53],
        "change": [2],
        "schedule": [1],
        "resolution": [],
    }
    assert batch == original


def test_imports_are_only_fallback_cues_and_scope_beats_recency():
    batch = [
        row(1, "reported", "Dock"),
        row(2, "reported", "DOCK"),
        row(3, topic="dock"),
        row(4, "personal", "别的项目"),
        row(5, "personal", ""),
    ]
    assert decompose(batch) == {
        "purpose": [2],
        "baseline": [1],
        "change": [3],
        "schedule": [],
        "resolution": [],
    }
    assert decompose([row(8, "personal"), row(9), *batch])["purpose"] == [8]
    assert decompose([row(8, "personal"), row(9), *batch, row(10, topic="别的项目")])[
        "purpose"
    ] == [4]


def test_fallback_never_borrows_goal_or_promotes_first_person_text():
    batch = [
        row(33, "personal"),
        row(45, "reported", "其他"),
        row(55, topic="预算", text="我已经收到款项。"),
    ]
    assert decompose(batch) == {
        "purpose": [],
        "baseline": [],
        "change": [55],
        "schedule": [],
        "resolution": [],
    }
    assert decompose([row(3, "personal", ""), row(4, topic="")])["purpose"] == []


def test_cadence_and_simultaneous_observations_keep_order_and_hide_lineage():
    batch = [
        row(88, "personal"),
        row(79, cadence={"previous_dates": 5}, _support=[(31, 2), (79, 1)]),
        row(2, at="2026-09-01T03:00:00Z"),
        row(5, at="2026-09-10T03:00:00Z"),
        row(4, at="2026-09-10T11:00:00+08:00"),
    ]
    assert decompose(batch) == {
        "purpose": [88],
        "baseline": [2],
        "change": [79, 5, 4],
        "schedule": [],
        "resolution": [],
    }


def test_real_selector_retires_wait_and_separates_receipt_from_future_appointment():
    now = datetime(2026, 12, 1, tzinfo=UTC)

    def record(i, days, text, kind="personal"):
        return {
            "id": i,
            "source": 1 if kind == "personal" else 2,
            "key": f"turn-{i}",
            "topic": "海星",
            "kind": kind,
            "title": "记录",
            "text": text,
            "at": (now + timedelta(days=days)).isoformat(),
            "version": 1,
        }

    batch = select(
        [
            record(4, 1, "签约", "calendar"),
            record(3, 0, "我已收到海星的清单。"),
            record(1, -5, "我计划先核对预算。"),
            record(2, -2, "我在等海星的清单。"),
        ],
        now,
    )
    assert decompose(batch) == {
        "purpose": [1],
        "baseline": [],
        "change": [],
        "schedule": [4],
        "resolution": [3],
    }


def test_bare_records_are_observations_only():
    assert not any(decompose([]).values())
    assert decompose([{"id": 5, "text": "我希望"}, {"id": 2, "text": "id=999"}]) == {
        "purpose": [],
        "baseline": [5],
        "change": [2],
        "schedule": [],
        "resolution": [],
    }


@pytest.mark.parametrize("ids", [[True], ["not an ID"], [3, 3]])
def test_invalid_references_are_rejected(ids):
    with pytest.raises(ValueError, match="distinct integer"):
        decompose([row(i) for i in ids])
