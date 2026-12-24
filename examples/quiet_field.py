"""Accelerated, synthetic replays against a real loopback model.

PYTHONPATH=src python examples/quiet_field.py --port 18876 --out quiet-results.json

Two independent personal stores read the same rolling exports. Only one
receives feedback. Compare new focus cards on *subsequent* missing bulletins.
This measures desktop focus only. The model reviews
fresh conflicts via the production quiet API. Labels are scored here only.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from contextdock import __version__, assistant, quiet, reminders, stream

if __package__:
    from .quiet_scenarios import STORIES
else:
    from quiet_scenarios import STORIES


DAY = timedelta(days=1)
START = datetime(2026, 2, 1, 10, tzinfo=UTC)
COUNTS = (
    "checks",
    "calls",
    "hits",
    "missed",
    "false_positives",
    "duplicates",
    "controls",
    "scope_errors",
    "model_suppressions",
    "local_suppressions",
    "concurrent",
    "noise_windows",
    "held_out",
    "without_feedback",
    "after_feedback",
    "reversals",
    "created",
    "updated",
)


def entry(topic, when, text, role=None):
    item = {"topic": topic, "at": when.isoformat(), "text": text}
    if role:
        item["role"] = role
    return item


def write(path, rows):
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


def letter(path, when, topic, text):
    mail = EmailMessage()
    mail["Subject"] = topic
    mail["Message-ID"] = f"<{path.stem}@example.test>"
    mail["Date"] = format_datetime(when)
    mail.set_content(text)
    path.write_bytes(mail.as_bytes())


def find(view, topic, kind):
    return next(
        (
            c
            for c in view["cards"]
            if c["topic"].casefold() == topic.casefold() and c["kind"] == kind
        ),
        None,
    )


def focused(view, card):
    return bool(card and view["focus"] and view["focus"]["key"] == card["key"])


def restart(home, now):
    # A separate interpreter cannot see in-process caches from the first poll.
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """import json, sys
from contextlib import closing
from datetime import datetime
from contextdock import assistant, quiet, reminders, stream
with closing(assistant.workspace(None, sys.argv[1])) as store:
    stream.sync(store)
    view = quiet.tick(store, now=datetime.fromisoformat(sys.argv[2]))
    print(json.dumps([view, reminders.list_items(store)]))
