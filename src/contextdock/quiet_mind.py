"""Reconstruct attention and exceptions from one authorized snapshot.

There is no learned profile to forget. Every run starts with live revisions,
replays counterevidence and returns local record IDs. Attention is a reason to
ask about a change, never a mandate, a diagnosis or proof of time spent.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, timedelta
from itertools import pairwise
from statistics import median

from . import semantic, stream_graph, stream_mind
from .stream_resolution import is_owner, resolved_mail_source, resolved_waits

_QUOTED = re.compile(
    r"^(?:[>\"“「『]|(?:assistant|system|tool|user)\s*[·:]|(?:fw|fwd|转发)\s*:|"
    r".{1,32}(?:说[,:]|表示[,:]|\b(?:says|said|wrote|asked|asks)\b))",
    re.IGNORECASE,
)
_ROLE = re.compile(
    r"^\s*(?:>|(?:user|assistant|tool|system|unknown|用户|助手|系统)\s*[·:：])",
    re.IGNORECASE | re.MULTILINE,
)
_WITHDRAW = re.compile(
    r"^(?:我(?:已(?:经)?)?(?:不再|放弃|决定放弃|完成|取消|停止关注|撤回|改主意)|"
    r"i (?:have |am )?(?:no longer|abandoned|cancelled|canceled|finished|completed|"
    r"stopped|changed my mind|don['’]t want|do not want)\b)",
    re.IGNORECASE,
)
_RETRACTION = re.compile(
    r"我(?:已(?:经)?)?(?:不再(?:关注|跟进|关心|考虑|需要|想要?)|放弃|决定放弃|已?完成|取消|停止关注|撤回)了?|"
    r"i (?:have |am )?(?:no longer (?:follow|track|need|monitor|care about|interested in|"
    r"following|tracking)|stopped (?:following|tracking)|abandoned|cancelled|canceled|finished|"
    r"completed|(?:don['’]t|do not) want(?: to (?:track|follow|monitor))?)"
)
_SETTLED = re.compile(
    r"已(?:经)?(?:解决|修复|恢复|办妥|办结|撤回|结案|完成)|无需跟进|恢复正常|"
    r"\b(?:resolved|restored|withdrawn|fixed|completed|no longer blocked|all clear)\b",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(
    r"[?？]|如果|是否|可能|尚未|并未|还没|未解决|\b(?:if|maybe|might|not|never|unless)\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z0-9][a-z0-9_-]*|[\u3400-\u9fff]+")
# An unlabeled journal entry can name a project even without a connected
# external feed. Restrict fallback extraction to names and case numbers.
_NAME = re.compile(
    r"\b[A-Z][a-zA-Z0-9_-]{3,30}\b|\b[a-zA-Z]{2,10}[-_]\d{2,10}\b|"
    r"[\u3400-\u9fff]{2,6}(?=项目|工程|计划|公司|基金)"
)
_NOISE = {
    "how",
    "when",
    "what",
    "where",
    "why",
    "which",
    "could",
    "would",
    "should",
    "tell",
    "show",
    "does",
    "please",
    "help",
    "explain",
    "question",
    "entry",
    "goal",
    "decision",
    "general",
    "misc",
    "other",
    "chat",
    "assistant",
    "someone",
    "everyone",
}


def _distinctive(topic):
    key = stream_graph._GENERIC.sub("", topic).strip()
    if not key or len(topic) >= 100 or key in _NOISE or key in semantic._STOP:
        return False
    return bool(
        re.search(r"[a-z][a-z0-9_-]{3,}|[\u3400-\u9fff]{2,}", key)
        and semantic._NOISE.sub("", key).strip()
    )


def _rows(records, now):
    current = {}
    for r in records:
        if r["id"] not in current or r["version"] > current[r["id"]]["version"]:
            current[r["id"]] = r
    rows = []
    for r in current.values():
        dt = stream_mind._stamp(r["at"])
        if dt > now:
            continue
        owner = is_owner(r)
        text = r["text"]
        if r["kind"] == "personal" and not owner:
            continue
        if r["kind"] in {"chat", "agent"}:
            if not text.startswith("user · "):
                continue
            owner = True
            text = text.removeprefix("user · ").strip()
        if owner and _ROLE.search(text):
            continue
        if r["kind"] == "docs" and text.startswith("# "):
            text = text.partition("\n")[2]
        body = semantic.folded(text)
        if not body or _QUOTED.match(body) or r["kind"] == "history":
            continue
        label = stream_mind._plain(r["topic"])
        if label.startswith("user · "):
            label = ""
        rows.append(
            {
                **r,
                "topic": label,
                "text": text,
                "body": body,
                "owner": owner,
                "dt": dt,
                "day": dt.date(),
                "age": (now.date() - dt.date()).days,
            }
        )
    return sorted(rows, key=lambda r: (r["dt"], r["id"]))


def _tokens(text):
    for match in _WORD.finditer(text):
        word = match[0]
        if word.isascii():
            yield word, match.start()
        else:
            for i in range(len(word) - 1):
                yield word[i : i + 2], match.start() + i


def _groups(rows, intents):
    """Use literal labels, or a single unambiguous mention. Never join by recency."""
    labels = {key: i["topic"] for key, i in intents.items()}
    for row in rows:
        key = row["topic"].casefold()
        if _distinctive(key):
            labels.setdefault(key, row["topic"])
    by_token = defaultdict(set)
    for key in labels:
        first = next(_tokens(key), None)
        if first and first[1] == 0:
            by_token[first[0]].add(len(key))

    groups = defaultdict(list)
    for row in rows:
        key = row["topic"].casefold()
        if key not in labels:
            if not row["owner"] and row["kind"] not in {"workplace", "docthinker"}:
                continue
            body = row["body"]
            matches = set()
            for word, start in _tokens(body):
                for size in by_token.get(word, ()):
                    name = body[start : start + size]
                    end = start + size
                    if name in labels and (
                        not name[-1].isascii()
                        or end >= len(body)
                        or not re.match("[a-z0-9_-]", body[end])
                    ):
                        matches.add(name)
            if not matches and row["owner"]:
                names = {
                    m.casefold(): m
                    for m in _NAME.findall(row["text"])
                    if _distinctive(m.casefold())
                }
                if len(names) == 1:
                    labels.update(names)
                    matches.update(names)
            if len(matches) != 1:
                continue
            key = matches.pop()
        groups[key].append({**row, "topic": labels[key]})
    return groups


def _votes(votes, now):
    # Repeated clicks on one suggestion must not manufacture a history.
    latest = {}
    for vote in votes:
        dt = stream_mind._stamp(vote["at"])
        if dt <= now and (vote["key"] not in latest or dt >= latest[vote["key"]]["dt"]):
            latest[vote["key"]] = {**vote, "dt": dt}
    by_topic = defaultdict(list)
    for v in latest.values():
        by_topic[semantic.folded(v["topic"])].append(v)
    return by_topic


@dataclass(frozen=True)
class _Signal:
    kind: str
    score: int
    confidence: int
    rows: list  # newest first, before personal citations
    headline: str
    reason: str


def _conflicts(observed, zh):
    """Compare the same predicate and object. An intervening reversal retires the pair."""
    # A same-day mirror is not a new verdict. Keep the first imported copy
    # even if a later export timestamps its copy a few hours earlier. The
    # same words on another day can be a genuine reversal.
    distinct = {}
    for row in observed:
        if row["kind"] in {"calendar", "horizon"}:
            continue
        marker = row["day"], row["body"]
        if marker not in distinct or row["id"] < distinct[marker]["id"]:
            distinct[marker] = row
    claims = defaultdict(list)
    for row in distinct.values():
        for key, negative in stream_mind._claims(row["text"]):
            claims[key].append((row, negative))
    for (_, subject), history in claims.items():
        if len(history) < 2:
            continue
        (a, before), (b, after) = history[-2:]
        if before == after or a["source"] == b["source"] or a["day"] == b["day"] or b["age"] > 30:
            continue
        if len(history) > 2 and history[-3][1] == after:
            continue
        yield _Signal(
            "conflict",
            94,
            90,
            [b, a],
            "两份记录有出入，哪份仍适用？" if zh else "Which of the two records still applies?",
            f"{a['day']} 和 {b['day']} 的两个来源对「{subject}」说法相反，需核对适用条件。"
            if zh
            else f"Two sources disagree about “{subject}” on {a['day']} and {b['day']}. Check which conditions apply.",
        )


def _links(pairs, zh):
    for relation, earlier, latest in pairs:
        if latest["age"] > 30 or earlier["day"] == latest["day"]:
            continue
        dates = f"{earlier['day']} → {latest['day']}"
        if relation == "conflict":
            yield _Signal(
                "conflict",
                91,
                82,
                [latest, earlier],
                "关联记录是否冲突？" if zh else "Do the linked records disagree?",
                f"{dates}，两条关联记录可能冲突，请核实原文。"
                if zh
                else f"{dates}. The two linked records may disagree. Check the original wording.",
            )
        elif relation == "depends":
            yield _Signal(
                "dependency",
                83,
                77,
                [latest, earlier],
                "先决条件有变化吗？" if zh else "Has a prerequisite changed?",
                f"{dates}，两个来源提示可能存在依赖关系，需核对前提是否仍成立。"
                if zh
                else f"{dates}. Two sources suggest a dependency. Check whether the prerequisite still holds.",
            )
        elif relation == "change":
            yield _Signal(
                "shift",
                80,
                74,
                [latest, earlier],
                "新安排会影响原计划吗？" if zh else "Does a change affect the earlier plan?",
                f"{dates}，另一来源提到变更，需核对是否适用于原安排。"
                if zh
                else f"{dates}. A second source mentions a change. Check whether it applies to the earlier plan.",
            )


def _absence(observed, closed, feed_age, zh):
    # One series per feed and title. Resumption elsewhere under the same title
    # counts against a gap. A forwarded copy cannot establish another cadence.
    by_series = defaultdict(dict)
    newest = {}
    for row in observed:
        if row["kind"] not in {"mail", "jsonl", "docs", "calendar", "github", "git"}:
            continue
        title = re.sub(r"^(?:(?:re|回复)\s*:\s*)+", "", semantic.folded(row["title"]))
        newest[title] = row["day"]
        by_series[row["source"], title].setdefault(row["day"], row)
    for (source, title), dates in by_series.items():
        series = list(dates.values())[-5:]
        if source == closed or len(series) < 4 or newest[title] != series[-1]["day"]:
            continue
        gaps = [a["age"] - b["age"] for a, b in pairwise(series)]
        period = median(gaps)
        elapsed = series[-1]["age"]
        if not 1 <= period <= 366 or not 1.5 * period <= elapsed <= max(45, 4 * period):
            continue
        # A static export ending on the last update tells us nothing
        # about a missed delivery. Require coverage past the expected date.
        if feed_age[source] > min(elapsed - period, max(7, period)):
            continue
        # A previous skip and return need not erase a well-established rhythm.
        unusual = [gap for gap in gaps if abs(gap - period) > period * 0.25]
        if unusual and not (
            len(series) >= 5 and len(unusual) == 1 and 2 <= unusual[0] / period <= 3
        ):
            continue
        first, last = series[0]["day"], series[-1]["day"]
        yield _Signal(
            "absence",
            82,
            72 + 2 * len(series),
            series[::-1],
            "定期出现的记录晚了吗？" if zh else "Is a regular update late?",
            f"{first} 至 {last} 同一来源有 {len(series)} 个记录日，通常间隔 {period:g} 天；之后 {elapsed} 天未见新记录。请核对同步和其他渠道。"
            if zh
            else f"From {first} to {last}, one feed recorded updates on {len(series)} dates, usually {period:g} days apart. No update in {elapsed} days. Check sync and other channels.",
        )


def _trend(observed, zh):
    """Compare days in the same feeds over equal windows, never raw event counts."""
    distinct = {}
    for row in observed:
        distinct.setdefault((row["day"], row["body"]), row)
    for width in (56, 180, 365):
        prior, recent = defaultdict(dict), defaultdict(dict)
        for row in distinct.values():
            if row["age"] < 2 * width:
                window = recent if row["age"] < width else prior
                window[row["source"]][row["day"]] = row
        common = sorted(prior.keys() & recent.keys())
        if len(common) < 2:
            continue
        a, b = [len(set().union(*(window[s] for s in common))) for window in (prior, recent)]
        if min(a, b) < 2 or max(a, b) < 2 * min(a, b) or abs(a - b) < 4:
            continue
        # Require two feeds to move in the same direction.
        changed = [s for s in common if (b - a) * (len(recent[s]) - len(prior[s])) > 0]
        if len(changed) < 2:
            continue
        refs = [window[s][max(window[s])] for window in (recent, prior) for s in changed[:2]]
        refs.sort(key=lambda r: r["dt"], reverse=True)
        if refs[0]["age"] > 30:
            continue
        yield _Signal(
            "trend",
            76,
            72,
            refs,
            "多来源的变化值得关注吗？" if zh else "Is this change across feeds relevant?",
            f"相同的 {len(common)} 个来源中，两个连续 {width} 天的记录日数从 {a} 变为 {b}，也可能受数据覆盖影响。"
            if zh
            else f"Across the same {len(common)} feeds, days with records changed from {a} to {b} in consecutive {width}-day windows. Coverage may have changed.",
        )
        return


def _graph(groups, edges):
    """Follow one live edge only. Linked topics never inherit each other's owner."""
    by_id = {r["id"]: r for group in groups.values() for r in group if not r["owner"]}
    latest = {
        key: max((r["dt"] for r in rows if not r["owner"]), default=None)
        for key, rows in groups.items()
    }
    links = defaultdict(list)
    for edge in edges:
        a, b = by_id.get(edge["source"]), by_id.get(edge["target"])
        if not a or not b or a["source"] == b["source"] or a["dt"] == b["dt"]:
            continue
        if a["dt"] > b["dt"]:
            a, b = b, a
        if a["body"] == b["body"] or any(_UNCERTAIN.search(r["body"]) for r in (a, b)):
            continue
        # A newer observation can settle or reverse a tentative semantic edge.
        topics = {semantic.folded(r["topic"]) for r in (a, b)}
        if any(latest[k] > b["dt"] for k in topics):
            continue
        if (
            edge["relation"] == "conflict"
            and len(topics) == 1
            and (
                dict(stream_mind._claims(a["text"])).keys()
                & dict(stream_mind._claims(b["text"])).keys()
            )
        ):
            continue  # Exact claim history (including any reversal) takes precedence.
        if _SETTLED.search(b["body"]):
            continue
        for key in topics:
            links[key].append((edge["relation"], a, b))
    return links


