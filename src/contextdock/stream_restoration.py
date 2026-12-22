"""Abstain only when a service is restored to the selected audience."""

import re

_BACK = re.compile(
    r"已(?:经)?(?:全部|全面|正式)?恢复|恢复正常|\b(?:restored|reinstated|resumed)\b", re.IGNORECASE
)
_DUTY = re.compile(
    r"请|须|需|务必|重新选|改期|\b(?:must|should|please|required|rebook|reschedule)\b",
    re.IGNORECASE,
)
_UNSURE = re.compile(
    r"若|如果|尚未|没有|并非|不一定|可能|预计|计划恢复|部分|所有|全员|大家|全体|每位|另需|还要|也要|[?？]|"
    r"\b(?:if|unless|not|may|might|expected|partially|will|pending|everyone|all)\b|n['’]t\b"
)
_MIXED = re.compile(r"和|与|以及|同时|还要|也要|都要|两边|、|不去|没报|\b(?:and|both|also|or)\b")
_SWITCH = re.compile(r"改为|改成|换成|改到|换到|改报|改选|更正为|\b(?:switched|changed) to\b")


def _group(clause):
    # Only a leading audience can bind. A location mentioned after a deadline
    # or as an alternate destination cannot establish who is affected.
    m = re.match(r"(?:[Tt]he )?([一-龥]{2}|[a-zA-Z][a-zA-Z-]{2,}(?: [A-Z][a-z]+)*\b)", clause)
    if not m or re.match(r"周.|星期|今天|明天|by\b", m[1], re.IGNORECASE):
        return None
    return re.compile(rf"\b{m[1]}\b" if m[1].isascii() else m[1], re.IGNORECASE)


def restored(batch, cue, cited):
    """Require an earlier listing or an explicit change of choice."""
    goals = [r for r in batch if r["role"] in ("reported", "personal") and r["text"] == cue]
    if len(goals) != 1 or goals[0]["id"] not in cited:
        return False
    goal = goals[0]
    rows = [r for r in batch if r["topic"].casefold() == goal["topic"].casefold()]
    facts = [r for r in rows if r["role"] == "observation"]
    own = [r for r in rows if r["role"] == goal["role"]]
    if (
        not facts
        or facts[-1]["id"] not in cited
        or not set(cited) <= {r["id"] for r in facts + own}
    ):
        return False
    news = facts[-1]["text"]
    choice = _SWITCH.split(cue.casefold())
    if _MIXED.search(cue.casefold()) or _UNSURE.search((news + " " + cue).casefold()):
        return False
    parts = [p.strip() for p in re.split(r"[。.!！;；\n]", news) if p.strip()]
    steady = [p for p in parts if _BACK.search(p)]
    rest = [p for p in parts if p not in steady]
    if len(steady) != 1 or _DUTY.search(steady[0]) or not any(_DUTY.search(p) for p in rest):
        return False
    saved, other = _group(steady[0]), _group(rest[0])
    if not saved or not other or not saved.search(choice[-1]) or other.search(choice[-1]):
        return False
    if any(_group(p) != other for p in rest) or any(r["at"] >= facts[-1]["at"] for r in facts[:-1]):
        return False
    prior = [r["text"] for r in facts[:-1]]
    if any(saved.search(p) and other.search(p) for p in prior):
        return True
    earlier = [r["text"] for r in own if r["at"] < goal["at"]]
    return len(choice) == 2 and any(other.search(p) for p in earlier + choice[:-1])
