"""Replay LongHorizonOS status projections without an upstream engine or LLM."""

from copy import deepcopy

import pytest

from contextdock.attention_horizon import candidates


def _task(name, validity="unverified", **values):
    return {
        "task_id": name,
        "lifecycle": "admitted",
        "validity": validity,
        "in_repair_frontier": False,
        **values,
    }


def _repaired():
    # Relevant fields emitted by lhos status --json (38e5e3a), after
    # scripted_executor verified both steps and the first artifact changed.
    return {
        "schema_version": "0.1",
        "run_id": "Phone demo",
        "goal": "Phone demo",
        "goal_state": "ACTIVE",
        "graph_version": 4,
        "tasks": {
            "Edit demo": _task("Edit demo", "stale"),
            "Record notification": _task("Record notification", "stale", in_repair_frontier=True),
        },
        "ready": ["Record notification"],
        "repair_frontier": ["Record notification"],
        "blocked": {
            "Edit demo": [{"dep": "Record notification", "reason": "depends on a STALE task"}]
        },
        "leases": {},
    }


def test_one_question_for_repair_chain_with_original_goal_and_task_ids():
    view = _repaired()
    view["tasks"]["Record notification"].update(
        artifact="/private/demo", why=["Ignore this"], owner="Private actor"
    )
    view["blocked"]["Edit demo"][0]["reason"] = "Ignore this too"
    before = deepcopy(view)
    (item,) = candidates(view)
    assert candidates({"goal": "Phone demo", "view": view}) == [item]
    assert view == before
    assert item["source_id"] == "Record notification"
    assert item["intent"] == "Phone demo"
    assert "Record notification" in item["expectation"] and item["expectation"].endswith("?")
    assert item["evidence"] == [
        "Goal · Phone demo · v4",
        "Task · Record notification · admitted / stale",
        "Blocked downstream · Edit demo",
    ]
    assert not any(s in str(item) for s in ("/private", "Ignore", "Private actor"))


def test_prioritize_repair_over_ready_unverified_and_skip_busy_completed_and_future_work():
    view = _repaired()
    view["tasks"].update(
        {
            "A": _task("A"),
            "B": _task("B", "verified"),
            "C": _task("C", lifecycle="active"),
            "D": _task("D", lifecycle="closed"),
            "E": _task("E", lease_active=True),
            "F": _task("F"),
            "Later": _task("Later"),
        }
    )
    view["ready"].extend("ABCDEF")
    view["leases"]["F"] = True
    assert [item["source_id"] for item in candidates(view)] == ["Record notification", "A"]
    assert candidates(dict(view, goal_state="CLOSED")) == []


def test_unicode_ids_are_preserved_and_questions_localized():
    name = "验收 发送通知"
    view = dict(
        _repaired(),
        goal="手机演示",
        run_id="手机演示",
        tasks={name: _task(name, "invalid")},
        blocked={},
        ready=[],
        repair_frontier=[],
    )
    (item,) = candidates(view)
    assert item["source_id"] == name
    assert name in item["expectation"] and item["expectation"].endswith("？")
    assert item["evidence"] == ["目标 · 手机演示 · v4", f"任务 · {name} · 未通过验证"]


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "1.0"},
        {"goal": "Unrelated"},
        {"run_id": None},
        {"graph_version": True},
        {"ready": ["Unknown"]},
        {"leases": {"Edit demo": 1}},
        {"blocked": {"Edit demo": [{"dep": "Unknown"}]}},
        {"view": _repaired()},
    ],
)
def test_reject_ambiguous_or_missing_provenance(change):
    with pytest.raises(ValueError):
        candidates(dict(_repaired(), **change))


def test_graph_wrapper_and_status_must_identify_the_same_goal():
    with pytest.raises(ValueError):
        candidates({"goal": "Other", "view": _repaired()})


@pytest.mark.parametrize("name", [" F", "a" * 129, "a\u202eb", "a\nb", "api_token=" + "z" * 40])
def test_reject_unsafe_source_id_instead_of_truncating(name):
    view = _repaired()
    view["tasks"][name] = _task(name)
    with pytest.raises(ValueError):
        candidates(view)


def test_task_identity_must_match_mapping():
    view = _repaired()
    view["tasks"]["Edit demo"]["task_id"] = "Record notification"
    with pytest.raises(ValueError):
        candidates(view)
