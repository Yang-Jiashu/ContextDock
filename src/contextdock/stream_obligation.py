"""Local cross-checks for the model's proposed action and exemption evidence."""

import re
from unicodedata import normalize

_BREAK = re.compile(r"[。;!?\n]|(?<![0-9])\.(?![0-9])")
_CONTRAST = re.compile(r"[,]|但是|但|然而|不过|\b(?:but|however)\b")
_NEGATED = re.compile(
    r"无需|免于|免除|不用|不必|无须|不需要|不允许|禁止|请勿|不得|已撤销|取消了?要求|可自愿|自愿选择|"
    r"\b(?:need not|do not|must not|no longer (?:need|required)|exempt from|optional|not required)\b"
)
_WITHDRAWN = re.compile(
    r"^(?:的)?(?:要求|规定|手续|义务)?(?:现已|已|予以)?(?:取消|作废|撤回|撤销|豁免)|"
    r"^(?:(?:is|are) )?(?:(?:no longer|not) (?:required|necessary)|optional|withdrawn)\b"
)
_REVOKE = re.compile(
    r"撤回|作废|撤销|取代|更正|修正|取消|\b(?:withdrawn|superseded|rescinded|correction)\b"
)
_EXEMPT = re.compile(
    r"(?:^|,)(?:本人|我|当事人|因此|故|所以)?(?:(?:无需|不用|不必|无须)(?:另行)?"
    r"(?:办理|补办|操作|行动|申请|办证)|可直接照旧|无需额外操作|已获豁免|不适用)$|"
    r"\b(?:no (?:further )?action (?:is )?(?:needed|required)|can proceed as usual)$"
)


def _normalize(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def positive_quote(quote, text):
    """Match one affirmative occurrence. Never join actions from two sentences."""
    fragment = _normalize(quote).strip("。;,.!? ")
    if len(fragment) < 2 or not any(c.isalpha() for c in fragment):
        return False
    # English word boundaries must not turn 'deregister' into 'register'.
    left = r"(?<![a-z])" if re.match("[a-z]", fragment) else ""
    right = r"(?![a-z])" if re.search("[a-z]$", fragment) else ""
    for sentence in _BREAK.split(normalize("NFKC", text)):
        clause = _normalize(sentence)
        for hit in re.finditer(left + re.escape(fragment) + right, clause):
            prefix = _CONTRAST.split(clause[: hit.start()])[-1]
            suffix = _CONTRAST.split(clause[hit.end() :])[0].lstrip()
            if _NEGATED.search(prefix + fragment) or _WITHDRAWN.match(suffix):
                continue
            if re.search(r"凭.{1,24}直接(?:进|入|用|通)|照旧|照常|维持原|沿用原", fragment):
                continue
            if re.fullmatch(r".{1,35}(?:公布|发布|确认|说明)(?:了)?", clause) and not re.search(
                r"须|请|务必|需要|应当|之前|前确认", clause
            ):
                continue
            return True
    return False


def superseded(quote, latest):
    """Handle a later exemption even when it isn't labelled 'correction'."""
    update = _normalize(latest)
    fragment = _normalize(quote).strip("。;,.!? ")
    if fragment and fragment in update and not positive_quote(quote, latest):
        return True
    if not _REVOKE.search(update):
        return False
    return not re.search(
        r"(?:要求|义务|规定|手续)(?:保持)?不变|\b(?:requirement|obligation)s? (?:remain |is )?unchanged\b",
        update,
    )


def exempt_choice(text):
    """An explicit conclusion about this user can veto a conflicting notice index."""
    last = _BREAK.split(_normalize(text).rstrip("。;.!?"))[-1].strip()
    if re.search(r"同伴|同行者|其他人|他人|对方|\b(?:companion|others)\b", last) and not re.search(
        r"(?:本人|我|当事人)(?:无需|不用|无须)", last
    ):
        return False
    return bool(_EXEMPT.search(last))


def different_target(quote, plan, update):
    """A later receipt for a named location cannot create a duty elsewhere."""

    def labels(text):
        return set(re.findall(r"[东西南北甲乙丙丁](?:楼|馆|站|区|队|组|班|厅|幢)", text))

    chosen, confirmed, requested = map(labels, (plan, update, quote))
    return bool(len(chosen) == 1 and confirmed == chosen and requested and not requested & chosen)
