"""Run a disposable personal watch from DocThinker import to human confirmation.

    python examples/attention_demo.py
    python examples/attention_demo.py --serve

The records and worker reply are synthetic. No model, account or phone is needed.
"""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import (
    assistant,
    attention,
    attention_links,
    cli,
    conversations,
    goals,
    memory_links,
    personal,
    reminders,
    worker,
)
from contextdock.store import Store

GOAL = "拍下离开电脑后，手机收到任务完成通知的那一刻"
STEP = "录一段 iPhone 锁屏收到任务通知的实拍视频"
ORIGINAL = "第一版手机通知演示允许用浏览器模拟推送。"
REVISED = "手机通知演示改用 iPhone 真机。关掉 Wi-Fi，用流量锁屏接收任务完成通知。"
REPLY = "按原定标准，浏览器模拟推送的录屏可以用作演示。"


def import_decision(home, revision, text):
    """Preview and approve only the exact synthetic decision written for this run."""
    session = "#00001"
    source = home / "research.json"
    row = {
        "session_id": session,
        "id": "phone-demo",
        "kind": "decision",
        "status": "active",
        "confirmed_by_user": True,
        "revision": revision,
        "text": text,
    }
    page = {"schema_version": 2, "session_id": session, "memories": [row]}
    source.write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    parser = cli.parser()

    def run(action, *args):
        flags = ["--home", str(home), "docthinker", action, str(source)]
        return cli.run(
            parser.parse_args([*flags, "--scope", "research", "--session", session, *args])
        )

    review = run("preview")
    expected = {
        "id": row["id"],
        "kind": row["kind"],
        "version": revision,
        "body": text,
        "valid_until": None,
    }
    if review["target"] != "personal" or review["more"] or review["items"] != [expected]:
        raise RuntimeError("Unexpected DocThinker preview. No import performed.")
    result = run("import", "--confirm", review["digest"])
    (item,) = result["items"]
    print(f"DocThinker · {item['source_id']} v{revision}  {text}")
    return item["memory_id"]


def offline_review(store, step, memory_id):
    """Use the real preview, dispatch and claim path with a scripted local answer."""
    with closing(Store(store.root, "demo-review", home=store.root, isolated=True)) as reviewer:
        fields = {
            "text": "第一镜用浏览器的模拟推送录屏，符合演示标准吗？",
            "agent": reviewer.agent,
            "lang": "zh",
            "thread_id": None,
            "memory_ids": [memory_id],
            "step": step,
        }
        with worker._lease(reviewer, "stdio"):
            preview = conversations.preview(store, **fields)
            if ORIGINAL not in preview["body"]:
                raise RuntimeError("The approved decision is missing from the handoff.")
            turn = conversations.send(
                store, **fields, device="demo", digest=preview["digest"], request_id="review"
            )
            task = reviewer.claim_dispatch()["task"]
            if task["id"] != turn["task_id"]:
                raise RuntimeError("Unexpected task in the demo workspace.")
            reviewer.change_task(
                task["id"], "finish", REPLY, expected_task_version=task["task_version"]
            )


def check(store, watch_id, reason, alert, description):
    detail = attention.detail(store, watch_id=watch_id)
    if detail["reason"] != reason or detail["alert"] != alert:
        raise RuntimeError(f"Unexpected state for {reason}: {detail['reason']}")
    print(f"  {'待核对' if detail['alert'] else '安静'} · {detail['reason']}  {description}")
    return detail


def prepare(home: Path):
    """Populate a new directory and leave the recorded decision open for review."""
    home.mkdir(mode=0o700)
    print("小渡 · 持续关注演示   使用虚构记录和本地预设回复，不会向手机发送推送。")
    source = import_decision(home, 1, ORIGINAL)
    with closing(assistant.workspace(None, home)) as store:
        goal = goals.create(
            store, title=GOAL, steps=[{"title": STEP, "due_at": None}], request_id="goal"
        )
        (idea,) = attention_links.suggest(store, query="通知")
        step = {"goal_id": goal["id"], "item_id": goal["items"][0]}
        if idea["step"] != step or idea["memory"] != {"id": source, "revision": 1}:
            raise RuntimeError("Expected a suggestion linking the goal and DocThinker decision.")
        print(f"从目标和决定中找到共同线索，确认关注「{idea['intent']}」。")
        fields = {
            "intent": idea["intent"],
            "expectation": STEP,
            "step": idea["step"],
            "memory": idea["memory"],
        }
        now = datetime.now(UTC)
        watch = attention.create(
            store, **fields, check_at=(now + timedelta(hours=1)).isoformat(), request_id="watch"
        )
        ident = watch["id"]
        check(store, ident, "awaiting", False, "还没到拍摄时间。")

        # Advance the check by editing the watch. Never change the system clock.
        due = (now - timedelta(minutes=1)).isoformat()
        watch = attention.edit(
            store, **fields, watch_id=ident, expected_revision=watch["revision"], check_at=due
        )
        check(store, ident, "missing", True, "提前到现在核对，还没看到完成确认。")
        offline_review(store, step, source)
        check(store, ident, "reply_ready", True, f"收到预设回复「{REPLY}」仍需本人确认。")

        if import_decision(home, 2, REVISED) != source:
            raise RuntimeError("The revision did not update the original decision.")
        check(store, ident, "memory_changed", True, "关联的决定从 v1 改为 v2。")
        preference = personal.remember(
            store,
            body="开场直接展示真实使用场景，让观众看到手机状态栏的蜂窝网络标志。",
            kind="preference",
            request_id="style",
        )
        memory_links.link(
            store,
            source=preference["id"],
            target=source,
            kind="related",
            source_revision=1,
            target_revision=2,
        )
        fields["memory"] = {"id": source, "revision": 2}
        attention.edit(
            store, **fields, watch_id=ident, expected_revision=watch["revision"], check_at=due
        )
        detail = check(store, ident, "reply_stale", True, "已确认新标准，旧回复只保留在历史里。")
        history = conversations.history(store)[0]["turns"][-1]
        if not history.get("stale") or history["answer"] != REPLY or REPLY in str(detail):
            raise RuntimeError("The old reply must remain in history only.")
        for item in detail["evidence"]:
            print(f"    {item['reason']} · {item['text']}")
        return detail


def main():
    parser = argparse.ArgumentParser(description="用临时个人空间演示小渡的持续关注。")
    parser.add_argument("--serve", action="store_true", help="打开本机网页，手动确认演示步骤")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="contextdock-demo-") as tmp:
        home = Path(tmp) / "personal-demo"
        entry = prepare(home)
        if args.serve:
            print("打开「今天」的提醒，展开「判断依据」。到「目标」勾选实拍步骤，再回到「今天」。")
            print("演示空间将在退出时删除。请勿输入个人资料或连接真实账号。", flush=True)
            return cli.main(
                ["--home", str(home), "--lang", "zh", "personal", "--open", "--hours", "1"]
            )
        with closing(assistant.workspace(None, home)) as store:
            reminders.set_done(store, item_id=entry["step"]["item_id"], done=True)
            check(store, entry["id"], "step_done", False, "模拟本人确认拍摄完成，提醒撤下。")
    print("演示结束，临时空间已清理。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
