"""Source-relative deadline extraction across unrelated types of notices."""

from datetime import UTC, datetime

import pytest

from contextdock.grounded_time import deadlines

AT = datetime(2026, 3, 1, 21, tzinfo=UTC)


@pytest.mark.parametrize(
    ("notice", "when", "zone"),
    [
        (
            "Vendor enrollment closes on June 8 (at midnight Anywhere on Earth).",
            "2026-06-09T12:00:00",
            "AoE",
        ),
        ("Deposit due Apr. 10 AOE EoD.", "2026-04-11T12:00:00", "AoE"),
        ("Sales window ends May 5 AoE (UTC−12:00).", "2026-05-06T12:00:00", "AoE"),
        (
            "Until **Thursday, July 1, 2027 (AoE)**, registration is open.",
            "2027-07-02T12:00:00",
            "AoE",
        ),
        ("Sign by 11:59 p.m. AoE on August 28.", "2026-08-29T11:59:00", "AoE"),
        ("Bid deadline 8th May 2026, 11:59 pm (UTC−12).", "2026-05-09T11:59:00", "-12:00"),
        ("The warranty expires 2026-11-02T00:01:53+05:30.", "2026-11-01T18:31:53", "+05:30"),
        ("Tax cutoff: 2026-03-31T23:59Z", "2026-03-31T23:59:00", "UTC"),
        ("Report due 30 Sep 2026 at 12 am UTC.", "2026-09-30T00:00:00", "UTC"),
        ("Bids due on April 20th at noon PT.", "2026-04-20T19:00:00", "America/Los_Angeles"),
        (
            "请在北京时间2026年4月12日（周日）下午五点半前提交采购清单。",
            "2026-04-12T09:30:00",
            "Asia/Shanghai",
        ),
        ("保险缴费截止时间为明天17:00 UTC+8。", "2026-03-03T09:00:00", "+08:00"),
        ("报名截止：下周二下午三点，Asia/Shanghai。", "2026-03-10T07:00:00", "Asia/Shanghai"),
        ("请于6月5日24:00前付款（北京时间）。", "2026-06-05T16:00:00", "Asia/Shanghai"),
        ("请在今晚八点前确认（北京时间）。", "2026-03-02T12:00:00", "Asia/Shanghai"),
        (
            "Please confirm tomorrow at 9:15 am Eastern Time before departure.",
            "2026-03-02T14:15:00",
            "America/New_York",
        ),
    ],
)
def test_verified_deadline_has_literal_evidence(notice, when, zone):
    [item] = deadlines(notice, AT)
    assert item["quote"] and item["quote"] in notice
    assert item["confidence"] == "verified"
    assert item["due"] == when + "+00:00"
    assert item["zone"] == zone


def test_relative_offer_uses_its_own_day_and_explicit_zone():
    text = "如有意，车位可为您保留到今天北京时间19：30。"
    [hold] = deadlines(text, AT, zone="America/Denver")
    assert hold["due"] == "2026-03-02T11:30:00+00:00"
    assert hold["optional"] and not hold["revised"]
    assert hold["quote"] == text[:-1]
    [offer] = deadlines("Our offer expires today at 7 pm.", AT, zone="America/Chicago")
    assert offer["due"] == "2026-03-02T01:00:00+00:00"
    assert offer["optional"]


def test_distinct_qualifiers_clocks_and_effective_replacement_date():
    source = (
        "Registration opens April 1 and closes April 8 at 17:00 UTC. "
        "Optional travel grants due April 9 at 11:00 UTC, invoices due April 12. "
        "Permit deadline moved from April 14 9am PDT to April 15 2pm EDT."
    )
    items = deadlines(source, AT)
    assert [item["due"] for item in items] == [
        "2026-04-08T17:00:00+00:00",
        "2026-04-09T11:00:00+00:00",
        None,
        "2026-04-15T18:00:00+00:00",
    ]
    assert [item["optional"] for item in items] == [False, True, False, False]
    assert [item["revised"] for item in items] == [False, False, False, True]
    assert "April 14" in items[-1]["quote"] and "April 15" in items[-1]["quote"]
    assert all(item["quote"] in source for item in items)


def test_long_notices_keep_the_due_date_and_zone_in_the_same_excerpt():
    deadline = "Conference submissions close July 20 at noon UTC"
    text = "Background material " * 40 + deadline + ", additional information " * 40
    [item] = deadlines(text, AT)
    assert deadline in item["quote"] and item["quote"] in text
    assert len(item["quote"]) <= 360
    assert item["due"] == "2026-07-20T12:00:00+00:00"


