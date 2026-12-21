"""Optional exact arithmetic for a single fixed population in a conversation.

Use only complete statements from the current selection. Unknown qualifiers,
additional populations, or competing measurements leave the question to the
model without a local annotation.
"""

import re
from fractions import Fraction
from math import ceil

# Compatibility normalization can turn an exponent (8²) into another digit
# (82). Only map full-width digits and punctuation used by this grammar.
_WIDTH = str.maketrans("０１２３４５６７８９，；？！．／％＞＝：", "0123456789,;?!./%>=:")
_NUMBER = r"[0-9]{1,9}"
_RATIO = rf"(?:{_NUMBER}/{_NUMBER}|[0-9]{{1,3}}(?:\.[0-9]{{1,6}})?%)"
_ZH_RATIO = rf"(?:{_RATIO}|[一二三四五六七八九十百]{{1,3}}分之[一二三四五六七八九十]{{1,3}})"
_UNIT = r"(?P<unit>项|个|人|件|条|例|份|个测试|个用例|项测试|项检查)"
_STATE = r"(?P<state>通过|完成|合格)"
_RATE = rf"{_STATE}(?:率|比例|{_UNIT}?占(?:总数|全部)(?:的比例)?)"
_BOUND = r"(?:(?P<strict>超过|高于|大于|>)|至少(?:为|达到)?|不低于|不少于|>=|≥)"
_ZH = (
    rf"(?:一共|总共|共计|共|总计|总数(?:为|是|:)?)有?(?P<total>{_NUMBER}){_UNIT}",
    rf"(?:已(?:经)?)?{_STATE}了?(?P<count>{_NUMBER}){_UNIT}",
    rf"(?P<count>{_NUMBER}){_UNIT}(?:已(?:经)?)?{_STATE}",
    rf"(?P<total>{_NUMBER}){_UNIT}中有?(?P<count>{_NUMBER})(?P=unit)(?:已)?{_STATE}",
    rf"其余(?:均|都)?未{_STATE}",
    (
        rf"(?:(?:达标条件|要求|目标|门槛)(?:是|为|:)?)?{_RATE}"
        rf"(?:(?:必须|需|要求|应)?{_BOUND}|(?:必须|需|要求|应)达到)(?P<ratio>{_ZH_RATIO})"
    ),
    rf"{_BOUND}(?P<ratio>{_ZH_RATIO})(?:的)?{_UNIT}?(?:必须|需|应)?{_STATE}",
)
_EN_RATIO = rf"(?:{_RATIO}|one[ -](?:half|third|quarter)|two[ -]thirds|three[ -]quarters)"
_NOUN = r"(?P<unit>items|checks|tests|tasks|cases|votes|people|applications)"
_VERB = r"(?P<state>passed|completed|qualified)"
_MIN = r"(?:(?P<strict>more than|over|above|greater than|>)|at least|no less than|>=|≥)"
_EN = (
    rf"(?:there are |total[: ]+)?(?P<total>{_NUMBER}) {_NOUN}(?: in total| total)?",
    (
        rf"(?P<count>{_NUMBER})(?: (?:out )?of (?P<total>{_NUMBER}))?(?: {_NOUN})? "
        rf"(?:have |are |were |have been )?{_VERB}(?: so far)?"
    ),
    (
        r"(?:the )?(?P<state>pass|completion|qualification) rate "
        rf"(?:must be |needs to be |is required to be )?{_MIN} (?P<ratio>{_EN_RATIO})"
    ),
    (
        rf"{_MIN} (?P<ratio>{_EN_RATIO})(?: of (?:the )?{_NOUN})? (?:must|need to) "
        r"(?P<state>pass|be completed|qualify)"
    ),
)
_STATES = {
    term: group[0]
    for group in (
        ("通过", "pass", "passed"),
        ("完成", "completed", "completion", "be completed"),
        ("合格", "qualified", "qualification", "qualify"),
    )
    for term in group
}

