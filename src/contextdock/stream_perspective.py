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
        # Imported first-person accounts do not share an identity across feeds.
        # Apply this boundary before source IDs are removed from the wire batch.
        "prior": [
            r["id"]
            for r in cues[1:]
            if r["id"] in seen and (role == "personal" or r["source"] == cues[0]["source"])
        ],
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


_INSTRUCTION = re.compile(
    r"必须|务必|(?<![无不免])(?:须|需要|需)|(?<!申)请(?:务必)?|应当|应于|要在|得在|要求"
)
_DEADLINE = re.compile(
    r"^(?:最晚|最迟|截止)?(?:在|于)?(?:[本今明早昨晚周星期下年月日天一二三四五六七八九十"
    r"零两点时分午上下\d:./-]|开门|关门|闭馆|下班|截止){1,20}(?:之)?前"
)
_UNSETTLED = re.compile(
    r"但|还要|还需|仍|未|不|没|待|准备|打算|失败|退回|驳回|撤回|改回|旧|上次|上周|"
    r"上月|上个|上回|去年|此前|之前|曾经|另|如果|还差|尚|明天|下周|计划|模板|草稿|"
    r"部分|一半|仅|只|稍后|再说|可能|似乎|撤销|作废|失效|等候|模拟|[?？]"
)
# The receipt may end with a confirmation, not a second unexamined predicate.
_CONFIRMATION = re.compile(
    r"(?:并且?|也)?(?:我)?(?:已经|已)?(?:"
    r"(?:收到|拿到)了?[^,。;!]{0,20}(?:回执|确认(?:短信|邮件|函)?|凭证)|"
    r"[^,。;!等需将再要]{0,12}(?:已受理|已生效|已通过|已确认|确认生效|核对无误|设置成功)|"
    r"确认(?:过|无误|了)?|核对过了?)"
)
_SETTING = re.compile(
    r"(?:(?:把|将)(.{2,32}?)(?:调整?|设置?|设定|改)|(?:调整|设置|设定|更改)(.{2,32}?))"
    r"(?:到|为|至|成)了?(.+)"
)
_LABEL = re.compile(
    r"[甲乙丙丁东西南北一二三四五六七八九十a-z0-9]+(?:组|区|座|站|版|楼|馆|班|队|号)|v[0-9]+"
)


def progress_report(text):
    """Route observed progress to receipt review, without declaring success."""
    text = text.removeprefix("user · ").strip()
    if re.match(
        r"我(?:已|刚|办完|把.{1,50}(?:办好|交完|提交|签收)了)|i(?:['’]ve | have | already )",
        text,
        re.IGNORECASE,
    ):
        return True
    # Acknowledgement can follow the description of an action. A conditional,
    # quoted example or proposed plan is not a report of what happened.
    if not text.startswith("我") or re.search(
        r"如果|假如|假设|要是|等到|打算|准备|计划|想要|希望|预计|到时|将会|示例|模板|[?？「『“\"]",
        text,
    ):
        return False
    clauses = re.split("[，,。；;！!]", text)
    return any(
        _CONFIRMATION.fullmatch(c.strip())
        or re.fullmatch(
            r"(?:已|已经)?(?:收到|拿到)了?[^，。]{0,16}(?:回单|签收单|受理单|回函)", c.strip()
        )
        for c in clauses[1:]
        if not re.search("未|没|等待|如有|尚需|有待|将要|之后|再|的话", c)
    )


def _single_instruction(text, receipt):
    """Keep the entire object and any restrictions in the affirmative clause."""
    if re.search(r"同时|另须|还须|并须|另需|还需|并需|以及|或需|[、]|\band\b", text):
        return None
    steps = []
    for part in re.split(r"[,。;!\n]", text):
        part = part.strip()
        if re.search(r"不必|无需|不用|免于|不需要|不得|取消|撤销", part):
            continue
        marker = _INSTRUCTION.search(part)
        if not marker and not _DEADLINE.match(part):
            # An unmarked continuation could be another required step.
            if (
                steps
                and part
                and not re.search(
                    r"照常|照旧|沿用|不受影响|保持不变|按原(?:安排|排班|计划)$|^.*?凭.{1,15}直接进入$",
                    part,
                )
            ):
                return None
            continue
        action = _DEADLINE.sub("", part[marker.end() :] if marker else part)
        action = re.sub(r"^(?:先|自行|在线)", "", action)
        if action:
            # A label from an unrelated clause cannot validate this receipt.
            if not set(_LABEL.findall(receipt)) <= set(_LABEL.findall(part)):
                return None
            steps.append(action)
    return steps[0] if len(steps) == 1 else None


def _predicate(text):
    """Compare whole predicates, including any destination value and unit.

    Chinese 把/将 moves the object ahead of the verb. Allow the result marker
    to move with the verb, without matching an arbitrary substring of the noun.
    """
    text = re.sub(r"(?:成功|完毕)?了?$", "", text)
    setting = _SETTING.fullmatch(text)
    if setting:
        return "设置", setting[1] or setting[2], setting[3]
    if text.startswith(("把", "将")) and not text.endswith(("调好", "办妥")):
        text = text.removesuffix("好")
    front = re.fullmatch(r"(?:把|将)(.{2,40}?)([一-龥]{2})", text)
    if front:
        verb, item = front[2], front[1]
    else:
        verb, item = text[:2], text[2:].removeprefix("了")
    verb = {"递交": "提交", "上交": "提交", "调好": "调整", "办妥": "办理"}.get(verb, verb)
    return verb, item, ""


def completed_step(goal, notice):
    """Only a later first-person receipt for the same single step can veto review."""
    from datetime import datetime
    from unicodedata import normalize

    if (
        goal.get("role") not in (None, "personal", "reported")
        or notice.get("role") not in (None, "observation")
        or goal.get("truncated")
        or notice.get("truncated")
        or goal.get("topic", "").casefold() != notice.get("topic", "").casefold()
        or datetime.fromisoformat(goal["at"]) <= datetime.fromisoformat(notice["at"])
    ):
        return False
    text = normalize("NFKC", goal["text"].removeprefix("user · ")).strip().casefold()
    speaker = re.match(r"我(?:已经|已|刚刚|刚才|刚|(?=办完))(?:按要求|按通知)?", text)
    if not speaker or _UNSETTLED.search(text):
        return False
    # Never borrow the requested action from a later clause or a quotation.
    clauses = re.split(
        r"[,。;!\n]+|(?<=[^,。;!\n])(?=并确认)", text[speaker.end() :].rstrip(",。;!")
    )
    if any(not _CONFIRMATION.fullmatch(c.strip()) for c in clauses[1:]):
        return False
    instruction = _single_instruction(normalize("NFKC", notice["text"]).casefold(), text)
    if not instruction or len(instruction) < 4:
        return False
    event = clauses[0].strip()
    if not instruction.startswith(("在", "到", "向", "通过")):
        event = re.sub(r"^在(?:系统|平台|网站|手机)上", "", event)
    return _predicate(instruction) == _predicate(event)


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
