"""An accelerated 30-day black-box test. Requires a real, local JSON-schema model."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

if __package__:
    from .first_song_lab import receive, reply, webdav
    from .first_song_smtp import smtp_sink
else:
    from first_song_lab import receive, reply, webdav
    from first_song_smtp import smtp_sink

MODEL = "Qwen3-4B-Instruct-2507"
ROSTER = {f"p{i}": f"peer{i}@example.test" for i in range(1, 7)}


def at(when):
    return f"2026-{when.replace(' ', 'T')}:00+08:00"


def setup(root, transport, *, trusted=False):
    (root / "replies").mkdir()
    (root / "inbox").mkdir()
    (root / "project").mkdir()
    (root / "chat.jsonl").touch()
    (root / "calendar.ics").write_text("BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n")
    settings = {
        "id": "expo-spring",
        "personal_alerts": True,
        "personal_graph": True,
        "trusted_reply_export": trusted,
        "sender": "lin@example.test",
        "supplier": "chen@example.test",
        "client": "client@example.test",
        "transport": transport,
        "participants": ROSTER,
        "budget": {
            "id": "EXPO-1",
            "revision": 1,
            "currency": "CNY",
            "total": 300000,
            "lines": [
                {"name": "展台搭建", "quantity": 1, "unit_price": 160000},
                {"name": "宣传物料", "quantity": 1, "unit_price": 100000},
                {"name": "测试费", "quantity": 1, "unit_price": 40000, "protected": True},
            ],
        },
        "instruction": "客户要从三十万砍到二十四万。展台搭建减四万，宣传物料减两万。测试费一分也别动。",
        "target": 240000,
        "due": at("04-18 15:00"),
        "agenda": {
            "owner": "lin",
            "roster": list(ROSTER),
            "meeting_uid": "weekly",
            "async_allowed": True,
            "routes": [
                {"depart": at("05-18 18:09"), "arrive": at("05-18 18:47")},
                {"depart": at("05-18 18:39"), "arrive": at("05-18 19:17")},
            ],
        },
    }
    (root / "config.json").write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
    return settings


def calendar(root, early_finish=False):
    text = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//First Song//Fixture//CN
BEGIN:VEVENT
UID:weekly
SEQUENCE:1
SUMMARY:项目周会
DTSTAMP:20260510T090000Z
DTSTART:20260518T100000Z
DTEND:20260518T103000Z
END:VEVENT
BEGIN:VEVENT
UID:other
SEQUENCE:0
SUMMARY:报销截止
DTSTART:20260518T090000Z
DTEND:20260518T091500Z
END:VEVENT
BEGIN:VEVENT
UID:show
SEQUENCE:1
SUMMARY:阿言首演 · 第一首歌
DTSTAMP:20260510T090000Z
DTSTART:20260518T110000Z
DTEND:20260518T120000Z
END:VEVENT
END:VCALENDAR
"""
    if early_finish:
        text = text.replace("T103000", "T100500")
    (root / "calendar.ics").write_bytes(text.replace("\n", "\r\n").encode())


def quote(root, index, wrong=False, *, collector=None):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = "chen@example.test"
    msg["To"] = "lin@example.test"
    msg["Subject"] = "Re: [EXPO-1 v2] 报价单"
    msg.set_content("报价单见附件。")
    # Deliberately independent from the application's budget renderer.
    amounts = [140000, 80000, 20000] if wrong else [120000, 80000, 40000]
    csv_text = "id,revision,currency,name,quantity,unit_price\n" + "".join(
        f"EXPO-1,2,CNY,{name},1,{price}\n"
        for name, price in zip(["展台搭建", "宣传物料", "测试费"], amounts, strict=True)
    )
    msg.add_attachment(csv_text.encode(), maintype="text", subtype="csv", filename="quote.csv")
    raw = msg.as_bytes()
    if collector:
        raw = receive(collector, msg["From"], raw)
    (root / "inbox" / f"{index}.eml").write_bytes(raw)
    return {"amounts": amounts, "total": sum(amounts), "sha256": hashlib.sha256(raw).hexdigest()}


def append(root, when, sender, **fields):
    with (root / "chat.jsonl").open("a", encoding="utf-8") as out:
        print(
            json.dumps({"at": at(when), "sender": sender, **fields}, ensure_ascii=False), file=out
        )