# Restrict the question too. A new denominator or hypothetical count in the
# request invalidates a calculation based solely on the selected records.
_ZH_CONTEXT = (
    r"(?:按|根据)(?:给出的|这些|以上|所选|上述)?(?:记录|数据|记忆)"
    r"|请?(?:给出|说明|列出)(?:计算依据|计算过程|理由|算式)"
    r"|总数(?:保持)?不变"
)
_ZH_QUERY = (
    r"(?:现在|目前|当前)?(?:是否|能否|有没有|已)?(?:达标|达到目标|达到门槛)(?:了|了吗|吗|没)?",
    (
        rf"(?:最少|至少|还|再|需要|需|要)(?:还|再)?(?:需要|需|要|差)?再?{_STATE}?(?:几|多少){_UNIT}?"
        r"(?:才(?:能)?达标)?"
    ),
)
_FIXED = r"(?:with |keeping )?(?:the )?(?:total|denominator) (?:unchanged|fixed)"
_EN_CONTEXT = (
    r"(?:based on|using) (?:the |these )?(?:records|data|memories)"
    r"|(?:please )?show (?:the |your )?(?:math|calculation|work)"
    rf"|{_FIXED}"
)
_EN_QUERY = (
    (
        r"(?:(?:do|did|have) we (?:meet|met|reach|reached) (?:the )?(?:threshold|target|goal)"
        r"|is (?:the )?(?:threshold|target|goal) met)(?: now)?"
    ),
    (
        rf"how many more(?: {_NOUN})?(?: (?:must|need to) (?P<state>pass|be completed|qualify)"
        rf"| are needed)?(?: to (?:meet|reach) (?:the )?(?:threshold|target|goal))?(?: {_FIXED})?"
    ),
)


def _numeral(text):
    if text == "百":
        return 100
    if re.fullmatch(r"[二三四五六七八九]?十[一二三四五六七八九]?", text):
        tens, ones = text.split("十")
        return (10 * _numeral(tens) if tens else 10) + (_numeral(ones) if ones else 0)
    if len(text) == 1:
        return "一二三四五六七八九".index(text) + 1
    raise ValueError


def _fraction(raw):
    if raw.endswith("%"):
        return Fraction(raw[:-1]) / 100
    if "分之" in raw:
        den, num = raw.split("分之")
        return Fraction(_numeral(num), _numeral(den))
    if raw[0].isalpha():
        num, den = raw.replace("-", " ").split()
        return Fraction(
            {"one": 1, "two": 2, "three": 3}[num],
            {"half": 2, "third": 3, "quarter": 4}[den.removesuffix("s")],
        )
    return Fraction(raw)


def _collect(question, records, zh):
    facts, units, states, scopes = {}, set(), set(), set()
    asked = False
    if "?" in records or re.search(
        r"[0-9一二三四五六七八九十百]\s+[0-9一二三四五六七八九十百]", records
    ):
        return
    if zh:
        questions, context, evidence = _ZH_QUERY, _ZH_CONTEXT, _ZH
    else:
        questions, context, evidence = _EN_QUERY, _EN_CONTEXT, _EN
    for query, text, patterns in ((True, question, questions), (False, records, evidence)):
        for clause in re.split(r"[,;。?!\n]|\.(?![0-9])", text):
            clause = ("" if zh else " ").join(clause.split())
            if not clause:
                continue
            if query:
                if re.fullmatch(context, clause):
                    continue
                asked = True
            elif zh:
                scope = re.match(r"(?:本轮|本次|当前|目前|现在)?(验收|测试|检查|审核)?", clause)
                if scope[1]:
                    scopes.add(scope[1])
                clause = clause[scope.end() :]
            for pattern in patterns:
                match = re.fullmatch(pattern, clause)
                if match:
                    break
            else:
                return
            for field, value in match.groupdict().items():
                if value is None:
                    continue
                if field == "unit":
                    units.add(value)
                elif field == "state":
                    states.add(_STATES[value])
                elif field in facts:
                    return
                else:
                    facts[field] = value
    if not asked or len(units) != 1 or len(states) != 1 or len(scopes) > 1:
        return
    if {"count", "total", "ratio"} <= facts.keys():
        return dict(facts, unit=units.pop(), state=states.pop())


