"""Turn authorized evidence into bounded, retractable decisions.

This layer proposes a check, never a submission or an external action. Time comes
from a quoted clause. Mail direction is supplied by the collector, not the model.
"""

import re
from datetime import datetime, timedelta

from . import grounded_time, matter_graph, operations, stream, stream_resolution

DAY = timedelta(days=1)
_ACTION = re.compile(
    r"\b(?:confirm|choose|decide|select|accept|complete|provide|register|registration|"
    r"enroll\w*|respond|reply|renew|review|reservation|submit|submission|return|response|"
    r"send|upload|apply|deliver|claim|commitment|rsvp|required|mandatory|approval|approve|"
    r"action needed|action requested|extension|extended|eligible|revise|attendance)\b|"
    r"确认|办理|选择|决定|完成|回复|申领|改期|修改|保留|续费|续期|审批|答复|提交|签署|交付|报名|延期",
    re.IGNORECASE,
)
_DECIDE = re.compile(
    r"choose (?:only )?one|only (?:one|choose|select|commit)|mutually exclusive|"
    r"cannot be changed|non.?refundable|irrevocable|final choice|forfeit|one.time|"
    r"只能选|仅限一次|免费修改|保留到|二选一|不可撤销|无法修改|逾期作废",
    re.IGNORECASE,
)
_OPTION = re.compile(
    r"\b(?:optional|voluntary|not required|if you (?:wish|want|choose|omitted|prefer)|"
    r"you (?:can|may)|at your discretion)\b|可选|选填|自愿|如有需要|如果|若您|可以",
    re.IGNORECASE,
)
_OTHER = re.compile(
    r"\b(?:co[- ]?authors?|other (?:members|applicants)|your (?:team|guests|dependents|colleagues))\b|其他成员|合作者|团队成员|同行人",
    re.IGNORECASE,
)
_WARN = re.compile(
    r"\b(?:will|may|scheduled to) (?:soon )?(?:be )?(?:disabled|closed|terminated|suspended|deleted|expire|deactivated)\b|"
    r"即将(?:停用|关闭|失效|到期|删除)|将被(?:暂停|关闭|停用)",
    re.IGNORECASE,
)
_MARKETING = re.compile(
    r"unsubscribe|marketing preferences|sponsored|promotional|exclusive discount|sale ends|"
    r"invitation to (?:publish|contribute)|newsletter|优惠券|优惠活动|退订|广告推广|限时折扣",
    re.IGNORECASE,
)
_PROMISE = re.compile(
    r"I(?:['’]ll| will|(?:['’]m| am) going to| promise to| agreed to)\s+"
    r"(?:(?:also|personally|definitely|now|then|still|gladly|try to|go ahead and|"
    r"see what I can do to|do my best to|make an effort to)\s+){0,3}"
    r"(?:send|share|deliver|provide|check|review|respond|submit|return|follow[ -]up|report|"
    r"call|retrieve|prepare|look (?:into|for)|confirm|finish|ask|book|pay|update|forward|"
    r"upload|attach|complete|gather|compile|find|get back to|investigate|contact|email|draft|"
    r"search|look through|collect|reach out|put together|write|locate)\b|"
    r"我(?:答应|承诺|负责|会|来|将|明天|今天|下周|稍后|回头|晚点|这周|周[一二三四五六日])"
    r"[^，,。！？\n]{0,40}?(?:发给|寄给|发送|发你|发您|提交|提供|交付|确认|回复|回电|核对|"
    r"查一下|处理|完成|安排|跟进|转给|联系|整理|上传|分享)",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(
    r"[?？]|\b(?:if|unless|maybe|might|possibly|never|not|whether|depending on)\b|n['’]t\b|"
    r"如果|可能|也许|考虑|不|没|是否|请他|让他|让她|能否|要是|再说",
    re.IGNORECASE,
)
_PROGRESS = re.compile(
    r"(?:(?:\[[^\]\n]{1,80}\]\s*|https?://\S+\s+)(?:this is|these are|here is|here are)|"
    r"here (?:is|are))\b"
    r"(?!.{0,20}\b(?:question|request|problem|issue|reminder)\b)|"
    r"(?:I(?: have|['’]ve)? (?:already |just |only |also )?(?:sent|shared|attached|submitted|"
    r"delivered|uploaded|forwarded|emailed|provided)|I(?: am|['’]m) (?:attaching|sending)|"
    r"please find attached|here['’]s|(?:attached|enclosed) (?:is|are)|"
    r"attached (?:the|my)|sent (?:the|you))\b|"
    r"(?:我)?已(?:经)?(?:把[^，,。]{1,16})?(?:发给|发送|交付|上传|提交|转交|寄给|提供)|"
    r"请查收|见附件|附件(?:是|为)",
    re.IGNORECASE,
)
_ACK = re.compile(
    r"(?:(?:(?:I|we)(?: have|['’]ve)? (?:just |only )?)?(?:received|got (?:it|them|the|your))|"
    r"(?:[\w .'\[\]-]{1,35},\s*)?(?:thanks|thank you)(?: (?:so|very) much| a lot)? "
    r"for (?:sending|sharing|providing|the|your))\b|"
    r"(?:我(?:们)?|文件|资料|附件)?(?:已经|已)?(?:收到|查收)|(?:感谢|谢谢)(?:你|您)?(?:发|分享|提供)",
    re.IGNORECASE,
)
_DOUBTFUL_ACK = re.compile(
    r"[?？]|吗|没收到|未收到|\b(?:if|in advance|nothing|neither|(?:got|received) no|said|wrote|says)\b",
    re.IGNORECASE,
)
_PARTIAL = re.compile(
    r"\b(?:partial\w*|some of|only|rest of|one of the few|I (?:could|can|was able to) (?:find|locate)|"
    r"(?:cannot|could not|can['’]t|couldn['’]t) (?:find|locate)|remaining|interim|missing|"
    r"not (?:yet |all |complete)|still need|more to (?:come|follow))\b|"
    r"部分|其余|剩下|未完成|还缺|缺少|只发|仅收到|能找到的|不全|尚未",
    re.IGNORECASE,
)
_CANCEL = re.compile(
    r"(?:I (?:withdraw|retract|cancel(?:led|ed)?|no longer|will not)|I won['’]t|"
    r"please (?:disregard|ignore) my)\b|我(?:决定)?(?:取消|撤回|放弃|不再|不会)|请忽略我",
    re.IGNORECASE,
)
_OUTGOING = re.compile(
    r"(?:(?:can|could|would|will) you (?:please )?|please |kindly )"
    r"(?:send|share|confirm|provide|reply|respond|review|approve|check|forward|update|"
    r"let me know|advise|return|sign|tell me|help|look into)\b|"
    r"any (?:news|updates?) (?:on|about)|I(?: am|['’]m) (?:still )?waiting for\b|"
    r"(?:请|麻烦|能否|可否|可以请)(?:你|您)?(?:帮忙|帮我|尽快)?(?:发给|发送|提供|回复|确认|审批|核对|告知|分享|签署|查一下)|"
    r"我(?:还|正)?在等",
    re.IGNORECASE,
)
_QUOTE = re.compile(
    r"^[ \t]*(?:[>＞]|--[ \t]*$|_{5,}|from\s*:|发件人[：:]|(?:begin )?forwarded message|"
    r"[- ]*(?:original message|forwarded message|原始邮件|转发的邮件)|"
    r"(?:assistant|system|tool|user|unknown|sent|received|用户|助手|系统)[ \t]*[·:：]|"
    r".{0,180}(?:\b(?:wrote|said|says|asked)\s*[:,]|(?:写道|说|表示)[：:，]))",
    re.IGNORECASE | re.MULTILINE,
)
_GREETING = re.compile(
    r"^(?:(?:hi|hello|dear)(?: [\w'-]+){0,3}|sure|yes|of course|as promised|no problem|"
    r"ok(?:ay)?|好的|可以|没问题|您好|你好|请放心)[,，]\s*",
    re.IGNORECASE,
)
_ANSWER = re.compile(
    r"\b(?:was|has been|is) (?:successfully )?(?:withdrawn|approved|cancelled|canceled|completed)\b|"
    r"已(?:成功)?(?:取消|通过|撤回|完成)",
    re.IGNORECASE,
)


def _own(r):
    if r["kind"] == "mail":
        return r.get("meta", {}).get("direction") == "sent"
    if r["kind"] in {"chat", "agent"}:
        return r["text"].startswith("user · ") and r.get("role", "user") == "user"
    return stream_resolution.is_owner(r)


def _candidate(case, rows, kind, role, stage, score, anchor, *, proof=None, stamp=None, refs=None):
    row = rows[-1]
    ids = list(dict.fromkeys(refs or [x["id"] for x in reversed(rows)]))[:8]
    label = row["topic"] or row["title"]
    return {
        "case": case,
        "topic": label[:100],
        "kind": kind,
        "role": role,
        "stage": stage,
        "score": score,
        "aligned": True,
        "confidence": 86 if proof and proof.get("due") else 74,
        "evidence": ids,
        "signal": ids,
        "personal": [],
        "days": 0,
        "anchor": anchor[:500],
        "due": proof.get("due") if proof else None,
        "zone": proof.get("zone") if proof else None,
        "observed": stamp or row["at"],
        "intent_id": None,
        "revision": None,
    }


def _statements(row):
    """Match only the writer's own sentence openings, before any quoted history."""
    text = row["text"]
    if row["kind"] in {"chat", "agent"}:
        text = text.removeprefix("user · ")
    if row.get("meta", {}).get("body") == "excerpt" and text == row["title"]:
        return []  # The collector can substitute a subject when the body was withheld.
    text = _QUOTE.split(text, 1)[0].strip()
    if text.startswith(('"', "“", "‘", "「", "『")):
        return []
    parts = re.split(
        r"(?<=[。！？!?;；\n])|(?<![ap]\.m)(?<=\.)\s+(?!\d)", text, flags=re.IGNORECASE
    )
    return [_GREETING.sub("", part.strip()) for part in parts if part.strip()]


def _follows(row, prior):
    """A matching case number alone cannot certify delivery or receipt."""
    if not prior or row["dt"] <= prior["dt"] or row["kind"] != prior["kind"]:
        return False
    if row["kind"] != "mail":
        return row.get("source") == prior.get("source")
    a, b = row.get("meta", {}), prior.get("meta", {})
    account = a.get("account", row.get("source"))
    return bool(
        account is not None
        and account == b.get("account", prior.get("source"))
        and a.get("thread")
        and a["thread"] == b.get("thread")
    )


def _pledge(case, rows, now):
    """Replay direct statements. Delivery, acknowledgement and completion are distinct."""
    pledge = progress = receipt = waiting = None
    partial = False
    for row in rows:
        statements = _statements(row)
        if not statements:
            continue
        if not _own(row):
            if row["kind"] != "mail" or row.get("meta", {}).get("direction") != "received":
                continue
            if waiting and _follows(row, waiting[0]):
                waiting = None
            if _follows(row, progress) and any(
                _ACK.match(s) and not _DOUBTFUL_ACK.search(s) for s in statements
            ):
                receipt = row
                partial |= any(_PARTIAL.search(s) for s in statements)
            continue

        if any(_CANCEL.match(s) for s in statements):
            current = pledge or waiting
            if current and _follows(row, current[0]):
                pledge = progress = receipt = waiting = None
            continue
        if (
            pledge
            and _follows(row, pledge[0])
            and any(_PROGRESS.match(s) and not re.search(r"[?？]", s) for s in statements)
        ):
            progress, receipt = row, None
            partial = any(_PARTIAL.search(s) for s in statements)
            continue
        direct = next(
            (s for s in statements if _PROMISE.match(s) and not _UNCERTAIN.search(s)), None
        )
        if direct:
            pledge = (row, direct)
            progress = receipt = waiting = None
        elif row["kind"] == "mail" and not pledge:
            request = next((s for s in statements if _OUTGOING.match(s)), None)
            if request:
                waiting = (row, request)

    if not pledge and not waiting:
        return None
    first, quote = pledge or waiting
    evidence = [r for r in (first, progress, receipt) if r]
    proof = None
    if waiting:
        kind, role, stage, score = "request", "waiting", "waiting", 45
    else:
        kind, role = "promise", "owner"
        deadlines = grounded_time.deadlines(quote, first["dt"])
        proof = next((d for d in deadlines if d["due"]), None)
        age = now - first["dt"]
        stage, score = "promised", 86 if age >= DAY else 72
        if progress:
            stage, score = ("acknowledged" if receipt else "sent"), 55
            if partial:
                stage = "partial_ack" if receipt else "partial"
        elif proof and now < datetime.fromisoformat(proof["due"]) <= now + DAY:
            score = 98
        elif age > 30 * DAY:
            stage, score = "recheck", 66
    out = _candidate(
        case,
        evidence,
        kind,
        role,
        stage,
        score,
        quote,
        proof=proof,
        refs=[r["id"] for r in evidence],
    )
    out["personal"] = [first["id"]]
    out["days"] = len({r["at"][:10] for r in evidence if _own(r)})
    out["episode"] = stream._hash([case, first["key"]])
    return out


_OPENING = re.compile(
    r"\b(?:opens?|begins?|starts?|becomes? available|will be (?:announced|available|published|provided))\b|开放时间|开始时间|公布时间",
    re.IGNORECASE,
)
_DUE = re.compile(
    r"\b(?:due|deadline|closes?|mandatory|required|must|expires?|action needed|last day|final day)\b|截止|最晚|最后期限|到期|务必|必须|过期|保留到|失效",
    re.IGNORECASE,
)
_NO_ACTION = re.compile(
    r"\b(?:no (?:further )?action (?:is )?(?:needed|required)|do not (?:reply|respond) to this (?:notification|message)\s+as)\b|无需(?:采取行动|操作|处理|回复)",
    re.IGNORECASE,
)
_BULLETIN = re.compile(
    r"\b(?:invitation|invite|coupon|trial|discount|promotion|offer|deal) (?:will|may|is scheduled to) (?:soon )?expire\b|邀请即将过期|优惠即将到期",
    re.IGNORECASE,
)


def _potential(proof):
    quoted = proof["quote"]
    if _NO_ACTION.search(quoted):
        return False
    if _OPENING.search(quoted) and not (
        _DUE.search(quoted) or re.search(r"\buntil\b|直至", quoted, re.IGNORECASE)
    ):
        return False
    return bool(_DUE.search(quoted) or _ACTION.search(quoted) or _DECIDE.search(quoted))


def _reminder_group(row, refs, dates):
    """Match date-bearing subjects despite a conventional reminder prefix.

    Restrict this weaker evidence to attention. Never propagate completion,
    replies, dates, feedback or permissions between the conversations.
    """
    day = dates[0].get("day")
    subject = row["title"]
    if not day or len(refs) != 1 or len(subject) >= 160 or len({d.get("day") for d in dates}) != 1:
        return
    if not row.get("meta", {}).get("account") or any(d["revised"] for d in dates):
        return
    label = re.sub(
        r"(?i)(^|[:：]\s*)(?:reminder|friendly reminder|提醒|温馨提醒)\s*[-–—:：]\s*",
        r"\1",
        subject,
    )
    normalized = " ".join(label.casefold().split())
    if not grounded_time.deadlines(normalized, row["dt"]):
        return
    return stream._hash(["digest", row["meta"]["account"], refs[0], normalized, day])


def _notice(case, rows, now):
    for r in reversed(rows):
        if r["kind"] != "mail" or r.get("meta", {}).get("direction") != "received":
            continue
        body = _QUOTE.split(r["text"], 1)[0].strip()
        # A rolling window may contain only one of several independent
        # requests in a conversation. Bind authority to this item as well.
        numbers = sorted(
            set(matter_graph.references(r["title"])) | set(matter_graph.references(body))
        )
        item = stream._hash([matter_graph.identity(r), case, numbers or [r["key"]]])
        text = r["title"] + "\n" + body
        age = now - r["dt"]
        if _MARKETING.search(text):
            continue
        if _ANSWER.search(r["title"]) and not _ACTION.search(body):
            return
        if _NO_ACTION.search(text[:160]) and not _DECIDE.search(text):
            return
        if _WARN.search(text) and age <= 7 * DAY and not _BULLETIN.search(text):
            match = _WARN.search(text)
            return _candidate(
                item,
                [r],
                "warning",
                "recipient",
                "risk",
                80,
                text[max(0, match.start() - 65) : match.end() + 100],
            )
        if not _ACTION.search(text):
            continue
        dates = [d for d in grounded_time.deadlines(text, r["dt"]) if _potential(d)]
        if not dates:
            continue
        choices = []
        certain = any(d["due"] for d in dates)
        for d in dates:
            if d["due"] and datetime.fromisoformat(d["due"]) <= now:
                continue
            if not d["due"] and (age > 3 * DAY or certain or grounded_time.day_has_passed(d, now)):
                continue
            choices.append(d)
        if not choices:
            return

        def weight(d):
            return (
                bool(d["due"]),
                bool(_DECIDE.search(d["quote"])),
                d["revised"],
                not d["optional"],
                bool(_ACTION.search(d["quote"])),
            )

        proof = max(choices, key=weight)
        due = proof["due"]
        left = datetime.fromisoformat(due) - now if due else None
        if left and left > 14 * DAY:
            score = 62
        elif left and left <= DAY:
            score = 96
        else:
            score = 84 if due else 76
        role = (
            "coordinator"
            if _OTHER.search(text)
            else "choice"
            if proof["optional"] or _OPTION.search(text) or _DECIDE.search(text)
            else "recipient"
        )
        if role == "choice" and _DECIDE.search(text) and score >= 75:
            score += 3
        stage = "revised" if proof["revised"] else "dated" if due else "verify"
        replies = [x for x in rows if _own(x) and x["dt"] > r["dt"]]
        if replies:
            score = 60
            stage = "answered"
        out = _candidate(
            case,
            [r],
            "deadline",
            role,
            stage,
            score,
            proof["quote"],
            proof=proof,
            stamp=r["at"],
            refs=[r["id"]] + [x["id"] for x in reversed(replies)],
        )
        out["episode"] = stream._hash([item, due or r["topic"], "deadline"])
        # A shared reference may collapse duplicate interruptions, but cannot
        # share a grant, inferred response, or closed state across conversations.
        refs = matter_graph.references(r["title"])
        scope = re.match(r"^\[([^\[\]\n]{2,50})\]", r["title"])
        if len(refs) == 1 and scope and due:
            out["attention"] = stream._hash(
                [
                    r["meta"].get("account", r["source"]),
                    scope[1].casefold(),
                    refs[0],
                    due,
                    proof["quote"],
                ]
            )
        if not due and (digest := _reminder_group(r, refs, choices)):
            out["attention"] = digest
        out["options"] = list(dict.fromkeys(d["due"] for d in choices if d["due"]))[:4]
        out["option_quotes"] = {d["due"]: d["quote"] for d in choices if d["due"] in out["options"]}
        if restriction := _DECIDE.search(text):
            out["condition"] = text[
                max(0, restriction.start() - 70) : restriction.end() + 100
            ].strip()
        return out


def _failures(records, now, rejected):
    records = [
        r
        for r in records
        if r["kind"] == "github"
        or (r["kind"] == "mail" and r.get("meta", {}).get("direction") == "received")
    ]
    by_id = {r["id"]: r for r in records}
    for incident in operations.incidents(records, now):
        ids = incident["evidence"]
        if any(a in ids and b in ids for a, b in rejected):
            ids = [i for i in ids if by_id[i]["kind"] == "github"]
            if not ids or any(a in ids and b in ids for a, b in rejected):
                continue
        lead = by_id[ids[0]]
        age = now - datetime.fromisoformat(incident["at"])
        if age > 30 * DAY:
            continue
        pr = incident.get("pr") or any(
            re.search(r"\bPR run failed\b", by_id[i]["title"], re.IGNORECASE) for i in ids
        )
        score = 48
        if incident["state"] == "open":
            # Never mistake a cancelled job for proof of broken code.
            score = 81 if pr and age >= timedelta(minutes=10) and age <= 7 * DAY else 65
        card = _candidate(
            incident["key"],
            [lead],
            "incident",
            "maintainer",
            incident["state"],
            score,
            lead["title"],
            refs=ids,
        )
        if lead["kind"] == "github":
            # Share only the attention budget across the same branch and
            # workflow in a short burst. Each run keeps independent state.
            lines = lead["text"].splitlines()
            branch = next((x for x in lines if x.startswith("Branch · ")), None)
            flow = next((x for x in lines if x.startswith("Workflow ID · ")), None)
            if not flow and len(lines) > 2 and lines[2] != "Workflow" and len(lines[2]) < 160:
                # A name is a fallback for attention only. Never close a run
                # or attribute a reply based on the display name.
                flow = "Name · " + lines[2]
            if branch and flow:
                card["attention"] = stream._hash(
                    [incident["repo"], flow, branch, incident["at"][:10]]
                )
        card["count"] = len(ids)
        # A collector may only return the latest run attempt. A check-off
        # must not silently resolve a later failing attempt of that run.
        card["episode"] = stream._hash([incident["key"], "failure", incident["attempt"]])
        if incident["attempt"] > 1:
            card.pop("attention", None)
        yield card


def discover(records, now, rejected=()):
    rows = []
    for r in records:
        if (r["kind"] == "mail" and r.get("meta")) or _own(r):
            rows.append({**r, "dt": datetime.fromisoformat(r["at"])})
    cards = []
    for case, group in matter_graph.threads(rows, now, rejected):
        for candidate in (_pledge(case, group, now), _notice(case, group, now)):
            if candidate:
                cards.append(candidate)
    cards.extend(_failures(records, now, rejected))
    for c in cards:
        c.setdefault("episode", stream._hash([c["case"], c["kind"]]))
    return cards


# These are suggested checks, never reported outcomes or free-form generated facts.
_STEPS = {
    "waiting": ("核对是否已收到答复。", "Check for a response."),
    "owner": ("核对承诺的交付范围和进度。", "Check the scope and progress of your commitment."),
    "coordinator": (
        "核对最新责任人和未完成项，避免重复催办。",
        "Compare the remaining items and owners before following up.",
    ),
    "choice": (
        "先确认是否适用、是否已经处理，再决定是否参加或办理。",
        "Check eligibility and any existing response before deciding whether to proceed.",
    ),
    "recipient": (
        "核对适用要求、最新状态和负责人。",
        "Verify applicability, status and who owns the next step.",
    ),
    "maintainer": (
        "查看同一次运行的最新尝试和失败项。",
        "Inspect the latest attempt and failed jobs for this run.",
    ),
}
_STAGES = {
    "waiting": (
        "已发出请求，可能还在等待对方回复。",
        "An outgoing request may still be awaiting a reply.",
    ),
    "promised": (
        "你可能答应过跟进，尚未看到对应交付记录。",
        "Possible commitment. No corresponding delivery in these records.",
    ),
    "recheck": (
        "较早的承诺，需要核实是否仍有效。",
        "Check whether this older promise still applies.",
    ),
    "partial": (
        "可能只提供了部分资料，等待确认。",
        "Possible partial delivery. Awaiting confirmation.",
    ),
    "partial_ack": (
        "对方有回应，部分交付不能视为全部完成。",
        "Acknowledgement after possible partial delivery. Completion is unverified.",
    ),
    "acknowledged": ("交付后收到回应，暂不催办。", "Reply after delivery. Holding follow-up."),
    "sent": (
        "已看到发出记录，等待对方确认。",
        "Delivery evidence found. Waiting for confirmation.",
    ),
    "answered": ("已回复，保留时间依据。", "A reply is on record. Retaining timing evidence."),
    "risk": ("存在服务或访问权限中断的风险。", "Possible loss of service or access."),
    "revised": ("时间安排可能有调整。", "The timing may have changed."),
    "dated": ("原文给出了截止时间。", "The source specifies a cutoff."),
    "verify": (
        "时间或时区不完整，不自动排期。",
        "Timing or zone needs verification. No automatic scheduling.",
    ),
    "open": ("运行仍需核查。", "Run requires review."),
    "pending": ("重试进行中，暂不重复提醒。", "Retry in progress. Holding duplicate notices."),
    "resolved": ("同一次运行已恢复，停止跟进。", "This run recovered. No follow-up."),
}


def describe(card, lang):
    en = lang == "en"
    card["next"] = _STEPS[card["role"]][en] if card["score"] >= 75 else ""
    card["reason"] = _STAGES[card["stage"]][en]
    card["headline"] = card["topic"]
    if card.get("count", 1) > 1:
        card["reason"] += (" Grouped records: " if en else " 合并记录数 ") + str(card["count"])
    card["note"] = card.pop("anchor")


def review_input(c, records):
    r = records[c["evidence"][0]]
    return {
        "subject": r["title"][:150],
        "author": "self-reported" if c["personal"] else "external",
        "role_to_check": c["role"],
        "evidence": c["note"][:360],
        "context": r["text"][:300] if c["note"][:80] not in r["text"][:100] else "",
        "constraint": c.get("condition", ""),
    }


_DRAFTS = {
    "owner": (
        "我在核对上次答应跟进的事项。请问目前还需要哪些材料，最迟什么时候需要？",
        "I’m checking on my earlier commitment. What do you still need, and by when?",
    ),
    "coordinator": (
        "请大家核对自己负责的部分。还有哪项需要我协助，或者已通过其他渠道办妥？",
        "Could you check your part and let me know what still needs my help or was handled elsewhere?",
    ),
    "recipient": (
        "请帮忙确认这项要求是否适用于我，以及当前状态和有效期限。",
        "Could you confirm whether this applies to me, its current status and any applicable deadline?",
    ),
    "choice": (
        "请帮忙确认目前还有哪些选项、各自的有效期，以及做出选择后是否可以变更。",
        "Could you confirm which options are still available, their cutoffs and whether a choice can be changed?",
    ),
    "maintainer": (
        "请核对最新一次运行的失败项。问题是否仍可复现，是否已有成功的重试？",
        "Could you check the latest failed jobs? Is the issue still reproducible, or has a retry succeeded?",
    ),
}


def prepare(card, lang):
    # Recalculate after a preference can promote an observation.
    if card["policy"] == "budget":
        card["next"] = _STEPS[card["role"]][lang == "en"]
        card["draft"] = _DRAFTS[card["role"]][lang == "en"]


def remember(db, cards, now, write):
    from . import personal

    # A source disappearing from the current rolling window must not
    # reactivate the same alert when that window is loaded again.
    if write:
        db.execute("""CREATE TABLE IF NOT EXISTS quiet_transitions(
         id INTEGER PRIMARY KEY, episode TEXT NOT NULL, stage TEXT NOT NULL,
         role TEXT NOT NULL, at TEXT NOT NULL, sources TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS quiet_episode ON quiet_transitions(episode,id)")
    if not personal._exists(db, "quiet_transitions"):
        return set()
    seen = {
        r[0]
        for r in db.execute(
            "SELECT episode FROM quiet_transitions WHERE stage IN ('shown','group') AND at<=?",
            (now.isoformat(),),
        )
    }
    for c in cards:
        if "episode" not in c:
            continue
        if write and c["policy"] != "stale":
            recent = db.execute(
                "SELECT stage FROM quiet_transitions WHERE episode=? AND stage!='shown' ORDER BY id DESC LIMIT 1",
                (c["episode"],),
            ).fetchone()
            if not recent or recent[0] != c["stage"]:
                record(db, c, c["stage"], now)
        c["timeline"] = [
            dict(r)
            for r in db.execute(
                "SELECT stage,at FROM quiet_transitions WHERE episode=? AND at<=? ORDER BY id DESC LIMIT 8",
                (c["episode"], now.isoformat()),
            )
        ]
    return seen


def record(db, card, stage, now):
    db.execute(
        "INSERT INTO quiet_transitions(episode,stage,role,at,sources) VALUES(?,?,?,?,?)",
        (card["episode"], stage, card["role"], now.isoformat(), card["sources"]),
    )
    if stage == "shown" and card.get("attention"):
        db.execute(
            "INSERT INTO quiet_transitions(episode,stage,role,at,sources) VALUES(?,?,?,?,?)",
            (card["attention"], "group", card["role"], now.isoformat(), card["sources"]),
        )
    db.execute(
        "DELETE FROM quiet_transitions WHERE id <= (SELECT max(id)-4096 FROM quiet_transitions)"
    )
