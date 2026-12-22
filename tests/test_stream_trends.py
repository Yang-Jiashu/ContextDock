"""Cross-source comparisons must survive retellings and contradictory readings."""

import json

import pytest

from contextdock.stream_trends import summarize


def row(i, day, text, **extra):
    return {
        "id": i,
        "version": 2,
        "topic": "transport",
        "title": "survey",
        "source": 1,
        "at": f"2026-01-{day:02d}T00:00:00Z",
        "text": text,
        "role": "observation",
    } | extra


def sample():
    return [
        row(1, 1, "Anna ｜ 记录。{'选择': '铁路'}"),
        row(2, 2, 'Ben ｜ 记录。{"选择":"铁路"}'),
        row(3, 3, '{"entity":"Cara","fields":{"选择":"航空"}}'),
        row(4, 8, 'Anna ｜ {"选择":"航空"}', source=3),
        row(5, 9, 'Ben ｜ {"选择":"航空"}', source=3),
        row(6, 10, '{"entity":"Cara","fields":{"选择":"航空"}}', source=3),
    ]


def test_unique_matched_subjects_and_exact_lineage():
    rows = sample()
    rows.extend(
        [
            row(7, 9, 'Ben ｜ {"选择":"航空"}', source=4),
            row(8, 9, 'Ben ｜ {"选择":"铁路"}', title="转发"),
            row(9, 12, 'Anna ｜ {"选择":"铁路"}', title="Fwd: survey"),
            row(10, 1, 'Dee ｜ {"选择":"铁路"}'),
            row(11, 10, 'Cara ｜ {"选择":"铁路"}', role="scheduled"),
        ]
    )
    assert summarize(rows) == summarize(reversed(rows))
    (trend,) = summarize(rows)
    assert trend["count"] == 3
    assert trend["before"] == {"铁路": 2, "航空": 1}
    assert trend["after"] == {"航空": 3}
    assert "2 个由铁路转为航空" in trend["summary"]
    assert "Ben" not in trend["summary"]
    assert trend["_support"] == [(i, 2) for i in range(1, 7)]


def test_decline_ambiguous_evidence():
    rows = sample()
    assert summarize(rows[:-1]) == []
    assert summarize([*rows, row(7, 9, 'Ben ｜ {"选择":"铁路"}')]) == []
    assert summarize([*rows, row(7, 9, "unrelated", topic="banking")]) == []
    # The supposed later report actually predates the first wave's end.
    rows[3]["at"] = "2026-01-02T12:00:00Z"
    assert summarize(rows) == []


def test_never_evaluate_dict_like_data_or_choose_duplicate_keys():
    rows = sample()[:-1]
    for text in (
        "Cara ｜ {'选择': print('航空')}",
        'Cara ｜ {"选择":"铁路","选择":"航空"}',
        '{"entity":"Cara","fields":{"选择":null}}',
        'Cara ｜ {"选择": ["航空"]}',
        '{"entity":{},"fields":{"选择":"航空"}}',
    ):
        assert not summarize([*rows, row(6, 10, text)])


def measurements(values, unit="km"):
    return [
        row(i, i, json.dumps({"metric": "Distance", "value": n, "unit": unit}))
        for i, n in enumerate(values, start=1)
    ]


@pytest.mark.parametrize(
    ("values", "expected"),
    [([100, 180, 120], "+20%"), ([40, 23, 20], "-50%"), ([3, 4, 5], "约+66.67%")],
)
def test_numeric_comparison_is_over_endpoints(values, expected):
    rows = measurements(values)
    (trend,) = summarize(rows)
    assert expected in trend["summary"]
    assert trend["count"] == 3
    rows[-1]["text"] = f"Distance {values[-1]} km."
    assert summarize(rows) == [trend]


def test_no_division_from_zero_or_comparison_between_units():
    rows = measurements([0, 3, 4])
    assert "%" not in summarize(rows)[0]["summary"]
    assert summarize(rows[:2]) == []
    assert summarize([*rows, row(4, 2, "Distance 4 km")]) == []
    assert summarize([*rows, row(4, 4, "Distance 50 miles")]) == []
    assert summarize([*rows, row(4, 4, "Distance 80 km", source=2)]) == []
    rows[0]["at"] = "2026-01-01T23:00:00-03:00"
    assert summarize(rows) == []


def test_same_cohort_stable_distribution_and_missing_data_stay_quiet():
    rows = sample()
    rows[5]["text"] = 'Cara ｜ {"选择":"铁路"}'
    rows[4]["text"] = 'Ben ｜ {"选择":"铁路"}'
    assert not summarize(rows)
    assert not summarize(measurements([1, 2, 1]))


def test_bounded_output_across_many_fields():
    records = sample()
    for i in range(20):
        records.extend(row(100 * (i + 1) + j, j, f"测量值{i} {j} 小时") for j in (2, 3, 4))
    trends = summarize(records)
    assert 2 <= len(trends) <= 3
    assert {t["kind"] for t in trends} == {"metric", "cohort"}
    assert sum(len(t["summary"]) for t in trends) <= 440
