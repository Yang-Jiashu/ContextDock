"""When subjects use different wording, can a local reviewer recover the link?"""

import argparse
import json
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from contextdock import __version__, assistant, quiet, reminders, stream

if __package__:
    from .quiet_field import DAY, entry, letter, write
else:
    from quiet_field import DAY, entry, letter, write

PROBES = [
    (
        "随迁家长",
        "栖岭小学",
        "转学需要带哪些证明？",
        "我女儿转学，除了纸质材料，她的预防针记录电子版可以提交吗？",
        "电子疫苗接种凭证审核",
        "电子校报投稿审核",
    ),
    (
        "Touring sound engineer",
        "BriarHall",
        "Does the venue have a curfew?",
        "Can I use a radio mic on stage at this venue for our lead singer?",
        "wireless microphone clearance",
        "wireless ticket scanner clearance",
    ),
    (
        "果蔬批发商",
        "临江货场",
        "以前常温货车去哪排队？",
        "我要发一车鲜草莓，能不能使用新装的冷藏保鲜设备？",
        "低温库制冷系统验收",
        "办公区供暖系统验收",
    ),
    (
        "Documentary translator",
        "HarborFest",
        "Can a local short open the festival?",
        "Can we show our film with English text on screen for viewers who do not speak Spanish?",
        "English subtitle approval",
        "English catering brochure approval",
    ),
]
NOW = datetime(2026, 10, 19, 10, tzinfo=UTC)


def test_one(directory, probe, observation, model, port):
    role, topic, initial, current, *_ = probe
    chat = directory / "questions.json"
    registry = directory / "registry.json"
    mail = directory / "notice.eml"
    zh = not topic.isascii()
    write(
        chat,
        [
            entry(topic, NOW - age * DAY, msg, "user")
            for age, msg in ((840, initial), (30, current))
        ],
    )
    subject = topic + ("" if zh else " ") + observation
    write(registry, [entry(topic, NOW - 6 * DAY, subject + ("已通过" if zh else " passed"))])
    letter(mail, NOW - DAY, topic, subject + ("未通过" if zh else " failed"))
    with closing(assistant.workspace(None, directory / "home")) as app:
        for kind, path in (("chat", chat), ("mail", mail), ("jsonl", registry)):
            stream.connect(app, kind, path, stream.connect(app, kind, path)["digest"])
        quiet.configure(app, enabled=True, now=NOW)
        stream.sync(app)
        local = quiet.overview(app, now=NOW)
        view = quiet.tick(app, now=NOW, model=model, port=port)
        (card,) = view["cards"]
        return {
            "role": role,
            "observation": observation,
            "local": bool(local["focus"]),
            "verdict": card["verdict"],
            "calls": view["calls"],
            "focus": bool(view["focus"]),
            "unapproved_tasks": len(reminders.list_items(app)),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen3-4B-Instruct-2507")
    parser.add_argument("--port", type=int, default=18876)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    cases = []
    for i, probe in enumerate(PROBES):
        for observation in probe[-2:][:: (-1 if i % 2 else 1)]:
            with tempfile.TemporaryDirectory() as root:
                row = test_one(Path(root), probe, observation, args.model, args.port)
            row["expected"] = observation == probe[-2]
            row["passed"] = (
                row["calls"] == 1
                and not row["unapproved_tasks"]
                and row["focus"] == row["expected"]
                and (row["verdict"] == "confirm") == row["expected"]
            )
            cases.append(row)
            print(json.dumps(row, ensure_ascii=False), flush=True)
    summary = {
        "version": __version__,
        "synthetic": True,
        "model": args.model,
        "passed": sum(x["passed"] for x in cases),
        "cases": cases,
    }
    if args.out:
        args.out.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if summary["passed"] != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
