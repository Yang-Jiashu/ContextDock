"""Unified project retrieval and decision summaries are for shared records only."""

import asyncio
import json

import pytest

from contextdock import personal
from contextdock import project_memory as pm
from contextdock.brief import brief
from contextdock.cli import main
from contextdock.context import Context
from contextdock.find import find
from contextdock.memory_rank import rank
from contextdock.server import build_server
from contextdock.store import Store
from contextdock.transfer import export_bundle, import_bundle


@pytest.fixture
def store(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    return Store(project, "author", home=tmp_path / "data")


def flags(store):
    return ["--project", str(store.root), "--home", str(store.path.parent)]


def test_default_glance_looks_past_progress_and_recent_page(store, capsys):
    for i in range(4):
        pm.publish(store, f"Initial rule {i}", kind="decision")
    with pytest.MonkeyPatch.context() as clock:
        clock.setattr(pm, "_now", lambda: "2099-01-01T00:00:00.000+00:00")
        pm.change(store, "correct", 1, 1, body="Amended rule")
    for i in range(24):
        store.write(f"Human update {i}", kind="progress")
    assert main([*flags(store), "--lang", "en", "brief"]) == 0
    result = capsys.readouterr().out
    glance = result.split("## At a glance")[1].split("##")[0]
    assert "Amended rule" in glance and "Initial rule 0" not in result
    assert "Initial rule 1" not in glance
    assert "Initial rule 2" in glance and "Initial rule 3" in glance
    assert "Human update 23" in result
    assert main([*flags(store), "brief", "--limit", "1"]) == 0
    assert "Amended rule" not in capsys.readouterr().out
    assert "Initial rule" not in str(pm.indexed(store, store.read()))


def test_default_note_decisions_across_many_task_events(store):
    for i in range(3):
        store.write(f"Chosen policy {i}", kind="decision")
    for i in range(8):
        task = store.create_task(f"Audit {i}")
        store.change_task(task["id"], "claim")
        store.change_task(task["id"], "finish", "Reviewed")
    store.write("Manual checkpoint", kind="progress")
    summary = brief(pm.brief_state(store), lang="en")
    glance = summary.split("## At a glance")[1].split("##")[0]
    assert glance.count("Chosen policy") == 3
    assert "Manual checkpoint" in summary
    assert "Task #" not in summary and "Audit 7" in summary and "Reviewed" in summary
    assert any("Task #" in n["body"] for n in store.read()["notes"])


def test_mixed_summary_preserves_decision_and_manual_progress(store):
    pm.publish(store, "Release on Friday", kind="decision")
    store.write("Green light", kind="decision")
    store.write("Count attempts", kind="decision")
    store.write("A human made progress", kind="progress")
    for i in range(7):
        pm.publish(store, f"Other project memory {i}")
    summary = brief(pm.brief_state(store), lang="en", max_chars=500)
    assert len(summary) <= 500
    for signal in ("Release on Friday", "Green light", "Count attempts", "A human made progress"):
        assert summary.count(signal) == 1
    assert "Project memory #" not in summary and "Other project memory" not in summary


def test_find_merges_sources_in_all_clients(store, capsys):
    store.write("证书过期，停止上线", kind="blocker", files=["ops.md"], request_id="not-shared")
    pm.publish(store, "证书过期后必须续签", kind="decision", source_note=1)
    result = find(store, "证书过期")
    assert "not-shared" not in str(result)
    hits = {item["source"]: item for item in result["items"]}
    assert hits["memory"]["id"] == hits["note"]["id"] == 1
    assert hits["memory"]["source_note"] == 1 and hits["memory"]["revision"] == 1
    assert hits["note"]["kind"] == "blocker" and hits["note"]["files"] == ["ops.md"]
    assert all(r["matched_terms"] and r["score"] >= pm.DEFAULT_MIN_SCORE for r in result["items"])
    assert main([*flags(store), "find", "证书过期"]) == 0
    assert json.loads(capsys.readouterr().out) == result
    assert main([*flags(store), "context", "find", "证书过期", "--limit", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["items"] == result["items"][:1]
    readonly = Context(store.root, "reader", home=store.path.parent, read_only=True)
    assert readonly.request({"v": 1, "op": "find", "query": "证书过期"})["result"] == result
    server = build_server(store)

    async def exchange():
        _, data = await server.call_tool("context_find", {"query": "证书过期"})
        assert data == result

    asyncio.run(exchange())


def test_find_restricts_retired_and_private_data(store, monkeypatch):
    monkeypatch.setattr(pm, "_now", lambda: "2025-01-01T00:00:00.000+00:00")
    pm.publish(store, "Old payment rate", kind="decision")
    pm.change(store, "correct", 1, 1, body="Current payment rate")
    pm.publish(store, "Archived payment rate")
    pm.change(store, "archive", 2, 1)
    pm.publish(store, "Expired payment rate", valid_until="2025-01-02T00:00:00Z")
    pm.publish(store, "Deleted payment rate")
    pm.change(store, "forget", 4, 1)
    phone = Store(store.root, "phone", home=store.path.parent)
    personal.remember(phone, body="My private payment rate", request_id="one")
    monkeypatch.setattr(pm, "_now", lambda: "2025-02-01T00:00:00.000+00:00")
    assert [r["body"] for r in find(store, "payment rate")["items"]] == ["Current payment rate"]
    assert not find(store, "project memory")["items"]
    assert not find(store, "payment rate", min_score=100)["items"]
    private = Store(store.root, "phone", home=store.path.parent, isolated=True)
    with pytest.raises(ValueError, match="project workspace"):
        find(private, "payment")
    with pytest.raises(ValueError, match="project workspace"):
        pm.brief_state(private)


def test_find_imported_note_includes_original_location(store, tmp_path):
    archive = tmp_path / "transfer.json"
    store.write("Review payment report", kind="handoff")
    export_bundle(store, archive)
    target = Store(tmp_path, "reader", home=tmp_path / "other-home")
    target.write("Different record")
    import_bundle(target, archive)
    hit = find(target, "payment")["items"][0]
    assert hit["id"] == 2 and hit["origin"] == {"project": store.project, "id": 1}


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 21}, {"min_score": True}, {"min_score": float("inf")}]
)
def test_find_checks_inputs_even_on_empty_journal(store, params):
    with pytest.raises(ValueError):
        find(store, "payment", **params)


