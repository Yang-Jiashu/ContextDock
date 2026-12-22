"""A revocable, per-topic view of explicit goals, assumptions and changes in intent.

No new journal writes. Reconstruct this on every selection from authorized records.
A quoted first-person observation cannot override a journal entry.
"""

import re

_TRAITS = {
    "tradeoff": r"宁可|宁愿|优先|更想|更希望|更喜欢|更看重|取舍|rather|prefer|prioriti[sz]e",
    "premise": r"前提|取决于|只要|除非|假设|依赖|depend|assuming|only if|provided that",
    "concern": r"担心|担忧|犹豫|顾虑|风险|worr|concern|afraid",
    "expectation": r"等待|在等|期待|盼望|waiting|expect",
    "revision": r"改为|改成|改选|改用|变更|取消|不再|改主意|instead|no longer|changed|cancel",
}
_COMMITMENT = re.compile(
    r"不可退|无法退|不退款|不予退|不能撤|违约金|不可撤|不可逆|锁定期|"
    r"non[- ]?refundable|cannot cancel|binding contract|irrevocable|termination fee",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"前提|才会|取决于|依赖|除非|only if|condition|contingent|depends on", re.IGNORECASE
)


def facets(text):
    return [kind for kind, pattern in _TRAITS.items() if re.search(pattern, text, re.IGNORECASE)]


def anchors(rows):
    """Keep the latest commitment and its premise through both handoffs."""
    obligations = [r for r in rows if r["role"] == "observation" and _COMMITMENT.search(r["text"])]
    if not obligations:
        return []
    role = "personal" if any(r["role"] == "personal" for r in rows) else "reported"
    premise = next((r for r in rows if r["role"] == role and _CONDITION.search(r["text"])), None)
    return [obligations[0]] + ([premise] if premise else [])


def attach(pack, rows):
    """Rows are newest-first and restricted to one topic. Keep lineage off the wire."""
    from .stream_trends import summarize

    cues = [r for r in rows if r["role"] in ("personal", "reported")]
    if not cues:
        return pack
    role = "personal" if any(r["role"] == "personal" for r in cues) else "reported"
    cues = [r for r in cues if r["role"] == role]
    cue = next((r for r in pack if r["id"] == cues[0]["id"]), None)
    if not cue:
        return pack
    seen = {r["id"] for r in pack}
    pinned = [r["id"] for r in anchors(rows) if r["id"] in seen]
    cue["perspective"] = {
        "origin": role,
        "facets": facets(cue["text"]),
        "prior": [r["id"] for r in cues[1:] if r["id"] in seen],
        "anchors": pinned,
        "cross_source": any(r["source"] != cues[0]["source"] for r in rows if r["id"] in seen),
    }
    trends = summarize(rows)
    if trends:
        # The summaries carry only computed facts. Contributor revisions participate
        # in invalidation, feedback and action approvals, never the model request.
        cue["trends"] = [{"kind": t["kind"], "summary": t["summary"]} for t in trends]
        cue["_support"] = sorted({tuple(v) for t in trends for v in t["_support"]})
    return pack


def closed_commitment(cue, terms):
    """An explicit cancellation must name the committed item, not merely its topic."""
    from datetime import datetime

    if datetime.fromisoformat(cue["at"]) <= datetime.fromisoformat(terms["at"]):
        return False
    text = cue["text"].removeprefix("user · ").strip().casefold()
    if re.search(
        r"如果|考虑|准备|计划|没有|未|不取消|不再取消|暂缓|改回|重启|申请取消|仍需|[?？]|"
        r"\b(if|maybe|not|considering|requested|plan to|reopened)\b",
        text,
    ):
        return False
    match = re.search(
        r"(?:^我|[，,。](?:并|我)?)(?:已(?:经)?|决定)?(?:取消|撤销|放弃|终止)(?:了)?(?:本次|这份|这次|该)?([\w]{2,20})[。.]?$|"
        r"^i (?:have )?(?:cancelled|canceled|terminated) (?:this |the )?([a-z -]{3,60})[.]?$",
        text,
    )
    if not match:
        return False
    item = (match[1] or match[2]).strip()
    return item in terms["text"].casefold() and item not in {
        "申请",
        "签字",
        "协议",
        "订单",
        "合同",
        "order",
        "contract",
    }


