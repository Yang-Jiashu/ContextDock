"""Run two MCP clients against a temporary project. No model or API key needed."""

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .language import language


@asynccontextmanager
async def client(root, agent):
    prefix = [] if getattr(sys, "frozen", False) else ["-P", "-m", "contextdock"]
    server = StdioServerParameters(
        command=sys.executable,
        args=[
            *prefix,
            "--home",
            str(root / "state"),
            "--project",
            str(root / "demo"),
            "--agent",
            agent,
            "serve",
        ],
        env={"PYTHONUTF8": "1"},
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


async def call(client, name, **args):
    result = await client.call_tool(name, args)
    if result.isError or result.structuredContent is None:
        raise RuntimeError(f"{name} failed: {result.content}")
    return result.structuredContent


async def demo(root, zh):
    (root / "demo").mkdir()
    async with client(root, "codex") as codex, client(root, "claude") as claude:
        task = await call(
            codex,
            "task_create",
            title=("补充空输入的回归测试" if zh else "Add a regression test for empty input"),
        )
        await call(
            codex,
            "context_write",
            kind="handoff",
            body=(
                "解析器现在拒绝空输入，请补一条回归测试。"
                if zh
                else "The parser rejects empty input now. Please add a regression test."
            ),
            files=["src/parser.py"],
            to_agent="claude",
        )
        context = await call(claude, "context_read")
        note = next(n for n in context["notes"] if n["to_agent"] == "claude")
        print(f"{note['agent']} -> {note['to_agent']}  {note['body']}")
        claimed = await call(claude, "task_claim", task_id=task["id"])
        action = "领取任务" if zh else "claimed task"
        print(f"{claimed['owner']} {action} #{task['id']}  {task['title']}")
        await call(
            claude,
            "task_finish",
            task_id=task["id"],
            summary=("示例回执，已覆盖空输入。" if zh else "Demo result: empty input is covered."),
        )
        result = (await call(codex, "context_read"))["tasks"][0]
        sees = "看到任务状态" if zh else "sees task status"
        print(f"codex {sees} {result['status']}  {result['summary']}")


def run_demo(show_board: bool = False, lang: str | None = None):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        asyncio.run(demo(root, language(lang) == "zh"))
        if show_board:
            from .board import serve
            from .store import Store

            journal = Store(root / "demo", "human", home=root / "state")
            serve(journal, 0)
