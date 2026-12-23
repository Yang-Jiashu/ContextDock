"""One afternoon, three priorities. Exercise a fresh installed CLI for each step.

Only synthetic household and work commitments are used. No account or model
is required for priority, authority and collision decisions.
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path


def run(root):
    home = root / "desk"
    calendar = root / "shift.ics"
    day = (datetime.now(UTC) + timedelta(days=2)).date()
    count = 0

    def cli(*args):
        nonlocal count
        count += 1
        result = subprocess.run(
            [sys.executable, "-m", "contextdock", "--home", str(home), *map(str, args)],
            capture_output=True,
            check=True,
            encoding="utf-8",
            timeout=60,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        return json.loads(result.stdout)

    def update(end):
        date = day.strftime("%Y%m%d")
        calendar.write_text(
            f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:inspection@example.test
DTSTART:{date}T130000Z
DTEND:{date}T{end}00Z
SUMMARY:消防检查
END:VEVENT
END:VCALENDAR
""",
            encoding="utf-8",
        )
        return calendar.read_bytes()

    def book(title, why, action, priority):
        intent = cli(
            "secretary",
            "track",
            title,
            "--why",
            why,
            "--next",
            action,
            "--at",
            f"{day}T19:00",
            "--zone",
            "UTC",
            "--every",
            "week",
        )["intent"]
        return cli(
            "autonomy",
            "grant",
            intent["id"],
            "--revision",
            intent["revision"],
            "--minutes",
            45,
            "--priority",
            priority,
            "--not-before",
            f"{day}T13:00Z",
            "--deadline",
            f"{day}T16:00Z",
        )["grant"]

    def inspect(stage, expected, focus=None):
        grants = {g["intent_id"]: g for g in cli("autonomy", "list")["grants"]}
        agenda = [
            g["start"][11:16] if g["start"] else g["state"] for _, g in sorted(grants.items())
        ]
        entry = cli("secretary", "focus")["focus"]
        if agenda != expected or (entry and entry["id"]) != focus:
            raise AssertionError((stage, agenda, entry))
        print(f"{stage}  {agenda}  {entry['next'] if entry else '无需打扰'}")
        return grants

    update("1330")
    link = ("stream", "connect", "calendar", calendar)
    feed = cli(*link, "--confirm", cli(*link)["digest"])
    low = book("培训复盘", "保留学员的反馈", "整理培训问卷", 1)
    work = book("客户验收", "及时修正缺页", "复核附件", 4)
    family = book("家人就诊", "预约窗口下午关闭", "准备家属证明", 5)
    grants = inspect("第一次调度", ["15:00", "14:15", "13:30"])
    if grants[low["intent_id"]]["todo_id"] != low["todo_id"]:
        raise AssertionError("Replanning duplicated a work block")
    raw = update("1430")
    cli("stream", "run", "--once")
    inspect("检查延长一小时", ["review", "15:15", "14:30"], low["intent_id"])
    cli(
        "secretary",
        "checkpoint",
        work["intent_id"],
        "--revision",
        1,
        "--status",
        "completed",
        "--outcome",
        "收到客户签收回执，无需复核",
    )
    cli("autonomy", "tick")
    resumed = inspect("客户已签收", ["15:15", "stale", "14:30"])
    if resumed[low["intent_id"]]["todo_id"] != low["todo_id"]:
        raise AssertionError("Resuming the block changed its ID")
    cli("autonomy", "done", family["id"])
    if cli("secretary", "show", family["intent_id"])["intent"]["state"] != "active":
        raise AssertionError("One finished work block closed a recurring commitment")
    cli("stream", "disconnect", feed["id"])
    inspect("收回日历权限", ["stale", "stale", "done"])
    if calendar.read_bytes() != raw:
        raise AssertionError("External calendar changed")
    print(f"{count} CLI processes · three priorities · one owner decision")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
