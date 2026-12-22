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
            # A permitted way of proceeding does not create an outstanding
            # obligation. Keep mandatory language such as "只能" and "须".
            if re.search(
                r"(?<![只仅不许])可(?:以)?(?:在|到|前往|直接|照常|照旧)|\b(?:may|can) (?:still |also )?",
                prefix + fragment,
            ) and not re.search(
                r"必须|务必|(?<![无不])(?:须|需)|只能|仅可|只可|方可|才可|\b(?:must|required|only)\b",
                prefix + fragment,
            ):
                continue
            # A leading condition may mention keeping an old arrangement,
            # while the final clause requires an action to retain it.
            end = _CONTRAST.split(fragment)[-1]
            actionable = end if re.match(r"(?:须|必须|需|请|务必)", end) else fragment
            if re.search(
                r"凭.{1,24}直接(?:进|入|用|通)|照旧|照常|维持(?:原|现|初)|沿用原|保持原|按原(?:安排|排班|计划|流程|排期)$",
                actionable,
            ):
                continue
            if re.search(
                r"(?:核准|验收|达标|合格|符合|通过|无误)(?:者|的|后)?(?:可)?直接", prefix + fragment
            ):
                continue
            if re.search(r"由.{1,14}自动", prefix + fragment) and not re.search(
                r"须|请|务必|需要|应当", prefix + fragment
            ):
                continue
            if re.search(r"(?:才抵|仅算|计作|计为|折合|抵扣).{1,8}(?:次|分|天|份|小时)$", fragment):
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
    if re.search(
        r"(?:要求|义务|规定|手续)(?:保持)?不变|\b(?:requirement|obligation)s? (?:remain |is )?unchanged\b",
        update,
    ):
        return False

    # A transaction may be cancelled while the instruction for handling it
    # remains in force. Bind the change to a notice or duty in the same clause.
    policy = r"(?:公告|通知|要求|规定|政策|手续|义务|安排|指示|消息|内容|通告)"
    previous = r"(?:上(?:一条|条|述|次)|原|此前|之前|先前|全部|该|本次|前一条)(?:的)?"
    change = r"(?:撤回|作废|撤销|取代|更正|修正|取消)"
    status = r"(?:现已|已经|已|现|即日起|自即日起|从今天起)?(?:予以|正式)?"
    for clause in _CONTRAST.split(_BREAK.sub(",", update)):
        clause = clause.strip()
        if not _REVOKE.search(clause):
            continue
        if re.search(
            rf"{policy}{status}{change}(?:了|$)|{change}(?:了)?{previous}{policy}|"
            r"\b(?:notice|message|rule|requirement|policy)s? (?:is |are |was |were |has been |have been )?"
            r"(?:now )?(?:withdrawn|superseded|rescinded)\b|"
            r"\bcorrection to (?:the )?(?:previous|earlier|original|above) (?:notice|message|rule|requirement|policy)\b",
            clause,
        ):
            return True
        if fragment and re.search(rf"{change}(?:了)?{re.escape(fragment)}", clause):
            return True
        # A scoped correction can name the subject without repeating the action.
        subject = re.search(
            rf"([一-鿿]{{2}}){status}{change}了?$|{change}了?([一-鿿]{{2,}})$", clause
        )
        if subject and fragment.endswith(subject[1] or subject[2]):
            return True
        if re.search(
            rf"^(?:更正|修正)[: ]|{change}.{{1,30}}(?:的要求|的规定|的义务)|\bcorrection:",
            clause,
        ):
            terms = re.findall(r"(?=([一-鿿]{2}))", fragment) + re.findall(r"[a-z]{4,}", fragment)
            if any(term in clause for term in terms):
                return True
    return False


def exempt_choice(text):
    """An explicit conclusion about this user can veto a conflicting notice index."""
    parts = _BREAK.split(_normalize(text).rstrip("。;.!?"))
    last = parts[-1].strip()
    # Do not let an exemption for the final person cancel a separately
    # established obligation. An explicit self-exemption still wins.
    if (
        len(parts) > 1
        and not re.search(r"本人|我|当事人|\bi\b", last)
        and any(
            re.search(
                r"符合(?:须办|办理|补办)条件|(?<![不未])触发.{0,12}(?:要求|义务|条件)|(?:仍|因而|故)(?:须|需)|\bmust\b",
                clause,
            )
            for clause in parts[:-1]
        )
    ):
        return False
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


