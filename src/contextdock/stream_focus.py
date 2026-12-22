"""Select one decision window from the ordinary, consented stream snapshot.

Choose bounded excerpts with optional observed cadence. No model call,
embedding store, or additional permission is needed to assemble the window.
"""

import re
from collections import defaultdict
from datetime import UTC, timedelta
from itertools import pairwise
from statistics import median

from . import stream_mind as mind
from . import stream_perspective
from .stream_resolution import is_owner, resolved_mail_source, resolved_waits

_LIMIT = 6
_FIRST = re.compile(
    r"^(?:我(?!们|校|区|院|市|省|镇|司|馆|方|县|国|局|部|店|单位)|i\b|my\b)", re.IGNORECASE
)
_CHOICE = re.compile(
    r"截止|定稿|签字|签约|不可退|到期|审批|前提|条件|取决于|依赖|预算|"
    r"\b(?:deadline|decide|due|renewal|expires?|depends?|nonrefundable|budget|approval)\b",
    re.IGNORECASE,
)
_CHANGE = re.compile(
    r"取消|撤回|改为|改用|已收|不再|更正|已完成|已通过|未通过|仍缺|还缺|只缺|最新|必须|禁止|"
    r"\b(?:cancelled|canceled|withdrawn|received|instead|revised|resolved|completed|missing|must|failed)\b",
    re.IGNORECASE,
)


def _role(row, now):
    if row["dt"] > now:
        return "scheduled"
    if is_owner(row):
        return "personal"
    if row["kind"] in {"agent", "chat"}:
        return "reported" if row["text"].startswith("user · ") else "observation"
    if row["kind"] in {"jsonl", "docs", "docthinker"} and _FIRST.match(row["text"].strip()):
        return "reported"
    return "observation"


def _window(rows, now):
    # Retire the precise wait and its matching source, not other work on this topic.
    closed = resolved_waits(rows)
    mailbox = resolved_mail_source(rows, closed)
    if closed:
        rows = [r for r in rows if r["id"] not in closed and r["source"] != mailbox]
    result = []
    for row in reversed(rows):
        role = "receipt" if row["id"] in closed.values() else _role(row, now)
        result.append({**row, "role": role})
    return result


def _recent_gap(present):
    """Stable interval on one exact series, never a claim about offline activity."""
    series = defaultdict(dict)
    newest = {}
    for r in present:
        if r["role"] != "observation" or r["kind"] not in {
            "mail",
            "jsonl",
            "docs",
            "chat",
            "github",
        }:
            continue
        title = mind._plain(r["title"]).casefold()
        if not title:
            continue
        newest.setdefault(title, r["age"])
        series[r["source"], title].setdefault(r["age"], r)
    gaps = []
    for (_, title), days in series.items():
        samples = list(days.values())[:7]
        if len(samples) < 5 or newest[title] < samples[0]["age"]:
            continue
        spans = [b["age"] - a["age"] for a, b in pairwise(samples)]
        period = median(spans)
        elapsed = samples[0]["age"]
        if (
            period > 45
            or elapsed < 2 * period
            or max(abs(period - x) for x in spans) > max(1, period * 0.25)
        ):
            continue
        # Bind every contributor to the cache and approval. Only the interval,
        # count and one representative excerpt are sent to the model.
        summary = {
            "previous_dates": len(samples),
            "median_days": period,
            "days_since_last_record": elapsed,
        }
        gaps.append(
            (
                elapsed / period,
                {
                    **samples[0],
                    "cadence": summary,
                    "_support": [(r["id"], r["version"]) for r in samples],
                },
            )
        )
    return max(gaps, key=lambda g: g[0])[1] if gaps else None


def _terms(row):
    # Prefer a detail tied to the same decision over generic project chatter.
    text = mind._plain(row["title"] + " " + row["text"][:260]).casefold()
    return set(re.findall(r"[a-z][a-z0-9_-]{2,}", text)) | set(
        re.findall(r"(?=([一-龥]{2}))", text)
    )


def _corroboration(rows, priority):
    keys = set()
    reserved = set()
    series = set()
    for row in priority:
        if row:
            reserved.add(row["id"])
            series.add((row["source"], row["title"]))
            if row["role"] in ("reported", "personal", "scheduled"):
                keys.update(_terms(row))
    evidence = (
        r
        for r in rows
        if r["id"] not in reserved
        and r["role"] == "observation"
        and (r["source"], r["title"]) not in series
    )
    size, match = max(
        ((len(_terms(r) & keys), r) for r in evidence), key=lambda pair: pair[0], default=(0, None)
    )
    return match if size else None


