"""Abstain only on an explicit headcount exemption for the suggested extra step."""

import re

from .thresholds import _numeral

_WIDTH = str.maketrans("０１２３４５６７８９，；。", "0123456789,;.")
_WORDS = (
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
)
_DIGITS = r"[1-9][0-9]{0,2}"
_ZH = rf"(?:{_DIGITS}|[一二三四五六七八九十百]{{1,3}})"
_EN = rf"(?:{_DIGITS}|{'|'.join(_WORDS)})"

# Require an affirmative count clause. A capacity or proposed attendance is
# not an actual total, even if the same number occurs in the policy.
_TOTAL_ZH = re.compile(
    r"(?:(?:我们(?:团队|这边|一行)?|我这边|这次|本次)?"
    r"(?:(?:实际(?:参加|到场|出席)?(?:人数)?|总人数)(?:是|为|有)?|一共|总共|总计|共计|合计|共)|"
    r"我们(?:一行)?|(?:算上|加上|连)我(?:本人)?(?:在内)?|正好|刚好)"
    rf"(?:一共|共|正好|刚好)? ?({_ZH}) ?人"
)
_PEOPLE = re.compile(rf"({_ZH}) ?(人|位|名|组|桌|座|席)")
_UNSURE = re.compile(
    r"预计|估计|计划|假如|如果|打算|暂定|可能|大概|尚未|并非|不是|没有|待定|另有|容量|名额|上限|[?？]"
)
_TOTAL_EN = re.compile(
    r"(?:(?:our|the) actual (?:headcount|group size) is |our (?:group|party) has |"
    r"we (?:are|have) |there are )"
    rf"(?:exactly )?(?P<count>{_EN}) people(?: in (?:total|our group|our party))?"
)

# Both sides of the boundary must be present. Extra instructions invalidate
# the exemption, including duties that apply even to smaller groups.
_RULE_ZH = re.compile(
    rf"(?:^|[,;.]|(?=实际)) ?(?:实际(?:到场|参加)?(?:人数)?)?不超过 ?(?P<limit>{_ZH}) ?人"
    r"(?:的(?:团队)?)?,? ?(?:可(?:以)?)?(?:直接|照常|按原订单)"
    r"(?:使用原订单|(?:刷原订单)?入场|使用|通行)[,;.] ?"
    rf"(?:只有|仅)?(?:实际(?:人数)?)?超过 ?(?P<above>{_ZH}) ?人(?:的(?:团队)?)?,? ?才?"
    r"(?:需要|必须|须|需)(?P<action>[^,;.]{2,60})"
    rf"(?:,否则(?:现场)?只能放行(?P<cap>{_ZH})人)?(?=[,;.]|$)"
)
_RULE_EN = re.compile(
    rf"(?:groups of )?(?:no more than|up to|at most) (?P<limit>{_EN}) people "
    r"(?:may|can) (?:proceed as usual|use (?:the|their) original booking)[,;.] ?"
    rf"(?:only )?(?:groups of )?(?:more than|over|above) (?P<above>{_EN}) people "
    r"(?:must|need to) (?P<action>[^,;.]{2,60})"
)

_OTHER = re.compile(
    r"超过|以上|以下|至少|最多|需|须|应当|(?<!申)请|务必|都要|还要|另|否则|仅限|所有人|全员|一律|[?？]"
    r"|如果|或者|可能|仅当|除非|并非|不是|假如|预计|同时|且|若|或"
)
_MULTIPLE = re.compile(r"同时|并|还要|另外|还需|另需|且|以及|和|或|再|先|、|[,;.]|无需|不必|不再")
_PREFIX = re.compile(
    r"请?(?:(?:核实|确认|检查)(?:是否)?(?:已(?:经)?|需要)?)?"
    r"(?:在?(?:周|星期)[一二三四五六日天](?:上午|中午|下午|晚上)?前)?"
    r"(?:电话|致电)?(?:(?:提交|提出)(?=申请))?"
)
_ACTION_EN = re.compile(
    r"(?:please )?(?:(?:check|confirm) (?:if|whether) (?:we |you )?(?:need to )?)?"
    r"(apply|make an (?:additional|extra) booking)"
    r"(?: by (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))?"
)


def _count(value):
    if value.isdigit():
        return int(value)
    if value in _WORDS:
        return _WORDS.index(value) + 1
    return _numeral(value)


def _actual(cue):
    if _UNSURE.search(cue) or re.search(r"[0-9]\s+[0-9]", cue):
        return None
    for clause in re.split(r"[,;.]", cue):
        match = _TOTAL_ZH.fullmatch(clause.strip())
        if not match:
            continue
        total = _count(match[1])
        numbers = _PEOPLE.findall(cue)
        if len(numbers) == 1:
            return total
        # One preceding subtotal is safe only if the speaker explicitly
        # includes themself and the two reported counts reconcile.
        if (
            len(numbers) == 2
            and numbers[0][1] in ("名", "位")
            and numbers[1][1] == "人"
            and re.search(r"(?:加上|算上|连)我", clause)
            and _count(numbers[0][0]) + 1 == total
        ):
            return total
    return None


def _matches(rule, step):
    required = _PREFIX.sub("", rule["action"], count=1)
    advised = _PREFIX.sub("", step, count=1)
    outside = rule.string[: rule.start()] + rule.string[rule.end() :]
    return (
        not _OTHER.search(outside)
        and not _PEOPLE.search(outside)
        and not _MULTIPLE.search(required)
        and 2 <= len(required) <= 40
        and required == advised
    )


def within_limit(cue: str, change: str, step: str) -> bool:
    """True only for one actual total <= the same inclusive person limit."""
    if max(len(cue), len(change), len(step)) > 600:
        return False
    cue, change, step = (
        s.translate(_WIDTH).casefold().strip().removesuffix(".") for s in (cue, change, step)
    )
    cue = cue.removeprefix("user · ")
    try:
        if "人" in cue:
            rule = _RULE_ZH.search(change)
            actual = _actual(cue)
            if not rule or actual is None or not _matches(rule, step):
                return False
            limit = _count(rule["limit"])
            if rule["cap"] and _count(rule["cap"]) != limit:
                return False
        else:
            total = _TOTAL_EN.fullmatch(cue)
            rule = _RULE_EN.fullmatch(change)
            if not total or not rule:
                return False
            advised = _ACTION_EN.fullmatch(step)
            required = _ACTION_EN.fullmatch(rule["action"])
            if not advised or not required or advised[1] != required[1]:
                return False
            actual, limit = _count(total["count"]), _count(rule["limit"])
        return actual <= limit == _count(rule["above"])
    except ValueError:
        return False


def exempt(cue: str, change: str) -> bool:
    """Validate a single unambiguous rule before any paraphrase by a model."""
    if len(change) > 600:
        return False
    text = change.translate(_WIDTH).casefold().strip().removesuffix(".")
    rule = _RULE_ZH.search(text) if "人" in cue else _RULE_EN.fullmatch(text)
    return bool(rule and within_limit(cue, change, rule["action"]))