def confirmed_receipt(plan, update, notice, choice):
    """Do not ask again for a verbatim, acknowledged step.

    This post-check uses a named recipient only if the earlier plan was
    exclusive. The same predicate must occur in both original records.
    A model paraphrase cannot override a named, confirmed step. Unsettled records always need semantic review.
    """
    from .stream_perspective import _UNSETTLED, _single_instruction

    update = _normalize(update)
    if _UNSETTLED.search(update) or re.search(
        r"失败|超时|有误|异常|不符|尚欠|还差|错误|缺|拒|重新|补交|重办|漏|逾期|错|但|未|仍需|退回|部分",
        update + choice,
    ):
        return False
    clauses = re.split(r"[,。;!]", update.rstrip("。;!"))
    if len(clauses) != 2 or not re.fullmatch(
        r"[^,。;!需将要等]{1,14}(?:已)?(?:确认|验收通过|核对无误|受理)[^,。;!需将要等须应]{0,26}",
        clauses[1],
    ):
        return False
    match = re.fullmatch(r"我(?:已经|已)(.+)", clauses[0])
    if not match:
        return False
    event = match[1]
    # Match the entire action, not an arbitrary suffix of a requested object.
    action = _single_instruction(_normalize(notice), update)
    if not action or len(action) < 4:
        return False
    if event == action:
        return event in _normalize(choice) and not re.search(
            r"每位|各自|分别|逐人|每人|逐个", notice
        )
    if not event.startswith("为") or not event.endswith(action):
        return False
    recipient = event[1 : -len(action)]
    return (
        2 <= len(recipient) <= 10
        and not re.search(r"及|和|与|、|以及|还有|也要|另需", plan)
        and bool(re.search(r"(?:只|仅)(?:让|为|给|替|有|安排)?" + re.escape(recipient), plan))
    )


def absence_only(reason, receipt):
    """Silence about another step is not evidence that it is still pending."""
    if re.search(
        "被退回|还差|仍差|仍欠|未通过|尚未|未完成|还未|失败|仍超|超出|不足|仅完成|只完成|待补|还要|还需",
        receipt,
    ):
        return False
    return bool(
        re.search(
            "未提及|没有提到|未说明|无.{1,24}(?:的记录|的证据)|未见.{1,25}(?:记录|证据)|没有.{1,25}记录",
            reason,
        )
    )


def shared_directive(first, second, notice):
    """Recover a common mandatory first clause, never stitch different excerpts."""
    text = _normalize(notice)
    left, right = _normalize(first), _normalize(second)
    if not left or not right or left not in text or right not in text:
        return None
    a, b = _BREAK.split(left), _BREAK.split(right)
    if len(a) < 2 or len(b) < 2:
        return None
    lead, longer = sorted((a[0].strip(), b[0].strip()), key=len)
    if longer != lead:
        # A quotation may omit the condition, or just the imperative marker.
        # Neither response may omit part of the verb or change the object.
        marker = r"(?:请|必须|务必|应当)"
        if not (
            (longer.endswith(lead) and re.match(marker, lead))
            or re.fullmatch(marker + re.escape(lead), longer)
        ):
            return None
    if not lead or text.count(lead) != 1 or _REVOKE.search(text) or _NEGATED.search(text):
        return None
    before, _, after = text.partition(lead)
    if re.search("举例|例如|旧版|过往|假设|样例|曾经|并非|草案|传言|自愿", before + lead):
        return None
    if re.search("除外|例外|免于|可选|仅为|仅供|豁免|无需|免办|失效|如已|改为|变更", after):
        return None
    # A model can start the quotation immediately after the source's 请.
    clause = _BREAK.split(before)[-1] + lead
    if not re.search(r"(?<!申)请|必须|务必|(?<![无不])须|应当", clause):
        return None
    if len(lead) < 3 or not positive_quote(lead, notice):
        return None
    return lead
