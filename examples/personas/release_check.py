"""Replay the five required cohorts and evaluate the 3.1 decision gate offline."""

import argparse
import json
from pathlib import Path

from audit import HERE, audit, check, evaluator, read, same

PREVIOUS = ("second-life.jsonl", "second-pro.jsonl")
RETEST = ("holdout-life.jsonl", "holdout-work.jsonl")
FRESH = ("confirm-life.jsonl", "confirm-work.jsonl")
# Original Qwen3-4B decision.3 run. These are row indices in the frozen
# regression fixtures only. They are never supplied to a model.
PRIOR_MISSES = {54, 63, 69, 88}


def thresholds(metrics):
    size = metrics["groups"]
    return (
        size >= 100
        and metrics["hits"] * 100 >= 96 * size
        and metrics["false_positives"] * 100 <= 5 * size
        and metrics["correct_pairs"] * 100 >= 90 * size
        and metrics["errors"] == metrics["repeat_or_stale"] == metrics["untraceable"] == 0
    )


def cohort(directory, model, names):
    paths = [HERE / name for name in names]
    manifest = read(directory / "manifest.json")
    same(manifest["model"], model, "unexpected model")
    metrics = audit(directory, paths)
    check(len(manifest["personas"]) == metrics["groups"], "duplicate personas")
    correct = set()
    for i in range(metrics["groups"]):
        pair = read(directory / f"pair-{i:03}.json")
        for r in pair["runs"]:
            check(90 <= r["days"] <= 365 and 1000 <= r["records"] <= 10000, "short input history")
            if r["arm"] == "active" and r["grade"]["match"]:
                correct.add(i)
    score = dict(metrics, passed=thresholds(metrics))
    if names == PREVIOUS:
        missing = sorted(set(range(100)) - PRIOR_MISSES - correct)
        score["prior_hits_lost"] = missing
        # Same-version control with thinking enabled hit all original positives.
        # Require full retention on this cohort, even for the four historical misses.
        score["passed"] = score["passed"] and not missing and len(correct) == 100
    return score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regression", type=Path, required=True)
    parser.add_argument("--retest3", type=Path, required=True)
    parser.add_argument("--retest4", type=Path, required=True)
    parser.add_argument("--qwen3", type=Path, required=True)
    parser.add_argument("--qwen4", type=Path, required=True)
    args = parser.parse_args()
    old = evaluator.load([HERE / name for name in PREVIOUS])
    retest = evaluator.load([HERE / name for name in RETEST])
    new = evaluator.load([HERE / name for name in FRESH])
    for key in ("persona", "topic", "active", "passive", "closed"):
        combined = old + retest + new
        check(len({c[key] for c in combined}) == len(combined), f"duplicate {key}")
    suites = [
        ("regression", args.regression, "qwen3.8-flash", PREVIOUS),
        ("retest3", args.retest3, "qwen3.8-flash", RETEST),
        ("retest4", args.retest4, "qwen4-35b-a3b", RETEST),
        ("qwen3", args.qwen3, "qwen3.8-flash", FRESH),
        ("qwen4", args.qwen4, "qwen4-35b-a3b", FRESH),
    ]
    passed = True
    for name, directory, model, files in suites:
        score = cohort(directory, model, files)
        print(json.dumps({"cohort": name, "model": model, **score}, sort_keys=True), flush=True)
        passed &= score["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, IndexError, OSError, RuntimeError) as exc:
        raise SystemExit(f"Could not verify the run ({type(exc).__name__})") from exc
