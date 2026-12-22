"""Offline verification of a saved paired evaluation. No model or network needed.

Run with the original wheel installed and the matching evaluate.py and case files.
Exit 0 means the recorded run passes, 1 means verified but below target and 2
means missing or inconsistent evidence. Replay checks internal consistency, not
the origin of the recorded answers. It cannot attest live inference or detect
a coordinated rewrite of the responses and every dependent artifact.
"""

import argparse
import importlib.util
import json
import re
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from contextdock import stream, stream_model

HERE = Path(__file__).resolve().parent
# Pin the original holdout independently of its report. Custom cases must
# use distinct filenames and are verified against their own run manifest.
SEALED = {
    "confirm-life.jsonl": "74c5ff31d4531468fbac35257ec47a883472f0c9ca504fdf925f0a011b194fd2",
    "confirm-work.jsonl": "e7ef121371d3d43e7e7418ea75df3f7313534506d1369c4c289b356eb37accaf",
    "holdout-life.jsonl": "24654fc37f27608469d4a710745cc70e60cab26cb9bf3189a6b104bbb4626d83",
    "holdout-work.jsonl": "96e127c229b4e27ddb875e18ef40136bdbaf46cdb99ec422e25de47bdd13da1e",
    "second-life.jsonl": "b4ca14c4817ce8bed4b101105db091d50567dedab3a5ecb863d508fc22d27bd6",
    "second-pro.jsonl": "25b46a2b46972b4af9fa4afc8a938b45632d2d7987b6867104faf944629535a6",
}


