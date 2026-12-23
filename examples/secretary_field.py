"""Run independent, accelerated secretary journeys against an actual loopback model.

Initial dates are injected into the same public Python operations as the CLI.
All subsequent operations including backup/restore run in fresh CLI processes.
No network except the specified loopback model. No real people, mail or payments.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from contextdock import __version__, assistant, secretary

if __package__:
    from .secretary_scenarios import STORIES
else:
    from secretary_scenarios import STORIES


def prepare(root, story, index, today):
    first = root / "first"
    topic = story.intent + " · 复核依据"
    prior = today.year - 8
    with closing(assistant.workspace(None, first)) as owner:
        secretary.track(
            owner,
            title=story.intent,
            why=story.previous,
            next="比较原方案",
            topic=topic,
            at=f"{prior}-01-31T09:00",
            zone="UTC",
            every="month",
            constraint="只整理个人资料，禁止外发",
            policy="adaptive",
            now=datetime(prior, 1, 1, tzinfo=UTC),
        )
        for year, choice in ((prior, "remind"), (prior + 4, "brief")):
            for day in (2, 4, 8):
                secretary.choose(
                    owner, topic, choice, f"{year}-{day}", now=datetime(year, 2, day, tzinfo=UTC)
                )
        secretary.tick(owner, now=datetime(prior, 3, 1, tzinfo=UTC))
        secretary.checkpoint(
            owner,
            1,
            1,
            status="waiting",
            outcome="现有依据不足",
            next="等待下一次评估",
            evidence="旧纪要",
            now=datetime(prior + 2, 4, 5, tzinfo=UTC),
        )
        secretary.checkpoint(
            owner,
            1,
            2,
            status="changed",
            outcome="旧方案已撤销",
            next=story.action,
            why=story.reason,
            evidence="本人更正",
            now=datetime(prior + 5, 4, 6, tzinfo=UTC),
        )
    # Half of the cases share an ID. The others have no shared subject or ID.
    prefix = story.code + " " if index % 2 == 0 else ""
    mail = EmailMessage()
    mail["Subject"] = prefix + topic
    mail["Message-ID"] = f"<evidence-{index}@example.test>"
    mail["Date"] = format_datetime(today - timedelta(days=2))
    mail.set_content(story.earlier)
    (root / "source.eml").write_bytes(mail.as_bytes())
    # Reverse the relative order to prevent relying on a fixed candidate position.
    texts = [story.later, story.control]
    if index % 4 in (1, 2):
        texts.reverse()
    data = [
        {
            "key": str(i),
            "at": (today - timedelta(hours=15 - i)).isoformat(),
            "title": prefix + ["工作记录", "近期消息"][i],
            "text": text,
        }
        for i, text in enumerate(texts)
    ]
    (root / "records.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return first


def schedule(path, tomorrow, until):
    date = tomorrow.strftime("%Y%m%d")
    path.write_text(
        f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:busy@example.test
DTSTART:{date}T090000Z
DTEND:{date}T{until:02d}0000Z
SUMMARY:已有预约
END:VEVENT
END:VCALENDAR
""",
        encoding="utf-8",
    )


