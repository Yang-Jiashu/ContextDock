"""Run two revisions and a resolved control through a real local model and the installed CLI."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx


def check(condition, label):
    if not condition:
        raise ValueError(label)


def run(args, root):
    output = []
    home = root / "data"

    def cli(*parts):
        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "contextdock",
                "--lang",
                "zh",
                "--home",
                str(home),
                "stream",
                *parts,
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=350,
            check=False,
        )
        if p.returncode:
            raise ValueError(p.stderr)
        return json.loads(p.stdout)

    with httpx.Client(trust_env=False) as client:
        info = client.get(f"http://127.0.0.1:{args.port}/v1/models").json()["data"]
    ident = next(x for x in info if x["id"] == args.model)
    report = {"model": ident, "cases": output, "transport": "loopback", "type": "synthetic records"}

    def save():
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    now = datetime.now(UTC)
    code = "澄海" + str(int(uuid4().hex[:6], 16) % 9000 + 1000)

    def item(key, days, text):
        return {
            "at": (now - timedelta(days=days)).isoformat(),
            "topic": "澄海",
            "key": key,
            "title": "澄海发布",
            "text": text,
        }

    initial = [
        item("me", 4, "我想周五发布澄海版本，担心锁屏推送验收延误。"),
        item("before", 3, "旧标准：允许模拟推送，使用浏览器模拟录屏即可验收。"),
    ]

    def write(file, items):
        file.write_text(
            "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8"
        )

    def connect(file):
        preview = cli("connect", "jsonl", str(file))
        return cli("connect", "jsonl", str(file), "--confirm", preview["digest"])["id"]

    A, B = root / "notes.jsonl", root / "decisions.jsonl"
    write(A, initial)
    connect(A)
    write(
        B,
        [
            item(
                "policy",
                2,
                f"新标准：{code} 必须真机验收，禁止模拟推送。关掉 Wi-Fi，使用手机流量，锁屏观察完成通知。还没有实拍录像。",
            )
        ],
    )
    source = connect(B)

    def ask(name):
        result = cli("review", "--port", str(args.port), "--model", args.model)
        output.append(
            {
                "name": name,
                "records": A.read_text().splitlines() + B.read_text().splitlines(),
                "response": result,
            }
        )
        save()
        answer = result["insight"]
        if answer:
            item = cli("show", answer["key"])
            check({r["id"] for r in item["records"]} == set(answer["evidence"]), "unbound evidence")
            policy_ids = {r["id"] for r in item["records"] if r["source"] == source}
            check(policy_ids.intersection(answer["cited_ids"]), "current decision not cited")
        return answer

    cards = cli("list")["insights"]
    check(any(c["kind"] == "conflict" for c in cards), "missing conflict")
    first = ask("changed acceptance criteria")
    check(
        first
        and any(term in first["reason"] + first["suggestion"] for term in ("真机", "手机", "实拍")),
        "missing real-device requirement",
    )
    key = first["key"]
    plan = cli("plan", key, "prepare", "--due-at", (now + timedelta(days=2)).isoformat())
    approved = cli(
        "plan",
        key,
        "prepare",
        "--due-at",
        (now + timedelta(days=2)).isoformat(),
        "--confirm",
        plan["digest"],
    )
    for _ in range(4):
        cli("run", "--once")
    delivered = next(p for p in cli("plans")["plans"] if p["id"] == approved["id"])
    check(delivered["status"] == "done" and delivered["completed"] == 4, "incomplete delivery")
    report["verified_steps"] = delivered["completed"]
    report["artifacts"] = {
        f.suffix: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in (home / "personal" / "outbox").glob("*")
        if f.is_file()
    }
    check(set(report["artifacts"]) == {".txt", ".eml", ".ics"}, "missing output")
    new = "星港" + str(int(uuid4().hex[:6], 16) % 9000 + 1000)
    write(
        B,
        [
            item(
                "policy",
                1,
                f"最新的唯一决定：改用{new}，当前只缺安卓平板横屏截图，必须补交平板截图。手机录屏要求已取消。",
            )
        ],
    )
    second = ask("same source revised")
    check(
        second and "平板" in second["reason"] + second["suggestion"] and code not in str(second),
        "revision not followed",
    )
    check(not any(i["key"] == key for i in cli("list")["insights"]), "stale model suggestion")
    cli("feedback", second["key"], "reject")
    check(not any(c["key"] == second["key"] for c in cli("list")["insights"]), "feedback lost")
    write(A, [item("me", 1, "我的目标已完成，项目正式发布，无其他待办。")])
    write(
        B, [item("policy", 0, "项目已全部验收通过，所有资料已归档，没有待办或风险，无需再提醒。")]
    )
    check(ask("resolved negative control") is None, "unexpected interruption")
    cli("disconnect", str(source))
    check(
        not cli("list")["insights"]
        or all(c["kind"] != "reflection" for c in cli("list")["insights"]),
        "cached reflection survived",
    )
    report["checks"] = "passed"
    save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    check(not args.report.exists(), "Choose a new report")
    with TemporaryDirectory() as tmp:
        run(args, Path(tmp))
    print("Live evidence, revision, quiet control, feedback and four verified steps passed.")
