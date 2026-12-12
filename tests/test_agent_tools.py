"""Model-directed calculations with a scripted text callback and no worker process."""

import json
from threading import Event
from types import SimpleNamespace

import pytest

from contextdock import agent_tools

JOB = {
    "task": {"title": "Private request", "files": ["unshared.txt"]},
    "note": {"body": "Private note"},
}
CALC = {"tool": "calculate", "a": "12.30", "op": "*", "b": "3"}
DATE = {"tool": "date_offset", "date": "2028-02-28", "days": 1}
SLOT = {
    "tool": "free_slot",
    "start": "09:00",
    "end": "17:00",
    "minutes": 30,
    "busy": [["09:00", "09:45"]],
}


def simulate(*replies, lang="en"):
    requests = []
    messages = iter(replies)

    def ask(request, remaining):
        assert 0 < remaining <= 30
        requests.append(request)
        msg = next(messages)
        return json.dumps(msg) if isinstance(msg, dict) else msg

    answer = agent_tools.run(JOB, ask, 30, Event(), lang)
    return answer, requests


def test_two_tools_and_observations_are_canonical_and_separate_from_private_job():
    answer, turns = simulate(CALC, DATE, "  共 36.9 元，日期是 2 月 29 日。  ", lang="zh")
    assert answer == (
        "本地计算\n12.30 * 3 → 36.9\n2028-02-28 +1 天 → 2028-02-29"
        "\n\n模型答复\n共 36.9 元，日期是 2 月 29 日。"
    )
    assert [turn["remaining"] for turn in turns] == [2, 1, 0]
    assert turns[0]["observations"] == []
    first = {"call": CALC, "result": "36.9"}
    assert turns[1]["observations"] == [first]
    assert turns[2]["observations"] == [first, {"call": DATE, "result": "2028-02-29"}]
    assert all(
        name in turns[0]["instructions"] for name in ("calculate", "date_offset", "free_slot")
    )
    assert "Private" not in json.dumps(turns) and "unshared" not in json.dumps(turns)


def test_plain_final_and_first_round_termination():
    answer, turns = simulate("  Plain text.\nNo calculation needed.  ")
    assert len(turns) == 1 and answer == "Plain text.\nNo calculation needed."
    answer, turns = simulate(SLOT, "Available.")
    assert len(turns) == 2 and "09:45-10:15" in answer and answer.endswith("Available.")


@pytest.mark.parametrize(
    ("a", "op", "b", "expected"),
    [
        ("0.10", "+", "0.20", "0.3"),
        ("-0.1", "-", "0.04", "-0.14"),
        ("-0.00", "/", "1", "0"),
        ("1", "/", "-3", "-1/3"),
        ("7", "/", "8", "0.875"),
        ("0.000001", "*", "0.000001", "0.000000000001"),
        ("999999999999", "*", "999999999999", str(999999999999**2)),
        ("999999999999.999999", "/", "0.000001", "999999999999999999"),
    ],
)
def test_exact_arithmetic(a, op, b, expected):
    answer, turns = simulate(dict(CALC, a=a, op=op, b=b), "Result.")
    assert turns[1]["observations"][0]["result"] == expected
    assert f"{a} {op} {b} → {expected}" in answer


@pytest.mark.parametrize(
    ("call", "result"),
    [
        (dict(DATE, date="2000-03-01", days=-1), "2000-02-29"),
        (dict(DATE, date="1900-02-28"), "1900-03-01"),
        (dict(DATE, date="2026-12-31"), "2027-01-01"),
        (
            dict(SLOT, busy=[["10:20", "10:40"], ["08:30", "10:00"], ["09:30", "10:05"]]),
            "10:40-11:10",
        ),
        (dict(SLOT, busy=[["09:30", "13:30"]]), "09:00-09:30"),
        (dict(SLOT, busy=[["08:00", "09:00"], ["17:00", "20:00"]]), "09:00-09:30"),
        (dict(SLOT, start="23:30", end="24:00", busy=[]), "23:30-24:00"),
        (dict(SLOT, start="00:00", end="24:00", minutes=1440, busy=[]), "00:00-24:00"),
        (dict(SLOT, end="10:00"), "none"),
    ],
)
def test_day_and_earliest_available_slot(call, result):
    answer, turns = simulate(call, "Reply.")
    assert turns[1]["observations"][0] == {"call": call, "result": result}
    assert result in answer
    if result == "none":
        assert "无空档" in simulate(call, "答复", lang="zh")[0]


