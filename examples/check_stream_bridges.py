"""Run all three upstream producers against a disposable personal workspace.

Install ContextDock and the dependencies of the trusted upstream projects first.
Supply checkout paths or install the projects themselves. No model is required.
"""

import argparse
import asyncio
import json
import sys
from contextlib import chdir, closing
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import assistant, stream

SESSION = "#00001"
QUOTE = "周五前完成手机通知实测和验收，周六提交测试报告。"
RULE = "宣传前必须有手机通知的锁屏实拍。"
TASK = "拍摄"


def check(condition, label):
    if not condition:
        raise RuntimeError(f"Bridge check failed: {label}")


def roots():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docthinker", type=Path, help="Trusted Doc-thinker checkout")
    parser.add_argument("--workplace", type=Path, help="Trusted WorkplaceThinker checkout")
    parser.add_argument("--horizon", type=Path, help="Trusted LongHorizonOS checkout")
    args = parser.parse_args()
    # DocThinker and WorkplaceThinker each contain a docthinker package.
    # Give the explicitly selected producer precedence.
    for folder, module in (
        (args.workplace, "workplace_thinker/harness.py"),
        (args.horizon / "src" if args.horizon else None, "lhos/sdk/observability.py"),
        (args.docthinker, "docthinker/server/research_store.py"),
    ):
        if folder:
            source = folder.expanduser().resolve(strict=True)
            if not (source / module).is_file():
                parser.error(f"Expected checkout containing {module}")
            sys.path.insert(0, str(source))


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def attach(store, kind, path):
    preview = stream.connect(store, kind, path)
    check(preview["records"] == 1, f"{kind} preview count")
    saved = stream.connect(store, kind, path, confirm=preview["digest"])
    check(saved["changed"] == 1, f"{kind} approved import")
    return preview["sample"][0]


def exercise(root, store):
    from docthinker.server.research_store import ResearchStore
    from lhos.sdk.observability import StatusView, TaskView
    from workplace_thinker.harness import WorkplaceInsightHarness

    decision, work, status = (root / f"{name}.json" for name in ("decision", "work", "status"))
    research_dir = root / "research"
    research_dir.mkdir()
    research = ResearchStore(research_dir, boot_id="bridge-test")
    memory = research.create_memory(SESSION, "decision", "演示可用模拟录屏。")
    write(decision, research.export_memories(SESSION))
    first = attach(store, "docthinker", decision)
    research.update_memory(SESSION, memory["id"], expected_revision=1, text=RULE)
    write(decision, research.export_memories(SESSION))
    check(stream.sync(store)[0]["changed"] == 1, "memory update")
    revised = stream.connect(store, "docthinker", decision)["sample"][0]
    check(
        revised["key"] == first["key"]
        and revised["text"] == RULE
        and revised["title"].endswith("v2"),
        "memory identity",
    )
    print("DocThinker · research decision updated in place")

    harness = WorkplaceInsightHarness(enable_memory=False)
    analysis = asyncio.run(
        harness.analyze_information(QUOTE, use_llm=False, use_memory=False, save_to_memory=False)
    )
    write(work, analysis)
    item = attach(store, "workplace", work)
    check(item["text"] == QUOTE, "work evidence")
    print("WorkplaceThinker · one cited observation retained from the offline work graph")

    task = TaskView(TASK, "admitted", "stale", in_repair_frontier=True)
    view = StatusView("手机通知", "ACTIVE", tasks={TASK: task.as_dict()}, ready=[TASK], version=3)
    write(status, view.as_dict())
    attach(store, "horizon", status)
    card = next(c for c in stream.insights(store) if c["kind"] == "verification")
    detail = stream.detail(store, card["key"])
    items = {r["kind"]: r for r in detail["records"]}
    check(set(items) == {"workplace", "horizon", "docthinker"}, "three connected sources")
    check(
        items["horizon"]["title"] == TASK
        and items["workplace"]["text"] == QUOTE
        and items["docthinker"]["text"] == RULE,
        "linked real evidence",
    )
    print("ContextDock · a single review links all three producers with the current rule")
    research.archive_memory(SESSION, memory["id"], expected_revision=2)
    write(decision, research.export_memories(SESSION))
    check(stream.sync(store)[0]["removed"] == 1, "memory withdrawal")
    updated = next(c for c in stream.insights(store) if c["kind"] == "verification")
    check(updated["key"] != card["key"], "stale review retired")
    fresh = stream.detail(store, updated["key"])
    check(
        {r["kind"] for r in fresh["records"]} == {"workplace", "horizon"}, "archived rule excluded"
    )
    print("DocThinker · archiving a decision withdrew it from review")
    view.tasks[TASK] = TaskView(TASK, "admitted", "verified").as_dict()
    view.ready.clear()
    view.verified.append(TASK)
    view.version += 1
    write(status, view.as_dict())
    check(stream.sync(store)[-1]["removed"] == 1, "verification refresh")
    check(not any(c["kind"] == "verification" for c in stream.insights(store)), "obsolete alert")
    print("LongHorizonOS · stale task prompted a review, verified task cleared it")
    for item in stream.sources(store):
        stream.disconnect(store, item["id"])
    check(not stream.sources(store), "disconnect")


if __name__ == "__main__":
    roots()
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        with chdir(root), closing(assistant.workspace(None, root / "home")) as workspace:
            exercise(root, workspace)
    print("PASS · real upstream producers with synthetic records, no model or phone")
