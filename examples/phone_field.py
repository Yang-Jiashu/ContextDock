"""Two-phone field run on a private Tailscale network. No model accounts needed.

Run from a trusted checkout with ContextDock installed. The operator must verify
cellular access and actual lock-screen delivery separately. Do not log stdout:
it includes temporary access codes and the computer's private address.
"""

import argparse
import json
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import urlsplit

from contextdock.remote import serve_remote
from contextdock.store import Store
from contextdock.webpush import PushSender

TASKS = (("field-a", "A · 14 + 27", "41"), ("field-b", "B · 92 - 35", "57"))
PROVIDERS = ("Apple Web Push", "Google FCM")


class FieldSender(PushSender):
    """Report provider acceptance only. Do not retain payloads, URLs or keys."""

    def __init__(self):
        super().__init__("https://github.com/Yang-Jiashu/ContextDock")
        self.lock = Lock()
        self.events = []

    def send(self, subscription, payload, *, ttl=300):
        outcome = super().send(subscription, payload, ttl=ttl)
        host = urlsplit(subscription["endpoint"]).hostname
        provider = (
            PROVIDERS[0]
            if host == "web.push.apple.com" or host.endswith(".web.push.apple.com")
            else PROVIDERS[1]
            if host == "fcm.googleapis.com"
            else "other"
        )
        task = payload.get("task_id")
        with self.lock:
            self.events.append(
                {
                    "at": datetime.now(UTC).isoformat(),
                    "task": task,
                    "provider": provider,
                    "status": outcome,
                }
            )
        print(f"{provider} · {task or 'test'} · {outcome}", flush=True)
        return outcome


class FieldStore(Store):
    """Only count dispatches authorized by separate paired sessions."""

    def __init__(self, folder):
        project = Path(folder) / "field"
        project.mkdir()
        super().__init__(project, "phone", home=Path(folder) / "data")
        self.dispatched = {}
        for agent, title, _ in TASKS:
            self.create_task(title, to_agent=agent)

    def route_task(self, task_id, revision, *, device=None, **kwargs):
        row = super().route_task(task_id, revision, device=device, **kwargs)
        if device and task_id in (1, 2):
            self.dispatched[task_id] = device
        return row

    def report(self, sender):
        with sender.lock:
            events = sender.events.copy()
        tasks = []
        for task_id, (agent, title, value) in enumerate(TASKS, 1):
            row = self.get("task", task_id)["task"]
            tasks.append(
                {
                    "task": task_id,
                    "worker": agent,
                    "completed": (
                        row["status"] == "done"
                        and row["owner"] == agent
                        and row["summary"] == f"{title} = {value}"
                    ),
                    "accepted_by": [
                        provider
                        for provider in PROVIDERS
                        if any(
                            e["task"] == task_id
                            and e["provider"] == provider
                            and e["status"] == "sent"
                            for e in events
                        )
                    ],
                }
            )
        return {
            "two_dispatch_sessions": len(set(self.dispatched.values())) == 2,
            "tasks": tasks,
            "provider_events": events,
            "cellular_network": "requires_device_observation",
            "lock_screen_delivery": "requires_device_observation",
            "notification_opened_correct_result": "requires_device_observation",
        }


def adapters():
    source = Path(__file__).resolve().with_name("phone_field_worker.py")
    return [f"{agent}={source}" for agent, _, _ in TASKS]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True, help="New local JSON file")
    args = parser.parse_args()
    if not sys.stdout.isatty():
        parser.error("Pairing codes require a private interactive terminal.")
    if args.report.exists() or not args.report.parent.is_dir():
        parser.error("Use a new report name in an existing directory.")
    print("仅使用临时项目和两个本地测试执行器。私网 HTTPS 会将主机名写入证书透明度日志。")
    print("两台手机关闭 Wi-Fi，配对并开启通知。iPhone 派发 #1，安卓派发 #2。")
    print("每次派发后锁定两台手机，等 35 秒，再核实通知和点按结果。最后在电脑按 Ctrl+C。")
    sender = FieldSender()
    with TemporaryDirectory() as tmp, closing(FieldStore(tmp)) as store:
        serve_remote(
            store, edit=True, devices=2, hours=1, lang="zh", adapters=adapters(), sender=sender
        )
        report = store.report(sender)
    with args.report.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
    print("已保存电脑端记录。sent 仅表示推送服务接受请求，蜂窝网络、锁屏显示和跳转须在设备上实测。")
    if not report["two_dispatch_sessions"] or not all(
        t["completed"] and len(t["accepted_by"]) == 2 for t in report["tasks"]
    ):
        raise SystemExit("缺少两端派发、执行器完成记录或推送服务回执。请核对报告。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
