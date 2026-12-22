"""Local, replayable leads from the current versions of opted-in observations.

A lead is a question for its owner. It is never a fact about them, a memory
write or permission to act. No file, clock, model or network access here.
"""

import hashlib
import itertools
import json
import re
import unicodedata
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median

from .stream_resolution import is_owner, resolved_mail_source, resolved_waits

# Only an explicit first-person statement can seed a personal interpretation.
# Even a direct quote in an email or a model's reply can be someone else's.
_PERSONAL = {"jsonl", "docs", "docthinker", "personal"}
_MIND = {
    "priority": (
        (
            r"我(?:的)?(?:首要任务|最在意|最关心|更看重|优先考虑|最重要的事)|"
            r"my (?:top |first )?priority\b|i prioriti[sz]e\b"
        ),
        71,
        "这是你现在的优先事项吗？",
        "Is this still your priority?",
        "核对最近的取舍，保留最想推进的一步。",
        "Check your recent choices and pick one next step.",
    ),
    "concern": (
        (
            r"我(?:很|最|有点|正在|仍然)?(?:担心|担忧|犹豫|顾虑)|"
            r"i(?:'m| am) (?:concerned|worried|unsure)\b|i worry\b"
        ),
        74,
        "这件事仍让你担心吗？",
        "Is this concern still open?",
        "找一条能消除疑虑的最新证据。",
        "Identify one recent observation that could settle this.",
    ),
    "commitment": (
        (
            r"我(?:答应|承诺|保证|会在|在等|正在等)|"
            r"i (?:promised|commit|will|am waiting for)\b|i'm waiting for\b"
        ),
        72,
        "这个约定还有后续吗？",
        "Does this commitment need follow-up?",
        "先核实是否已收到结果，再决定要不要跟进。",
        "Check for a result before following up.",
    ),
    "hypothesis": (
        (
            r"我(?:的假设是|怀疑|猜测|认为|正在验证|在验证)|"
            r"my hypothesis\b|i (?:suspect|believe|am testing)\b"
        ),
        62,
        "这条判断经得起反例吗？",
        "What could challenge this hypothesis?",
        "选一项会改变判断的反例，对照最近的记录。",
        "Compare recent evidence with a counterexample that would change your view.",
    ),
    "goal": (
        (
            r"我(?:的目标是|想要?|打算|希望|计划|准备|要)|"
            r"my goal\b|i (?:want|plan|hope|intend) to\b"
        ),
        60,
        "这个目标还要继续吗？",
        "Is this goal still active?",
        "先确认是否仍值得投入，再定下一个可核对的结果。",
        "Check that it still matters and define a verifiable outcome.",
    ),
}
_SEEDS = {k: re.compile(v[0], re.IGNORECASE) for k, v in _MIND.items()}
_RETRACT = re.compile(
    r"^我(?:不再|已不|决定放弃|已完成|已经完成)|^i (?:no longer|have finished|abandoned)\b",
    re.IGNORECASE,
)

# Compare only opposite assertions on the *same object* within a topic.
# Requirements and permissions are distinct. A pass on a simulation does
# not contradict a failure on hardware.
_POLARITY = {
    "permission": (
        r"禁止|不允许|不再允许|不准|不得|不可|不接受|\b(?:not allowed|forbid(?:den)?|prohibited|ban(?:ned)?)\b",
        r"允许|可以|准许|接受|\b(?:allow(?:ed)?|permitted)\b",
    ),
    "requirement": (
        r"无需|不需要|不必|不再要求|\b(?:not required|optional)\b",
        r"必须|需要|要求|\b(?:require[ds]?|mandatory)\b",
    ),
    "result": (
        r"尚未通过|未通过|没通过|不通过|失败|\b(?:failed|did not pass)\b",
        r"已经通过|已通过|通过|成功|\bpassed\b",
    ),
}
_MARKERS = {
    k: re.compile(f"(?P<negative>{negative})|{positive}")
    for k, (negative, positive) in _POLARITY.items()
}
_UNCERTAIN = re.compile(
    r"是否|可能|假如|假设|如果|不确定|不禁止|并非|[?？]|\b(if|maybe|might|could)\b"
)
_WINDOW = 56
_HISTORY = 180


def _plain(value):
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _stamp(value):
    at = datetime.fromisoformat(value)
    if at.utcoffset() is None:
        raise ValueError("A UTC timestamp or offset is required")
    return at.astimezone(UTC)