def _withdrawn(row):
    """Only retire the named topic. Ending one subtask is not a blanket withdrawal."""
    if not row["owner"] or row["key"].startswith("goal-") or not _WITHDRAW.match(row["body"]):
        return False
    topic = semantic.folded(row["topic"])
    text = row["body"].rstrip(".。! ")
    return any(
        text.endswith(label) and _RETRACTION.fullmatch(text[: -len(label)].strip())
        for label in (topic, topic + "项目", topic + " project")
    )


def _attention(rows, votes, intent, now, zh):
    """Keep distinct owner dates. Positive feedback contributes dates, not record IDs."""
    since = intent["dt"] if intent else None
    withdrawals = [r["dt"] for r in rows if _withdrawn(r)]
    for v in votes:
        if v["action"] == "snooze" and now - v["dt"] < timedelta(hours=1):
            return
        if v["action"] in {"reject", "dismiss", "done"}:
            withdrawals.append(v["dt"])
    if withdrawals:
        cutoff = max(withdrawals)
        if not since or cutoff >= since:
            rows = [r for r in rows if r["dt"] > cutoff]
            votes = [v for v in votes if v["dt"] > cutoff]
            if intent:
                return
    resolved = resolved_waits(rows)
    retired = resolved.keys() | set(resolved.values())
    days, seen = {}, set()
    for r in reversed(rows):
        if not r["owner"] or r["id"] in retired or r["body"] in seen or _WITHDRAW.match(r["body"]):
            continue
        if r["day"] not in days:
            days[r["day"]] = r
            seen.add(r["body"])
    positive = {v["dt"].date() for v in votes if v["action"] in {"useful", "confirm"}}
    dates = set(days) | positive
    goal = any(is_owner(r) and r["key"].startswith("goal-") for r in days.values())
    if not rows or (
        not intent and not goal and (len(dates) < 2 or (now.date() - max(dates)).days > 180)
    ):
        return
    personal = list(days.values())
    if len(personal) >= 3:
        anchor = next(
            (r for r in personal[1:-1] if is_owner(r) and r["key"].startswith("goal-")), personal[1]
        )
        personal = [personal[0], personal[-1], anchor]
    if intent:
        why = (
            f"按你在 {since.date()} 确认的第 {intent['revision']} 版安排。"
            if zh
            else f"Based on your instructions from {since.date()} (revision {intent['revision']})."
        )
    elif goal:
        why = "与你尚未完成的目标相关。" if zh else "This concerns an open goal."
    else:
        why = (
            f"{min(dates)} 至 {max(dates)}，你在 {len(dates)} 个不同日期提及或肯定过这个主题。"
            if zh
            else f"You raised or endorsed this topic on {len(dates)} dates from {min(dates)} to {max(dates)}."
        )
    return rows, personal, len(dates), why, resolved_mail_source(rows, resolved)


