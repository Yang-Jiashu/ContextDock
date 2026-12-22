"""Behavior at the boundaries between evidence, intent, statistics and a model."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, cli, contract_demo, stream, stream_model, stream_perspective

NOW = datetime(2026, 5, 25, tzinfo=UTC)


def entry(i, text, *, title="安排", topic="山海", source=1, kind="jsonl", version=1):
    return {
        "id": i,
        "version": version,
        "key": str(i),
        "source": source,
        "kind": kind,
        "topic": topic,
        "at": (NOW - timedelta(days=20 - i)).isoformat(),
        "title": title,
        "text": text,
    }


def example():
    return [
        entry(1, "我希望拿到学分，前提是学校认可。"),
        entry(2, "我担心上课时间冲突。"),
        entry(3, "我改为旁听，优先保留周末。"),
        entry(4, "我院下月更换设备。", source=2),
        entry(5, "仅计学分的同学请提前确认身份。", source=2),
    ]


def test_perspective_is_versioned_and_retractable():
    records = example()
    report = stream_perspective.explain(records, NOW, topic="山海")
    assert len(report) == 1
    view = report[0]
    assert view["current_id"] == 3 and view["origin"] == "reported"
    assert view["facets"]["premise"] == 1 and view["facets"]["concern"] == 2
    assert view["facets"]["tradeoff"] == view["facets"]["revision"] == 3
    updated = entry(2, "我更喜欢周末。", version=2)
    view = stream_perspective.explain(records + [updated], NOW)[0]
    assert "concern" not in view["facets"]
    assert "担心" not in str(view)
    assert not stream_perspective.explain(records, NOW, topic="别处")
    assert not stream_perspective.explain(records, NOW + timedelta(days=185))
    assert not stream_perspective.explain(records[3:], NOW)


def test_local_journal_precedes_imported_statements():
    real = entry(1, "我在等山海的证书。", title="decision", topic="", kind="personal") | {
        "key": "memory-1"
    }
    view = stream_perspective.explain([real, *example()[1:]], NOW)[0]
    assert view["origin"] == "personal" and view["current_id"] == 1
    assert "旁听" not in str(view)
    assert view["facets"] == {"expectation": 1}


def test_cli_reports_only_local_evidence(tmp_path, capsys, monkeypatch):
    home = tmp_path / "home"
    file = tmp_path / "notes.json"
    now = datetime.now(UTC)
    file.write_text(
        json.dumps(
            [dict(r, at=(now - timedelta(days=10 - r["id"])).isoformat()) for r in example()]
        ),
        encoding="utf8",
    )
    monkeypatch.setattr(stream_model, "_complete", lambda *a: pytest.fail("unexpected model call"))
    with closing(assistant.workspace(None, home)) as db:
        key = stream.connect(db, "jsonl", file)["digest"]
        stream.connect(db, "jsonl", file, key)
    assert cli.main(["--home", str(home), "stream", "perspective", "--topic", "山海"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["perspectives"][0]["facets"]["premise"] == 1
    assert str(file) not in str(result)


def test_authority_and_notice_binding(monkeypatch):
    seen = []

    def completion(model, port, prompt, data, schema, limit):
        seen.append(data)
        return {
            "适用条件": "旁听",
            "本人情况": "旁听",
            "裁定": "须办",
            "办理原文": "须带一张照片",
            "通知编号": 1,
        }

    monkeypatch.setattr(stream_model, "_complete", completion)
    rows = example()
    rows[3]["text"] = "旁听人员须带一张照片。"
    batch = stream_model.selection(rows, now=NOW)
    result = stream_model.infer(batch, "demo", 12345, "zh")
    assert "照片" in result["suggestion"] and "确认身份" not in result["suggestion"]
    assert seen[0]["本人"] == rows[2]["text"] and "_support" not in str(seen)
    assert set(result["cited_ids"]) == {3, 4, 5}
    assert result["score"] < 75


@pytest.mark.parametrize("value", [True, 3, -1, None, "1", 1.0])
def test_model_cannot_select_invented_sources(value, monkeypatch):
    monkeypatch.setattr(
        stream_model,
        "_complete",
        lambda *args: {
            "适用条件": "A",
            "本人情况": "B",
            "裁定": "须办",
            "办理原文": "需要办事",
            "通知编号": value,
        },
    )
    with pytest.raises(ValueError, match="Invalid scope"):
        stream_model.infer(stream_model.selection(example(), now=NOW), "test", 12345, "zh")


def test_contract_review_has_complete_lineage(monkeypatch):
    calls = []

    def complete(model, port, prompt, data, schema, limit):
        calls.append(data)
        return {"required": True}

    monkeypatch.setattr(stream_model, "_complete", complete)
    stages = contract_demo.run_demo("test", 12345)["stages"]
    assert len(calls) == 1
    assert "不可退款" in str(calls[0]["premises"]) and "前提" in str(calls[0]["premises"])
    assert "_support" not in str(calls[0]) and "立夏" not in str(calls[0]["measures"])
    assert [bool(s["insight"]) for s in stages] == [True, False, False]
    assert all(s["repeat_unchanged"] for s in stages)
    row = stages[0]
    card = row["insight"]
    assert "按月方案" in card["suggestion"] and "48 万" in card["suggestion"]
    assert all(k in card["reason"] for k in ("20→8", "+44%", "21 天", "留足现金"))
    ids = {r["id"] for r in row["evidence"]}
    assert all(i in ids for t in row["trends"] for i, _ in t["_support"])
    assert len(ids) >= 67