def run(root, transport, deliveries, model, port, out, incoming):
    cfg = setup(root, transport, trusted=True)
    calendar_env = {}
    events, checks = [], []
    report = {
        "model": model,
        "events": events,
        "checks": checks,
        "clock": "accelerated, UTC+08:00",
        "sources": "synthetic cases; automated confirmation; loopback SMTP; local ICS",
    }

    def verify(value, label):
        if not value:
            raise AssertionError(label)
        checks.append(label)

    def call(when, label, op="check", *args, reject=False):
        cmd = [
            sys.executable,
            "-m",
            "contextdock",
            "--envelope",
            "--home",
            str(root / "home"),
            "--project",
            str(root / "project"),
            "case",
            str(root),
            "--at",
            at(when),
            op,
            *args,
        ]
        if op == "write":
            cmd = cmd[: cmd.index("case")] + ["--agent", "production", op, *args]
        output = subprocess.run(
            cmd,
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=320,
            env={**os.environ, **calendar_env, "PYTHONUTF8": "1"},
        )
        if not output.stdout:
            raise RuntimeError(output.stderr)
        response = json.loads(output.stdout)
        res = response.get("result", response.get("error"))
        print(when, label, op, "OK" if response["ok"] else res["message"], flush=True)
        if response["ok"] == reject or output.returncode != int(reject):
            raise AssertionError((label, res))
        events.append(
            {"at": at(when), "operation": op, "label": label, "ok": response["ok"], "result": res}
        )
        return res

    def graph(when, *, paths, absent=()):
        snapshot = call(when, "从另一进程读取当时的自动关联", "graph")
        nodes = {n["id"]: n for n in snapshot["nodes"]}
        links = {
            (nodes[e["source"]]["event"], e["relation"], nodes[e["target"]]["event"])
            for e in snapshot["edges"]
        }
        seen = {n["event"] for n in nodes.values()}
        verify(
            not snapshot["limited"]
            and all(
                n["evidence"]
                and datetime.fromisoformat(n["observed_at"]) <= datetime.fromisoformat(at(when))
                for n in nodes.values()
            )
            and all(path in links for path in paths)
            and seen.isdisjoint(absent),
            f"{when} 已有关联，未提前出现后续结果",
        )
        return snapshot

    def send(when, label, op):
        draft = call(when, "预览" + label, op)
        receipt = call(when, "批准" + label, op, "--confirm", draft["digest"])
        sender, recipients, raw = deliveries[-1]
        mail = BytesParser(policy=policy.default).parsebytes(raw)
        verify(
            receipt["status"] == "smtp_accepted"
            and mail["Message-ID"] == receipt["message_id"]
            and sender == cfg["sender"]
            and list(recipients) == draft["to"]
            and mail.get_body().get_content().strip() == draft["body"],
            label + "通过 SMTP，收件人与正文吻合",
        )
        receipt["test_inbox"] = {
            "recipients": recipients,
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
        return mail

    def vote(clock, owner, kind="confirm", seq=1):
        reference = weekly["Message-ID"] if seq else "<previous@example.test>"
        reply(
            root,
            incoming,
            at("05-18 " + clock),
            ROSTER.get(owner, "outsider@example.test"),
            reference,
            "确认" if kind == "confirm" else "拒绝",
        )

    def quiet(when, label):
        state = call(when, label)
        if state["alerts"]:
            raise AssertionError(label)
        return state

    llm = ("--model", model, "--port", str(port))
    quiet("04-18 09:00", "接收原始预算")
    draft = call("04-18 09:15", "本地模型分配降本金额", "propose", *llm)
    approved = draft["budget"]
    verify(
        [i["unit_price"] for i in approved["lines"]] == [120000, 80000, 40000]
        and approved["total"] == 240000,
        "模型改价正确，测试费保持 4 万元",
    )
    handoff = call("04-18 09:32", "写入项目决策并交接", "apply", "--confirm", draft["digest"])
    auditor = quiet("04-18 10:00", "新进程接手核价")
    verify(
        handoff["writer"] == "writer"
        and auditor["agent"] == "auditor"
        and handoff["memory_id"] == auditor["handoff"]["memory_id"]
        and auditor["quote"]["status"] == "waiting",
        "换进程后读回同一条项目决策，未提前催办",
    )
    graph(
        "04-18 10:00",
        paths=[("decision", "delegated", "handoff"), ("handoff", "read_back", "audit")],
        absent={"overdue", "client"},
    )
    due = call("04-18 15:05", "到点仍然没有报价")
    verify([x["kind"] for x in due["alerts"]] == ["missing_quote"], "缺席触发一次提醒")
    quiet("04-18 15:06", "重启不再重复提醒")
    send("04-18 15:12", "催价邮件", "followup")
    call("04-18 15:13", "阻止重复催价", "followup", reject=True)
    wrong = quote(root, 1, True, collector=incoming)
    result = call("04-18 16:47", "同总价错误报价")
    report["wrong_quote"] = wrong
    call("04-18 16:47", "禁止给客户发错版", "client", reject=True)
    verify(
        wrong["total"] == 240000
        and wrong["sha256"] == result["quote"]["sha256"]
        and result["quote"]["status"] == "blocked"
        and len(deliveries) == 1,
        "总价同为 24 万，测试费偷减至 2 万，拦截且无客户邮件",
    )
    quote(root, 2, collector=incoming)
    valid = call("04-18 17:12", "正确报价到达")
    verify(
        valid["quote"]["status"] == "verified" and valid["quote"]["protected"] == {"测试费": 40000},
        "修正报价逐项通过",
    )
    old = call("04-18 17:14", "预览后供应商又改版", "client")
    quote(root, 3, True, collector=incoming)
    call("04-18 17:15", "拒绝沿用过时的批准", "client", "--confirm", old["digest"], reject=True)
    verify(len(deliveries) == 1, "预览后证据变更，没有误发")
    quote(root, 4, collector=incoming)
    mail = send("04-18 17:28", "客户定稿", "client")
    files = {a.get_filename(): a.get_payload(decode=True).decode() for a in mail.iter_attachments()}
    rows = list(csv.DictReader(files["quote.csv"].splitlines()))
    verify(
        set(files) == {"plan.md", "quote.csv"}
        and "240,000 CNY" in files["plan.md"]
        and [int(i["unit_price"]) for i in rows] == [120000, 80000, 40000]
        and len(deliveries) == 2,
        "测试收件箱独立解析两份附件，金额逐项复核",
    )
    graph(
        "04-18 17:28",
        paths=[
            ("overdue", "approved_send", "followup"),
            ("audit", "checked_against", "blocked"),
            ("verified", "approved_send", "client"),
        ],
        absent={"invitation", "commitment"},
    )
    current = date(2026, 4, 18)
    for day in range(1, 31):
        current += timedelta(days=1)
        stamp = current.strftime("%m-%d")
        if day in (7, 21):
            t = "18:35" if day == 7 else "19:10"
            message, response_text = (
                ("今晚来听排练吗？", "在加班。下次一定。")
                if day == 7
                else ("这周，老地方？", "会还没散，下次一定。")
            )
            append(root, f"{stamp} {t}", "阿言", topic="阿言", text=message)
            append(
                root,
                f"{stamp} " + ("18:36" if day == 7 else "19:11"),
                "lin",
                topic="阿言",
                text=response_text,
            )
        elif day == 23:
            calendar(root)
        elif day == 29:
            call(
                "05-17 17:00",
                "项目同事汇报施工进度",
                "write",
                "展台搭建完成，测试按四万元预算执行。",
                "--kind",
                "progress",
                "--to",
                "weekly",
            )
            call(
                "05-17 17:10",
                "项目同事登记验收待办",
                "write",
                "下周请核对验收清单。",
                "--kind",
                "progress",
                "--to",
                "weekly",
            )
        append(root, f"{stamp} 08:30", "ops", topic="行政", text=f"本日食堂菜单 {day}")
        quiet(f"{stamp} " + ("09:00" if day == 30 else "20:00"), "第" + str(day) + "天 · 日常检查")
        if day in (7, 21):
            pairs = graph(
                f"{stamp} 20:00",
                paths=[("invitation", "declined", "decline")],
                absent={"commitment", "conflict"},
            )
            verify(
                sum(n["event"] == "decline" for n in pairs["nodes"]) == (1 if day == 7 else 2),
                "日历事件出现前已分别记下两次婉拒",
            )
        if day == 23:
            graph(
                f"{stamp} 20:00",
                paths=[("decline", "matched_topic", "commitment")],
                absent={"conflict", "weekly"},
            )
    verify(current == date(2026, 5, 18), "连续 30 天逐日重启检查，未因普通消息打扰")
    chats = (root / "chat.jsonl").read_bytes()
    (root / "chat.jsonl").write_bytes(b"")
    quiet("05-18 17:38", "对照：没有失约记录")
    (root / "chat.jsonl").write_bytes(chats)
    calendar(root, early_finish=True)
    quiet("05-18 17:39", "对照：缩短会议后能赶上")
    calendar(root)
    checks.append("去掉个人经历或消除行程冲突均保持安静")
    decision = call("05-18 17:40", "自动关联两次失约、首演与周会")
    graph(
        "05-18 17:40",
        paths=[("commitment", "at_risk", "conflict"), ("meeting", "delays_departure", "conflict")],
        absent={"weekly", "cancelled"},
    )
    a = decision["agenda"]
    verify(
        len(a["missed"]) == 2
        and a["minutes_left"] == 29
        and a["early_minutes"] == 13
        and a["late_minutes"] == 17
        and len(decision["alerts"]) == 1
        and a["can_propose"],
        "没有指定首演或好友，自动关联两次失约，比较早到 13 分与迟到 17 分",
    )
    verify(decision["alerts"][0]["todo_id"] > 0, "冲突已写入隔离个人空间的提醒队列")
    quiet("05-18 17:40", "同一冲突重启不重报")
    question = call("05-18 17:40", "结合个人经历起草私下询问", "suggest", *llm)
    text = question["answer"]["question"]
    print("Attention:", question["answer"], flush=True)
    verify(
        question["answer"]["choice"] == "ask_team"
        and text.startswith(a["reason"])
        and all(word in text for word in ("阿言", "迟到 17 分钟", "还有 29 分钟", "周报"))
        and text.endswith("吗？")
        and "错过了" not in text
        and len(deliveries) == 2,
        "模型选择征询团队，个人建议逐字核对事实，没有虚构已错过的会议或自行外发",
    )
    append(root, "05-18 17:41", "p6", kind="confirm", meeting_uid="weekly", sequence=1)
    weekly = send("05-18 17:42", "书面周报征询", "weekly")
    verify(
        set(deliveries[-1][1]) == set(ROSTER.values())
        and "阿言" not in str(weekly.get_body().get_content())
        and "展台搭建完成" in weekly.get_body().get_content()
        and "核对验收清单" in weekly.get_body().get_content(),
        "仅向测试团队六人交付工作周报，没有夹带私人约定",
    )
    for n in range(1, 6):
        vote(f"17:{42 + n}", "p" + str(n))
    vote("17:48", "p5")
    vote("17:49", "outsider")
    vote("17:50", "p6", seq=0)
    waiting = quiet("05-18 17:51", "五人同意，仍差一票")["agenda"]
    before = (root / "calendar.ics").read_bytes()
    call("05-18 17:52", "禁止提前取消", "cancel", reject=True)
    verify(
        waiting["pending"] == ["p6"] and (root / "calendar.ics").read_bytes() == before,
        "重复、陌生、过早和旧版本表态都不能凑齐第六票",
    )
    vote("17:53", "p6")
    tentative = call("05-18 17:53", "首次六人确认", "cancel")
    graph("05-18 17:53", paths=[("awaiting", "reply", "ready")], absent={"withdrawal", "cancelled"})
    vote("17:54", "p6", "reject")
    call(
        "05-18 17:54",
        "有人反悔，撤销旧授权",
        "cancel",
        "--confirm",
        tentative["digest"],
        reject=True,
    )
    verify((root / "calendar.ics").read_bytes() == before, "即使已有预览，撤回同意仍阻止改会")
    graph("05-18 17:54", paths=[("ready", "revoked", "withdrawal")], absent={"cancelled"})
    vote("17:55", "p6")
    ready = call("05-18 17:56", "六人再次确认，等待本人决定")
    preview = call("05-18 17:56", "预览本地日历变更", "cancel")
    change = call("05-18 17:57", "本人批准修改本地日历", "cancel", "--confirm", preview["digest"])
    after = (root / "calendar.ics").read_bytes()
    final = quiet("05-18 17:58", "重读日历并复核路线")
    verify(
        after.count(b"STATUS:CANCELLED") == 1
        and b"SEQUENCE:2" in after
        and after.split(b"UID:other")[-1] == before.split(b"UID:other")[-1]
        and change["status"] == "cancelled"
        and final["agenda"]["meeting"]["cancelled"],
        "全员确认并批准后只取消目标会议，保留首演及其他事件",
    )
    verify(
        len(incoming[1]) == 15 and len(list((root / "replies").glob("*.eml"))) == 11,
        "四张报价和十一封团队回信均通过独立本机 SMTP，按原邮件标识核对",
    )
    with webdav(before) as (settings, state):
        calendar_env.update(settings)
        proposal = call("05-18 17:59", "检查独立日历副本", "sync")
        synced = call("05-18 17:59", "确认同步并回读", "sync", "--confirm", proposal["digest"])
        same = call("05-18 17:59", "再次检查无需覆盖", "sync")
        verify(
            synced["status"] == "synced"
            and same["status"] == "already_synced"
            and state["puts"] == 1
            and state["calendar"] == after,
            "本机 WebDAV 条件写入一次，回读与批准后的日历完全相同",
        )
        calendar_env.clear()
    receipts = call("05-18 18:09", "对账三个 SMTP 回执", "receipts")
    verify(
        len(deliveries) == 3 and all(x["status"] == "smtp_accepted" for x in receipts.values()),
        "三封邮件最终对账，无额外投递",
    )
    project_files = list((root / "home").glob("*.sqlite3"))
    verify(
        project_files and all("阿言".encode() not in db.read_bytes() for db in project_files),
        "共享项目库中未检出好友姓名",
    )
    live = graph(
        "05-18 18:09",
        paths=[
            ("withdrawal", "reply", "ready"),
            ("ready", "approved_cancel", "cancelled"),
            ("cancelled", "read_back", "synced"),
        ],
    )
    summary = {
        "graph_nodes": len(live["nodes"]),
        "graph_edges": len(live["edges"]),
        "graph_snapshots": sum(e["operation"] == "graph" for e in events),
        "model": model,
        "before": cfg["budget"]["total"],
        "after": approved["total"],
        "test_fee": valid["quote"]["protected"]["测试费"],
        "wrong_fee": wrong["amounts"][2],
        "blocked": result["quote"]["status"] == "blocked",
        "sent_attachments": len(files),
        "missed": len(a["missed"]),
        "remaining": a["minutes_left"],
        "late": a["late_minutes"],
        "early": a["early_minutes"],
        "pending_count": len(waiting["pending"]),
        "confirmed": len(ready["agenda"]["confirmed"]),
        "cancelled": change["status"] == "cancelled",
        "depart": a["route"]["depart"][11:16],
        "arrive": a["route"]["arrive"][11:16],
        "start": datetime.fromisoformat(a["event"]["start"])
        .astimezone(timezone(timedelta(hours=8)))
        .strftime("%H:%M"),
    }
    report["summary"] = summary
    out.mkdir(exist_ok=True, parents=True)
    for path, data in (("proof.json", summary), ("trace.json", report), ("graph.json", live)):
        (out / path).write_text(
            json.dumps(data, indent=2, ensure_ascii=False).replace(str(root), "<isolated>"),
            encoding="utf-8",
        )
    (out / "before.ics").write_bytes(before)
    (out / "after.ics").write_bytes(after)
    for file in (root / "inbox").glob("*.eml"):
        (out / ("quote-" + file.name)).write_bytes(file.read_bytes())
    for file in (root / "replies").glob("*.eml"):
        (out / ("reply-" + file.name)).write_bytes(file.read_bytes())
    for index, (_, _, raw) in enumerate(deliveries):
        (out / f"delivery-{index + 1}.eml").write_bytes(raw)
    print(f"{len(events)} processes / {len(checks)} checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--port", type=int, default=18876)
    parser.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args()
    with (
        tempfile.TemporaryDirectory(prefix="first-song-") as tmp,
        smtp_sink() as (transport, deliveries),
        smtp_sink() as incoming,
    ):
        run(Path(tmp), transport, deliveries, opts.model, opts.port, opts.out, incoming)