def _candidate(rows):
    cues = [r for r in rows if r["role"] in {"personal", "reported"}]
    if not cues:
        return None
    focus = next((r for r in cues if r["role"] == "personal"), cues[0])
    # A date is a prospective choice, never evidence that work was done.
    appointment = next((r for r in reversed(rows) if r["role"] == "scheduled"), None)
    present = [r for r in rows if r["role"] != "scheduled"]
    decision = next((r for r in present if _CHOICE.search(r["title"])), None)
    if decision is None:
        decision = next((r for r in present if _CHOICE.search(r["text"][:260])), None)
    change = next((r for r in present if _CHANGE.search(r["text"][:260])), None)
    support = any(r["source"] != focus["source"] for r in present)
    if not appointment and not any(r["id"] != focus["id"] for r in present):
        return None
    score = (
        bool(appointment),
        focus["role"] == "personal",
        bool(change or decision),
        support,
        present[0]["dt"],
        focus["dt"],
        focus["id"],
    )
    # Keep the first explicit goal as well as its latest revision. New evidence
    # must not disappear behind six recent but unrelated feeds.
    first = next((r for r in reversed(cues) if r["role"] == focus["role"]), focus)
    gap = _recent_gap(present)
    # Avoid losing a binding commitment behind routine changes. A later
    # correction and the immediately preceding viewpoint both matter.
    previous = next((r for r in cues if r["role"] == focus["role"] and r is not focus), None)
    pinned = stream_perspective.anchors(present)
    # A completion should displace an obsolete plan, not the policy it
    # fulfilled. Keep both candidate notices and their supporting facts.
    context = []
    if re.match(
        r"我(?:已|刚|办完|把.{1,50}(?:办好|交完|提交|签收)了)|i(?:['’]ve | have | already )",
        focus["text"].removeprefix("user · ").strip(),
        re.IGNORECASE,
    ):
        owner = next(
            (
                r
                for r in cues
                if r is not focus
                and r["role"] == focus["role"]
                and (focus["role"] == "personal" or r.get("source") == focus.get("source"))
            ),
            None,
        )
        facts = [r for r in present if r["role"] == "observation"]
        if owner and facts and focus["dt"] > facts[0]["dt"]:
            context = [owner, *facts[:4]]
    priority = [focus, appointment, *pinned, gap, *context, change, decision, previous, first]
    return score, priority, present


def _take(priority, rows):
    selected = {}
    sources = set()
    seen = set()

    def keep(row):
        if row is None:
            return
        if row["id"] in selected:
            if "cadence" in row:
                selected[row["id"]] = row
            return
        if len(selected) >= _LIMIT:
            return
        identity = (row["role"], row["topic"], row["title"], row["text"][:260])
        if identity in seen:
            return
        seen.add(identity)
        selected[row["id"]] = row
        sources.add(row["source"])

    for row in priority:
        keep(row)
    for row in rows:
        if row["source"] not in sources:
            keep(row)
    for row in rows:
        keep(row)
    return sorted(selected.values(), key=lambda r: (r["dt"], r["id"]))


def select(records, now):
    """One bounded pack. Sort on timestamps, never on insertion order."""
    if now.utcoffset() is None:
        raise ValueError("An aware evaluation time is required")
    now = now.astimezone(UTC)
    groups = mind._active([r for r in records if "id" in r], now, schedule=timedelta(hours=48))
    windows = [_window(rows, now) for rows in groups.values()]
    best = max((item for w in windows if (item := _candidate(w))), key=lambda x: x[0], default=None)
    if best:
        _, priority, rows = best
        priority.append(_corroboration(rows, priority))
        # Simultaneously ingested records can have identical event times.
        # Prefer literal relevance over the order their sources were attached.
        terms = set().union(
            *(_terms(r) for r in priority if r and r["role"] in ("personal", "reported"))
        )
        # Reserve a slot before optional history fills the window. A correction
        # need not use any of the change keywords to invalidate an old plan.
        observed = [r for r in rows if r["role"] in {"observation", "receipt"}]
        if observed:
            latest = (r for r in observed if r["dt"] == observed[0]["dt"])
            priority.insert(1, max(latest, key=lambda r: len(_terms(r) & terms)))
    else:
        priority = []
        rows = sorted(
            (r for w in windows for r in w if r["role"] != "scheduled"),
            key=lambda r: (r["dt"], r["id"]),
            reverse=True,
        )
    pack = [
        {k: r[k] for k in ("id", "version", "at", "kind", "topic", "title", "role")}
        | {"text": r["text"][:260]}
        | ({"truncated": True} if len(r["text"]) > 260 else {})
        | {k: r[k] for k in ("cadence", "_support") if k in r}
        for r in _take(priority, rows)
    ]
    return stream_perspective.attach(pack, rows) if best else pack