def _active(records, today, *, schedule=timedelta(0)):
    # Newer versions supersede earlier ones, even when backdated.
    latest = {}
    for r in records:
        if r["id"] not in latest or r["version"] > latest[r["id"]]["version"]:
            latest[r["id"]] = r
    active = []
    names = {}
    for r in latest.values():
        dt = _stamp(r["at"])
        age = (today.date() - dt.date()).days
        # Only the optional model window can include upcoming calendar entries.
        if age > _HISTORY or (dt > today and (r["kind"] != "calendar" or dt > today + schedule)):
            continue
        active.append({**r, "dt": dt, "age": age})
        topic = _plain(r["topic"])
        if r["kind"] not in {"personal", "workplace", "docthinker"} and re.fullmatch(
            r"[一-龥]{2,12}|[a-zA-Z][a-zA-Z0-9_-]{3,31}", topic
        ):
            names[topic.casefold()] = topic
    # Private notes and unlabelled exports may reference a project named
    # in another stream. Join only one unambiguous literal name, never a
    # generic label like "Question", "Goal" or an automatically generated check.
    prefixes = defaultdict(set)
    for name in names:
        if not name.isascii():
            prefixes[name[:2]].add(len(name))
    grouped = defaultdict(list)
    for r in active:
        topic = _plain(r["topic"] or r["title"])[:100]
        if r["kind"] in {"docthinker", "workplace"} or (r["kind"] == "personal" and not r["topic"]):
            text = _plain(r["text"])
            extra = set()
            for token in re.findall(r"[一-龥]+|[a-z][a-z0-9_-]+", text[:256].casefold()):
                if token.isascii():
                    if token in names:
                        extra.add(token)
                else:
                    extra.update(
                        token[i : i + n]
                        for i in range(len(token) - 1)
                        for n in prefixes.get(token[i : i + 2], ())
                        if token[i : i + n] in names
                    )
            if len(extra) == 1:
                topic = names[extra.pop()]
                r["linked"] = True
            else:
                topic = text[:100]
        if topic:
            grouped[topic.casefold()].append({**r, "topic": topic})
    for rows in grouped.values():
        rows.sort(key=lambda r: (r["dt"], r["id"]))
    return grouped


def _card(rows, kind, headline, reason, suggestion, score, confidence, *, rule="", topic=None):
    display = topic or rows[-1]["topic"]
    refs = sorted({(r["id"], r["version"]) for r in rows})
    identity = json.dumps([kind, display.casefold(), rule, refs], separators=(",", ":"))
    # Keep enough representatives from both ends of a long series to audit it.
    ids = list(dict.fromkeys(r["id"] for r in rows))
    if len(ids) > 12:
        # Include every contributing source for feedback erasure on disconnect.
        representatives = {r["source"]: r["id"] for r in rows}
        ids = list(dict.fromkeys([*ids[:6], *representatives.values(), *ids[-6:]]))
    return {
        "key": hashlib.sha256(identity.encode()).hexdigest(),
        "topic": display,
        "kind": kind,
        "headline": f"{display[:54]} · {headline}",
        "reason": reason,
        "suggestion": suggestion,
        "score": score,
        "confidence": round(confidence, 2),
        "evidence": ids,
    }


def _self_reports(rows, resolved=None):
    resolved = resolved_waits(rows) if resolved is None else resolved
    reports = {}

    def record(kind, row, phrase):
        existing = reports.get(kind)
        if existing and is_owner(existing[0]) and not is_owner(row):
            return
        reports[kind] = (row, phrase[:110])

    for row in rows:
        if row["age"] >= _WINDOW or row["id"] in resolved or row["id"] in resolved.values():
            continue
        text = row["text"]
        if row["kind"] in {"chat", "agent"} and text.startswith("user · "):
            text = text.removeprefix("user · ")
        elif row["kind"] not in _PERSONAL or text.startswith(
            ("WorkplaceThinker · Snapshot", "LongHorizonOS · Snapshot", "DocThinker · Inference")
        ):
            continue
        if is_owner(row) and row["key"].startswith("goal-"):
            record("goal", row, text)
        phrase = " ".join(text.partition("\n")[0].split())
        # Cancelling one wait must not clear other commitments or goals.
        if re.match(r"我不再等|i (?:am )?no longer wait", phrase, re.IGNORECASE):
            continue
        if _RETRACT.match(phrase):
            # Exported words may revise an inference, not a direct journal statement.
            if is_owner(row):
                reports.clear()
            else:
                reports = {k: item for k, item in reports.items() if is_owner(item[0])}
            continue
        if re.match(r"我想(?:知道|问|了解)|i want to (know|ask)\b", phrase, re.IGNORECASE):
            continue
        for kind, pattern in _SEEDS.items():
            if pattern.match(phrase):
                record(kind, row, phrase)
                if re.search(r"[,;，；]\s*(?:我)?(?:很|仍然)?担[忧心]", phrase):
                    record("concern", row, phrase)
                break
    return reports