def test_date_without_year_crosses_december_boundary_and_does_not_resurrect_yesterday():
    source = "Shipping cutoff Dec 27 at 14:00 UTC. Balance due Jan 2 at 10:00 UTC."
    [item] = deadlines(source, datetime(2026, 12, 28, tzinfo=UTC))
    assert item["due"] == "2027-01-02T10:00:00+00:00"
    [next_item] = deadlines("Final payment due February 8 AoE", datetime(2027, 1, 1, tzinfo=UTC))
    assert next_item["due"] == "2027-02-09T12:00:00+00:00"


@pytest.mark.parametrize(
    ("notice", "when"),
    [
        ("Payment due ~~May 8 at 1pm UTC~~ **May 12 at noon UTC**", "2026-05-12T12:00:00+00:00"),
        ("贷款申请截止时间从北京时间5月7日17:00改至5月8日18:00", "2026-05-08T10:00:00+00:00"),
        ("The deadline was May 3, now May 15 at 4pm GMT", "2026-05-15T16:00:00+00:00"),
        ("Correction: badges due March 20 11:59pm AoE", "2026-03-21T11:59:00+00:00"),
        (
            "Registration extended. Until May 5 AoE, you can choose a venue",
            "2026-05-06T12:00:00+00:00",
        ),
        ("Revised payment deadline:\nMay 15 at noon UTC", "2026-05-15T12:00:00+00:00"),
        ("Registration extended to April 15 at noon UTC", "2026-04-15T12:00:00+00:00"),
    ],
)
def test_edits_retain_the_notice_but_resolve_only_the_replacement(notice, when):
    [item] = deadlines(notice, AT)
    assert item["quote"] == notice
    assert item["revised"]
    assert item["due"] == when


@pytest.mark.parametrize(
    ("notice", "local"),
    [
        ("Payment due tomorrow at 16:00.", None),
        ("Invoice due tomorrow.", "UTC"),
        ("截止日期为3月7日。", None),
        ("Review due tomorrow by midnight.", "UTC"),
        ("Workshop registration closes March 8 at 2:30 am.", "America/New_York"),
        ("Permit expires November 1 at 1:15 am America/New_York.", None),
        ("Inspection due April 31 at 15:00 UTC.", None),
        ("Batch due June 14 at 25:00 UTC.", None),
        ("Filing due May 2 at noon CST.", "UTC"),
        ("Survey closes May 2 at 17:00 UTC+25.", "UTC"),
        ("Survey closes May 2 at 17:00 UTC+06:2.", "UTC"),
        ("Survey closes May 2 at 17:00 XYZST.", "UTC"),
        ("Survey closes Friday, March 8, 2026 at 17:00 UTC.", None),
        ("Option Z expires Friday at 14:00.", None),
        ("Survey closes May 2 at 2-4pm UTC.", None),
        ("Delivery due May 4 at noon.", "Invalid/Zone"),
        ("Order due tomorrow, meeting at 14:00 UTC.", None),
        ("Meeting at 14:00 UTC, please apply by Thursday.", None),
        ("Payment due May 2 at 16:00 UTC (12:00 ET).", None),
    ],
)
def test_no_guessing_from_missing_ambiguous_or_invalid_evidence(notice, local):
    [item] = deadlines(notice, AT, zone=local)
    assert item["confidence"] == "tentative"
    assert item["due"] is None
    assert item["quote"] in notice


@pytest.mark.parametrize(
    "notice",
    [
        "Seminar on March 20 at 16:30 UTC.",
        "The meeting runs until Friday at 2pm.",
        "Registration was updated March 1 at 9am.",
        "No deadline on March 8.",
        "Closed due to repairs on March 8 at 15:00 UTC.",
        "Rent due today at 19:00 UTC.",
        "Renewal deadline 2025-03-03 at 14:00 UTC.",
        "账单已于2025年3月6日到期。",
        "航班将于明天下午3点起飞。",
    ],
)
def test_no_deadline_from_unrelated_or_past_dates(notice):
    assert deadlines(notice, AT) == []


def test_never_use_host_timezone_for_an_observation():
    with pytest.raises(ValueError, match="aware"):
        deadlines("Reports due tomorrow at noon UTC", AT.replace(tzinfo=None))
