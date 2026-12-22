"""A replay must distinguish statistics, actual silence, and missing evidence."""

import runpy
from pathlib import Path

import pytest

from contextdock import contract_demo, stream_model

render = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "examples/personas/contract_report.py")
)["render"]


def test_statistics_never_claim_a_model_decision():
    report = contract_demo.run_demo()
    page = render(report)
    assert page.count("仅统计") == 3
    assert "保持安静" not in page
    assert 'value="20"' in page and 'value="8"' in page
    report["synthetic"] = False
    with pytest.raises(ValueError):
        render(report)


def test_replay_quotes_the_record_and_checks_evidence(monkeypatch):
    monkeypatch.setattr(stream_model, "_complete", lambda *args: {"required": True})
    report = contract_demo.run_demo("test", 12345)
    first = report["stages"][0]
    first["insight"]["headline"] = "</h2><script>123</script>"
    page = render(report)
    assert page.count("保持安静") == 2
    assert "<script" not in page and "&lt;script&gt;" in page
    assert first["insight"]["suggestion"] in page
    assert "http://" not in page and "https://" not in page
    for evidence in [[], first["evidence"][1:], first["evidence"] + first["evidence"][:1]]:
        first["evidence"] = evidence
        with pytest.raises(ValueError, match="Evidence mismatch"):
            render(report)


def test_compare_only_allows_the_same_input_history(monkeypatch):
    calls = []

    def review(name, port, prompt, data, schema, limit):
        calls.append(data)
        return {"required": "内部训练" not in str(data)}

    monkeypatch.setattr(stream_model, "_complete", review)
    base = contract_demo.run_demo("test", 12345)
    second = contract_demo.run_demo("test", 12345, purpose="internal")
    assert len(calls) == 2
    assert "内部训练" not in str(calls[0])
    assert "内部训练" in str(calls[1])
    assert [r["added"] for r in base["stages"]] == [1299, 1, 1]
    assert stream_model._replay_at.get() is None
    assert "为内部训练采购" in render(base, second)
    second["stages"][0]["common_inputs"] = "different"
    with pytest.raises(ValueError, match="Different external evidence"):
        render(base, second)
