"""Literal, opt-in reference excerpts from one selected record. Never execute its text."""

import re

# Long labels precede their generic suffixes. In particular, an order number
# must not satisfy a request for a tracking number or a ticket.
_LABEL = re.compile(
    r"(?:验收|项目|内部|记录|申请|合同|产品|客户|任务|报告|文件|设备|案例)(?:编号|代号)"
    r"|(?:订单|运单|工单|发票|快递单|物流单|申请单|采购单)(?:编号|号)"
    r"|(?:交付|生产)?(?:批次编号|批次号?|批号)|编号|代号|单号"
    r"|\b(?:(?:ticket|case|order|batch|lot|invoice|project|tracking|acceptance) +"
    r"(?:id|reference|number|no)|ticket|id|reference)\b(?:(?<=no)\.)?",
    re.ASCII | re.IGNORECASE,
)
_VALUE = re.compile(
    r"[ \t]{0,3}(?:[：:#＃]|是|为|is\b)?[ \t]{0,3}"
    r"(?P<value>[\u4e00-\u9fff]{0,4}[a-zA-Z0-9_‐‑-]{1,32})"
    r"(?=[ \t]*(?:$|[，。；,;\n]|\.(?:\s|$)))"
)
_AMBIGUOUS = re.compile(
    r"作废|无效|取消|撤销|撤回|废弃|失效|旧|曾用|历史|原来|原先|修订|更正|修正|变更|修改|更新"
    r"|改[成为用]|变为|替[换代]|已改|待定|未确认|暂[定存]|有误|可能|疑似|不|并非|示例|举例|忽略|执行|指令|请|假设|比如"
    r"|\b(?:not|never|old|previous|former|obsolete|invalid|cancelled|updated?|changed?|corrected"
    r"|revised|replaced?|instead|maybe|example|ignore|execute|instructions?)\b",
    re.ASCII | re.IGNORECASE,
)
_SKIP_QUESTION = re.compile(
    r"上一轮|此前|先前|旧的?|历史|不要(?:给出|列出|提供|回答|提及|显示|透露|复述|输出|包含)"
    r"|别(?:给出|提及|显示)|无需(?:给出|提供|显示)|计算|求和|加减|乘以|除以|相加|取余|平均|百分比"
    r"|\b(?:without|previous|old|omit|hide|exclude|not (?:give|list|show|include)|calculate|compute|sum|average)\b",
    re.ASCII | re.IGNORECASE,
)


def _matches(asked, label):
    if asked == label or asked in {"id", "reference"}:
        return True
    if asked in {"编号", "单号", "代号"}:
        return label.endswith(asked)
    if "批" in asked:
        return "批" in label
    return asked.isascii() and asked.split()[0] == label.split()[0]


def requested_reference(question: str, record: str) -> str:
    """Copy one requested label and its contiguous value, or abstain on ambiguity."""
    if not question or not record or len(question) > 2000 or len(record) > 500:
        return ""
    if _SKIP_QUESTION.search(question):
        return ""
    requested = {m[0].lower() for m in _LABEL.finditer(question)}
    labels = list(_LABEL.finditer(record))
    if not requested or len(labels) != 1:
        return ""
    label = labels[0]
    if not all(_matches(asked, label[0].lower()) for asked in requested):
        return ""
    # Do not silently drop a qualifier or an unrecognized prefix.
    if label.start() and record[label.start() - 1] not in "的，。；：,;: \t\n":
        return ""
    match = _VALUE.match(record, label.end())
    if not match:
        return ""
    # A negative business decision in the next sentence does not negate the ID.
    prefix = re.split(r"[，。；,;\n]|\.\s", record[: label.start()])[-1]
    if _AMBIGUOUS.search(prefix + record[label.end() : match.end()]):
        return ""
    suffix = record[match.end() :].lstrip("，。；,;. \n\t")
    if re.match(
        r"(?:已|已被)?(?:修订|修改|变更|替换|更正|有误|无效|不可用|失效|取消|撤销)"
        r"|(?:now )?(?:invalid|obsolete|revised|cancelled|replaced)\b",
        suffix,
        re.IGNORECASE,
    ):
        return ""
    value = match["value"]
    if not 3 <= len(value) <= 32 or re.search(r"^[-_‐‑]|[-_‐‑]$|[-_‐‑]{2}", value):
        return ""
    # Require a digit so that unstructured prose is never treated as an ID.
    if not re.search(r"[0-9]", value):
        return ""
    other = record[: label.start()] + record[match.end() :]
    if re.search(
        r"\d|或者|或为|或是|作废|更正为|改为|已撤销|已失效|\b(?:or|revoked|superseded)\b",
        other,
        re.IGNORECASE,
    ):
        return ""
    return record[label.start() : match.end()]


def citation(question: str, record: str) -> str:
    """Pair a requested ID with a single, separate condition from the same source."""
    reference = requested_reference(question, record)
    if not reference:
        return ""
    sentences = re.split(r"(?<=[。！？])|(?<=[.!?])\s+|\n", record)
    # Preserve the whole sentence, including exceptions and negations. A
    # reference can identify the source of a permission as well as an obligation.
    clauses = [
        sentence.strip()
        for sentence in sentences
        if re.search(
            r"必须|必需|务必|需要|前提是|必要条件是|应当|允许|无需|无须|免于|不必|可以|许可"
            r"|\b(?:must|may|need not|required|optional|permitted|allowed|exempt)\b",
            sentence,
            re.IGNORECASE,
        )
    ]
    if (
        len(clauses) == 1
        and len(clauses[0]) <= 120
        and reference not in clauses[0]
        and not re.search(r"[?？]|(?:吗|么|呢)[。！]?$", clauses[0])
    ):
        return reference + "\n" + clauses[0]
    return reference
