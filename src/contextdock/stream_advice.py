"""Catch a review verdict whose own advice explicitly rules out intervention."""

import re

_NONE = re.compile(
    r"(?:你|用户)?(?:无需|不必|不需要)(?:再|进一步|任何|额外|采取|进行|后续)*"
    r"(?:操作|行动|处理|复核|复查|审核|跟进|干预|提醒)|"
    r"no (?:further |additional |more )?(?:action|review|intervention|follow[- ]up)"
    r"(?: is)? (?:needed|required|necessary)|"
    r"(?:there is )?no need to (?:act|intervene|review|follow up|take (?:further )?action)"
)
# A status clause can accompany a no-op. An instruction to check whether
# something happened is a real next step, even if another task is settled.
_STATUS = re.compile(
    r"[^。]{0,48}已(?:经)?(?:生效|完成|确认|通过|办妥|解决|提交|收到|获批|处理)|"
    r".{0,24}已(?:经)?确认.{1,24}(?:生效|有效|通过|属实)|"
    r".{1,64} (?:is|was|has been) (?:already )?(?:valid|approved|confirmed|resolved|completed)"
)
_CAUTION = re.compile(
    r"[?？]|如果|若|除非|只要|假如|一旦|是否|可能|须|需|应当|务必|(?<!申)请|"
    r"未知|未必|没有|不知道|不能|不确定|核实|核对|查看|检查|并非|尚不|不代表|无法|建议|暂时|"
    r"\b(?:if|unless|until|once|but|however|except|otherwise|must|should|please|"
    r"verify|confirm|ensure|check|may|might|could|unknown|uncertain|unclear|whether|not|never|pending)\b|n['’]t\b"
)


def no_action(reason, step):
    """Only unconditional, complete no-action clauses can veto a review."""
    explicit = False
    for message, explanation in ((step, False), (reason, True)):
        text = " ".join(message.casefold().split())
        clauses = [c.strip() for c in re.split(r"[。.!！,，;；]", text) if c.strip()]
        # Both fields must independently conclude no action before we
        # allow the reason to describe other events or alternatives.
        descriptive = explanation and explicit and clauses and _NONE.fullmatch(clauses[-1])
        for clause in clauses:
            if _NONE.fullmatch(clause):
                explicit = True
            elif _CAUTION.search(clause) or not (descriptive or _STATUS.fullmatch(clause)):
                return False
    return explicit


# Avoid a circular "check whether you have checked". Where the proposed
# step matches a single deadline, quote the obligation instead of letting
# a paraphrase turn a conditional outcome into a completed event.
_DIRECTIVE = re.compile(
    r"(?<!申)请|(?<![无不])(?:须|需)|务必|应当|"
    r"\b(?:must|please|required|should|needs? to)\b",
    re.IGNORECASE,
)
_DUTY = re.compile(
    r"(?<![无不])(?:须|需要|请在).{0,45}(?:前|截止)|"
    r"\b(?:must|required to)\b.{0,80}\b(?:before|by)\b",
    re.IGNORECASE,
)


def direct_requirement(plan, cited, step, lang):
    """Return a source-attributed alternative only for one clear cited duty."""
    changes = [r for r in cited if r["id"] in plan["change"]]
    if len(changes) != 1 or "cadence" in changes[0]:
        return None
    fact = changes[0]
    # Do not borrow a different group's deadline or truncate an abbreviated
    # date, a decimal or a sentence cut off by the selector's excerpt bound.
    text = fact["text"].strip()
    if (
        len(_DIRECTIVE.findall(text)) != 1
        or "." in text[:-1]
        or not text.endswith(("。", "！", ".", "!"))
    ):
        return None
    clauses = re.findall(r"[^。！？.!?\n]+[。！？.!?]", fact["text"])
    required = [s.strip() for s in clauses if _DUTY.search(s)]
    if len(required) != 1 or len(required[0]) > 160:
        return None
    # Do not pick an unrelated instruction merely because it has a date.
    shared = re.findall(r"(?=([一-龥]{4}))|([a-z]{5,})", step.casefold())
    if not any((zh or en) in required[0].casefold() for zh, en in shared):
        return None
    cue = next(r for r in cited if r["id"] in plan["purpose"])
    goal = cue["text"].removeprefix("user · ").strip()
    if not 1 <= len(goal) <= 180:
        return None
    title = fact["title"][:80] or fact.get("topic", "")[:80]
    if not title:
        return None
    if lang == "en":
        return title, f"The record says “{goal}”", f"The notice says “{required[0]}”"
    return title, f"原记录写道「{goal}」", f"通知原文为「{required[0]}」"


# The scope verdict and its account of who is affected are independent fields.
# A direct exemption for this user cannot justify soliciting an action.
_EXEMPT = re.compile(
    r"(?:^|[，,。；;])\s*(?:但|而|不过)?(?:本人|你|用户|当事人)"
    r"(?:(?:因|已|自|用|持|选择|属于)[^，,。；;！？?]{0,24})?(?:不受影响|无需行动|无需处理)[。!！.]?$|"
    r"(?:^|[.,;])\s*(?:but )?(?:you are|the user is|this user is) (?:unaffected|not affected)\.?$",
    re.IGNORECASE,
)
_QUALIFIED = re.compile(
    r"如果|若|假如|除非|只要|可能|未必|不一定|并非|部分|仍须|仍需|还要|另外|[？?]|"
    r"\b(?:if|unless|possibly|only|partially|must|also|still)\b",
    re.IGNORECASE,
)


def excludes_user(affected):
    """Reject a self-contradictory positive even when there is no explicit exception field."""
    return bool(_EXEMPT.search(affected.strip()) and not _QUALIFIED.search(affected))
