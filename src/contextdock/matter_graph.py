"""Identity links for evidence. A link may explain a change, never confer authority."""

import re
from collections import defaultdict

from . import operations, stream, stream_graph

# A bare number or a subject prefix is never globally unique.
_REFERENCE = re.compile(
    r"(?P<kind>\b(?:request|proposal|submission|paper|order|contract|project|application|"
    r"invoice|ticket|case|booking|claim|job|issue|reservation|shipment|reference)\b|"
    r"工单|订单|申请|合同|案件|项目|编号|预约|单号|稿件)"
    r"\s*(?:(?:id|no\.?|number|编号|号)\s*)?[:：#-]?\s*(?P<number>[a-z]{0,8}[-_]?\d{3,15})"
    r"(?![a-z0-9])",
    re.IGNORECASE,
)
_CODE = re.compile(r"(?<!\w)[A-Z]{2,9}-\d{3,12}(?!\w)")
_NAMESPACE = re.compile(r"^\[([^\[\]\n]{2,50})\]")


def references(title):
    refs = {m[0].casefold() for m in _CODE.finditer(title)}
    for m in _REFERENCE.finditer(title):
        number = m["number"].casefold()
        if (
            m[0].casefold() not in refs
            and number not in refs
            and not re.fullmatch("20[0-9]{2}", number)
        ):
            refs.add(m["kind"].casefold() + ":" + number)
    return sorted(refs)


def _feed(r):
    # The graph query aliases source to _feed. Never link missing source identities.
    return r.get("source", r.get("_feed"))


def _record(r):
    return stream._hash(
        ["record", r["kind"], _feed(r), r.get("meta", {}).get("account"), r.get("key") or r["id"]]
    )


def _conversation(r):
    # The conversation reader marks only declared user turns this way.
    # An inferred heading made from the turn itself is not a trusted topic.
    if r["kind"] in {"chat", "agent"} and r["text"].startswith("user · "):
        topic = r.get("topic", "")
        if _feed(r) is not None and not topic.startswith("user · "):
            return stream_graph._topic(topic)


def identity(r):
    """The authority for a reply is the conversation, never a shared title or code."""
    meta = r.get("meta", {})
    if r["kind"] == "mail" and meta.get("thread"):
        scope = meta.get("account") or _feed(r)
        if scope is not None:
            return stream._hash(["thread", scope, meta["thread"]])
    if topic := _conversation(r):
        return stream._hash(["conversation", r["kind"], _feed(r), topic])
    return _record(r)


def _link_keys(r):
    meta = r.get("meta", {})
    if r["kind"] == "mail":
        if meta.get("thread"):
            yield "thread", identity(r)
        # A namespaced reference may explain a link across mail threads, but
        # only within one mailbox. It is never used to apply replies or grants.
        if meta.get("account") and (match := _NAMESPACE.match(r["topic"])):
            refs = references(r["topic"])
            if len(refs) == 1 and len(r["topic"]) < 100:
                yield "reference", (meta["account"], match[1].casefold(), refs[0])
    elif _conversation(r):
        yield "conversation", identity(r)
    if r["kind"] in {"mail", "github", "calendar", "docs", "jsonl", "chat", "agent"}:
        runs = {(repo, run) for repo, run, _ in operations.run_refs(r["text"])}
        if len(runs) == 1:
            yield "execution", runs.pop()


def links(rows):
    """Emit a sparse chain per identity in observation order, including title changes."""
    last = {}
    for r in rows:
        linked = set()
        for key in _link_keys(r):
            prior = last.get(key)
            last[key] = r
            if not prior or prior["id"] in linked:
                continue
            if min(len(a["title"].strip()) for a in (prior, r)) >= 2:
                linked.add(prior["id"])
                yield (
                    prior,
                    r,
                    {
                        "basis": "identity",
                        "relation": key[0],
                        "source_quote": prior["title"][:100].strip(),
                        "target_quote": r["title"][:100].strip(),
                        "confidence": 0.95,
                    },
                )


def _items(case, rows):
    """Split only when the same conversation contains competing item numbers."""
    if len(rows) == 1:
        yield case, rows
        return
    identifiers = [set(references(r["title"])) | set(references(r["text"])) for r in rows]
    # A project number repeated on every message cannot disambiguate its orders.
    common = set.intersection(*identifiers)
    if len(set.union(*identifiers) - common) <= 1:
        yield case, rows
        return
    groups = defaultdict(list)
    for r, refs in zip(rows, identifiers, strict=True):
        # Don't assign a bare reply or a multi-item message to either item.
        items = refs - common
        key = stream._hash([case, items.pop()]) if len(items) == 1 else _record(r)
        groups[key].append(r)
    yield from groups.items()


def threads(records, now, rejected=()):
    grouped = defaultdict(list)
    for r in records:
        if r["dt"] <= now:
            grouped[identity(r)].append(r)
    for case, rows in grouped.items():
        rows.sort(key=lambda r: (r["dt"], r["id"]))
        # Rejected associations must not reappear via a different grouping path.
        ids = {r["id"] for r in rows}
        if any(a in ids and b in ids for a, b in rejected):
            for r in rows:
                yield _record(r), [r]
        else:
            yield from _items(case, rows)