def _evaluator():
    spec = importlib.util.spec_from_file_location("persona_evaluator", HERE / "evaluate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluator = _evaluator()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(items):
    data = dict(items)
    check(len(data) == len(items), "duplicate JSON field")
    return data


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def same(actual, expected, message):
    # Keep booleans distinct from 0/1, even deep in an answer or evidence list.
    check(
        json.dumps(actual, sort_keys=True, allow_nan=False)
        == json.dumps(expected, sort_keys=True, allow_nan=False),
        message,
    )


def _manifest(meta, paths, cases):
    check(len({p.name for p in paths}) == len(paths), "ambiguous case filenames")
    check(isinstance(meta["model"], str) and meta["model"].strip(), "missing model")
    check(type(meta["port"]) is int and 1024 <= meta["port"] <= 65535, "invalid port")
    check(type(meta["workers"]) is int and 1 <= meta["workers"] <= 8, "invalid worker count")
    digest = evaluator.digest
    same(meta["cases"], {p.name: digest(p.read_bytes()) for p in paths}, "case hashes differ")
    for name, expected in SEALED.items():
        if name in meta["cases"]:
            same(meta["cases"][name], expected, "sealed holdout changed")
    same(meta["personas"], Counter(c["persona"] for c in cases), "persona coverage differs")
    same(meta["review_version"], stream_model.REVIEW_VERSION, "review version differs")
    same(meta["evaluator"], digest((HERE / "evaluate.py").read_bytes()), "evaluator differs")
    modules = Path(stream.__file__).parent.glob("stream*.py")
    same(meta["modules"], {p.name: digest(p.read_bytes()) for p in modules}, "install differs")


def _clock(case, row):
    # Source timestamps are stored at second precision. The current statement
    # was written 16 days before the evaluation's observation cutoff.
    for source in row.get("sources", []):
        if source["text"] == case[row["arm"]] and source["title"] == "近况":
            return datetime.fromisoformat(source["at"]) + timedelta(days=16, minutes=2)
    # Open-ended reviews send dated facts even when no card survives.
    for call in row["calls"][: row["initial_calls"]]:
        data = call["input"]
        for source in data.get("records", []) if isinstance(data, dict) else data:
            if source["text"] == case[row["arm"]] and source["title"] == "近况":
                return datetime.fromisoformat(source["at"]) + timedelta(days=16, minutes=2)
    return None


def _replay(case, row, number, meta):
    calls = row["calls"]
    n = row["initial_calls"]
    check(isinstance(calls, list) and type(n) is int and 1 <= n <= len(calls), "missing calls")
    check(not row.get("error"), "failed inference")
    arm = row["arm"]
    when = _clock(case, row)
    check(not row["card"] or when is not None, "missing current statement")
    original = when or datetime.now(UTC)
    answers = iter(calls)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return original.astimezone(tz)

    def saved(model, port, prompt, content, schema, limit):
        request = next(answers, None)
        check(request is not None, "missing recorded response")
        check(model == meta["model"] and port == meta["port"], "wrong model endpoint")
        same(request["prompt"], evaluator.digest(prompt.encode()), "wrong prompt")
        same(request["input"], content, "wrong evidence or arm")
        return request["output"]

    # Rebuild the isolated stores using the original generation and review code.
    # The response boundary is replaced before the first request can be issued.
    with (
        patch.object(evaluator, "datetime", Clock),
        patch.object(stream_model, "datetime", Clock),
        patch.object(stream, "datetime", Clock),
        patch.object(stream, "_now", lambda: original.isoformat()),
        patch.object(stream_model, "_complete", saved),
    ):
        replay = evaluator.run(case, arm, 72132 + number, meta["model"], meta["port"])
    check(next(answers, None) is None, "unused response")
    replay["grade"] = evaluator.grade(case, replay)
    check(not replay["grade"]["error"], "model did not see the user and latest change")
    if when is None and replay.get("after"):
        # A missed initial card has no recorded timestamp. A spurious card after
        # closure is a failure even when its timestamp-based hashes are unknown.
        for key in ("key", "feedback_key", "window"):
            check(re.fullmatch("[0-9a-f]{64}", row["after"][key]), "invalid card hash")
            replay["after"][key] = row["after"][key]
    same(row, replay, "changed calls, sources, card, cache, closure or grade")
    return replay


def _summary(pairs):
    summary = evaluator.metrics(pairs)
    n = len(pairs)
    # Require one correct arm of each type, independently of aggregate recall.
    active = [r for p in pairs for r in p["runs"] if r["arm"] == "active"]
    passive = [r for p in pairs for r in p["runs"] if r["arm"] == "passive"]
    passed = (
        n >= 100
        and len(active) == len(passive) == n
        and sum(r["grade"]["match"] for r in active) * 10 >= 9 * n
        and sum(bool(r["card"]) for r in passive) * 20 <= n
        and sum(all(r["grade"]["match"] for r in p["runs"]) for p in pairs) * 10 >= 9 * n
        and all(
            g["trace"] and g["closed"] and g["repeat"] and not g["error"]
            for p in pairs
            for r in p["runs"]
            for g in [r["grade"]]
        )
    )
    same(summary["passed"], passed, "inconsistent acceptance thresholds")
    return summary


def audit(directory, paths):
    meta = read(directory / "manifest.json")
    cases = evaluator.load(paths)
    check(cases, "empty evaluation")
    _manifest(meta, paths, cases)
    expected = {f"pair-{i:03}.json" for i in range(len(cases))}
    same(sorted(p.name for p in directory.glob("pair-*.json")), sorted(expected), "pair coverage")
    pairs = []
    for i, case in enumerate(cases):
        path = directory / f"pair-{i:03}.json"
        pair = read(path)
        same(pair["id"], i, "wrong pair ID")
        same(pair["persona"], case["persona"], "wrong persona")
        runs = pair["runs"]
        same(sorted(r["arm"] for r in runs), ["active", "passive"], "wrong paired arms")
        for row in runs:
            try:
                _replay(case, row, i, meta)
            except (KeyError, TypeError, ValueError, IndexError) as exc:
                raise ValueError(f"{path.name} {row['arm']}: {exc}") from exc
        pairs.append(pair)
    summary = _summary(pairs)
    same(read(directory / "metrics.json"), summary, "reported metrics differ from replay")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--cases",
        type=Path,
        nargs="+",
        default=[HERE / "second-life.jsonl", HERE / "second-pro.jsonl"],
    )
    args = parser.parse_args(argv)
    print("Offline replay of recorded responses only. No live model inference.")
    try:
        score = audit(args.directory, args.cases)
    except (
        KeyError,
        IndexError,
        TypeError,
        ValueError,
        OSError,
        OverflowError,
        RuntimeError,
    ) as exc:
        print(f"Incomplete or inconsistent evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(score, sort_keys=True))
    return 0 if score["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
