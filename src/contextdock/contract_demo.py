"""Replay a synthetic procurement decision through the normal personal stream.

python -m contextdock.contract_demo
python -m contextdock.contract_demo --model MODEL --port PORT --report run.json

No existing home or connected file is used. Without a model this only measures
the input, with no claim about what the assistant would recommend.
"""

import argparse
import hashlib
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from . import assistant, stream, stream_focus, stream_mind, stream_model, stream_trends

_TOPIC = "岚图"
_NAMES = [
    "天河",
    "见山",
    "慢岛",
    "连峰",
    "远洲",
    "新谷",
    "正午",
    "凡木",
    "多棱",
    "东栖",
    "乘云",
    "万川",
    "须弥",
    "南陆",
    "文星",
    "九溪",
    "林下",
    "光浦",
    "春池",
    "追光",
    "思远",
    "禾屿",
    "立夏",
    "知秋",
]


def _visits():
    # Independent records in two sources. The second interviewer is different
    # for every subject. Several reports circulate again without new evidence.
    for wave, start in enumerate((34, 91)):
        for i, name in enumerate(_NAMES):
            day = start + i * 2
            if name in {"光浦", "思远"}:
                choice = "未定"
                text = "部署方式要等采购会。"
            elif name in {"天河", "正午"} or (
                wave
                and name
                in [
                    "见山",
                    "慢岛",
                    "远洲",
                    "新谷",
                    "凡木",
                    "东栖",
                    "乘云",
                    "万川",
                    "南陆",
                    "九溪",
                    "春池",
                    "禾屿",
                ]
            ):
                choice = "内网部署"
                text = (
                    "预算申报按自有机房测算。",
                    "生产文档留在公司内网。",
                    "希望把推理服务装到自己机房。",
                )[i % 3]
            else:
                choice = "云端托管"
                text = "试点结束希望继续按量买云服务。" if i % 2 else "想让供应商负责运维。"
            fields = {
                "部署偏好": choice,
                "行业": ("开发工具", "设计", "零售", "传媒")[i % 4],
                "结算周期": "月度" if (i + wave) % 3 == 0 else "季度",
            }
            visit = name + " ｜ " + text + json.dumps(fields, ensure_ascii=False)
            yield day, 2 + (i + wave) % 2, name + " · 试点回访", visit
            if wave and name in {"见山", "慢岛", "禾屿"}:
                for n in range(5):
                    yield day + 1 + n // 3, 6, name + " · 转发", "转发同一份回访｜" + choice + "。"


def _story(purpose):
    yield (
        5,
        0,
        "季度判断",
        "我想用年约锁住折扣，但这笔钱只够押一次。前提是试点转付费后还会用我们的托管算力。",
    )
    if purpose == "internal":
        yield (
            84,
            0,
            "复盘",
            "我已改为只给内部训练预留算力。前提是训练排期不变，这笔需求与客户部署方式、试用和付费无关。",
        )
    else:
        yield 84, 0, "复盘", "我宁可错过一次折扣，也想留足现金。试用热度不等于未来有托管收入。"
    yield 123, 1, "采购签字", "48 万元托管算力年约，不可退款，另有可按月续订的方案。"
    yield from _visits()
    for i in range(12):
        yield 47 + 7 * i, 4, "付费迁移签回清单", f"第 {i + 1} 周已出具托管试点转付费签回清单。"
        yield 64 + 7 * i, 5, "托管用量", f"托管试用周用量 {1000 + 40 * i} 卡时。"
    yield 137, 6, "合作伙伴", "对方销售认为需求仍然旺盛，支持年付。"
    for day in range(1, 142, 4):
        yield day, 9, "接口构建", f"Build {2400 + day} 回归完成，文档已同步。"
    yield 146, 0, "审批结果", "我选择先付一个月，并取消本次年约。"
    yield 149, 6, "补发", "托管转付费签回清单已在项目群补发。"


