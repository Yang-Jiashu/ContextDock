"""Bounded arithmetic hints for explicit, single-record relations."""

import re
from fractions import Fraction

from .thresholds import _numeral

_WIDTH = str.maketrans("０１２３４５６７８９，：．／＋－", "0123456789,:./+-")
_NUM = r"(?:[0-9]{1,8}|[零一二两三四五六七八九十百]{1,4})"
_VALUE = rf"(?:[0-9]{{1,8}}\.[0-9]{{1,4}}|{_NUM})"
_UNIT = r"个人|人|个|件|台|套|条|份|张|箱|次|项|页|座|元|分钟|小时|秒|天|米|厘米|毫米|公里|千克|公斤|克|升|毫升|kg|km|cm|mm|min|mL"
# Only join operands inside one explicit relation. Keep comma-linked labels
# with their quantity and avoid splitting grouped digits such as 1,500.
_CLAUSE = re.compile(
    r"[。；;\n]|\.(?![0-9])|,(?! *(?:其中|实测|实际|实付|实到|现有|已用|有|[0-9零一二两三四五六七八九十百]))"
)
_DIGIT = r"[零〇一二两三四五六七八九十百千万亿几半]"
# Do not silently consume an earlier operand when a longer expression fails.
_LABEL = rf"(?:(?!{_DIGIT}(?:{_UNIT}|点|时))[\u4e00-\u9fffA-Za-z :]){{0,72}}?(?<!{_DIGIT})"
_TAIL = r"(?![几半多余左右点分])(?!.*[零〇一二两三四五六七八九十百千万亿])[\u4e00-\u9fff ]{0,50}"
_REVISED = re.compile(
    r"更正|修订|改为|改成|取消|作废|原定|版本|旧版|新版|延期|推迟|调整|延后|延至|移至|"
    r"\b(?:moved|delayed|changed|revised|version|was|old|new|updated|cancelled)\b",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(
    r"约|近|估计|大概|可能|假设|如果|不(?!合格)|未(?!通过|完成|到场)|至少|最多|至多|多于|超过|低于|高于|"
    r"改|暂定|待定|或|分别|第|每|提前|中午|傍晚|夜里|比分|时间码|片段|四舍五入|"
    r"\b(?:about|around|not|if|over|under|at least|at most|score|approximately)\b",
    re.IGNORECASE,
)
_RATIO = re.compile(
    rf"{_LABEL}(?:"
    rf"(?:率|比例|占比|占|\b(?:ratio|rate|share))(?:为|是|:| is )? *(?P<n>{_NUM}) */ *(?P<d>{_NUM})"
    rf"|(?P<den>{_NUM})分之(?P<num>{_NUM})"
    rf"|(?P<part>{_NUM}) out of (?P<all>{_NUM}))",
    re.IGNORECASE,
)
_AMOUNT = rf"(?P<a>{_VALUE}) *(?P<u>{_UNIT})"
_OTHER = rf"(?P<b>{_VALUE}) *(?P=u)"
_PAIR = re.compile(rf"{_LABEL}{_AMOUNT} *(?P<op>加上?|再加|减去?|扣除|[+]) *{_OTHER}")
# Only the matched number/unit span is quoted. Free text is never forwarded.
_PART = re.compile(
    rf"{_LABEL}(?P<span>(?P<a>{_NUM}) *(?P<u>{_UNIT}) *(?:中有?|, *其中有?) *{_OTHER}){_TAIL}"
)
_DURATION = re.compile(
    rf"{_LABEL}(?<![点分])(?<!小时)(?P<span>(?P<a>{_VALUE}) *(?P<u>个?小时|分钟)){_TAIL}"
)
# An unlabeled pair of quantities with identical units is not a comparison.
_COMPARE = re.compile(
    rf"{_LABEL}(?:上限|下限|限额|预算|容量|标准)(?:为|是|:)? *{_AMOUNT} *, *"
    rf"(?:实测|实际|实付|实到|现有|已用)(?:为|是|有|:)? *{_OTHER}"
)
_PM = ("下午", "晚上", "今晚", "明晚")
_TIME = rf"(上午|凌晨|{'|'.join(_PM)})? *({_NUM})(?::([0-9]{{2}})|[点时](?:({_NUM})分|(半))?)"
_RANGE = re.compile(rf"{_LABEL}{_TIME} *(?:到|至|[-–—~]|to) *(次日|翌日)?{_TIME}{_TAIL}")
# Bind the weekday before parsing the hour. A minute without 分 needs
# a two-place reading (零一, 十五, 05), not an isolated decimal digit.
_WEEKDAY = re.compile(
    rf"{_LABEL}(?P<span>(?P<day>(?:本|这|上上?|下下?)?(?:周|星期|礼拜)[一二三四五六日天]) *"
    r"(?P<period>上午|凌晨|下午|晚上)? *(?P<hour>[0-9]{1,2}|[零一二两三四五六七八九十]{1,3})"
    r"(?::(?P<mins>[0-9]{2})|[点时](?:整|钟|(?P<half>半)|"
    r"(?P<words>[零〇][零一二三四五六七八九]|[二三四五]?十[一二三四五六七八九]?|"
    r"[0-9]{2}|[0-9一二三四五六七八九](?=分))分?)?))"
    rf"(?!{_UNIT}|[年月日号刻许来之贝钟]|上下|前后|刚过|过几){_TAIL}"
)


def _int(raw):
    if raw.isascii():
        return int(raw)
    if raw == "百":
        return 100
    if raw == "零":
        return 0
    if raw == "两":
        return 2
    if "百" not in raw:
        return _numeral(raw)
    head, tail = raw.replace("两百", "二百").split("百")
    if len(head) != 1 or head == "十":
        raise ValueError
    hundreds = _numeral(head) * 100
    if not tail:
        return hundreds
    if re.fullmatch("零[一二三四五六七八九]", tail):
        return hundreds + _numeral(tail[1:])
    if not re.fullmatch("[一二三四五六七八九]十[一二三四五六七八九]?", tail):
        raise ValueError
    return hundreds + _numeral(tail)


def _decimal(value):
    # All input decimals have at most four places. Never round a threshold.
    whole, rest = divmod(int(value * 10_000), 10_000)
    return f"{whole}.{rest:04d}".rstrip("0").rstrip(".")


def _percent(n, d, unit=""):
    if not 0 <= n <= d or not d:
        return
    ratio = f"{n}{unit}/{d}{unit}"
    percent = Fraction(n * 100, d)
    if (percent * 10_000).denominator != 1:
        return f"{_decimal(percent)}% < {ratio} < {_decimal(percent + Fraction(1, 10_000))}%"
    return f"{ratio} = {_decimal(percent)}%"


def _clock(period, hour, mins, words, half):
    h = _int(hour)
    m = 30 if half else _int(mins or words or "0")
    if h >= 24 or m >= 60 or (period and h >= 12):
        raise ValueError
    if period in _PM:
        if not h:
            raise ValueError
        h += 12
    return h * 60 + m, f"{h:02d}:{m:02d}"


def _value(raw):
    return Fraction(raw) if "." in raw else _int(raw)


def _measure(raw):
    text = raw.translate(_WIDTH)
    if _UNCERTAIN.search(text):
        return
    if match := _PART.fullmatch(text):
        hint = _percent(_int(match["b"]), _int(match["a"]), match["u"])
        if hint:
            start, stop = match.span("span")
            return f"{raw[start:stop]} → {hint}"
        return
    if (match := _DURATION.fullmatch(text)) and not re.search(
        r"小时|分钟", text[: match.start("span")]
    ):
        unit = "秒" if match["u"] == "分钟" else "分钟"
        start, stop = match.span("span")
        return f"{raw[start:stop]} = {_decimal(_value(match['a']) * 60)}{unit}"
    if match := _RATIO.fullmatch(text):
        n = match["n"] or match["num"] or match["part"]
        d = match["d"] or match["den"] or match["all"]
        return _percent(_int(n), _int(d))
    if match := _RANGE.fullmatch(text):
        start, left = _clock(*match.groups()[:5])
        period = match[7]
        if period in _PM and not match[1] and not match[6]:
            return
        if not period and not match[6] and match[1] in _PM:
            period = match[1]
        end, right = _clock(period, *match.groups()[7:])
        if match[6]:
            end += 1440
            right = "次日" + right
        if 0 < end - start <= 1440:
            return f"{left}–{right} = {end - start}分钟"
        return
    if match := _WEEKDAY.fullmatch(text):
        if re.search(r"积分|得分|分数|评分|分值|点数|指数|涨幅|跌幅|分之", text):
            return
        period, hour, mins, words, half = match.group("period", "hour", "mins", "words", "half")
        # A bare twelve-hour reading could be either morning or evening.
        if not period and not mins and 0 < _int(hour) < 12:
            return
        if words and words[0] in "零〇":
            words = words[1:]
        _, clock = _clock(period, hour, mins, words, half)
        start, stop = match.span("span")
        return f"{raw[start:stop]} → {match['day']} {clock}"

    match = _COMPARE.fullmatch(text) or _PAIR.fullmatch(text)
    if not match:
        return
    a, b = map(_value, match.group("a", "b"))
    u = match["u"]
    if (u in "人个件台套条份张箱次项页座" or u == "个人") and (
        a.denominator > 1 or b.denominator > 1
    ):
        return
    left, right = f"{_decimal(a)}{u}", f"{_decimal(b)}{u}"
    if match.re is _COMPARE:
        op = "<" if a < b else ">" if a > b else "="
        return f"{left} {op} {right}"
    if match["op"] in ("减", "减去", "扣除"):
        if a >= b:
            return f"{left} - {right} = {_decimal(a - b)}{u}"
        return
    return f"{left} + {right} = {_decimal(a + b)}{u}"


def summarize(texts: list[str]) -> list[str]:
    """Return arithmetic only. Brackets index the original input from one."""
    hints = []
    for index, raw in enumerate(texts, 1):
        if not raw or len(raw) > 600 or _REVISED.search(raw):
            continue
        # Width conversion preserves offsets in the original evidence.
        start = 0
        for boundary in _CLAUSE.finditer(raw.translate(_WIDTH) + "。"):
            clause = raw[start : boundary.start()].strip()
            start = boundary.end()
            try:
                hint = _measure(clause)
            except ValueError:
                continue
            if hint:
                hints.append(f"[{index}] {hint}")
                if len(hints) == 8:
                    return hints
    return hints


# Check literal numerical claims only. In particular, do not parse the final
# operand of an addition as if it were the whole left-hand side.
_RELATION = re.compile(
    rf"(?<![.0-9,，零〇一二两三四五六七八九十百千万亿])(?P<a>{_VALUE}) *(?P<u>{_UNIT}|%|瓦|千瓦) *"
    rf"(?P<op><=|>=|[<>=≤≥]) *(?P<b>{_VALUE}) *(?P=u)(?![a-zA-Z0-9/每钟厘毫千])"
)


def contradicts_arithmetic(text: str) -> bool:
    """Reject an impossible literal comparison, never infer a duty by inversion."""
    if re.search(r"[-＋+×÷*/−]|并非|不是|错误示例|反例|不成立", text):
        return False
    for m in _RELATION.finditer(text):
        try:
            a, b = (_value(m[k]) for k in ("a", "b"))
        except ValueError:
            continue
        if not {
            "<": a < b,
            ">": a > b,
            "=": a == b,
            "<=": a <= b,
            "≤": a <= b,
            ">=": a >= b,
            "≥": a >= b,
        }[m["op"]]:
            return True
    return False


def reported_balance(current: str, notices: str) -> str | None:
    """Compare an explicit post-action total to a single duration ceiling.

    This is a unit hint only. The reviewer must establish that both quantities
    refer to the same person, period and category before applying a rule.
    """
    parts = re.split("[，,。；;]", current.translate(_WIDTH).rstrip("。；; "))
    if len(parts) < 2 or not re.match("我已|我刚", parts[0]):
        return None
    final = parts[-1]
    if re.search(
        "原先|原来|之前|此前|处理前|调整前|预计|可能|约|大概|仍需|还需|未确认|计划", final
    ):
        return None
    amount = rf"({_VALUE})(分钟|小时|秒)"
    total = re.search(
        rf"(?:共计?|合计|总计|剩余|现有|现为|总时长|实测)(?:为|是|还有)?{amount}$", final
    )
    limits = re.findall(
        rf"(?<![不未])(?:多于|超过|大于){amount}(?!半|[零一二两三四五六七八九十百0-9])",
        notices.translate(_WIDTH),
    )
    if not total or len(limits) != 1:
        return None
    units = {"秒": 1, "分钟": 60, "小时": 3600}
    try:
        seconds = _value(total[1]) * units[total[2]]
        limit = _value(limits[0][0]) * units[limits[0][1]]
    except ValueError:
        return None
    unit = "分钟" if seconds % 60 == limit % 60 == 0 else "秒"
    actual = _decimal(seconds / Fraction(units[unit]))
    ceiling = _decimal(limit / Fraction(units[unit]))
    excess = _decimal(max(0, seconds - limit) / Fraction(units[unit]))
    return (
        f"若属同一统计范围且末项是操作后的最新总数，则现值{actual}{unit}，"
        f"门槛{ceiling}{unit}，仍超出{excess}{unit}。"
        "已执行的数量已反映在现值内，不重复扣减。核对时间顺序和适用范围。"
    )
