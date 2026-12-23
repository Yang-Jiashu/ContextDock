"""Reconstruct explicit private memory links from a completed First Song replay.

Run with python -m examples.first_song_graph --trace trace.json --out graph.json.
These are editorial associations after replay, not automatically inferred causes.
The output is an actual ContextDock graph read back from a throwaway workspace.
"""

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import assistant, context_graph, memory_links, personal

_RETAINED = "即使已有预览，撤回同意仍阻止改会"


def _evidence(trace):
    """Validate the story against event payloads before authoring its nodes."""
    events = trace["events"]

    def find(op, matches, start=0, ok=True):
        for i in range(start, len(events)):
            row = events[i]
            if row["operation"] == op and row["ok"] is ok and matches(row["result"]):
                return i, row["result"]
        raise ValueError(f"Missing First Song evidence for {op}")

    draft, data = find("propose", lambda r: "budget" in r)
    budget = data["budget"]
    summary = trace["summary"]
    if (
        (summary["before"], summary["after"], summary["test_fee"]) != (300000, 240000, 40000)
        or budget["total"] != summary["after"]
        or not any(
            line["name"] == "测试费"
            and line.get("protected") is True
            and line["quantity"] * line["unit_price"] == 40000
            for line in budget["lines"]
        )
    ):
        raise ValueError("Missing protected testing fee or inconsistent budget")
    sent, handoff = find(
        "apply", lambda r: r.get("status") == "published" and r.get("to") == "auditor", draft + 1
    )
    read, _ = find(
        "check",
        lambda r: (
            r.get("agent") == "auditor"
            and r.get("handoff")
            and all(
                r["handoff"].get(k) == handoff[k]
                for k in ("memory_id", "handoff_id", "fingerprint")
            )
        ),
        sent + 1,
    )
    conflict, check = find("check", lambda r: r.get("agenda", {}).get("status") == "conflict", read)
    agenda = check["agenda"]
    first, second = agenda["missed"]
    if (
        first["sender"] != second["sender"]
        or first["sender"] not in agenda["event"]["summary"]
        or "首演" not in agenda["event"]["summary"]
        or "周会" not in agenda["meeting"]["summary"]
        or "排练" not in first["invitation"]
        or not all("下次一定" in r["reply"] for r in (first, second))
        or not first["at"][:10] < second["at"][:10] < events[conflict]["at"][:10]
        or agenda["late_minutes"] <= 0
    ):
        raise ValueError("Missing paired invitations or timetable conflict")
    preview, initial = find("cancel", lambda r: r.get("status") == "preview", conflict + 1)
    blocked, _ = find(
        "cancel",
        lambda r: "participants must consent" in r.get("message", ""),
        preview + 1,
        ok=False,
    )
    final, revised = find("cancel", lambda r: r.get("status") == "cancelled", blocked + 1)
    if (
        len(set(initial["confirmed"])) != 6
        or set(initial["confirmed"]) != set(agenda["pending"])
        or initial["meeting"] != agenda["meeting"]
        or _RETAINED not in trace["checks"]
        or revised["meeting"]["uid"] != initial["meeting"]["uid"]
        or revised["meeting"]["sequence"] != initial["meeting"]["sequence"] + 1
        or revised["meeting"]["cancelled"] is not True
    ):
        raise ValueError("Incomplete consent, withdrawal or cancellation record")

    def date(at):
        d = datetime.fromisoformat(at)
        return f"{d.month}/{d.day}"

    def clock(i):
        return datetime.fromisoformat(events[i]["at"]).strftime("%H:%M")

    return {
        "budget": [
            ("预算 30 万 → 24 万", [draft], "summary.before + budget.total"),
            ("保留测试费 4 万", [draft], "budget.lines protected"),
            ("交给核价助手", [sent, read], "handoff fingerprint read back"),
        ],
        "concert": [
            (f"{date(first['at'])} 第一次婉拒排练", [conflict], "agenda.missed[0]"),
            (f"{date(second['at'])} 又说「下次一定」", [conflict], "agenda.missed[1]"),
            (
                f"{date(events[conflict]['at'])} {first['sender']}首演与周会冲突",
                [conflict],
                "agenda.event + meeting + late_minutes",
            ),
        ],
        "vote": [
            (f"{clock(preview)} 六人同意", [preview], "confirmed"),
            (
                f"{clock(blocked)} 一人撤回",
                [blocked],
                "first_song.py p6 reject fixture + consent error",
            ),
            ("保留周会", [blocked], _RETAINED),
            (f"{clock(final)} 批准后取消周会", [final], "meeting.cancelled"),
        ],
    }


def reconstruct(raw):
    trace = json.loads(raw)
    facts = _evidence(trace)
    chains, sources, required = {}, {}, set()
    with TemporaryDirectory(prefix="first-song-graph-") as tmp:
        store = assistant.workspace(None, tmp)
        for key, rows in facts.items():
            ids = []
            for index, (label, events, field) in enumerate(rows):
                memory = personal.remember(
                    store, body=label, request_id=f"first-song-{key}-{index}"
                )
                ident = f"memory:{memory['id']}"
                sources[ident] = {"events": events, "field": field}
                if ids:
                    kind = "supports" if key == "vote" and index == 2 else "related"
                    memory_links.link(
                        store,
                        source=int(ids[-1].split(":")[1]),
                        target=memory["id"],
                        source_revision=1,
                        target_revision=1,
                        kind=kind,
                    )
                    required.add((ids[-1], ident, kind))
                ids.append(ident)
            chains[key] = ids[:3]
        graph = context_graph.graph(assistant.workspace(None, tmp), query="", focus="")
    edges = {(e["source"], e["target"], e["kind"]) for e in graph["edges"]}
    if not required <= edges or set(sources) != {n["id"] for n in graph["nodes"]}:
        raise ValueError("Graph read-back missing a memory or relationship")
    return {
        "chains": chains,
        "graph": graph,
        "trace_sha256": hashlib.sha256(raw).hexdigest(),
        "provenance": "Explicit associations reconstructed after synthetic replay; not automatic discovery.",
        "evidence": sources,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.resolve() == args.trace.resolve():
        parser.error("Choose an output separate from the trace")
    result = reconstruct(args.trace.read_bytes())
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
