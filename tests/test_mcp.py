"""Integration tests against real stdio servers, isolated from the user's database."""

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from contextdock import __version__


@asynccontextmanager
async def connect(home: Path, project: Path, agent: str):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "contextdock", "--project", str(project), "--agent", agent, "serve"],
        env={"CONTEXTDOCK_HOME": str(home), "PYTHONUTF8": "1"},
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        handshake = await session.initialize()
        assert handshake.serverInfo.name == "ContextDock"
        assert handshake.serverInfo.version == __version__
        yield session


async def call(session, name, **args):
    result = await session.call_tool(name, args)
    assert not result.isError, (name, result.content)
    assert isinstance(result.structuredContent, dict), (name, result.content)
    return result.structuredContent


def test_context_shared_persistent_and_scoped(tmp_path):
    home = tmp_path / "store"
    project = tmp_path / "one" / "same name"
    other = tmp_path / "two" / "same name"
    for path in (project, other):
        path.mkdir(parents=True)

    async def scenario():
        async with (
            connect(home, project, "codex") as writer,
            connect(home, project, "claude") as reader,
        ):
            available = {tool.name for tool in (await reader.list_tools()).tools}
            assert {
                "context_read",
                "context_write",
                "context_search",
                "task_create",
                "task_claim",
                "task_release",
                "task_finish",
            } <= available
            first = await call(writer, "context_write", body="旧记录")
            checkpoint = await call(reader, "context_read")
            assert first["id"] in {note["id"] for note in checkpoint["notes"]}
            payload = {
                "kind": "handoff",
                "body": "修改完成。\n请验证中文检索与迁移。",
                "files": ["src/index.py"],
                "to_agent": "claude",
            }
            written = await call(writer, "context_write", **payload)
            assert written["agent"] == "codex"
            delta = await call(reader, "context_read", after=checkpoint["revision"])
            assert delta["revision"] > checkpoint["revision"]
            assert [note["id"] for note in delta["notes"]] == [written["id"]]
            for key, value in payload.items():
                assert delta["notes"][0][key] == value
            hits = await call(reader, "context_search", query="中文检索")
            assert [note["id"] for note in hits["notes"]] == [written["id"]]
            await call(reader, "task_create", title="迁移校验")

        # No server stays alive between sessions. A new process must read durable data.
        async with connect(home, project, "claude") as restored:
            state = await call(restored, "context_read")
            assert written["id"] in {note["id"] for note in state["notes"]}
            assert [task["title"] for task in state["tasks"]] == ["迁移校验"]

        # Projects can have the same basename and agent, and use the same store root.
        async with connect(home, other, "claude") as isolated:
            state = await call(isolated, "context_read")
            assert state["notes"] == []
            assert state["tasks"] == []
            assert (await call(isolated, "context_search", query="迁移"))["notes"] == []

    asyncio.run(scenario())