def _personal(rows, reports, zh):
    for kind, (anchor, phrase) in reports.items():
        _, score, h_zh, h_en, s_zh, s_en = _MIND[kind]
        # A recurring topic can make a question timely. It cannot prove intent.
        supporting = {}
        for item in rows:
            if (
                item["source"] != anchor["source"]
                and item["age"] < 28
                and _plain(item["text"]) != _plain(anchor["text"])
            ):
                supporting[item["source"]] = item
        selected = sorted(supporting.values(), key=lambda r: r["dt"])
        n = min(3, len(selected))
        count = len(supporting)
        reason = (
            f"记录写着「{phrase}」。近 28 天另有 {count} 个来源提到同一主题。需确认这句话是否代表你的现状。"
            if zh
            else f"One entry says “{phrase}”. The topic also appeared in {count} other sources over 28 days. Check whose words these are and whether they still apply."
        )
        yield _card(
            [anchor, *selected],
            kind,
            h_zh if zh else h_en,
            reason,
            s_zh if zh else s_en,
            score + min(8, n * 4),
            0.52 + 0.06 * n,
            topic=anchor["topic"],
        )


def _claims(text):
    value = unicodedata.normalize("NFKC", text).casefold()
    for clause in re.split(r"[,;。.!\n「」“”]", value):
        if _UNCERTAIN.search(clause):
            continue
        for family, pattern in _MARKERS.items():
            match = pattern.search(clause)
            if match is None:
                continue
            before = clause[: match.start()].strip()
            after = clause[match.end() :].strip()
            if before.endswith(("不", "没", "未", "not")):
                continue
            subject = after or re.sub(r"\s+(is|are|was|were|has)$", "", before)
            subject = re.sub(r"^(?:使用|用|use of |using )", "", subject)
            subject = subject.strip(" :‘’'\"[]")
            if 2 <= len(subject) <= 64 and subject not in {"测试", "验收", "test", "tests"}:
                yield (family, subject), bool(match["negative"])


def _conflicts(rows, zh):
    latest = {}
    conflicts = {}
    for row in rows:
        if row["kind"] in {"history", "calendar", "horizon"} or (
            row["kind"] == "workplace" and not row.get("linked")
        ):
            continue
        for claim, negative in _claims(row["text"]):
            if claim in latest:
                old, prior = latest[claim]
                if prior != negative and old["id"] != row["id"]:
                    conflicts[claim] = (old, row, negative)
            latest[claim] = (row, negative)
    for (family, obj), (old, new, negative) in conflicts.items():
        if new["age"] >= _WINDOW:
            continue
        first, second = old["dt"].date(), new["dt"].date()
        labels = {
            "permission": ("允许", "禁止") if zh else ("allowed", "prohibited"),
            "requirement": ("需要", "无需") if zh else ("required", "optional"),
            "result": ("通过", "未通过") if zh else ("passed", "failed"),
        }[family]
        previous, current = labels if negative else labels[::-1]
        yield _card(
            [old, new],
            "conflict",
            f"「{obj[:24]}」从{previous}变为{current}？"
            if zh
            else f"“{obj[:24]}” changed from {previous} to {current}?",
            f"对「{obj}」，{first} 的记录是“{previous}”，{second} 的记录是“{current}”。请检查两者的适用条件。"
            if zh
            else f"Two entries disagree on “{obj}”. The {first} record indicates {previous}, while the {second} entry indicates {current}. The conditions may have changed.",
            "核对原文、适用范围和生效时间，再继续依赖旧结论的任务。"
            if zh
            else "Check scope and effective date before acting on an earlier conclusion.",
            95,
            0.89,
            rule=family + "-" + obj,
        )