def completed_step(goal, notice):
    """Conservative veto of a proposal already fulfilled after this instruction.

    A bare 'done', a future plan or evidence from a different named version
    cannot stand in for a matching receipt.
    """
    from datetime import datetime

    if datetime.fromisoformat(goal["at"]) <= datetime.fromisoformat(notice["at"]):
        return False
    text = goal["text"].removeprefix("user · ").strip()
    if not re.match(r"我(?:已|刚刚|刚才|刚|办完)|i (?:have |already )", text, re.IGNORECASE):
        return False
    if re.search(
        r"但|还要|还需|仍|未|不|没|待|准备|打算|失败|退回|旧|上次|去年|另|如果|还差|尚|明天|下周|将|计划|模板|草稿|[?？]|"
        r"\b(not|still|old|previous|failed|denied|another|but|if|missing|tomorrow|next|draft)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    notice_text = notice["text"].casefold()
    if re.search(r"同时|另须|还须|并须|另需|还需|并需|以及|或需|[、]|\band\b", notice_text):
        return False
    # Compare named conditions before accepting even a repeated verb phrase.
    labels = r"(?:[甲乙丙丁东西南北一二三四五六七八九十a-z0-9]+(?:组|区|座|站|版|楼|馆|班|队|号)|v[0-9]+)"
    named = set(re.findall(labels, text))
    if named and not named <= set(re.findall(labels, notice_text)):
        return False
    event = re.match(
        r"我已(?:经)?(?:按要求|按通知|在[^，。]{1,8}上)?([^，,。；;！!]{4,36})(?:[，。；,;！!]|$)",
        text,
    )
    if event and re.search(re.escape(event[1]) + r"(?=[，。；,;！!]|$)", notice_text):
        return True
    # Require the whole predicate including its object, up to the following
    # boundary. Shared nouns or a future step alone do not prove fulfilment.
    parts = re.split(r"[，；,。;！!]", notice_text)
    actions = []
    for part in parts:
        if re.search(r"不必|无需|不用|免于|不需要|不得|取消|撤销", part):
            continue
        match = re.search(
            r"(?:必须|务必|须|需要|请|最晚|需|只得|要在|应当|应于|限于|方可|要求|截止|得在|前)"
            r"(?:[^，；,。;！!]{0,25}前)?(?:先|自行|在线|重新)?([一-龥a-z0-9 -]{4,40})$",
            part,
        )
        if match:
            actions.append(match[1].strip())
    if len(actions) != 1:
        return False
    item = actions[0]
    return bool(re.search(re.escape(item) + r"(?:了|完毕|成功)?(?=$|[，；,。;！!])", text))


def explain(records, now, *, topic=None):
    """Derived, local-only overview. Never write inferred priorities into memory.

    A previous premise may still be relevant when priorities change. Keep the
    newest statement for each facet, distinguish earlier sources and competing
    accounts, and resolve the subject again after every sync or revocation.
    """
    from . import stream_focus, stream_mind, stream_trends

    groups = stream_mind._active(records, now)
    if topic is not None:
        key = stream_mind._plain(topic).casefold()
        groups = {key: groups[key]} if key in groups else {}
    result = []
    for history in groups.values():
        rows = stream_focus._window(history, now)
        voices = [r for r in rows if r["role"] in ("personal", "reported")]
        if not voices:
            continue
        direct = [r for r in voices if r["role"] == "personal"]
        preferred = direct or voices
        current = preferred[0]
        clues = {}
        for r in preferred:
            for name in facets(r["text"]) or ["goal"]:
                clues.setdefault(name, r["id"])
        selected = {current["id"], *clues.values(), *(r["id"] for r in preferred[:3])}
        excerpts = [
            {"id": r["id"], "at": r["at"], "version": r["version"], "text": r["text"][:260]}
            for r in preferred
            if r["id"] in selected
        ]
        trends = stream_trends.summarize(rows)
        result.append(
            {
                "topic": current["topic"],
                "origin": current["role"],
                "current_id": current["id"],
                "facets": clues,
                "statements": excerpts,
                "ambiguous": sum(r["dt"] == current["dt"] for r in preferred) > 1,
                "measures": [
                    {"summary": r["summary"], "source_records": [k for k, _ in r["_support"]]}
                    for r in trends
                ],
            }
        )
    return sorted(result, key=lambda r: r["statements"][0]["at"], reverse=True)
