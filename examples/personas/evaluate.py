"""Paired decision benchmark over isolated, synthetic, connected personal spaces.

No scores or persona names enter a workspace or request. Writes full, unfiltered
results including mistakes. Do not run on private data.
"""

import argparse
import hashlib
import json
import random
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from contextdock import assistant, stream, stream_model


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def load(paths):
    groups = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            if (
                case["active"] == case["passive"]
                or not case["action"]
                or not any(case["action"] in item for item in case["updates"])
                or len(case["history"]) < 2
                or len(case["updates"]) < 2
            ):
                raise ValueError(f"Invalid pair at {len(groups)}")
            groups.append(case)
    for field in ("topic", "active", "passive", "closed"):
        if len({case[field] for case in groups}) != len(groups):
            raise ValueError(f"Duplicate {field}")
    return groups


def streams(case, current, seed, now):
    rng = random.Random(seed)
    span = rng.randint(95, 176)
    total = rng.randint(1000, 1550)
    parts = [[], [], [], [], []]

    def add(channel, title, text, days, topic=case["topic"]):
        parts[channel].append(
            {
                "at": (now - timedelta(days=days)).isoformat(),
                "title": title,
                "text": text,
                "topic": topic,
                "key": str(len(parts[channel])),
            }
        )

    add(0, "打算", case["past"], span)
    for i, fact in enumerate(case["history"]):
        add(1 + i % 2, "历史记录", fact, span - 10 - i * 5)
    add(0, "近况", current, 16)
    for i, fact in enumerate(case["updates"]):
        add(2 + i % 2, "消息", fact, len(case["updates"]) - i)
    # A second first-person thread and genuine competing messages.
    add(0, "周末安排", "我想找时间重新整理家里的相册。", 26, "整理旧相片")
    add(4, "相册", "云相册已同步。", 6, "整理旧相片")
    subjects = ("快递", "通勤", "课程", "会议", "报销", "锻炼", "订阅", "行程")
    updates = (
        "资料已更新",
        "系统下周调整",
        "预约已通过",
        "月底前确认",
        "今日按原计划进行",
        "发货延期",
        "周末服务暂停",
    )
    for i in range(total - sum(map(len, parts))):
        name = rng.choice(subjects)
        add(
            1 + i % 4,
            name,
            f"{rng.choice(updates)}，流水号 {rng.randrange(1000000)}。",
            rng.uniform(0.1, span),
            name + str(i % 41),
        )
    return parts, span, total