def journey(root, story, index, model, port):
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=2)
    home = prepare(root, story, index, today)
    checked = []
    commands = 0

    def verify(ok, label):
        if not ok:
            raise AssertionError(f"{story.role} / {label}")
        checked.append(label)

    def run(*argv, fail=False):
        nonlocal commands
        commands += 1
        result = subprocess.run(
            [sys.executable, "-m", "contextdock", "--home", str(home), *map(str, argv)],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1"},
            timeout=680,
        )
        if fail:
            verify(
                result.returncode == 1 and "Traceback" not in result.stderr,
                "stale revision refused",
            )
            return
        if result.returncode:
            raise RuntimeError(f"{story.role} / {argv[:2]} / {result.stderr[:380]}")
        return json.loads(result.stdout)

    def connect(kind, file):
        t = run("stream", "connect", kind, file)
        return run("stream", "connect", kind, file, "--confirm", t["digest"])["id"]

    run("backup", root / "transfer.sqlite3")
    home = root / "second"
    run("restore", root / "transfer.sqlite3")
    result = run("secretary", "recap", 1)
    summary = result["continuity"]
    verify(
        summary["current"]["why"] == story.reason
        and summary["current"]["next"] == story.action
        and summary["previous_decision"]["why"] == story.previous,
        "mandate superseded",
    )
    verify(
        summary["age_days"] > 2500 and "year_without_update" in summary["uncertainties"],
        "long gap visible",
    )
    verify(len(result["patterns"]) >= 2, "historical preferences retained")
    run("secretary", "revise", 1, "--revision", 1, "--next", "旧的催办要求", fail=True)
    missed = run("secretary", "tick")["reviews"]
    verify(
        len(missed) == 1 and missed[0]["skipped"] > 60 and missed[0]["decision"] == "brief",
        "silent catch-up",
    )
    verify(run("secretary", "tick")["reviews"] == [], "restart idempotent")
    connect("mail", root / "source.eml")
    other = connect(("chat", "agent", "jsonl")[index % 3], root / "records.json")
    before = run("stream", "graph")
    review = run("stream", "relate", "--model", model, "--port", port, "--discover")
    verify(
        not before["edges"] and review["reviewed"] == 2 and review["ignored"] == 0,
        "both pairs reviewed by the model",
    )
    edges = run("stream", "graph")["edges"]
    verify(
        any(
            e.get("target_quote") == story.later
            and e.get("source_quote") == story.earlier
            and e.get("basis") == "model"
            for e in edges
        ),
        f"paraphrase linked with literal evidence {review}",
    )
    verify(len(edges) == 1 and review["abstained"] == 1, "same-entity control excluded")
    e = edges[0]
    verify(len(run("secretary", "recap", 1)["related"]) == 1, "secretary saw live edge")
    verify(
        run("stream", "relate", "--model", model, "--port", port, "--discover")["reviewed"] == 0,
        "unchanged input suppressed",
    )
    focus = run("secretary", "focus")["focus"]
    verify(
        focus
        and focus["id"] == 1
        and focus["reason"] == e["relation"]
        and focus["next"] == story.action,
        "new lead highlights the current decision",
    )
    run("stream", "reject-link", e["source"], e["target"])
    verify(not run("secretary", "recap", 1)["related"], "manual correction took effect")
    verify(run("secretary", "focus")["focus"] is None, "rejected evidence cannot interrupt")
    run("stream", "disconnect", other)
    verify(not run("stream", "graph")["edges"], "withdrawal")
    cal = root / "agenda.ics"
    schedule(cal, tomorrow, 10)
    connect("calendar", cal)
    window = [
        "--not-before",
        tomorrow.replace(hour=9).isoformat(),
        "--deadline",
        tomorrow.replace(hour=17).isoformat(),
        "--minutes",
        30 + 15 * (index % 4),
    ]

    def mark(rev, status, note):
        return run(
            "secretary",
            "checkpoint",
            1,
            "--revision",
            rev,
            "--status",
            status,
            "--outcome",
            note,
            "--next",
            story.action,
        )

    mark(3, "waiting", "需本人确认后才可安排")
    hold = run("autonomy", "grant", 1, "--revision", 4, *window)["grant"]
    verify(hold["state"] == "review" and not hold["todo_id"], "defer while waiting")
    mark(4, "progress", "本人已确认可以安排私人复核")
    grant = run("autonomy", "grant", 1, "--revision", 5, *window)["grant"]
    verify(
        grant["state"] == "planned" and datetime.fromisoformat(grant["start"]).hour == 10,
        "calendar respected",
    )
    schedule(cal, tomorrow, 11)
    run("stream", "run", "--once")
    after = run("autonomy", "list")["grants"][0]
    verify(
        after["todo_id"] == grant["todo_id"] and datetime.fromisoformat(after["start"]).hour == 11,
        "same task rescheduled",
    )
    schedule(cal, tomorrow, 18)
    run("autonomy", "tick")
    verify(run("autonomy", "list")["grants"][0]["state"] == "review", "fully booked escalation")
    focus = run("secretary", "focus")["focus"]
    verify(
        focus
        and focus["id"] == 1
        and focus["reason"] == "schedule"
        and focus["next"] == story.action,
        "one owner decision",
    )
    if index % 2 == 0:
        run("autonomy", "revoke", grant["id"])
        status = "revoked"
    else:
        mark(5, "blocked", "暂停执行，重新核对依据")
        status = "stale"
    schedule(cal, tomorrow, 10)
    raw = cal.read_bytes()
    run("autonomy", "tick")
    verify(
        run("autonomy", "list")["grants"][0]["state"] == status and cal.read_bytes() == raw,
        "no revival or external write",
    )
    verify(run("secretary", "focus")["focus"] is None, "no obsolete focus")
    return {
        "role": story.role,
        "checks": len(checked),
        "processes": commands,
        "model_pairs": review["reviewed"],
        "prior_edges": len(before["edges"]),
        "basis": e["basis"],
        "relation": e["relation"],
        "final": status,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="Qwen3-4B-Instruct-2507")
    p.add_argument("--port", default=18876, type=int)
    p.add_argument("--case", type=int, choices=range(1, len(STORIES) + 1))
    args = p.parse_args()
    passed = []
    for i, story in enumerate(STORIES):
        if args.case and args.case != i + 1:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            try:
                row = journey(Path(tmp), story, i, args.model, args.port)
            except (AssertionError, RuntimeError, ValueError, KeyError) as err:
                print(
                    json.dumps({"failed": story.role, "detail": str(err)}, ensure_ascii=False),
                    flush=True,
                )
                continue
        passed.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    print(
        json.dumps(
            {
                "version": __version__,
                "model": args.model,
                "passed": len(passed),
                "totals": {
                    k: sum(r[k] for r in passed) for k in ("checks", "processes", "model_pairs")
                },
            }
        )
    )
    if len(passed) != (1 if args.case else len(STORIES)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