def test_streaming_recall_has_identical_order_scores_and_fields(store):
    for i in range(29):
        pm.publish(store, f"Payment retries {i}")
    pm.change(store, "correct", 3, 1, body="Payments retry twice")
    pm.change(store, "archive", 9, 1)
    with store._transaction() as db:
        rows = pm.active(db)
    for query in ("payment retries", "revert", "next steps", "p"):
        expected = rank(query, rows, limit=20, min_score=0)
        assert pm.recall(store, query, limit=20, min_score=0)["memories"] == expected


def test_find_prioritizes_content_over_repeated_automatic_transitions(store):
    pm.publish(store, "支付回调最多重试两次", kind="decision")
    store.handoff("支付回调第一次重试通过，请补充边界用例。", to_agent="QA", task_title="支付回调")
    for _ in range(5):
        task = store.change_task(1, "claim")
        last = store.change_task(1, "release", expected_task_version=task["task_version"])
    hits = find(store, "支付回调")["items"]
    assert {h["kind"] for h in hits[:2]} == {"decision", "handoff"}
    assert [h["id"] for h in hits[2:]] == [last["revision"]]
    assert find(store, "支付回调", limit=2)["items"] == hits[:2]
    assert len(store.search("支付回调")["notes"]) >= 11
    # Even many different matching task titles cannot displace authored records.
    for i in range(15):
        store.create_task(f"支付回调 {i}")
    assert find(store, "支付回调", limit=2)["items"] == hits[:2]


def test_find_preserves_manual_imported_and_completed_task_text(store, tmp_path):
    store.create_task("Billing ledger")
    manual = store.write("Task #1 claimed · Billing ledger", kind="progress", files=["other"])
    other = Store(tmp_path, "author", home=tmp_path / "other")
    other.create_task("Billing ledger")
    archive = tmp_path / "transfer.json"
    export_bundle(other, archive)
    import_bundle(store, archive)
    store.change_task(1, "claim")
    done = store.change_task(1, "finish", "Billing ledger reconciled")
    hits = find(store, "ledger")["items"]
    assert {h["id"] for h in hits if "origin" not in h} == {manual["id"], done["revision"]}
    assert [h["origin"]["id"] for h in hits if "origin" in h] == [1]
    assert find(store, "reconciled")["items"][0]["id"] == done["revision"]
