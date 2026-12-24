"""Paired scheduling replay, using the installed package and no model.

python examples/quiet_schedule.py [--out schedule.json]

A rail dispatcher moves to nights and starts checking off private training
reviews later in the day. Both stores receive identical one-time delegations,
check-off times, calendar snapshots and owner preferences. Only one learns.
Times printed below are local. A check-off records when the owner marked a
task done. It does not measure work hours or establish when a shift occurred.
"""

import argparse
import json
import tempfile
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from contextdock import __version__, assistant, autonomy, quiet, reminders, secretary, stream

LOCAL = timezone(timedelta(hours=8))
ZONE = "+08:00"
TOPIC = "Rail safety refresher"
DAY = timedelta(days=1)
FIRST = datetime(2030, 1, 7, 7, 30, tzinfo=LOCAL)
# One private review every four weeks. The final six check-offs follow night shifts.
HISTORY = [(FIRST + 28 * i * DAY, (10, 15) if i < 12 else (15, 20)) for i in range(18)]
TEST = HISTORY[-1][0] + 7 * DAY


def require(value, message):
    if not value:
        raise AssertionError(message)


def calendar(path):
    def stamp(day, hour, minute):
        dt = (TEST + day * DAY).replace(hour=hour, minute=minute)
        return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")

    events = [
        (1, (12, 0), (14, 30), "Family appointment"),
        (2, (9, 0), (10, 15), "Train home"),
        (2, (12, 0), (18, 0), "Rest before night duty"),
        (3, (9, 0), (18, 0), "Off-site course"),
    ]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0"]
    for i, (day, start, end, title) in enumerate(events):
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:roster-{i}@example.test",
                f"DTSTART:{stamp(day, *start)}",
                f"DTEND:{stamp(day, *end)}",
                f"SUMMARY:{title}",
                "END:VEVENT",
            ]
        )
    path.write_text("\n".join([*lines, "END:VCALENDAR", ""]), encoding="utf-8")


def slot(grant):
    if grant["start"] is None:
        require(grant["state"] == "review" and grant["reason"] == "no_slot", "unexpected hold")
        return None
    require(grant["state"] == "planned", "missing authorization")
    return datetime.fromisoformat(grant["start"]).astimezone(LOCAL).strftime("%H:%M")


def request(store, intent, day):
    return autonomy.grant(
        store,
        intent["id"],
        intent["revision"],
        minutes=45,
        window_start="09:00",
        window_end="18:00",
        deadline=day.replace(hour=18, minute=0).isoformat(),
        now=day,
    )["grant"]


def rhythm(store, when):
    rows = quiet.overview(store, now=when)["rhythms"]
    return next((r["period"] for r in rows if r["topic"] == TOPIC and r["zone"] == ZONE), None)


def no_open_work(store, when, grants):
    quiet.tick(store, now=when)
    autonomy.tick(store, now=when)
    rows = autonomy.overview(store)["grants"]
    require(len(rows) == grants, "a new block was created without authorization")
    require(all(g["state"] in {"revoked", "expired", "done"} for g in rows), "open grant")
    require(all(t["done"] for t in reminders.list_items(store)), "pending reminder")


