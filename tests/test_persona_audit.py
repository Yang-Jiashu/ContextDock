"""Verify the offline auditor with tiny synthetic fixtures and no inference."""

import json
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

from contextdock import stream, stream_model

AUDIT = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/personas/audit.py"))
EVALUATOR = AUDIT["evaluator"]


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    folder = tmp_path_factory.mktemp("recorded")
    cases = folder / "sample.jsonl"
    case = {
        "topic": "青山读书会",
        "persona": "领读人",
        "past": "我想参加本季读书会。",
        "active": "我要参加线下朗读。",
        "passive": "我只看录像。",
        "history": ["上期活动在一层。", "录像回放限时三天。"],
        "updates": ["活动改至二层。", "线下朗读者须在周四前提交出席申请。"],
        "closed": "我已提交出席申请。",
        "action": "提交出席申请",
    }
    save(cases, case)
    model, port = "recorded-fixture", 17100

    def fixture(model, port, prompt, content, schema, limit):
        return {
            "适用条件": "线下朗读",
            "本人情况": content["本人"],
            "裁定": "须办" if content["本人"] == case["active"] else "照旧",
            "办理原文": "提交出席申请" if content["本人"] == case["active"] else "",
            "通知编号": 2 if content["本人"] == case["active"] else 0,
        }

    with patch.object(stream_model, "_complete", fixture):
        pair = EVALUATOR.evaluate(0, case, ["passive", "active"], model, port)
    assert all(r["grade"]["match"] for r in pair["runs"])
    digest = EVALUATOR.digest
    manifest = {
        "model": model,
        "port": port,
        "workers": 1,
        "review_version": stream_model.REVIEW_VERSION,
        "evaluator": digest(Path(EVALUATOR.__file__).read_bytes()),
        "cases": {cases.name: digest(cases.read_bytes())},
        "personas": {case["persona"]: 1},
        "modules": {
            p.name: digest(p.read_bytes()) for p in Path(stream.__file__).parent.glob("stream*.py")
        },
    }
    return cases, manifest, pair


@pytest.fixture
def report(tmp_path, example):
    cases, manifest, pair = example
    save(tmp_path / "manifest.json", manifest)
    save(tmp_path / "pair-000.json", pair)
    save(tmp_path / "metrics.json", EVALUATOR.metrics([pair]))
    return [str(tmp_path), "--cases", str(cases)]


def test_complete_small_report_below_thresholds(report, capsys):
    with patch("httpx.Client", side_effect=AssertionError("offline only")):
        assert AUDIT["main"](report) == 1
    assert "Offline replay" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "keys", "value"),
    [
        ("manifest", ("evaluator",), "changed"),
        ("manifest", ("cases", "sample.jsonl"), "changed"),
        ("metrics", ("passed",), True),
        ("pair-000", ("id",), False),
        ("pair-000", ("runs", 0, "arm"), "active"),
        ("pair-000", ("runs", 0, "initial_calls"), 0),
        ("pair-000", ("runs", 0, "calls"), []),
        ("pair-000", ("runs", 0, "calls", 0, "input", "本人"), "我改主意了。"),
        ("pair-000", ("runs", 1, "calls", 0, "output", "通知编号"), 1),
        ("pair-000", ("runs", 1, "card", "cited_ids"), [2]),
        ("pair-000", ("runs", 1, "grade", "match"), False),
        ("pair-000", ("runs", 1, "repeat_after"), False),
    ],
)
def test_invalid_evidence_is_distinct_from_a_missed_target(report, name, keys, value):
    path = Path(report[0]) / f"{name}.json"
    data = current = AUDIT["read"](path)
    for key in keys[:-1]:
        current = current[key]
    current[keys[-1]] = value
    save(path, data)
    assert AUDIT["main"](report) == 2


def test_missing_pair_rejected(report):
    (Path(report[0]) / "pair-000.json").unlink()
    assert AUDIT["main"](report) == 2


def test_replacing_both_sealed_sample_and_manifest_rejected(report, tmp_path):
    original = Path(report[-1])
    impostor = tmp_path / "second-life.jsonl"
    impostor.write_bytes(original.read_bytes())
    path = tmp_path / "manifest.json"
    meta = AUDIT["read"](path)
    meta["cases"] = {impostor.name: EVALUATOR.digest(impostor.read_bytes())}
    save(path, meta)
    assert AUDIT["main"]([*report[:-1], str(impostor)]) == 2


@pytest.mark.parametrize(("fp", "misses", "passed"), [(5, 5, True), (6, 0, False), (5, 6, False)])
def test_thresholds(fp, misses, passed):
    def arm(active, correct):
        return {
            "arm": "active" if active else "passive",
            "card": active == correct,
            "grade": {
                "match": correct,
                "closed": True,
                "trace": True,
                "repeat": True,
                "error": False,
            },
        }

    pairs = [{"runs": [arm(True, i >= misses), arm(False, i < 100 - fp)]} for i in range(100)]
    assert AUDIT["_summary"](pairs)["passed"] is passed


def test_frozen_personas_and_notice_positions():
    base = AUDIT["HERE"]
    old = EVALUATOR.load([base / name for name in ("second-life.jsonl", "second-pro.jsonl")])
    paths = [base / name for name in ("holdout-life.jsonl", "holdout-work.jsonl")]
    for path in paths:
        assert EVALUATOR.digest(path.read_bytes()) == AUDIT["SEALED"][path.name]
    new = EVALUATOR.load(paths)
    assert len(new) == 100
    for key in ("persona", "topic", "active", "passive", "closed"):
        assert len({c[key] for c in new}) == len(new)
        assert {c[key] for c in old}.isdisjoint(c[key] for c in new)
    assert sum(c["action"] in c["updates"][0] for c in new) == 38
    confirm = [base / name for name in ("confirm-life.jsonl", "confirm-work.jsonl")]
    for path in confirm:
        assert EVALUATOR.digest(path.read_bytes()) == AUDIT["SEALED"][path.name]
    sealed = EVALUATOR.load(confirm)
    assert len(sealed) == 100
    assert sum(c["action"] in c["updates"][0] for c in sealed) == 48
    for key in ("persona", "topic", "active", "passive", "closed"):
        assert len({c[key] for c in old + new + sealed}) == 300


def test_release_cannot_trade_hits_for_quiet(monkeypatch):
    monkeypatch.syspath_prepend(str(AUDIT["HERE"]))
    gate = runpy.run_path(str(AUDIT["HERE"] / "release_check.py"))
    metrics = {
        "groups": 100,
        "hits": 96,
        "false_positives": 5,
        "correct_pairs": 91,
        "errors": 0,
        "repeat_or_stale": 0,
        "untraceable": 0,
    }
    assert gate["thresholds"](metrics)
    for field, value in [
        ("hits", 95),
        ("groups", 99),
        ("correct_pairs", 89),
        ("false_positives", 6),
        ("untraceable", 1),
        ("errors", 1),
        ("repeat_or_stale", 1),
    ]:
        assert not gate["thresholds"](metrics | {field: value})
