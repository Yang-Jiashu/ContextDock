"""Build a self-contained, script-free replay from a contract_demo JSON report."""

import argparse
import base64
import json
from html import escape
from pathlib import Path


def line(item):
    return f"""<li><small>#{int(item["id"])} · {escape(item["title"])}</small>
    <p>{escape(item["text"])}</p></li>"""


def panel(stage):
    day = int(stage["day"])
    insight = stage.get("insight")
    if "insight" not in stage:
        state = "仅统计，未开启模型复核"
        action = ""
    elif insight:
        state = escape(insight["headline"])
        action = f"""<p class="step">{escape(insight["suggestion"])}</p>
        <details><summary>为什么值得核对</summary><p>{escape(insight["reason"])}</p></details>"""
    else:
        state = "保持安静"
        action = "<p>这次复核没有生成新的建议卡。</p>"
    facts = "".join(line(x) for x in stage["inputs"])
    evidence = ""
    if insight or stage.get("evidence"):
        entries = stage.get("evidence", [])
        if (
            not insight
            or not entries
            or len(entries) != len(set(insight["evidence"]))
            or {x["id"] for x in entries} != set(insight["evidence"])
        ):
            raise ValueError("Evidence mismatch")
        evidence = f"""<details><summary>展开 {len(entries)} 条支持记录</summary>
          <ul>{"".join(line(x) for x in entries)}</ul></details>"""
    repeat = ""
    if "repeat_unchanged" in stage:
        repeat = "重复复核已去重" if stage["repeat_unchanged"] else "重复复核需要检查"
    return f"""<section id="d{day}">
    <div class="box">
    <div class="tag">第 {day} 天　·　{int(stage["records"]):,} 条记录</div>
    <h2>{state}</h2>{action}<div class="check">{repeat}</div></div>
    <div class="material"><h3>当时的记录</h3><ul>{facts}</ul>{evidence}</div></section>"""


def contrast(data, other):
    if other is None:
        return ""
    if (
        data.get("purpose") != "hosting"
        or other.get("purpose") != "internal"
        or other.get("synthetic") is not True
        or not data["model"]
        or other["model"] != data["model"]
        or len(other["stages"]) != len(data["stages"])
    ):
        raise ValueError("Use hosting and internal reports from the same model")
    for a, b in zip(data["stages"], other["stages"], strict=True):
        if not a.get("common_inputs") or any(
            a[k] != b[k] for k in ("day", "common_inputs", "gap", "trends", "records", "sources")
        ):
            raise ValueError("Different external evidence")
    stage = other["stages"][0]
    (cue,) = [r["text"] for r in stage["inputs"] if r["title"] == "复盘"]
    card = stage["insight"]
    result = escape(card["suggestion"]) if card else "保持安静，本次没有生成复核卡。"
    return f"""<div class="contrast"><h3>如果是为内部训练采购呢？</h3>
    <small>第 145 天 · 同一批数据，只改一条个人记录</small>
    <p>「{escape(cue)}」</p><b>小渡</b>　{result}</div>"""


def render(data, other=None):
    if data.get("synthetic") is not True or [s["day"] for s in data["stages"]] != [145, 146, 149]:
        raise ValueError("Use a synthetic contract_demo report")
    stages = data["stages"]
    brand = Path(__file__).resolve().parents[2] / "docs" / "brand"
    icon = base64.b64encode((brand / "dori.svg").read_bytes()).decode()
    logo = base64.b64encode((brand / "lockup.svg").read_bytes()).decode()
    cohort, usage = stages[0]["trends"]
    gap = stages[0]["gap"]
    prior = cohort["before"]["云端托管"]
    later = cohort["after"]["云端托管"]
    if any(type(n) is not int for n in (prior, later, cohort["count"])):
        raise ValueError("Invalid observation type")
    count = cohort["count"]
    if not 0 <= prior <= count or not 0 <= later <= count or not count:
        raise ValueError("Invalid observation count")
    css = Path(__file__).with_name("contract_report.css").read_text(encoding="utf8")
    purpose = "内部训练" if data.get("purpose") == "internal" else "客户托管"
    labels = ["年约待定", "改为月付", "清单补发"]
    choices = "".join(
        f'<input type="radio" name="day" id="t{s["day"]}" {"checked" if i == 0 else ""}>'
        for i, s in enumerate(stages)
    )
    timeline = "".join(
        f'<label for="t{s["day"]}"><small>第 {s["day"]} 天</small>{labels[i]}</label>'
        for i, s in enumerate(stages)
    )
    bars = "".join(
        f'<div class="bar"><span>{label}</span><meter min="0" max="{count}" value="{v}">{v}/{count}</meter><b>{v} 家</b></div>'
        for label, v in [("首次", prior), ("最近", later)]
    )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
    <link rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,{icon}">
    <title>ContextDock · 四十八万元的决定</title><style>{css}</style></head>
    <body><main><header><img class="brand" alt="ContextDock" src="data:image/svg+xml;base64,{logo}">
    <span>模拟采购　/　运行记录</span></header>
    <div class="intro"><div><div class="tag">岚图　·　{int(stages[0]["sources"])} 个模拟来源　·　{purpose}</div>
    <h1>试用量还在涨，<br>这笔 <em>48 万</em> 年约<br>该签吗？</h1></div>
    <aside><h3>偏好云端托管的客户</h3>{bars}
    <p>两轮走访同一批 {count} 家客户，排除转发记录。</p>
    <div class="line"><small>试用周用量</small><strong>{int(usage["first"]):,} → {int(usage["last"]):,} 卡时</strong></div>
    <div class="line"><small>签回清单</small><strong>{gap["median_days"]:g} 天一次，已隔 {int(gap["days_since_last_record"])} 天</strong></div></aside></div>
    <div class="legend"><h3>回到当时</h3><small>以上统计截至第 145 天</small></div>
    {choices}<nav aria-label="选择复核时间">{timeline}</nav>
    {"".join(panel(s) for s in stages)}
    {contrast(data, other)}
    <footer>{escape(data.get("model") or "本地统计")}　·　离线回放<br>模拟数据。客户偏好不等于付费承诺，缺少记录也不能证明没有成交。</footer>
    </main></body></html>"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--compare", type=Path, help="Matching internal-purpose model report")
    args = cli.parse_args()
    other = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    html = render(json.loads(args.report.read_text(encoding="utf-8")), other)
    with args.out.open("x", encoding="utf-8") as dest:
        dest.write(html)


if __name__ == "__main__":
    main()
