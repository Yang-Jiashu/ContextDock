"""CLI, JSON Lines and MCP share the same optimistic locks and recall policy."""

import asyncio
import io
import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from contextdock.cli import main
from contextdock.server import build_server
from contextdock.store import Store


@pytest.fixture
def cli(tmp_path, capsys):
    def invoke(*args, code=0, machine="A"):
        root = tmp_path / machine / "project"
        root.mkdir(parents=True, exist_ok=True)
        args = ["--project", root, "--home", root.parent / "data", "--agent", "qa", *args]
        assert main(list(map(str, args))) == code
        out, err = capsys.readouterr()
        if not out:
            assert code and err
            return err
        return json.loads(out)

    return invoke


def test_guard_across_clients(cli, tmp_path):
    for name in ("first", "second"):
        assert cli("task", "create", name)["task_version"] == 1
    task = cli("task", "claim", 1, "--task-version", 1)
    assert (task["revision"], task["task_version"]) == (3, 2)
    stale = cli("context", "finish", 1, "ok", "--task-version", 1, code=1)["error"]
    assert stale["code"] == "task_changed"
    assert (stale["task_id"], stale["task_version"], stale["revision"]) == (1, 2, 3)
    assert "2" in cli("task", "finish", 1, "ok", "--revision", 2, code=1)
    store = Store(tmp_path / "A" / "project", "qa", home=tmp_path / "A" / "data")
    mcp = build_server(store)

    async def exchange():
        with pytest.raises(ToolError):
            await mcp.call_tool(
                "task_finish", {"task_id": 1, "summary": "no", "expected_task_version": True}
            )
        _, done = await mcp.call_tool(
            "task_finish", {"task_id": 1, "summary": "ok", "expected_task_version": 2}
        )
        assert done["task_version"] == 3

    asyncio.run(exchange())
    legacy = cli("context", "claim", 2, "--revision", 2)["result"]["task"]
    assert legacy["task_version"] == 2
    assert cli("task", "finish", 2, "ok", "--revision", legacy["revision"])["status"] == "done"


def test_recall_cli_and_mcp(cli, tmp_path):
    cli("memory", "publish", "支付失败后最多重试两次", "--kind", "decision")
    hit = cli("memory", "recall", "付款失败", "--min-score", 1.5)["result"]["memories"][0]
    assert hit["matched_terms"] and hit["alias_matches"]
    assert not cli("memory", "recall", "付款失败", "--min-score", 1000)["result"]["memories"]
    assert not cli("memory", "recall", "支付", "--min-score", "nan", code=1)["ok"]
    mcp = build_server(Store(tmp_path / "A" / "project", "cli", home=tmp_path / "A" / "data"))

    async def exchange():
        for invalid in (True, -1, None, "0"):
            with pytest.raises(ToolError):
                await mcp.call_tool("memory_recall", {"query": "支付", "min_score": invalid})
        _, result = await mcp.call_tool("memory_recall", {"query": "支付", "min_score": 0})
        assert result["memories"][0]["matched_terms"]

    asyncio.run(exchange())


def test_jsonl_required_guard(tmp_path, monkeypatch, capsys):
    messages = [
        {"op": "describe"},
        {"op": "claim", "task_id": 1},
        {"op": "claim", "task_id": 1, "task_version": True},
        {"op": "memory_recall", "query": "x", "min_score": False},
        {"op": "memory_recall", "query": "x", "min_score": 0},
    ]
    raw = "\n".join(json.dumps({"v": 1, **m}) for m in messages)
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    assert (
        main(["--home", str(tmp_path / "data"), "--project", str(tmp_path), "context", "stdio"])
        == 0
    )
    results = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["ok"] for r in results] == [True, False, False, False, True]
    ops = results[0]["result"]["operations"]
    assert "task_version" in ops["claim"]["require_one_of"]
    assert "min_score" in ops["memory_recall"]["optional"]


def test_portable_cli_and_reviewed_json(tmp_path, cli, monkeypatch):
    monkeypatch.setattr("contextdock.cli._passphrase", lambda *a, **kw: "public fixture only")
    cli("memory", "publish", "Release on Tuesday", "--kind", "decision")
    cli("memory", "correct", 1, "Release on Friday", "--revision", 1)
    snapshot = tmp_path / "move.enc"
    bundle = tmp_path / "share.json"
    assert cli("project", "backup", snapshot)["revisions"] == 2
    assert cli("project", "restore", snapshot, "--dry-run", machine="B")["memories"] == 1
    assert not (tmp_path / "B" / "data").exists()
    assert not list((tmp_path / "B" / "project").iterdir())
    assert cli("project", "restore", snapshot, machine="B")["revisions"] == 2
    assert (
        cli("memory", "history", 1, machine="B")["result"] == cli("memory", "history", 1)["result"]
    )
    cli("export", bundle, "--full", machine="B")
    preview = cli("import", bundle, "--dry-run", machine="C")
    assert preview["memories"] == 1 and preview["revisions"] == 2
    cli("import", bundle, "--confirm", "0" * 64, machine="C", code=1)
    assert (
        cli("import", bundle, "--confirm", preview["sha256"], machine="C")["revisions_imported"]
        == 2
    )
    assert cli("import", bundle, machine="C")["revisions_imported"] == 0
    legacy = tmp_path / "notes.json"
    cli("export", legacy, "--notes-only")
    assert "memories" not in json.loads(legacy.read_text(encoding="utf-8"))