def test_claim_race_and_failed_operations(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    home = tmp_path / "store"

    async def scenario():
        async with (
            connect(home, project, "codex") as codex,
            connect(home, project, "claude") as claude,
        ):
            bad = await codex.call_tool("context_write", {"kind": "invalid", "body": "rejected"})
            assert bad.isError
            assert (await call(claude, "context_read"))["notes"] == []

            task = await call(codex, "task_create", title="同步接口文档")
            assert task["status"] == "open"
            args = {"task_id": task["id"]}
            sessions = {"codex": codex, "claude": claude}
            claims = await asyncio.gather(
                *(client.call_tool("task_claim", args) for client in sessions.values())
            )
            assert sum(not result.isError for result in claims) == 1
            (owner,) = (name for name, result in zip(sessions, claims) if not result.isError)
            (next_owner,) = (name for name in sessions if name != owner)
            winner, loser = sessions[owner], sessions[next_owner]
            snapshot = await call(loser, "context_read")
            assert snapshot["tasks"][0]["owner"] == owner
            assert snapshot["tasks"][0]["status"] == "claimed"
            assert (await loser.call_tool("task_release", args)).isError
            assert (await loser.call_tool("task_finish", {**args, "summary": "错误提交"})).isError
            released = await call(winner, "task_release", **args)
            assert released["status"] == "open"
            assert (await call(loser, "task_claim", **args))["owner"] == next_owner
            await call(loser, "task_finish", **args, summary="接口文档已同步")
            current = (await call(winner, "context_read"))["tasks"][0]
            assert current["status"] == "done"
            assert current["summary"] == "接口文档已同步"

    asyncio.run(scenario())


def test_wait_resource_and_retries(tmp_path):
    import json

    home = tmp_path / "state"

    async def scenario():
        async with (
            connect(home, tmp_path, "codex") as writer,
            connect(home, tmp_path, "cursor") as reader,
        ):
            wait = asyncio.create_task(call(reader, "context_wait", after=0, timeout_seconds=5))
            await asyncio.sleep(0.2)
            payload = {"body": "重试只写一次", "kind": "decision", "request_id": "retry-1"}
            original = await call(writer, "context_write", **payload)
            assert original == await call(writer, "context_write", **payload)
            assert (await wait)["notes"] == [original]
            brief = await reader.read_resource("contextdock://project/brief")
            assert json.loads(brief.contents[0].text)["notes"] == [original]
            task = await call(writer, "task_create", title="分页查询任务")
            assert (await call(reader, "task_list", status="open"))["tasks"] == [task]

    asyncio.run(scenario())


def test_short_context_tool(tmp_path):
    async def scenario():
        async with connect(tmp_path / "data", tmp_path, "codex") as client:
            await call(
                client, "context_write", body="Keep the pagination cursor stable.", kind="decision"
            )
            result = await client.call_tool("context_brief", {"max_chars": 500})
            assert not result.isError
            assert "pagination" in result.content[0].text
            assert len(result.content[0].text) <= 500

    asyncio.run(scenario())


def test_handoff_task_overlap_and_filtered_readback(tmp_path):
    import subprocess

    project = tmp_path / "project"
    project.mkdir()
    home = tmp_path / "store"
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "parser.py").write_text("NO_FILE_CONTENT_ON_WIRE", encoding="utf-8")
    subprocess.run(["git", "add", "parser.py"], cwd=project, check=True)

    async def scenario():
        async with (
            connect(home, project, "codex") as writer,
            connect(home, project, "claude") as reader,
        ):
            inventory = {tool.name: tool for tool in (await reader.list_tools()).tools}
            assert inventory["task_conflicts"].annotations.readOnlyHint
            assert not inventory["context_handoff"].annotations.readOnlyHint
            preview = await call(writer, "context_checkpoint", dry_run=True)
            assert preview["files"] == ["parser.py"] and not preview["written"]
            assert (await call(reader, "context_read"))["revision"] == 0
            assert (await call(writer, "context_checkpoint"))["written"]
            assert not (await call(reader, "context_checkpoint"))["written"]
            payload = {
                "body": "支付接口，API 需要回归测试",
                "files": ["./parser.py"],
                "task_title": "Test parser",
                "to_agent": "claude",
                "request_id": "parser-1",
            }
            first = await call(writer, "context_handoff", **payload)
            assert await call(writer, "context_handoff", **payload) == first
            result = await call(
                reader,
                "context_search",
                query="测试 api",
                match_all=True,
                file="parser.py",
                agent="codex",
                to_agent="claude",
                kind="handoff",
            )
            assert result["notes"] == [first["note"]]
            task = first["task"]
            assert task["handoff_id"] == first["note"]["id"]
            by_id = await call(reader, "context_get", record_type="task", record_id=task["id"])
            assert by_id == {**first, "conflicts": []}
            assert (await call(reader, "task_list", to_agent="claude"))["tasks"] == [task]
            await call(reader, "task_claim", task_id=task["id"])
            other = await call(
                writer, "task_create", title="Update parser", files=["parser.py"], request_id="2"
            )
            overlap = await call(writer, "task_conflicts", files=["parser.py"])
            assert overlap["conflicts"][0]["id"] == task["id"]
            assert (await writer.call_tool("task_claim", {"task_id": other["id"]})).isError
            assert not (await call(writer, "task_list", owner="codex"))["tasks"]
            await call(reader, "task_finish", task_id=task["id"], summary="通过")
            await call(writer, "task_claim", task_id=other["id"])
            state = await call(reader, "context_read")
            assert "NO_FILE_CONTENT_ON_WIRE" not in str(state)
            assert state["tasks"][0]["owner"] == "codex"

    asyncio.run(scenario())
