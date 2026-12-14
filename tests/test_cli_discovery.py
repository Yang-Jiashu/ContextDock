"""Test opt-in CLI presentation and the read-only search adapters."""

import asyncio
import json

import pytest

from contextdock.cli import main
from contextdock.server import build_server
from contextdock.store import Store


@pytest.fixture
def command(tmp_path, capsys):
    def invoke(*argv, code=0):
        assert main(["--project", str(tmp_path), "--home", str(tmp_path / "home"), *argv]) == code
        return json.loads(capsys.readouterr().out)

    return invoke


def test_unified_search_on_cli_context_and_mcp(command, tmp_path):
    command("write", "证书过期导致支付失败", "--kind", "blocker")
    command("memory", "publish", "支付失败最多重试两次", "--kind", "decision")
    result = command("find", "支付失败")
    assert {i["source"] for i in result["items"]} == {"note", "memory"}
    assert command("context", "find", "支付失败")["result"] == result
    assert command("context", "find", "支付失败", "--min-score", "100")["result"]["items"] == []
    server = build_server(Store(tmp_path, "qa", home=tmp_path / "home"))

    async def run():
        tools = {t.name: t for t in await server.list_tools()}
        assert tools["context_find"].annotations.readOnlyHint
        _, data = await server.call_tool("context_find", {"query": "支付失败"})
        assert data == result

    asyncio.run(run())


def test_conflicts_revision_and_display(command):
    task = command("--envelope", "task", "create", "one", "--file", "one.py")["result"]
    commanded = command("--local-time", "task", "list")["tasks"][0]
    assert commanded["updated_at"] == task["updated_at"]
    assert "updated_at_local" in commanded
    command("task", "claim", "1")
    command("task", "create", "two", "--file", "./one.py")
    conflict = command("--envelope", "task", "claim", "2", code=1)["error"]
    assert "--allow-overlap" in conflict["message"]
    command("task", "claim", "2", "--allow-overlap")
    assert len(command("conflicts")["conflicts"][0]["tasks"]) == 2
    stale = command("--envelope", "task", "release", "1", "--task-version", "1", code=1)
    assert stale["error"]["task_version"] == 2
    command("memory", "publish", "First")
    command("memory", "correct", "1", "Second", "--revision", "1")
    memory = command("memory", "archive", "1", "--revision", "1", code=1)["error"]
    assert memory["code"] == "memory_changed" and memory["current_revision"] == 2
    assert "Second" not in str(memory)
    assert command("maintain", "--reindex")["indexed_memories"] == 1


def test_os_errors_are_safe(tmp_path, capsys):
    assert main(["--lang", "zh", "--project", str(tmp_path / "private-name"), "info"]) == 1
    msg = capsys.readouterr().err
    assert "找不到" in msg and "private-name" not in msg and "WinError" not in msg
