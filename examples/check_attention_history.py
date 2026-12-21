"""Check pinned evidence beyond the recent discovery window after reopening the app.

Run against an installed wheel. Timings cover warm local calls, not end-to-end
latency. Only correctness is a gate. Uses synthetic data and no external model.
"""

import json
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from contextdock import (
    __version__,
    assistant,
    attention,
    attention_links,
    goals,
    memory_lifecycle,
    memory_links,
    personal,
    reminders,
)


def timing(fn):
    fn()
    samples = []
    for _ in range(15):
        start = perf_counter()
        fn()
        samples.append((perf_counter() - start) * 1000)
    return round(statistics.median(samples), 1)


def run(home):
    app = assistant.workspace(None, home)
    first = personal.remember(
        app, body="验收现场必须提供真机通知实拍", kind="decision", request_id="source"
    )["id"]
    support = personal.remember(app, body="客户上次要求保留原始录像", request_id="record")["id"]
    memory_links.link(
        app, source=support, target=first, kind="supports", target_revision=1, source_revision=1
    )
    task = goals.create(
        app,
        title="发布前验收",
        steps=[{"title": "实拍蜂窝网络锁屏结果", "due_at": None}],
        request_id="goal",
    )
    watch = attention.create(
        app,
        intent="准备验收",
        expectation="真机通知实拍录像",
        check_at="2001-01-01T08:05+08:00",
        request_id="watch",
        step={"goal_id": task["id"], "item_id": task["items"][0]},
        memory={"id": first, "revision": 1},
    )
    with personal._private(app, write=True) as db:
        for num in range(10_000):
            personal._remember(
                db,
                body=f"无关的日常信息 · 办公室采购成本与排期 {num}",
                request_id="noise" + str(num),
            )
    app.close()
    app = assistant.workspace(None, home)

    def detail():
        return attention.detail(app, watch_id=watch["id"])

    initial = detail()
    assert initial["alert"] and initial["reason"] == "missing"
    assert {r["reason"] for r in initial["evidence"]} == {"linked", "supports"}
    assert len(initial["evidence"]) == 3
    assert not attention_links.suggest(app, query="验收录像")
    times = {
        k: timing(v)
        for k, v in [
            ("list", lambda: attention.list_watches(app)),
            ("detail", detail),
            ("suggest", lambda: attention_links.suggest(app, query="验收录像")),
        ]
    }
    memory_lifecycle.revise(
        app,
        memory_id=first,
        expected_revision=1,
        body="现场验收改用双机位录制",
        kind="decision",
        valid_until=None,
    )
    revised = detail()
    assert revised["reason"] == "memory_changed"
    assert "双机位" in str(revised) and "上次要求" not in str(revised)
    reminders.set_done(app, item_id=task["items"][0], done=True)
    assert not detail()["alert"] and detail()["reason"] == "step_done"
    print(
        json.dumps(
            {
                "application": __version__,
                "attention": attention.VERSION,
                "synthetic_memories": 10002,
                "median_ms_warm_15": times,
                "retained_originals": ["goal", "decision", "support"],
                "changed_record": "memory_changed",
                "withdrawn_after_confirmation": True,
            },
            ensure_ascii=False,
        )
    )
    app.close()


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp) / "data")
