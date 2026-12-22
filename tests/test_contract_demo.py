"""Exercise the isolated data replay. Real inference is an opt-in CLI run."""

import json
from datetime import UTC, datetime

import pytest

from contextdock import contract_demo, stream


def test_replay_statistics_cli(tmp_path, capsys, monkeypatch):
    previous = tmp_path / "previous"
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(previous))
    monkeypatch.setattr(stream, "review", lambda *a, **kw: pytest.fail("unexpected model request"))
    report = tmp_path / "observed.json"
    assert contract_demo.main(["--report", str(report)]) == 0
    stdout = capsys.readouterr().out
    assert "未调用模型" in stdout and "48 万元" in stdout and "不可退款" in stdout
    assert "20→8" in stdout and "2→14" in stdout and "+44%" in stdout
    assert "7 天" in stdout and "21 天" in stdout
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["synthetic"] and data["model"] is None
    stages = data["stages"]
    assert [s["day"] for s in stages] == [145, 146, 149]
    assert [s["records"] for s in stages] == [1299, 1300, 1301]
    assert all(s["sources"] == 10 and "insight" not in s for s in stages)
    cohort, measurement = stages[0]["trends"]
    assert cohort["before"] == {"云端托管": 20, "内网部署": 2, "未定": 2}
    assert cohort["after"] == {"云端托管": 8, "内网部署": 14, "未定": 2}
    assert "12 个由云端托管转为内网部署" in cohort["summary"]
    assert len(cohort["_support"]) == 48
    assert len(measurement["_support"]) == 12
    assert stages[0]["gap"]["median_days"] == 7
    assert stages[0]["gap"]["days_since_last_record"] == 21
    assert not previous.exists()


def test_no_information_from_future_days():
    now = datetime(2026, 8, 1, tzinfo=UTC)
    for day in (145, 146, 149):
        feeds = contract_demo._feeds(day, now)
        records = [record for feed in feeds for record in feed]
        assert all(datetime.fromisoformat(r["at"]) <= now for r in records)
        titles = {r["title"] for r in records}
        assert ("审批结果" in titles) == (day >= 146)
        assert ("补发" in titles) == (day >= 149)


def test_existing_report_is_not_replaced(tmp_path):
    report = tmp_path / "run.json"
    report.write_text("saved", encoding="utf-8")
    with pytest.raises(SystemExit):
        contract_demo.main(["--report", str(report)])
    assert report.read_text(encoding="utf-8") == "saved"
