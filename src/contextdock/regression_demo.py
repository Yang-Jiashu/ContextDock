"""An isolated search regression handed between two scripted MCP clients."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from .demo import call, client
from .language import language

_NOTES = ("trip", "camera", "tickets")
_CASES = (("", ()), ("cam", ("camera",)), ("xyz", ()))


def _search(query):
    return tuple(note for note in _NOTES if query in note)


def _fixed_search(query):
    return _search(query) if query else ()


def _verify(zh):
    # The two implementations and all test inputs are local, never taken from shared text.
    before = after = 0
    label = "预期" if zh else "expected"
    for query, expected in _CASES:
        old, new = _search(query), _fixed_search(query)
        before += old == expected
        after += new == expected
        print(f'     "{query}"  {len(old)} -> {len(new)}  ({label} {len(expected)})')
    total = len(_CASES)
    if before == total or after != total:
        raise ValueError("Search regression did not reproduce or the fix failed.")
    if zh:
        return f"回归测试通过数从 {before}/{total} 变为 {after}/{total}。"
    return f"Passing regression tests went from {before}/{total} to {after}/{total}."


async def _demo(root, zh):
    (root / "demo").mkdir()
    async with client(root, "editor") as editor, client(root, "qa") as qa:
        hits = len(_search(""))
        body = (
            f"空关键词返回了全部 {hits} 条笔记，预期为 0 条。请同时复查正常搜索和无匹配搜索。"
            if zh
            else f"Empty search returned all {hits} notes. Expected 0. Also check a hit and a miss."
        )
        sent = await call(
            editor,
            "context_handoff",
            body=body,
            task_title="验证搜索修复" if zh else "Verify the search fix",
            to_agent="qa",
        )
        print(f"1/3  editor -> qa  #{sent['task']['id']}  {sent['task']['title']}", flush=True)

        # Discover the task in the receiving client's own queue, without passing its ID.
        queue = await call(qa, "task_list", status="open", to_agent="qa")
        (task,) = queue["tasks"]
        record = await call(qa, "context_get", record_type="task", record_id=task["id"])
        if task != sent["task"] or record["note"] != sent["note"] or record["note"]["body"] != body:
            raise ValueError("Handoff mismatch.")
        claim = await call(qa, "task_claim", task_id=task["id"], expected_revision=task["revision"])
        label = "收到交接" if zh else "received"
        print(f"2/3  qa  {label}  {record['note']['body']}")
        print(
            "     修复方式为跳过空关键词。下表对比修复前后的结果数。"
            if zh
            else "     Skip empty queries. Compare the hit counts before and after the fix."
        )
        summary = _verify(zh)
        await call(
            qa,
            "task_finish",
            task_id=task["id"],
            expected_revision=claim["revision"],
            summary=summary,
        )

        receipt = await call(
            editor, "context_get", record_type="note", record_id=sent["note"]["id"]
        )
        done = receipt["task"]
        if (
            done["id"] != task["id"]
            or done["owner"] != "qa"
            or done["status"] != "done"
            or done["summary"] != summary
        ):
            raise ValueError("Completion mismatch.")
        label = "读回结果" if zh else "read back"
        print(f"3/3  editor  {label}  #{done['id']}  {done['summary']}")


def run_demo(lang: str | None = None):
    zh = language(lang) == "zh"
    print(
        "离线示例 · 两个 MCP 客户端按脚本交接临时项目，无需模型。"
        if zh
        else "Offline example with two scripted MCP clients, a temporary project and no model.",
        flush=True,
    )
    try:
        with TemporaryDirectory() as directory:
            asyncio.run(_demo(Path(directory), zh))
    except Exception as exc:
        # Async stdio clients may wrap a failed check in nested exception groups.
        raise ValueError(
            "未能验证搜索修复或交接结果。" if zh else "Could not verify the fix or its handoff."
        ) from exc