def test_bounded_summary_keeps_both_local_results_and_checks_the_entire_answer():
    busy = [[f"{i:02d}:00", f"{i:02d}:30"] for i in range(12)]
    call = dict(SLOT, busy=busy)
    answer, _ = simulate(call, call, "a" * 1000)
    assert len(answer) == 1000 and answer.endswith("…")
    assert answer.count("09:30-10:00") == 2 and answer.count("11:00-11:30") == 2
    with pytest.raises(ValueError):
        simulate(call, call, "a" * 900 + " password=example")


def test_rejects_bad_types_limits_and_operators_without_retry():
    invalid = [
        {"tool": "other"},
        {"tool": []},
        {"tool": {}},
        dict(CALC, extra="not allowed"),
        dict(CALC, op="**"),
        dict(CALC, op=[]),
        dict(CALC, op="/", b="-0.000"),
        dict(DATE, date="2026-02-29"),
        dict(DATE, date="20280101"),
        dict(DATE, date="2028-W08-1"),
        dict(DATE, date="9999-12-31"),
        dict(DATE, date="0001-01-01", days=-1),
        dict(DATE, days=-3661),
        dict(DATE, days=3661),
        dict(DATE, days=True),
        dict(DATE, days=1.0),
        dict(SLOT, start="24:00"),
        dict(SLOT, end="08:50"),
        dict(SLOT, minutes=True),
        dict(SLOT, minutes=0),
        dict(SLOT, minutes=1441),
        dict(SLOT, minutes="30"),
        dict(SLOT, busy="none"),
        dict(SLOT, busy=[None]),
        dict(SLOT, busy=[["09:00"]]),
        dict(SLOT, busy=[["09:20", "09:10"]]),
        dict(SLOT, busy=[["12:00", "12:60"]]),
        dict(SLOT, busy=[["10:00", "10:30"]] * 13),
    ]
    for bad in [
        None,
        True,
        0,
        1.0,
        [],
        {},
        "1e90",
        "00",
        "1.0000001",
        "1000000000000",
        "3+5",
        "-",
        ".1",
        " 1",
        "１",
    ]:
        invalid.append(dict(CALC, a=bad))
    for value in invalid:
        with pytest.raises(ValueError):
            simulate(value)


def test_rejects_ambiguous_malformed_or_unsafe_model_output():
    for value in (
        None,
        "",
        "   ",
        "a" * 1001,
        "x\x00",
        "x\u202e",
        "x\ud800",
        "Bearer " + "x" * 30,
        "password=secret",
        "[]",
        "{",
        "[" * 1000,
        "{}",
        '{"tool":"calendar"} trailing',
        '{"tool":"x","tool":"calculate","a":"1","op":"+","b":"2"}',
        '{"tool":"date_offset","date":"2028-02-28","days":NaN}',
        '{"tool":"date_offset","date":"2028-02-28","days":1e9999}',
        '{"tool":"date_offset","date":"2028-02-28","days":999999999}',
        "```json\n" + json.dumps(CALC) + "\n```",
        "Run " + json.dumps(CALC),
        json.dumps(CALC) + json.dumps(SLOT),
        json.dumps([CALC]),
    ):
        with pytest.raises(ValueError):
            simulate(value)
    with pytest.raises(ValueError, match="limit"):
        simulate(DATE, CALC, SLOT)


def test_deadline_is_shared_by_all_calls_and_cancellation_stops_promptly(monkeypatch):
    stamp = [100]
    monkeypatch.setattr(agent_tools, "time", SimpleNamespace(monotonic=lambda: stamp[0]))
    lost = Event()
    times = []

    def slow(request, remaining):
        times.append(remaining)
        stamp[0] += 2
        return json.dumps(CALC) if request["remaining"] else "Too late"

    with pytest.raises(TimeoutError):
        agent_tools.run(JOB, slow, 5, lost, "en")
    assert times == [5, 3, 1]

    def cancelled(request, remaining):
        lost.set()
        return "Do not deliver"

    with pytest.raises(TimeoutError):
        agent_tools.run(JOB, cancelled, 5, lost, "en")
    with pytest.raises(TimeoutError):
        agent_tools.run(JOB, slow, 5, lost, "en")
    assert times == [5, 3, 1]
    for timeout in (True, None, -1, 0, 86401, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            agent_tools.run(JOB, slow, timeout, Event(), "en")
    with pytest.raises(ValueError):
        agent_tools.run(JOB, slow, 30, Event(), "other")