def _calculation(question, selected):
    """Return the preview and structured gap together, from one set of inputs."""
    if not selected or len(question) + sum(map(len, selected)) > 4000:
        return
    zh = bool(re.search(r"[\u4e00-\u9fff]", question))
    question = question.translate(_WIDTH).lower()
    records = "\n".join(selected).translate(_WIDTH).lower()
    facts = _collect(question, records, zh)
    if not facts:
        return
    total, count = int(facts["total"]), int(facts["count"])
    try:
        ratio = _fraction(facts["ratio"])
    except (ValueError, ZeroDivisionError):
        return
    strict = "strict" in facts
    if not 0 <= count <= total or not total or not 0 < ratio <= 1 or (strict and ratio == 1):
        return
    target = int(total * ratio) + 1 if strict else ceil(total * ratio)
    gap = max(0, target - count)
    left, right = count * ratio.denominator, total * ratio.numerator
    op = "<" if left < right else ">" if left > right else "="
    compare = f"{count}/{total} {op} {ratio} ({left} {op} {right})"
    formula = f"floor({total} × {ratio}) + 1" if strict else f"ceil({total} × {ratio})"
    if zh:
        verdict = "未达标" if gap else "已达标"
        note = (
            f"精确核算：{compare}，{verdict}。总数不变，最低需要 {formula} = {target}，还差 {gap}。"
        )
    else:
        verdict = "not met" if gap else "met"
        note = (
            f"Exact check: {compare}, threshold {verdict}. With a fixed total, "
            f"minimum = {formula} = {target}, {gap} more needed."
        )
    return note, gap, facts["unit"], facts["state"]


def hint(question: str, selected: list[str]) -> str:
    """Use only the original question and this turn's explicitly selected memories."""
    calculation = _calculation(question, selected)
    return calculation[0] if calculation else ""


def verified_gap(handoff):
    # Check the entire preview against a fresh calculation. A heading, an old
    # answer or an isolated "exact check" line cannot establish the gap.
    for request, selection, history in (
        ("当前请求", "选中记忆", "近期对话"),
        ("Current request", "Selected memories", "Recent conversation"),
    ):
        if not handoff.startswith(request + "\n"):
            continue
        current = handoff[len(request) + 1 :].partition(f"\n\n{history}\n")[0]
        question, _, tail = current.partition(f"\n\n{selection}\n- ")
        rows, _, note = tail.rpartition("\n\n")
        if not rows or not note or "\n" in rows.replace("\n- ", ""):
            return
        calculation = _calculation(question, rows.split("\n- "))
        if calculation and calculation[0] == note:
            return calculation[1:]


_VALUE = r"[0-9]{1,9}(?:\.[0-9]{1,24}|/[1-9][0-9]{0,8})?"


def conflicting_gap(handoff: str, answer: str) -> bool:
    """Flag only explicit final counts in the selected unit, never a raw decimal
    calculation, quoted example, total, or a claim from conversation history.
    This intentionally leaves other wording and ambiguous claims unclassified.
    """
    if len(handoff) > 4000 or len(answer) > 4000:
        return False
    check = verified_gap(handoff)
    if not check:
        return False
    expected, unit, state = check
    text = answer.translate(_WIDTH).lower()
    if re.search(
        r"""["'“”‘’「」『』`]|(?:^|\n)\s*>|如果|假设|比如|并非|错误|\b(?:if|wrong)\b""", text
    ):
        return False
    if unit.isascii():
        pattern = rf"({_VALUE}) more {unit} (?:are )?needed"
    else:
        pattern = (
            rf"(?:所以|因此|故)?(?:最少|至少)?还(?:差|需要?(?:再)?{state})"
            rf"(?:的?{unit}数(?:是|为|=))?\s*(?:{_VALUE}\s*[-−]\s*{_VALUE}\s*=\s*)?"
            rf"({_VALUE})\s*{unit}(?:才(?:能)?达标)?"
        )
    # Only the last clause is eligible. A later rounding step can legitimately
    # follow a non-integral intermediate result. Keep trailing question marks
    # on the claim so fullmatch rejects questions, but allow earlier headings.
    claim = re.split(r"[,;。!:\n]|\.(?![0-9])", text.rstrip("。.! \n"))[-1].strip()
    match = re.fullmatch(pattern, claim)
    return bool(match and Fraction(match[1]) != expected)
