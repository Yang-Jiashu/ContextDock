"""Project decisions may appear in Markdown, never in the underlying journal."""

import asyncio
import json

import pytest

from contextdock import personal, project_memory
from contextdock.cli import main
from contextdock.context import Context
from contextdock.server import build_server
from contextdock.store import Store


@pytest.fixture
def project(tmp_path):
    return Store(tmp_path, "author", home=tmp_path / "data")


def render(project, **params):
    reader = Context(project.root, "reader", home=project.path.parent, read_only=True)
    return reader.request({"v": 1, "op": "brief", "lang": "en", **params})["result"]["markdown"]


@pytest.mark.parametrize(("lang", "title"), [("en", "At a glance"), ("zh", "交接重点")])
def test_cli_glance_features_current_decision_after_five_corrections(project, capsys, lang, title):
    project_memory.publish(project, "Initial policy", kind="decision")
    for version in range(1, 6):
        project_memory.change(project, "correct", 1, version, body=f"支付失败最多重试 {version} 次")
    flags = ["--project", str(project.root), "--home", str(project.path.parent), "--lang", lang]
    assert main([*flags, "brief", "--max-chars", "500"]) == 0
    result = capsys.readouterr().out.strip()
    glance = result.split(f"## {title}\n")[1].split("\n## ")[0]
    assert len(result) <= 500
    assert "支付失败最多重试 5 次" in glance and "#1 v6" in glance
    assert "Project memory #" not in result
    assert len(project.read()["notes"]) == 6
    assert "Initial policy" not in result and "重试 4 次" not in result
    assert "支付失败" not in str(project.read())


def test_brief_respects_window_snapshot_and_scope(project):
    phone = Store(project.root, "phone", home=project.path.parent)
    personal.remember(phone, body="Private rule", kind="decision", request_id="test")
    project_memory.publish(project, "Current payment policy", kind="decision")
    for i in range(3):
        project_memory.publish(project, f"Unrelated note {i}")
    project.write("Review tests", kind="handoff", to_agent="reader")
    project.write("Integration pending", kind="progress")
    assert "Current payment policy" not in render(project, limit=2)
    summary = render(project, max_chars=500)
    assert "Current payment policy" in summary and "Review tests" in summary
    assert "Unrelated" not in summary and "Private rule" not in summary
    assert "Integration pending" in render(project).split("## Recent updates")[1]
    snapshot = project.read()
    assert "Current payment policy" not in str(project_memory.indexed(project, snapshot))
    project_memory.change(project, "correct", 1, 1, body="Revised policy")
    assert "Revised policy" not in str(
        project_memory.indexed(project, snapshot, include_decision=True)
    )


def test_retired_decisions_never_reappear_in_brief(project, monkeypatch):
    monkeypatch.setattr(project_memory, "_now", lambda: "2025-01-01T00:00:00.000+00:00")
    project_memory.publish(project, "Keep this", kind="decision")
    project_memory.publish(project, "Archived rule", kind="decision")
    project_memory.change(project, "archive", 2, 1)
    project_memory.publish(project, "Deleted rule", kind="decision")
    project_memory.change(project, "forget", 3, 1)
    project_memory.publish(
        project, "Time limited rule", kind="decision", valid_until="2025-01-02T00:00:00Z"
    )
    assert "Time limited rule" in render(project)
    monkeypatch.setattr(project_memory, "_now", lambda: "2025-01-02T00:00:00.000+00:00")
    summary = render(project)
    assert "Keep this" in summary
    assert all(
        text not in summary for text in ("Time limited rule", "Archived rule", "Deleted rule")
    )


def test_mcp_brief_tool_and_json_resource_are_distinct(project):
    project_memory.publish(project, "Decided today " + "x" * 900, kind="decision")
    server = build_server(project)

    async def read():
        tool = await server.call_tool("context_brief", {"max_chars": 500})
        summary = tool[0][0].text
        assert len(summary) <= 500 and "Decided today" in summary and "…" in summary
        (resource,) = await server.read_resource("contextdock://project/brief")
        payload = json.loads(resource.content)
        assert "Decided today" not in str(payload)
        assert payload["project_memories"] == [{"id": 1, "revision": 1}]

    asyncio.run(read())


def test_progress_from_another_project_cannot_select_a_local_decision(project):
    project_memory.publish(project, "Local decision", kind="decision")
    event = project.write("Project memory #1 · v1 · published", kind="progress")
    state = project.read(limit=1)
    state["notes"][0]["origin"] = {"project": "external", "id": event["id"]}
    indexed = project_memory.indexed(project, state, include_decision=True)
    assert "brief_decision" not in indexed
    assert state["notes"] == indexed["notes"]


def test_manual_lookalike_cannot_select_a_decision_outside_the_window(project):
    project_memory.publish(project, "Private release timetable", kind="decision")
    project.write("Project memory #1 · v1 · published", kind="progress")
    assert "Private release timetable" not in render(project, limit=1)
    assert "Private release timetable" in render(project)


def test_existing_v200_events_still_render_and_can_be_corrected(project):
    project_memory.publish(project, "Legacy decision", kind="decision")
    with project._transaction(write=True) as db:
        db.execute("DROP TABLE project_memory_events")
    assert "Legacy decision" in render(project)
    project_memory.change(project, "correct", 1, 1, body="Updated decision")
    latest = render(project)
    assert "Updated decision" in latest and "Legacy decision" not in latest
    assert "Project memory #" not in latest