def _verification(rows, zh):
    # Match the task to research decisions and directly cited work observations.
    # A shared label adds context, never proof of success.
    links = {
        r["kind"]: r for r in rows if r.get("linked") and r["kind"] in {"workplace", "docthinker"}
    }
    extra = (
        (" 同主题的记录仅供核对。" if zh else " Related entries are for context only.")
        if links
        else ""
    )
    for row in rows:
        if row["kind"] != "horizon":
            continue
        state, sep, task = (
            row["text"].splitlines()[0].partition(" · ") if row["text"] else ("", "", "")
        )
        if not sep or state not in {"invalid", "stale", "unverified"}:
            continue
        yield _card(
            [row, *links.values()],
            "verification",
            "先核对上游任务" if zh else "Check this upstream task",
            f"LongHorizonOS 中「{task[:100]}」的验证状态为 {state}。{extra}"
            if zh
            else f"LongHorizonOS reports {state} for “{task[:100]}”.{extra}",
            "检查验收证据，必要时重新验证后再推进依赖任务。"
            if zh
            else "Inspect the evidence and recheck before advancing dependent tasks.",
            {"invalid": 93, "stale": 91, "unverified": 73}[state],
            0.95,
            rule=state,
        )


def _activity(rows):
    # Same-day mirrors (including across multiple exports) count once.
    seen = set()
    for row in rows:
        if row["kind"] in {"workplace", "horizon"}:
            continue  # Generated prompts and status snapshots aren't personal activity.
        marker = (row["age"], _plain(row["text"] or row["title"]).casefold())
        if marker in seen:
            continue
        seen.add(marker)
        yield row


def _trend(rows, zh):
    recent = [r for r in rows if r["age"] < _WINDOW]
    prior = [r for r in rows if _WINDOW <= r["age"] < 2 * _WINDOW]
    a, b = len(prior), len(recent)
    dense = recent if b > a else prior
    sources = len({r["source"] for r in dense})
    if (
        not a
        or not b
        or sources < 2
        or max(a, b) < 4
        or abs(a - b) < 3
        or max(a, b) < 2 * min(a, b)
        or len({r["age"] for r in dense}) < 3
    ):
        return
    yield _card(
        prior + recent,
        "trend",
        "提及频率上升，值得复核判断吗？"
        if zh and b > a
        else "提及频率下降，要检查原因吗？"
        if zh
        else "More mentions. Revisit your assumptions?"
        if b > a
        else "Fewer mentions. Check for a gap?",
        f"最近 56 天有 {b} 条相关记录，此前 56 天有 {a} 条。较多的一段来自 {sources} 个来源。记录量也会受数据覆盖影响。"
        if zh
        else f"{b} records in the latest 56 days versus {a} in the previous 56 days. The busier period spans {sources} sources. Coverage may have changed.",
        "先核对来源是否增减，再挑两条独立记录交叉验证。"
        if zh
        else "Check for changes in coverage, then compare two independent records.",
        80 + min(7, abs(a - b)),
        min(0.9, 0.62 + 0.03 * min(a + b, 9)),
        rule="up" if b > a else "down",
    )


