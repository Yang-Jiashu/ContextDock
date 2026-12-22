"""Check narrow, explicit exceptions to a disruption in a model review.

These checks can abstain from one proposed reflection. They never establish
completion in the journal or retire a separate waiting item.
"""

import re

_STABLE = re.compile(
    r"照常|不受影响|仍按原|维持原|保持不变|均不变|时间不变|不作调整|照旧|沿用原|仍然?有效|"
    r"无需重[新复]|无需再|\b(?:unaffected|as scheduled|as usual|unchanged|"
    r"remains? valid|still valid|no need to resubmit)\b"
)
_INTERRUPTED = re.compile(
    r"取消|暂停|停止|关闭|推迟|延期|中断|故障|损坏|无法|"
    r"\b(?:cancelled|canceled|suspended|closed|postponed|delayed|disrupted|unavailable)\b"
)
_REQUIRED = re.compile(r"(?<![无不])(?:须|需)|务必|请在|\b(?:must|required|needs? to|have to)\b")
_MIXED = re.compile(
    r"同时|还要|也要|还有|全部|两种|都要|既要|以及|和|与|另需|还得|另外|"
    r"\b(?:both|and|also|either|or|too|plus)\b"
)
_UNCERTAIN = re.compile(
    r"并非|并不|不再|未必|不一定|考虑|犹豫|可能|仍需|仍须|如果|除非|只要|取决于|待确认|[?？]|"
    r"\b(?:not|unless|if|maybe|might|considering|subject to|pending|provided that)\b|n[’']t\b"
)
# An exception for a completed action cannot be proved by the object
# alone. Keep action classes separate, even when objects share a name.
_ACTIONS = (
    (
        r"提交|上交|上传|递交|传上去|交过|\b(?:submitted|uploaded|filed)\b",
        r"提交|上交|上传|递交|补交|\b(?:submit|upload|file|provide|resubmit)\b",
    ),
    (
        r"缴纳|支付|交费|付清|\bpaid\b",
        r"缴纳|支付|交费|付清|\bpay\b",
    ),
)
_CONDITION = re.compile("|".join(done for done, _ in _ACTIONS))
_ACTOR = re.compile(
    r"我(?:[^，,。]{1,6}时|今天|昨天|上周|此前|之前)?(?:早)?(?:就|已|已经|刚|提前|曾经)?"
)
_RESTRICTED = re.compile(
    r"仅限|除外|限于|审核|通过后|日前|截止|截至|到期|过期|之前完成|"
    r"\b(?:only|except|approved|verified|before|unless|until|expires?)\b"
)


def _terms(text):
    return set(re.findall(r"[a-z][a-z0-9_-]{2,}", text)) | set(
        re.findall(r"(?=([一-龥]{2}))", text)
    )


_COMMON = _terms(
    "monday tuesday wednesday thursday friday saturday sunday the for and this that with "
    "will have from only plan want already previously they those their are"
)


def _object_matches(before, after, gate, request, listing):
    """Require both the earlier offer and the new request to name the same item."""
    condition = gate.string[gate.end() :]
    if gate[0].isascii():
        if not re.fullmatch(r"i(?:'ve| have)? (?:already |previously )?", before):
            return False
        item = re.sub(r"^\s*(?:my |the |a )?", "", after).strip().removesuffix("s")
        noun = rf"\b{re.escape(item)}s?\b"
        return bool(
            len(item) >= 3
            and re.match(r"\s+(?:the |a )?" + noun, condition)
            and re.search(noun, request)
            and re.search(noun, listing)
        )

    actor, _, front = before.partition("把")
    if not _ACTOR.fullmatch(actor) or not (
        actor.endswith(("已", "已经")) or after.startswith(("过", "了", "成功"))
    ):
        return False
    item = re.sub(r"^整[一-龥]", "", front) if front else after.lstrip("过了")
    target = re.split(r"的|仍|沿用|无需|[，,]", condition.lstrip("过了"))[0]
    if len(target) < 2 or len(item) < 2:
        return False
    # A shortened object is only linked through a literal compound
    # repeated in both records. Do not equate two synonyms by topic.
    name = item if item.endswith(target) else item + target
    return name in listing and name in request


def _completed(cue, exception, request, listing):
    """Link a first-person completion to the exempt group, not just its deadline."""
    for pattern, required in _ACTIONS:
        gate = re.search(pattern, exception)
        if not gate or not re.search(required, request):
            continue
        for clause in re.split(r"[，,。.!！;；\n]", cue.removeprefix("user · ")):
            clause = clause.strip()
            action = re.search(pattern, clause)
            if action and _object_matches(
                clause[: action.start()], clause[action.end() :], gate, request, listing
            ):
                return True
    return False


def unchanged_option(batch, cue, cited):
    """Require a cited goal, an earlier listing and the cited latest observation."""
    focus = [r for r in batch if r.get("role") in ("personal", "reported") and r["text"] == cue]
    if len(focus) != 1 or focus[0]["id"] not in cited:
        return False
    topic = focus[0]["topic"].casefold()
    facts = [r for r in batch if r.get("role") == "observation" and r["topic"].casefold() == topic]
    if (
        len(facts) < 2
        or facts[-1]["id"] not in cited
        or not set(cited) <= {r["id"] for r in facts + focus}
    ):
        return False
    latest = facts[-1]
    cue = cue.casefold()
    news = latest["text"].casefold()
    if (
        _MIXED.search(cue)
        or _INTERRUPTED.search(cue)
        or _UNCERTAIN.search(cue)
        or _UNCERTAIN.search(news)
        or re.search(
            r"还没|没有|未曾|尚未|失败|退回|撤回|作废|\b(?:failed|rejected|never|withdrawn)\b", cue
        )
        or re.search(r"所有人|全员|人人|所有.*[须需]|\b(?:everyone|everybody|all .*must)\b", news)
    ):
        return False
    parts = [p.strip() for p in re.split(r"[。.!！;；\n]", news) if p.strip()]
    steady = [s for s in parts if _STABLE.search(s)]
    changes = [s for s in parts if _INTERRUPTED.search(s) or _REQUIRED.search(s)]
    if len(steady) != 1 or not changes or steady[0] in changes or len(_REQUIRED.findall(news)) > 1:
        return False

    if len(parts) != len(changes) + 1 or _RESTRICTED.search(steady[0]):
        return False
    if any(r["at"] >= latest["at"] for r in facts[:-1]):
        return False
    prior = [r["text"].casefold() for r in facts[:-1]]
    common = _COMMON.union(_terms(topic), *(_terms(r["title"].casefold()) for r in facts + focus))
    common.update(re.findall(r"周[一二三四五六日天]|星期|本周|下周|今天|时间|安排|通知|使用", cue))
    selected = _terms(cue) - common
    # A remedy can itself be the unaffected option. Only the audience
    # before 'must' identifies who was affected, never the requested object.
    subject = " ".join(_REQUIRED.split(s, 1)[0] for s in changes)
    affected = _terms(subject) - common
    if any(_terms(p) & selected & affected for p in prior):
        return False
    if _CONDITION.search(steady[0]):
        request = next((s for s in changes if _REQUIRED.search(s)), "")
        return any(
            _completed(cue, steady[0], _REQUIRED.split(request)[-1], p)
            for p in prior
            if _terms(p) & affected
        )
    if any(not _INTERRUPTED.search(s) for s in changes):
        return False
    distinct = (_terms(steady[0]) - affected) & selected
    return any(_terms(p) & distinct and _terms(p) & affected for p in prior)