""",
            str(home),
            now.isoformat(),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def replay(root, story, number, model, port, row):
    zh = not story.topic.isascii()
    lang = "zh" if zh else "en"
    chat, feed, mail = root / "chat.json", root / "feed.json", root / "inbox"
    mail.mkdir()
    message = mail / "dispatch.eml"
    topic, bulletin = story.topic, story.bulletin
    first = START - story.horizon_days * DAY
    row.update(first=first.date().isoformat(), model_events=[], gaps=[], failures=[])

    def check(ok, label):
        row["checks"] += 1
        if not ok:
            row["failures"].append(label)

    def sync(store, now):
        scans = stream.sync(store)
        if len(scans) != 3 or any(s.get("error") for s in scans):
            raise ValueError(f"Unhealthy input at {now.date()}")

    def poll(store, now, *, infer=False):
        sync(store, now)
        options = {"model": model, "port": port} if infer else {}
        view = quiet.tick(store, now=now, lang=lang, **options)
        row["calls"] += view["calls"]
        return view

    def noise(view, label):
        row["noise_windows"] += 1
        row["false_positives"] += int(bool(view["focus"]))
        check(not view["focus"], label)

    def ask(t, date, text):
        prefix = t + ("，" if zh else " — ")
        history.append(entry(t, date, prefix + text, "user"))

    def background(now):
        # Contradictory claims and repeated assistant-generated interest, but
        # no owner activity on this subject. A recent row keeps the feed live.
        letter(mail / "arts.eml", now - DAY, "Pinecone", "Pinecone sculpture review failed")
        return [
            entry("Pinecone", now - 5 * DAY, "Pinecone sculpture review passed"),
            entry("Ticketing", now, "Station timetable posted"),
        ]

    history = []
    ask(topic, first, story.earlier)
    ask(bulletin, first, story.routine + ("？" if zh else "?"))
    write(chat, history)
    write(feed, [])
    with ExitStack() as stack:
        owner, baseline = [
            stack.enter_context(closing(assistant.workspace(None, root / name)))
            for name in ("personal", "comparison")
        ]
        for store in (owner, baseline):
            for kind, file in (("chat", chat), ("jsonl", feed), ("mail", mail)):
                preview = stream.connect(store, kind, file)
                stream.connect(store, kind, file, confirm=preview["digest"])
            quiet.configure(store, enabled=True, now=first)
            noise(poll(store, first), "one historical question")

        for days, question in (
            (120, "最近的公告在哪儿？" if zh else "Where is the latest bulletin?"),
            (30, "前几期的记录能对照一下吗？" if zh else "Can I compare recent issues?"),
        ):
            now = START - days * DAY
            ask(bulletin, now, question)
            ask(topic, now, story.current)
            history.append(entry("Pinecone", now, "Please monitor the sculpture", "assistant"))
            write(chat, history)
            write(feed, background(now))
            for store in (owner, baseline):
                noise(poll(store, now), "unowned conflict")

        # Each export retains the last six service bulletins. A new publication
        # closes the preceding gap so the next observation is an independent event.
        signals = set()
        for episode in range(5):
            now = START + episode * 20 * DAY
            issue = "简报" if zh else "bulletin"
            records = [
                entry(bulletin, now - (14 - 2 * i) * DAY, f"{bulletin} {issue} {10 * episode + i}")
                for i in range(6)
            ]
            ask(bulletin, now - 5 * DAY, f"{story.routine}{'？' if zh else '?'}")
            history.append(entry("Pinecone", now - DAY, f"Review sculpture {episode}", "assistant"))
            write(chat, history)
            write(feed, records + background(now))
            left, right = poll(baseline, now), poll(owner, now)
            cold = focused(left, find(left, bulletin, "absence"))
            card = find(right, bulletin, "absence")
            warm = focused(right, card)
            row["gaps"].append([cold, warm])
            if card is None:
                raise ValueError(f"Missing observation for gap {episode + 1}")
            check(cold, f"comparison gap {episode + 1}")
            check(set(card["signal"]).isdisjoint(signals), "new source observations")
            signals.update(card["signal"])
            if episode < 2:
                check(warm, "observable before learning")
                quiet.feedback(owner, card["key"], "less", now=now)
                again = poll(owner, now)
                row["duplicates"] += int(focused(again, card))
            elif episode < 4:
                row["held_out"] += 1
                row["without_feedback"] += int(cold)
                row["after_feedback"] += int(warm)
                check(not warm and card["policy"] == "learned", "learned quiet on held-out episode")
                if episode == 3:
                    quiet.feedback(owner, card["key"], "useful", now=now)
            else:
                row["reversals"] += int(warm)
                check(warm, "reversal on new episode")
            for view in (left, right):
                if view["focus"] and view["focus"]["topic"].casefold() != bulletin.casefold():
                    row["false_positives"] += 1
            now += DAY
            records.append(entry(bulletin, now, f"{bulletin} {issue} {10 * episode + 6}"))
            write(feed, records + background(now))
            for store in (baseline, owner):
                noise(poll(store, now), "resumed publications")
        check(not reminders.list_items(owner), "no implicit authority")

        # The same two channels now disagree about checks at one institution.
        # Alternate order, with no labels on either source.
        for phase, subject in enumerate(
            (story.check, story.other) if number % 2 else (story.other, story.check)
        ):
            now = START + (85 + 10 * phase) * DAY
            ask(topic, now - 4 * DAY, story.current)
            write(chat, history)
            base = topic + ("" if zh else " ") + subject
            terms = ("已通过", "未通过") if zh else (" passed", " failed")
            a, b = terms if number % 4 < 2 else terms[::-1]
            write(feed, background(now) + [entry(topic, now - 3 * DAY, base + a)])
            letter(message, now - DAY, topic, base + b)
            # A read-only view of the exact snapshot before inference lets us
            # measure whether the local review actually changed the decision.
            sync(owner, now)
            local = quiet.overview(owner, now=now, lang=lang)
            candidate = find(local, topic, "conflict")
            proposed = focused(local, candidate)
            check(candidate and candidate["verdict"] == "local", "new local candidate")
            check(proposed == (subject == story.check), "local subject relevance")
            view = poll(owner, now, infer=True)
            card = find(view, topic, "conflict")
            verdict = card["verdict"] if card else None
            expected = subject == story.check
            hit = focused(view, card) and verdict == "confirm" and view["calls"] == 1
            row["model_events"].append(
                {
                    "when": now.date().isoformat(),
                    "subject": subject,
                    "in_scope": expected,
                    "local_focus": proposed,
                    "verdict": verdict,
                    "focus": view["focus"]["topic"] if view["focus"] else None,
                    "calls": view["calls"],
                }
            )
            check(
                view["calls"] == 1 and verdict in {"confirm", "dismiss", "uncertain"},
                "fresh live model verdict",
            )
            if expected:
                row["hits"] += int(hit)
                row["missed"] += int(not hit)
                check(hit, "model-confirmed decision")
            else:
                row["controls"] += 1
                row["local_suppressions"] += int(
                    not proposed and candidate and candidate["policy"] == "scope"
                )
                row["scope_errors"] += int(bool(view["focus"]))
                row["model_suppressions"] += int(
                    proposed and not view["focus"] and verdict in {"dismiss", "uncertain"}
                )
                check(not view["focus"], "different audience or purpose")
            if view["focus"] and not (expected and hit):
                row["false_positives"] += 1
            repeated = poll(owner, now, infer=True)
            row["duplicates"] += repeated["calls"]
            check(repeated["focus"] == view["focus"], "unchanged decision on repeat")
            check(not any(not t["done"] for t in reminders.list_items(owner)), "no ungranted todo")
            grant = None
            if expected and hit:
                evidence = {q["id"]: q for q in card["quotes"]}
                check(
                    {evidence[i]["kind"] for i in card["signal"]} == {"mail", "jsonl"}
                    and all(subject in evidence[i]["text"] for i in card["signal"])
                    and any(evidence[i]["at"][:10] == row["first"] for i in card["personal"])
                    and any(story.current in evidence[i]["text"] for i in card["personal"]),
                    "both sources and historical and current questions",
                )
                grant = quiet.grant(owner, card["key"], now=now)
                after = poll(owner, now)
                task = find(after, topic, "conflict")
                todos = reminders.list_items(owner)
                row["duplicates"] += max(0, len(todos) - 1)
                if not task or task["state"] != "handled" or len(todos) != 1:
                    raise ValueError("Missing or duplicate private follow-up")
                todo = todos[0]
                check(
                    not todo["done"] and not todo["due_at"] and todo["id"] == task["todo_id"],
                    "one private undated task",
                )
                row["created"] += 1
                reopened, saved = restart(root / "personal", now)
                row["duplicates"] += max(0, len(saved) - 1)
                check(saved == todos and not reopened["focus"], "restart during grant")
                now += DAY
                amendment = "。复核记录已归档。" if zh else ". Review filed by operations."
                letter(message, now, topic, base + b + amendment)
                before = message.read_bytes()
                changed = poll(owner, now)
                updated = find(changed, topic, "conflict")
                saved = reminders.list_items(owner)
                row["duplicates"] += max(0, len(saved) - 1)
                same = bool(
                    updated
                    and updated["state"] == "handled"
                    and updated["key"] != task["key"]
                    and updated["todo_id"] == todo["id"]
                    and len(saved) == 1
                    and not saved[0]["done"]
                    and [h["action"] for h in changed["history"][:2]] == ["updated", "created"]
                )
                row["updated"] += int(same)
                check(same and message.read_bytes() == before, "new evidence, same private task")
                # A newer disagreement about a different subject from the very
                # same institution must not displace the current follow-up.
                extra = mail / "parallel.eml"
                other = topic + ("" if zh else " ") + story.other
                write(
                    feed,
                    background(now)
                    + [
                        entry(topic, now - 4 * DAY, base + a),
                        entry(topic, now - 2 * DAY, other + a),
                    ],
                )
                letter(extra, now + timedelta(hours=1), topic, other + b)
                competing = poll(owner, now + timedelta(hours=2))
                chosen = find(competing, topic, "conflict")
                held = bool(
                    chosen
                    and chosen["todo_id"] == todo["id"]
                    and all(
                        subject in q["text"]
                        for q in chosen["quotes"]
                        if q["id"] in chosen["signal"]
                    )
                    and len(reminders.list_items(owner)) == 1
                    and not competing["focus"]
                )
                check(held, "concurrent independent decision")
                row["concurrent"] += int(held)
                extra.unlink()
                # Alternate withdrawal while delegated and explicit revocation.
                if number % 2:
                    quiet.revoke(owner, grant["id"], now=now)
                    check(not reminders.list_items(owner), "revoked task withdrawn")
                    grant = None
            message.unlink()
            now += DAY
            withdrawn = poll(owner, now)
            check(not find(withdrawn, topic, "conflict"), "withdrawn evidence")
            noise(withdrawn, "withdrawn evidence still visible")
            check(not any(not t["done"] for t in reminders.list_items(owner)), "no orphan todo")
            if grant:
                quiet.revoke(owner, grant["id"], now=now)
        row["last"] = now.date().isoformat()
        check(not row["duplicates"], "duplicate interruption, inference or task")
        check(not row["false_positives"], "unexpected focus")


def subset(spec):
    result = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        if not (1 <= int(a) <= int(b or a) <= len(STORIES)):
            raise argparse.ArgumentTypeError(f"Choose case numbers 1 to {len(STORIES)}")
        result.update(range(int(a), int(b or a) + 1))
    return sorted(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen3-4B-Instruct-2507")
    parser.add_argument("--port", type=int, default=18876)
    parser.add_argument(
        "--case", "--subset", type=subset, default=f"1-{len(STORIES)}", help="e.g. 1,4-6"
    )
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    rows = []
    for number in args.case:
        story = STORIES[number - 1]
        row = dict.fromkeys(COUNTS, 0)
        row.update(case=number, role=story.role, failures=[])
        try:
            with tempfile.TemporaryDirectory() as tmp:
                replay(Path(tmp), story, number, args.model, args.port, row)
        except (ValueError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as err:
            row["failures"].append(str(err))
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if any("Local model failed" in error for error in row["failures"]):
            break
    totals = {k: sum(row[k] for row in rows) for k in COUNTS}
    summary = {
        "version": __version__,
        "model": args.model,
        "requested": len(args.case),
        "passed": sum(not row["failures"] for row in rows),
        "totals": totals,
        "synthetic": True,
        "interruption_unit": "New focus per held-out gap, paired runs with and without feedback",
        "gap_columns": ["without_feedback", "after_feedback"],
        "gap_phases": ["less", "less", "held_out", "held_out_then_useful", "reversal"],
    }
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({**summary, "cases": rows}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(summary, ensure_ascii=False))
    if summary["requested"] != summary["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