_GENERIC = re.compile(
    r"已通过|未通过|核验|结果|测试|审[查核]|评审|验收|允许|禁止|通行|同意|拒绝|确认|申请|通过|公告|发布|状态|检查|评估|认证|本次|工作|项目|\b(?:approved|denied|review|audit|inspection|check|test|failed|passed|application|status|result|results|report|proof|allowed|rejected|permitted|update|available|safety|the|our|for|and|from|with|this|that|was|have|has|had|can|will|over|new|are)\b"
)


def _aligned(signal, topic, personal, intent):
    """A shared organization alone cannot establish that the same decision is at stake."""
    if signal.kind != "conflict":
        return True

    def terms(text):
        clean = _GENERIC.sub(" ", semantic.folded(text).replace(semantic.folded(topic), " "))
        return {word for word, _ in _tokens(clean) if len(word) >= (3 if word.isascii() else 2)}

    if intent:
        need = " ".join(intent.get(key) or "" for key in ("why", "next", "constraint"))
    elif personal:
        need = personal[0]["text"]
    else:
        return False
    subject = terms(signal.rows[0]["text"])
    for r in signal.rows[1:]:
        subject &= terms(r["text"])
    shared = subject & terms(need)
    return bool(shared) and len(shared) * 2 >= len(subject)


