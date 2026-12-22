"""Partial work must not be subtracted twice from a post-action measurement."""

import pytest

from contextdock.stream_measure import reported_balance


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("我已腾出一刻钟，系统显示共二百分种。", None),
        ("我刚移出15分钟，登记表合计200分钟。", "仍超出20分钟"),
        ("我已移出20分钟，管理员确认总计三小时。", "仍超出0分钟"),
        ("我已调课，复测共10801秒。", "仍超出1秒"),
        ("我已休息，原来共二百分钟。", None),
        ("我已移出一刻钟，预计总计190分钟。", None),
        ("我打算改表，总计220分钟。", None),
        ("我已移出一刻钟。", None),
    ],
)
def test_current_figure(text, expected):
    value = reported_balance(text, "多于三小时的须调整。")
    if expected is None:
        assert value is None
    else:
        assert expected in value
        assert "不重复扣减" in value


@pytest.mark.parametrize(
    "rule", ["不超过3小时", "多于两小时或超过1小时", "超过三小时半", "满三小时", "超过三小时二十分"]
)
def test_ignore_ambiguous_time_conditions(rule):
    assert reported_balance("我已办妥，现有190分钟。", rule) is None