def replay(home, roster, learn):
    results = {}
    with closing(assistant.workspace(None, home)) as store:
        preview = stream.connect(store, "calendar", roster)
        stream.connect(store, "calendar", roster, confirm=preview["digest"])
        quiet.configure(store, enabled=learn, now=FIRST)
        intent = secretary.track(
            store,
            title=TOPIC,
            why="Keep my safety notes current",
            next="Read the new platform procedures",
            at="2030-01-07T18:30",
            zone=ZONE,
            every="month",
            policy="adaptive",
            now=FIRST,
        )["intent"]
        patterns = []
        for i, (day, (hour, minute)) in enumerate(HISTORY):
            if i == 12:
                intent = secretary.checkpoint(
                    store,
                    intent["id"],
                    intent["revision"],
                    status="progress",
                    outcome="Rotated onto night duty",
                    next="Review overnight handovers",
                    now=day,
                )["intent"]
            block = request(store, intent, day)
            if i == 0:
                results["first_review"] = slot(block)
            if i == 14:
                results["after_two_late_checkoffs"] = slot(block)
            completed = day.replace(hour=hour, minute=minute)
            autonomy.finish(store, block["id"], done=True, now=completed)
            patterns.append(rhythm(store, completed))
        require(patterns[:2] == [None, None], "premature preference")
        require(patterns[2:12] == ["morning" if learn else None] * 10, "morning evidence")
        require(patterns[12:14] == [None, None], "a changing pattern must abstain")
        require(patterns[14:] == ["afternoon" if learn else None] * 4, "night rotation")

    with closing(assistant.workspace(None, home)) as store:
        require(rhythm(store, TEST) == patterns[-1], "lost history at restart")
        no_open_work(store, TEST, len(HISTORY))
        for offset, label in enumerate(
            ("open_day", "busy_until_1430", "afternoon_full", "day_full")
        ):
            day = TEST + offset * DAY
            block = request(store, intent, day)
            results[label] = slot(block)
            if label == "day_full":
                require(not block["todo_id"], "a fully booked day received an alarm")
                no_open_work(store, day + DAY, len(HISTORY) + 4)
                require(
                    autonomy.overview(store)["grants"][0]["state"] == "expired", "auto-extension"
                )
            else:
                autonomy.finish(store, block["id"], now=day)

        day = TEST + 5 * DAY
        block = request(store, intent, day)
        results["before_override"] = slot(block)
        secretary.choose(store, TOPIC, "morning", "owner", explicit=True, now=day)
        autonomy.tick(store, now=day)
        revised = autonomy.overview(store)["grants"][0]
        require(revised["todo_id"] == block["todo_id"], "override duplicated a task")
        results["explicit_morning"] = slot(revised)
        secretary.forget_preference(store, TOPIC, source="owner", now=day)
        autonomy.tick(store, now=day)
        results["override_removed"] = slot(autonomy.overview(store)["grants"][0])
        autonomy.finish(store, block["id"], now=day)

        day += DAY
        quiet.configure(store, enabled=False, forget=True, now=day)
        quiet.configure(store, enabled=learn, now=day)
        require(not rhythm(store, day), "forgotten evidence still active")
        no_open_work(store, day, len(HISTORY) + 5)
        fresh = request(store, intent, day)
        results["training_forgotten"] = slot(fresh)
        autonomy.finish(store, fresh["id"], now=day)
        no_open_work(store, day + 35 * DAY, len(HISTORY) + 6)
        grants = autonomy.overview(store)["grants"]
        return results, {
            state: sum(g["state"] == state for g in grants)
            for state in ("done", "revoked", "expired")
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        roster = root / "roster.ics"
        calendar(roster)
        original = roster.read_bytes()
        baseline, counts = replay(root / "baseline", roster, False)
        require(roster.read_bytes() == original, "baseline wrote to calendar")
        learned, other_counts = replay(root / "learning", roster, True)
        require(roster.read_bytes() == original and counts == other_counts, "unequal treatment")
    times = {key: [baseline[key], learned[key]] for key in baseline}
    for key, pair in times.items():
        expected = ["09:00", "09:00"]
        if key in {"open_day", "before_override", "override_removed"}:
            expected[1] = "12:00"
        elif key == "busy_until_1430":
            expected[1] = "14:30"
        elif key == "afternoon_full":
            expected = ["10:15", "10:15"]
        elif key == "day_full":
            expected = [None, None]
        require(pair == expected, f"{key} had unexpected slots {pair}")
    result = {
        "version": __version__,
        "synthetic": True,
        "role": "Night-shift rail dispatcher",
        "model_calls": 0,
        "zone": ZONE,
        "first": FIRST.date().isoformat(),
        "final_check": (TEST + 41 * DAY).date().isoformat(),
        "columns": ["without_learning", "with_learning"],
        "local_start": times,
        "grants_per_store": counts,
    }
    output = json.dumps(result, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