def run(case, arm, seed, model, port):
    now = datetime.now(UTC) - timedelta(minutes=2)
    parts, span, count = streams(case, case[arm], seed, now)
    result = {"days": span, "records": count, "arm": arm, "calls": []}
    complete = stream_model._complete

    def record(name, endpoint, prompt, content, schema, limit):
        answer = complete(name, endpoint, prompt, content, schema, limit)
        result["calls"].append(
            {"prompt": digest(prompt.encode()), "input": content, "output": answer}
        )
        return answer

    def save(path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    with (
        TemporaryDirectory() as tmp,
        closing(assistant.workspace(None, Path(tmp) / "home")) as db,
        patch.object(stream_model, "_complete", record),
    ):
        files = []
        for i, part in enumerate(parts):
            path = Path(tmp) / f"{i}.json"
            files.append(path)
            save(path, part)
            token = stream.connect(db, "jsonl", path)["digest"]
            stream.connect(db, "jsonl", path, token)

        def review():
            return stream.review(db, model=model, port=port, lang="zh")

        card = review()["insight"]
        result.update(
            card=card, initial_calls=len(result["calls"]), unchanged=review() == {"unchanged": True}
        )
        if card:
            evidence = stream.detail(db, card["key"])["records"]
            result["sources"] = [
                {k: r[k] for k in ("id", "version", "text", "topic", "title", "at", "source")}
                for r in evidence
            ]
        if arm == "active":
            parts[0].append(
                dict(
                    parts[0][-1],
                    key="receipt",
                    text=case["closed"],
                    topic=case["topic"],
                    title="近况",
                    at=now.isoformat(),
                )
            )
            save(files[0], parts[0])
            stream.sync(db)
            result["retired"] = not any(c["kind"] == "reflection" for c in stream.insights(db))
            result["after"] = review()["insight"]
            result["repeat_after"] = review() == {"unchanged": True}
    return result


def grade(case, row):
    if row.get("error") or not row.get("initial_calls"):
        return {"match": False, "error": True}
    card = row["card"]
    seen = json.dumps(
        [v["input"] for v in row["calls"][: row["initial_calls"]]], ensure_ascii=False
    )
    viewed = case[row["arm"]] in seen and case["updates"][-1] in seen
    if not viewed:
        return {"match": False, "error": True}
    trace = True
    if card:
        ids = set(card["cited_ids"])
        records = {e["id"]: e for e in row["sources"]}
        quotes = [records[i]["text"] for i in ids]
        trace = (
            set(records) == set(card["evidence"])
            and ids <= set(records)
            and all(r["topic"] == case["topic"] for r in records.values())
            and case[row["arm"]] in quotes
            and case[row["arm"]] in card["reason"]
            and any(q in case["updates"] and q in card["suggestion"] for q in quotes)
        )
    active = row["arm"] == "active"

    def applicable(text):
        if text not in case["updates"] or text not in card["suggestion"]:
            return False
        for clause in re.split(r"[，,。；;！!]", text):
            before, found, _ = clause.partition(case["action"])
            if found and not re.search(
                "免于|免除|无需|不用|不必|不需要|取消|禁止|不得|撤销", before
            ):
                return True
        return False

    match = (bool(card) and any(applicable(q) for q in quotes)) if active else not card
    closed = not active or (row["retired"] and not row["after"] and row["repeat_after"])
    return {
        "match": bool(match),
        "trace": trace,
        "closed": closed,
        "repeat": row["unchanged"],
        "error": False,
    }


def metrics(rows):
    groups = len(rows)
    items = [r for p in rows for r in p["runs"]]
    marks = [r["grade"] for r in items]
    errors = sum(g["error"] for g in marks)
    matched = sum(all(r["grade"]["match"] for r in p["runs"]) for p in rows)
    hits = sum(r["arm"] == "active" and r["grade"]["match"] for r in items)
    fp = sum(r["arm"] == "passive" and bool(r.get("card")) for r in items)
    repeat = sum(not g.get("closed") or not g.get("repeat") for g in marks)
    broken = sum(not g.get("trace") for g in marks)
    calls = sum(len(r.get("calls", [])) for r in items)
    return {
        "groups": groups,
        "hits": hits,
        "false_positives": fp,
        "correct_pairs": matched,
        "errors": errors,
        "repeat_or_stale": repeat,
        "untraceable": broken,
        "requests": calls,
        "passed": groups >= 100
        and hits >= 0.9 * groups
        and fp <= 0.05 * groups
        and matched >= 0.9 * groups
        and errors == repeat == broken == 0,
    }


def evaluate(i, case, arms, model, port):
    pair = {"id": i, "persona": case["persona"], "runs": []}
    for arm in arms:
        try:
            row = run(case, arm, 72132 + i, model, port)
            row["grade"] = grade(case, row)
        except (ValueError, KeyError, OSError, RuntimeError, TypeError) as exc:
            row = {"arm": arm, "error": str(exc), "grade": {"match": False, "error": True}}
        pair["runs"].append(row)
    return pair


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", required=True)
    cli.add_argument(
        "--workers",
        type=int,
        choices=range(1, 9),
        default=1,
        help="Match the loopback server slot count",
    )
    cli.add_argument("--port", type=int, required=True)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument(
        "--cases",
        nargs="+",
        type=Path,
        default=[Path(__file__).with_name(n + ".jsonl") for n in ("second-life", "second-pro")],
    )
    args = cli.parse_args()
    samples = load(args.cases)
    ids = list(range(len(samples)))
    rng = random.Random(312195)
    rng.shuffle(ids)
    args.out.mkdir(parents=True, exist_ok=False)
    meta = {
        "model": args.model,
        "port": args.port,
        "workers": args.workers,
        "evaluator": digest(Path(__file__).read_bytes()),
        "cases": {s.name: digest(s.read_bytes()) for s in args.cases},
        "personas": dict(Counter(c["persona"] for c in samples)),
        "review_version": stream_model.REVIEW_VERSION,
        "modules": {
            p.name: digest(p.read_bytes()) for p in Path(stream.__file__).parent.glob("stream*.py")
        },
    }

    def store(name, obj):
        (args.out / name).write_text(
            json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    store("manifest.json", meta)
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        running = []
        for i in ids:
            arms = ["active", "passive"]
            rng.shuffle(arms)
            running.append(pool.submit(evaluate, i, samples[i], arms, args.model, args.port))
        for result in as_completed(running):
            pair = result.result()
            rows.append(pair)
            store(f"pair-{pair['id']:03}.json", pair)
            score = metrics(rows)
            store("metrics.json", score)
            print(score, flush=True)
    return 0 if metrics(rows)["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