def _feeds(day, today, purpose="hosting"):
    # Input keys, dates and previous record versions stay stable across checkpoints.
    first = today - timedelta(days=day)
    feeds = [[] for _ in range(10)]

    def add(index, offset, source, topic, title, text):
        stamp = first + timedelta(days=offset)
        feeds[source].append(
            {
                "key": str(index),
                "at": stamp.isoformat(),
                "topic": topic,
                "title": title,
                "text": text,
            }
        )

    for index, (offset, source, title, text) in enumerate(_story(purpose)):
        if offset <= day:
            add(index, offset, source, _TOPIC, title, text)
    background = (
        ("读书会", "分享", "日程改到周二下午。"),
        ("首页", "动效", "图标对齐问题已修复。"),
        ("校招", "面试", "本周评审顺序已定。"),
        ("展会", "名单", "调整入场批次，访客证由前台保管。"),
        ("离线版", "文档", "中文索引重新生成。"),
        ("旅费", "差旅", "财务已核过车票。"),
        ("会议室", "设备", "投影仪已更换。"),
    )
    for i in range(1172):
        add(10000 + i, i * 145 // 1172, i % 10, *background[i % len(background)])
    return feeds


def _ingest(store, folder, day, today, purpose):
    feeds = _feeds(day, today, purpose)
    fixed = [[row for row in feed if row["title"] != "复盘"] for feed in feeds]
    common = hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest()
    for n, feed in enumerate(feeds):
        file = folder / f"source-{n}.json"
        file.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
        if day == 145:
            digest = stream.connect(store, "jsonl", file)["digest"]
            stream.connect(store, "jsonl", file, digest)
    if day > 145:
        synced = stream.sync(store)
        if len(synced) != 10 or any(r.get("error") for r in synced):
            raise ValueError("Failed to update the simulated sources")
        if sum(s["changed"] for s in synced) != 1 or any(s["removed"] for s in synced):
            raise ValueError("Replay must append exactly one new record per checkpoint")
    with stream.transaction(store) as db:
        records, _, _ = stream._snapshot(db)
    if any(r["version"] != 1 for r in records):
        raise ValueError("Existing evidence changed during replay")
    group = stream_mind._active(records, today)[_TOPIC]
    rows = stream_focus._window(group, today)
    gap = stream_focus._recent_gap(rows)
    highlights = {
        145: {"季度判断", "复盘", "采购签字"},
        146: {"审批结果"},
        149: {"补发"},
    }[day]
    return {
        "day": day,
        "records": len(records),
        "as_of": today.isoformat(),
        "common_inputs": common,
        "added": len(records) if day == 145 else 1,
        "sources": len(stream.sources(store)),
        "inputs": [
            {k: r[k] for k in ("id", "title", "text")} for r in group if r["title"] in highlights
        ],
        "trends": stream_trends.summarize(rows),
        "gap": {"title": gap["title"], **gap["cadence"]} if gap else None,
    }


def _review(store, model, port):
    card = stream.review(store, model=model, port=port)["insight"]
    evidence = []
    if card:
        evidence = stream.detail(store, card["key"])["records"]
        if set(card["evidence"]) != {r["id"] for r in evidence}:
            raise ValueError("Incomplete evidence for this model response")
    repeated = stream.review(store, model=model, port=port)
    return {
        "insight": card,
        "evidence": evidence,
        "repeat_unchanged": repeated == {"unchanged": True},
    }


def run_demo(model=None, port=11434, *, purpose="hosting"):
    if purpose not in ("hosting", "internal"):
        raise ValueError("Unknown purchase purpose")
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    report = {"model": model, "synthetic": True, "purpose": purpose, "stages": []}
    with TemporaryDirectory() as sandbox:
        folder = Path(sandbox)
        with closing(assistant.workspace(None, folder / "home")) as store:
            for day in (145, 146, 149):
                date = today - timedelta(days=149 - day)
                token = stream_model._replay_at.set(date)
                try:
                    stage = _ingest(store, folder, day, date, purpose)
                    if model is not None:
                        if day > 145 and any(
                            c["kind"] == "reflection" for c in stream.insights(store)
                        ):
                            raise ValueError("A stale review survived the next record")
                        stage.update(_review(store, model, port))
                    report["stages"].append(stage)
                finally:
                    stream_model._replay_at.reset(token)
    return report


def _print(report):
    print("岚图 · 模拟采购决策", "内部训练" if report["purpose"] == "internal" else "客户托管")
    if report["model"] is None:
        print("离线统计，未调用模型。加上 --model 和 --port 可运行决策复核。")
    else:
        print(f"本地模型 {report['model']}")
    for stage in report["stages"]:
        day = stage["day"]
        print(f"第 {day} 天 · {stage['sources']} 个来源 · {stage['records']} 条记录")
        for entry in stage["inputs"]:
            print(f"  {entry['title']} · {entry['text']}")
        if day == 145:
            for trend in stage["trends"]:
                print(trend["summary"])
            if gap := stage["gap"]:
                print(
                    f"{gap['title']}通常相隔 {gap['median_days']:g} 天，"
                    f"该来源已 {gap['days_since_last_record']} 天未见更新。"
                )
        if "insight" in stage:
            if card := stage["insight"]:
                print(card["headline"], card["reason"], card["suggestion"], sep="\n")
            else:
                print("本轮没有生成模型复核卡。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Local model ID for live review")
    parser.add_argument("--port", type=int, default=11434, help="Loopback port (default 11434)")
    parser.add_argument("--report", type=Path, help="New JSON file for results and model evidence")
    parser.add_argument(
        "--purpose",
        choices=["hosting", "internal"],
        default="hosting",
        help="Change a single decision cue while holding all external facts fixed",
    )
    args = parser.parse_args(argv)
    if args.report and args.report.exists():
        parser.error("Choose a new report file")
    try:
        report = run_demo(args.model, args.port, purpose=args.purpose)
        if args.report:
            with args.report.open("x", encoding="utf-8") as output:
                json.dump(report, output, ensure_ascii=False, indent=2)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    _print(report)
    if args.model is not None:
        stages = report["stages"]
        if [bool(s["insight"]) for s in stages] != [
            args.purpose == "hosting",
            False,
            False,
        ] or not all(s["repeat_unchanged"] for s in stages):
            print("决策卡的出现、撤回或去重未达到本案例预期。")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
