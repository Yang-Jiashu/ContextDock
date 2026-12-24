"""Four independent longitudinal probes of the local secretary and CLI.

Run with PYTHONPATH=src python examples/quiet_journeys.py --out journeys.json.
Dates are relative to today so fresh CLI processes can open the same workspace
and apply real clock, source and permission checks. All files are synthetic.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from contextdock import __version__, assistant, quiet, reminders, secretary, stream

if __package__:
    from .quiet_field import DAY, entry, find, focused, letter, write
else:
    from quiet_field import DAY, entry, find, focused, letter, write


class Journey:
    def __init__(self, store, root, args, row, today):
        self.store, self.root, self.args = store, root, args
        self.row, self.today = row, today
        self.connections = 0

    def ago(self, days):
        return self.today - days * DAY

    def check(self, condition, name):
        self.row["checks"] += 1
        if not condition:
            self.row["failures"].append(name)

    def cli(self, *args):
        self.row["processes"] += 1
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "contextdock",
                "--home",
                str(self.root / "home"),
                "secretary",
                "quiet",
                *args,
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError(f"secretary quiet {args[0]} failed: {result.stderr[:240]}")
        return json.loads(result.stdout)

    def connect(self, name, rows=None, kind="jsonl"):
        path = self.root / name
        if rows is not None:
            write(path, rows)
        preview = stream.connect(self.store, kind, path)
        stream.connect(self.store, kind, path, confirm=preview["digest"])
        self.connections += 1
        return path

    def start(self, age):
        first = self.ago(age)
        self.row["first"] = first.date().isoformat()
        quiet.configure(self.store, enabled=True, now=first)

    def poll(self, days=0, *, model=False):
        result = stream.sync(self.store)
        if len(result) != self.connections or any(s.get("error") for s in result):
            raise ValueError("An input could not refresh")
        options = {"model": self.args.model, "port": self.args.port} if model else {}
        view = quiet.tick(self.store, now=self.ago(days), **options)
        self.row["calls"] += view["calls"]
        return view

    def silent(self, view, label):
        self.row["control_windows"] += 1
        self.row["unexpected_focus"] += int(bool(view["focus"]))
        self.check(view["focus"] is None, label)

    def review(self, topic, kind):
        # Only the production API sees the records. The expected topic and
        # type below are used by the scorer, never to select a candidate.
        self.row["kind"] = kind
        observed = self.poll(model=True)
        card = find(observed, topic, kind)
        if not card:
            self.row["missed"] = 1
            raise ValueError(f"No {kind} candidate for {topic}")
        self.row["verdict"] = card["verdict"]
        self.row["reason"] = card["reason"]
        self.check(
            observed["calls"] == 1 and card["verdict"] in {"confirm", "dismiss", "uncertain"},
            "one new model review",
        )
        hit = focused(observed, card) and card["verdict"] == "confirm" and observed["calls"] == 1
        self.row["hits"] = int(hit)
        self.row["missed"] = int(not hit)
        self.check(hit, "model surfaced the decision")
        if observed["focus"] and not focused(observed, card):
            self.row["unexpected_focus"] += 1
        # A fresh CLI process should retain conservative model decisions.
        reopened = self.cli("tick")
        saved = find(reopened, topic, kind)
        self.check(
            saved
            and saved["key"] == card["key"]
            and saved["verdict"] == card["verdict"]
            and saved["state"] == card["state"],
            "durable decision on restart",
        )
        self.check(not reminders.list_items(self.store), "no implicit grant")
        return card


def researcher(run):
    topic = "白屿海岸"
    run.start(1960)
    questions = [
        entry(topic, run.ago(1960), "白屿海岸过去每月只见一次崩塌，能按低风险区取样吗？", "user")
    ]
    chat = run.connect("fieldwork.json", questions, "chat")
    run.silent(run.poll(1960), "a single question")
    questions.extend(
        [
            entry(topic, run.ago(480), "白屿海岸的步道还适合徒步测绘吗？", "user"),
            entry(
                topic,
                run.ago(105),
                "我负责白屿海岸步道调查。如果两个监测站都频繁报告崩塌，就要重新评估徒步取样路线。",
                "user",
            ),
        ]
    )
    write(chat, questions)
    # Two independent stations, irregular dates, no fixed publication cadence.
    paths = []
    for station, ages in (("北站", (99, 73, 39, 21, 11, 3)), ("南站", (96, 73, 30, 17, 7, 2))):
        records = [
            entry(
                topic,
                run.ago(age),
                f"{station}巡查第{i}次，"
                + (
                    "步道沿线平稳，未见新崩塌。"
                    if i < 2
                    else "步道边出现新的崩塌，原测绘路线存在落石风险。"
                ),
            )
            for i, age in enumerate(ages)
        ]
        paths.append((run.connect(station + ".json", records[:2]), records))
    run.silent(run.poll(70), "sparse coverage")
    write(paths[0][0], paths[0][1])
    run.silent(run.poll(3), "one station changed")
    write(paths[1][0], paths[1][1])
    card = run.review(topic, "trend")
    citations = [q for q in card["quotes"] if q["id"] in card["signal"]]
    run.check(
        len(citations) == 4
        and all(sum(station in q["text"] for q in citations) == 2 for station in ("北站", "南站"))
        and sum(q["at"][:10] < run.ago(56).date().isoformat() for q in citations) == 2,
        "both observation periods and both stations",
    )
    # The southern station retracts its data after discovering a location error.
    write(paths[1][0], [])
    corrected = run.cli("tick")
    run.silent(corrected, "single-station remainder")
    run.check(not find(corrected, topic, "trend"), "invalid trend removed")


def founder(run):
    topic = "Copperfin"
    run.start(2380)
    questions = [
        entry(topic, run.ago(2380), "Does Copperfin send quarterly royalty statements?", "user")
    ]
    chat = run.connect("royalties.json", questions, "agent")
    run.silent(run.poll(2380), "single question at incorporation")
    questions.append(
        entry(topic, run.ago(830), "Where did we file the Copperfin royalty totals?", "user")
    )
    write(chat, questions)
    ledger = [
        entry(topic, run.ago(age), f"Copperfin quarterly royalty statement, period {i}")
        for i, age in enumerate(range(720, 179, -90), start=1)
    ]
    ledger.append(entry("Parking", run.ago(9), "The depot pass is available"))
    reports = run.connect("ledger.json", ledger)
    run.silent(run.poll(8), "dormant mandate")
    questions.append(
        entry(
            topic,
            run.ago(7),
            "I need the latest Copperfin quarterly royalty statement for refinancing. Is the next quarter overdue?",
            "user",
        )
    )
    write(chat, questions)
    card = run.review(topic, "absence")
    run.cli("feedback", card["key"], "snooze")
    paused = run.cli("show")
    run.silent(paused, "snooze survived restart")
    muted = find(paused, topic, "absence")
    run.check(muted and muted["policy"] == "snooze", "manual snooze")
    later = run.poll(-2)
    run.check(
        focused(later, card) == (card["verdict"] == "confirm"), "expiry respects model verdict"
    )
    ledger.append(entry(topic, run.ago(-3), "Copperfin quarterly royalty statement, period 8"))
    write(reports, ledger)
    resumed = run.poll(-3)
    run.silent(resumed, "statement arrived")
    run.check(not find(resumed, topic, "absence"), "resumed series")


def operations(run):
    topic = "云柏仓储"
    run.start(1350)
    intent = secretary.track(
        run.store,
        title="夜间入库",
        topic=topic,
        why="北门允许外包车队进入",
        next="查北门通行证",
        at=run.ago(-30).strftime("%Y-%m-%dT08:00"),
        zone="UTC",
        every="month",
        policy="adaptive",
        now=run.ago(1350),
    )["intent"]
    intent = secretary.checkpoint(
        run.store,
        intent["id"],
        intent["revision"],
        status="progress",
        outcome="外包车队换季，继续使用北门",
        next="核对新司机通行证",
        now=run.ago(381),
    )["intent"]
    prior = [entry(topic, run.ago(370), "允许北门外包车辆通行")]
    notice = [entry(topic, run.ago(365), "禁止北门外包车辆通行")]
    dispatch = run.connect("dispatch.json", prior)
    gate = run.connect("security.json", notice)
    previous = run.poll(364)
    old = find(previous, topic, "conflict")
    if not old:
        raise ValueError("Missing prior revision")
    quiet.grant(run.store, old["key"], now=run.ago(364))
    granted = run.poll(364)
    run.check(
        granted["grants"] and len(reminders.list_items(run.store)) == 1,
        "early permission active",
    )
    secretary.checkpoint(
        run.store,
        intent["id"],
        intent["revision"],
        status="changed",
        outcome="北门封闭，车队改走西门",
        why="晚班冷藏车需要西门通行许可",
        next="核实西门冷藏车通行规定",
        now=run.ago(363),
    )
    revised = run.poll(363)
    run.silent(revised, "old conflict retired")
    run.check(
        not revised["grants"] and not reminders.list_items(run.store), "old authority withdrawn"
    )
    prior.append(entry(topic, run.ago(12), "允许西门冷藏车通行"))
    notice.append(entry(topic, run.ago(1), "禁止西门冷藏车通行"))
    write(dispatch, prior)
    write(gate, notice)
    card = run.review(topic, "conflict")
    run.check(
        card["revision"] == 3 and all("西门" in q["text"] for q in card["quotes"]),
        "only the current route",
    )
    notice.append(entry(topic, run.today, "西门冷藏车通行争议已解决，统一按新名单核验。"))
    write(gate, notice)
    settled = run.cli("tick")
    run.silent(settled, "settled route")
    run.check(not find(settled, topic, "conflict"), "resolution retained")


def caregiver(run):
    topic = "Fernbank"
    run.start(1560)
    history = [entry(topic, run.ago(1560), "How long is the bus ride to Fernbank clinic?", "user")]
    chat = run.connect("family.json", history, "chat")
    run.silent(run.poll(1560), "isolated trip")
    history += [
        entry(topic, run.ago(380), "Can Mum bring her wheelchair on the Fernbank shuttle?", "user"),
        entry(
            topic,
            run.ago(25),
            "I take Mum to Fernbank clinic. The only accessible shuttle arrives at 09:30 so she needs a later appointment.",
            "user",
        ),
    ]
    write(chat, history)
    run.connect(
        "appointments.json",
        [
            entry(
                topic, run.ago(14), "ET-174 clinic appointment at 10:00. Shuttle arrives at 09:30."
            )
        ],
    )
    run.silent(run.poll(12), "original trip works")
    letter(
        run.root / "clinic.eml",
        run.ago(2),
        "ET-174 outpatient desk",
        "ET-174 clinic rescheduled to 07:40. The shuttle still arrives at 09:30.",
    )
    run.connect("clinic.eml", kind="mail")
    card = run.review(topic, "shift")
    run.check(
        {q["kind"] for q in card["quotes"]} == {"mail", "jsonl", "chat"},
        "joined different subjects through a live graph edge",
    )
    run.cli("grant", card["key"])
    delegated = run.cli("tick")
    active = find(delegated, topic, "shift")
    run.check(
        active
        and (active["state"] == "handled") == (card["verdict"] == "confirm")
        and len(reminders.list_items(run.store)) == int(card["verdict"] == "confirm"),
        "only a confirmed shift may open a task",
    )
    history.append(entry(topic, run.today, "I no longer monitor Fernbank.", "user"))
    write(chat, history)
    withdrawn = run.cli("tick")
    run.silent(withdrawn, "owner withdrew")
    run.check(
        not find(withdrawn, topic, "shift") and not reminders.list_items(run.store),
        "no task from retired evidence",
    )


JOURNEYS = {fn.__name__: fn for fn in (researcher, founder, operations, caregiver)}
COUNTS = ("checks", "processes", "calls", "hits", "missed", "control_windows", "unexpected_focus")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen3-4B-Instruct-2507")
    parser.add_argument("--port", type=int, default=18876)
    parser.add_argument("--case", choices=JOURNEYS, action="append")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for name in args.case or JOURNEYS:
        row = dict.fromkeys(COUNTS, 0)
        row.update(journey=name, failures=[])
        try:
            with (
                tempfile.TemporaryDirectory() as tmp,
                closing(assistant.workspace(None, Path(tmp) / "home")) as store,
            ):
                JOURNEYS[name](Journey(store, Path(tmp), args, row, today))
        except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as err:
            row["failures"].append(str(err))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    summary = {
        "version": __version__,
        "model": args.model,
        "as_of": today.date().isoformat(),
        "synthetic": True,
        "passed": sum(not r["failures"] for r in rows),
        "totals": {key: sum(r[key] for r in rows) for key in COUNTS},
    }
    print(json.dumps(summary, ensure_ascii=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({**summary, "cases": rows}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if len(rows) != summary["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