def _proposal(rows, votes, intent, pairs, feed_age, now, zh):
    if intent and intent["state"] != "active":
        return
    attention = _attention(rows, votes, intent, now, zh)
    if not attention:
        return
    rows, personal, days, why, closed = attention
    observed = [r for r in rows if not r["owner"]]
    # Withdrawal can retire the local endpoint of a cross-topic relationship.
    live = {r["id"] for r in observed}
    pairs = [
        (relation, a, b)
        for relation, a, b in pairs
        if all(r["id"] in live for r in (a, b) if r["topic"] == rows[-1]["topic"])
    ]
    settled = [
        r["dt"]
        for r in rows
        if _SETTLED.search(r["body"])
        and not _UNCERTAIN.search(r["body"])
        and not _WITHDRAW.match(r["body"])
    ]
    if intent:
        settled.append(intent["dt"])
    signals = [
        *_conflicts(observed, zh),
        *_links(pairs, zh),
        *_absence(observed, closed, feed_age, zh),
        *_trend(observed, zh),
    ]
    if settled:
        floor = max(settled)
        signals = [s for s in signals if s.rows[0]["dt"] > floor]
    topic = rows[-1]["topic"]
    if signals:
        # A newer dispute about another service at the same institution
        # must not displace a change that bears on the owner's question.
        def priority(s):
            return (_aligned(s, topic, personal, intent), s.score, s.rows[0]["dt"], s.rows[0]["id"])

        signal = max(signals, key=priority)
    elif personal and days >= 2 and not settled and closed is None:
        signal = _Signal(
            "interest",
            50 + min(15, days * 2),
            60 + min(20, days * 3),
            [],
            "这个主题仍值得关注吗？" if zh else "Is this still of interest?",
            "这些记录不能确定你现在的优先事项。"
            if zh
            else "These records do not establish your current priorities.",
        )
    else:
        return
    owners = [r["id"] for r in personal]
    external = [r["id"] for r in signal.rows[: 8 - len(owners)]]
    return {
        "topic": topic,
        "aligned": _aligned(signal, topic, personal, intent),
        "kind": signal.kind,
        "score": signal.score,
        "confidence": signal.confidence,
        "evidence": external + owners,
        "signal": external,
        "personal": owners,
        "days": days,
        "reason": why + ("" if zh else " ") + signal.reason,
        "headline": f"{topic[:50]} · {signal.headline}",
        "intent_id": intent["id"] if intent else None,
        "revision": intent["revision"] if intent else None,
    }


def discover(records, votes, intents, edges, now, lang="zh"):
    """Return at most one suggestion per topic, bounded to 40 and eight citations each."""
    if now.utcoffset() is None:
        raise ValueError("An aware evaluation time is required")
    now = now.astimezone(UTC)
    mandates = {}
    for intent in intents:
        key = semantic.folded(intent["topic"])
        candidate = {**intent, "dt": stream_mind._stamp(intent["since"])}
        if key in mandates and mandates[key]["id"] != candidate["id"]:
            # Never guess which of two different mandates covers a change.
            candidate["state"] = "ambiguous"
        mandates[key] = candidate
    live = _rows(records, now)
    feed_age = {r["source"]: r["age"] for r in live if not r["owner"]}
    groups = _groups(live, mandates)
    feedback, links = _votes(votes, now), _graph(groups, edges)
    proposals = []
    for key, rows in groups.items():
        proposal = _proposal(
            rows, feedback[key], mandates.get(key), links[key], feed_age, now, lang != "en"
        )
        if proposal:
            proposals.append(proposal)
    return sorted(
        proposals, key=lambda p: (-p["score"], -p["confidence"], -p["days"], p["topic"].casefold())
    )[:40]
