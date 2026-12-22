"""Evaluate one configured local model on fixed synthetic scope pairs.

These are synthetic records only. Keep the expected verdict and case label
out of the model inputs. Run every case and preserve failures for inspection.
"""

import argparse
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from contextdock import assistant, stream, stream_model


def run_case(case, model, port):
    now = datetime.now(UTC)
    records = sorted(case["rows"], key=lambda r: -r["at"])
    raw = {}
    original = stream_model._ask
    request = stream_model._request
    raw["stages"] = []
    raw["calls"] = []
    complete = stream_model._complete

    def record(name, endpoint, prompt, data, schema, limit):
        answer = complete(name, endpoint, prompt, data, schema, limit)
        raw["calls"].append({"input": data, "output": answer})
        return answer

    def capture(rows, *args, plan=None):
        answer = request(rows, *args, plan=plan)
        raw["stages"].append(
            {
                "role": "scope" if plan is not None else "answer",
                "optional_offer": bool(plan and stream_model.stream_review.optional_offer(rows)),
                "ids": [r["id"] for r in rows],
                "groups": plan,
                "result": answer,
            }
        )
        return answer

    def trace(batch, *args):
        raw["batch"] = batch
        raw["answer"] = original(batch, *args)
        return raw["answer"]

    with (
        TemporaryDirectory() as tmp,
        closing(assistant.workspace(None, Path(tmp) / "home")) as store,
    ):
        for kind, part in (("chat", records[:1]), ("jsonl", records[1:])):
            path = Path(tmp) / (kind + ".json")
            body = []
            for i, r in enumerate(part):
                entry = {**r, "key": str(i), "at": (now - timedelta(days=r["at"])).isoformat()}
                if kind == "chat":
                    entry["role"] = "user"
                body.append(entry)
            path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            consent = stream.connect(store, kind, path)
            stream.connect(store, kind, path, consent["digest"])
        with (
            patch.object(stream_model, "_ask", trace),
            patch.object(stream_model, "_request", capture),
            patch.object(stream_model, "_complete", record),
        ):
            result = stream.review(store, model=model, port=port, lang="zh")
        suggestion = result["insight"]
        if suggestion:
            details = stream.detail(store, suggestion["key"])
            if {r["id"] for r in details["records"]} != set(suggestion["evidence"]):
                raise ValueError("Lost evidence binding")
        actual = "review" if suggestion else "quiet"
        return {
            "name": case["name"],
            "expected": case["expected"],
            "actual": actual,
            "match": actual == case["expected"],
            "insight": suggestion,
            **raw,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--model", required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--cases", type=Path, help="Alternative synthetic cases JSON file")
    args = parser.parse_args()
    if args.report.exists():
        parser.error("Choose a fresh report file")
    samples = args.cases or Path(__file__).with_name("stream_scope_cases.json")
    results = []
    for case in json.loads(samples.read_text(encoding="utf-8")):
        entry = run_case(case, args.model, args.port)
        results.append(entry)
        print(len(results), entry["expected"], entry["actual"], flush=True)
        args.report.write_text(
            json.dumps(
                {
                    "model": args.model,
                    "type": "synthetic",
                    "instructions": stream_model._instructions("zh"),
                    "scope_instructions": stream_model.stream_review.analyst_prompt("zh"),
                    "optional_instructions": stream_model.stream_review.analyst_prompt(
                        "zh", [{"role": "observation", "text": "自愿"}]
                    ),
                    "results": results,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    matches = sum(r["match"] for r in results)
    print(f"Matched {matches} / {len(results)}")
    if matches != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
