"""Test the report verifier's contract. No model evaluation happens in this file."""

import io
import json
import runpy
from pathlib import Path
from types import SimpleNamespace

import pytest

live = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/check_live_models.py"))


@pytest.mark.parametrize(
    ("saved", "matches"),
    [
        ("编号 AB 123", True),
        (" 编号 AB 123", False),
        ("编号 AB 123 ", False),
        ("编号 AB123", False),
        ("编号 AB 12", False),
        ("号 AB 123", False),
    ],
)
def test_journal_comparison_accepts_only_normal_storage_normalization(saved, matches):
    raw = " 编号 AB 123\n"
    fields = live["response_fields"](
        {
            "model": "local",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": raw, "reasoning_content": "excluded"},
                }
            ],
            "usage": {"completion_tokens": 5},
        }
    )
    assert fields["raw_answer"] == raw
    assert "excluded" not in json.dumps(fields)
    args = SimpleNamespace(timeout=1, model_a="local", model_b="local", single_model=True)
    evaluation = live["Evaluation"](args, io.StringIO())
    evaluation.connections["writer"] = ("unused", "local")
    evaluation.records.append(
        {
            **fields,
            "agent": "writer",
            "http_status": 200,
            "request": {
                "model": "local",
                "messages": [{"role": "user", "content": "ready\n\nabc\n\nanswer\nreview"}],
            },
        }
    )
    store = SimpleNamespace(get=lambda *_: {"task": {"status": "done", "summary": saved}})
    calls = []

    def compare():
        evaluation.verify(
            store,
            None,
            "writer",
            "B",
            1,
            "abc",
            ["abc"],
            [],
            calls,
            title="review",
            scope="project",
        )

    exchange = evaluation.records[0]
    if matches:
        compare()
    else:
        with pytest.raises(AssertionError, match="final answer differs"):
            compare()
    assert calls[0]["raw_answer"] == raw
    assert calls[0]["transport_ok"] is matches
    if matches:
        evaluation.records.extend([exchange, exchange])
        with pytest.raises(AssertionError, match="exactly one generation"):
            compare()
        assert len(calls[-1]["exchanges"]) == 2 and not calls[-1]["transport_ok"]