def _absence(rows, zh, resolved):
    closed = resolved_mail_source(rows, resolved)
    by_source = defaultdict(dict)
    for row in rows:
        if row["kind"] not in {"workplace", "horizon", "docthinker", "history"}:
            by_source[row["source"]][row["age"]] = row
    for source, days in by_source.items():
        if source == closed:
            continue
        series = list(days.values())[-7:]
        if len(series) < 4:
            continue
        gaps = [left["age"] - right["age"] for left, right in itertools.pairwise(series)]
        period = median(gaps)
        elapsed = series[-1]["age"]
        regular = period <= 45 and all(abs(g - period) <= max(1, period * 0.25) for g in gaps)
        if regular and elapsed >= period * 1.5:
            rhythm = (
                f"最近 {len(series)} 次约每 {period:g} 天一条"
                if zh
                else f"The latest {len(series)} entries were about {period:g} days apart"
            )
            rule = "cadence"
        elif elapsed >= 42 and series[-1]["kind"] in {"mail", "chat", "jsonl", "calendar"}:
            # Irregular contact twice a month can be meaningful without
            # falling on a particular weekday. Use only complete 4-week
            # periods preceding the latest observation, never the gap itself.
            series = [r for r in days.values() if r["age"] - elapsed < 84]
            counts = [sum((r["age"] - elapsed) // 28 == i for r in series) for i in (2, 1, 0)]
            if min(counts) < 2 or max(counts) > min(counts) * 2:
                continue
            distribution = " / ".join(str(n) for n in counts)
            rhythm = (
                f"中断前连续三个 28 天内有记录的天数分别是 {distribution}"
                if zh
                else f"The three preceding 28-day periods had entries on {distribution} days"
            )
            rule = "monthly"
        else:
            continue
        yield _card(
            series,
            "absence",
            "规律出现的记录中断了吗？" if zh else "Has a regular update gone missing?",
            f"同一来源{rhythm}，过去 {elapsed} 天未见新记录。线下情况未知。"
            if zh
            else f"{rhythm}. No new entry in {elapsed} days. Offline activity is unknown.",
            "先核对来源同步和其他渠道，再决定是否跟进。"
            if zh
            else "Verify the feed and other channels before following up.",
            85 + min(5, int(elapsed / period)),
            0.60 + 0.04 * min(7, len(series)),
            rule=f"{rule}-{source}",
        )


def _drift(groups, reports, zh):
    # Compare one stated priority with attention elsewhere, without pretending
    # record volume measures actual time spent.
    candidates = [r["priority"][0] for r in reports.values() if "priority" in r]
    if not candidates:
        return
    anchor = max(candidates, key=lambda row: (row["dt"], row["id"]))
    focus = anchor["topic"].casefold()
    if groups[focus][-1]["age"] < 14:
        return
    activity = [
        [r for r in _activity(rows) if r["age"] < 14] for k, rows in groups.items() if k != focus
    ]
    busy = max(
        (
            rows
            for rows in activity
            if len({r["age"] for r in rows}) >= 3 and len({r["source"] for r in rows}) >= 2
        ),
        key=lambda rows: (len(rows), rows[-1]["id"]),
        default=[],
    )
    if len(busy) < 4:
        return
    other = busy[-1]["topic"][:64]
    yield _card(
        [anchor, *busy],
        "priority",
        "优先事项改变了吗？" if zh else "Have your priorities shifted?",
        f"记录中曾将这件事列为优先项。近 14 天这里没有新记录，「{other}」有 {len(busy)} 条。记录量不能代表投入时间。"
        if zh
        else f"An entry marked this as a priority. It has no new entries in 14 days. “{other}” has {len(busy)}. Counts do not measure time spent.",
        "核实是否已完成或改了方向，再安排下一步。"
        if zh
        else "Check whether the earlier priority is resolved or has changed.",
        83,
        0.68,
        rule="shift",
        topic=anchor["topic"],
    )


def _rank(leads, feedback, now):
    votes = {}
    for item in feedback:
        at = _stamp(item["at"])
        if at <= now and (item["key"] not in votes or at >= votes[item["key"]][0]):
            votes[item["key"]] = (at, item)
    bias = defaultdict(int)
    muted = set()
    for key, (at, item) in votes.items():
        action = item["action"]
        if action in {"dismiss", "done", "reject", "confirm"} or (
            action == "snooze" and now - at < timedelta(hours=1)
        ):
            muted.add(key)
        if now - at < timedelta(days=56):
            weight = {"useful": 6, "confirm": 4, "reject": -12, "dismiss": -6}.get(action, 0)
            bias[_plain(item["topic"]).casefold(), item["kind"]] += weight
    result = []
    for lead in leads:
        if lead["key"] in muted:
            continue
        delta = bias[lead["topic"].casefold(), lead["kind"]]
        lead["score"] = max(0, min(100, lead["score"] + min(12, max(-24, delta))))
        result.append(lead)
    return sorted(result, key=lambda r: (-r["score"], -r["confidence"], r["key"]))


def analyze(records, feedback, now, lang="zh"):
    """Rank questions with evidence, without changing any caller-owned data."""
    if now.utcoffset() is None:
        raise ValueError("An aware evaluation time is required")
    now = now.astimezone(UTC)
    zh = lang != "en"
    groups = _active(records, now)
    closed = {topic: resolved_waits(rows) for topic, rows in groups.items()}
    reports = {topic: _self_reports(rows, closed[topic]) for topic, rows in groups.items()}
    leads = list(_drift(groups, reports, zh))
    for lead in leads:
        # A change of focus replaces the generic question about the same priority.
        reports[lead["topic"].casefold()].pop("priority")
    for topic, rows in groups.items():
        leads.extend(_conflicts(rows, zh))
        leads.extend(_verification(rows, zh))
        leads.extend(_personal(rows, reports[topic], zh))
        leads.extend(_trend(list(_activity(rows)), zh))
        leads.extend(_absence(rows, zh, closed[topic]))
    return _rank(leads, feedback, now)
