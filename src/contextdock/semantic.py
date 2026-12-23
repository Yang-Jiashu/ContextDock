"""Conservative bilingual candidate retrieval for the private stream graph.

An anchor (reference or uncommon lexical fragment) narrows the search. An
independent predicate is needed to publish a rule link. No embeddings, source
text or dictionary of user names are retained by the retrieval index.
"""

import re
import unicodedata
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta

# Different words can describe the same activity. These are predicate groups,
# not project names. Unrecognised activities still get candidate retrieval.
_GROUPS = (
    "续签|续约|展期|合约延期|合同到期|合同延长|延长合同|自动扣费|renew|renews|renewal|renewals|renewed|renewing|contract extension|rollover",
    "退费|退款|退钱|返款|退回款项|refund|refunds|refunded|reimbursement",
    "开票|发票|票据|账单|invoice|invoiced|invoices|billing|bill",
    "收款|付款|支付|汇款|打款|转账|到账|汇入|尾款|回款|结清|结算|payment|paid|payable|remittance|settled",
    "预算|报价|费用|成本|开支|支出|经费|标价|定价|budget|pricing|price|quote|quotation|cost|costs|spending",
    "复诊|随访|复查|挂号|门诊|看诊|就诊|体检|medical review|checkup|check-up|follow-up visit|clinic|consultation",
    "接送|接孩子|接娃|接人|代接|放学|pick up|pick-up|pickup|school dismissal|school run",
    "入学|招生|录取|报名|入园|enrollment|enrolment|admission|registration",
    "答辩|论文|投稿|返修|审稿|学术评审|thesis|dissertation|manuscript|peer review",
    "发货|收货|发运|派送|到货|物流|送达|出库|签收|货运|交货|交付|shipping|shipped|shipment|dispatch|dispatched|deliver|delivery|delivered|parcel",
    "登机|起飞|航班|机票|转机|乘机|航程|flight|boarding|takeoff|airfare",
    "火车票|高铁|车次|列车|进站|动车|rail ticket|train|railway",
    "客房|酒店|住宿|入住|订房|离店|民宿|酒店预订|hotel|lodging|accommodation|check-in",
    "部署|上线|投产|发布|发版|交版|上架|deliverable|launch|deployment|deploy|deployed|release|go-live|rollout",
    "演出|演唱会|首演|排练|彩排|开演|rehearsal|concert|recital|performance",
    "验收|质检|检验|测试|审核|审查|检测|验货|核验|inspection|testing|acceptance|audit|validation",
    "会面|洽谈|面谈|面试|约谈|interview|appointment|discussion",
    "批准|获批|审批|批复|驳回|否决|拒批|通过申请|同意申请|授权|approval|approved|denied|rejected|authorised|authorized",
    "取消|撤销|撤回|作废|取消预约|cancel|cancelled|canceled|cancellation|withdrawn|revoked",
)
_PREDICATES = {term: i for i, words in enumerate(_GROUPS) for term in words.split("|")}
_ZH = re.compile(
    "|".join(sorted((k for k in _PREDICATES if not k.isascii()), key=len, reverse=True))
)
_EN = re.compile("[a-z]+(?:-[a-z]+)*", re.ASCII | re.IGNORECASE)
_NAMED = re.compile(r"([\u3400-\u9fff]{2,6})(?:工程|项目|医院|学校|公司|基金|集团|计划|同学)")
_NUMBER = re.compile(
    r"(?:#|编号|订单号|合同号|订单|批次|单号|order|ticket|ref|booking)\s*[:#-]?\s*(\d{2,16})\b",
    re.ASCII,
)
_CODE = re.compile(
    r"(?<![a-z0-9])(?:[a-z]{2,10}[-_]?\d{2,12}(?:-[a-z0-9]{1,10})?|[a-z]-\d{2,12})(?![a-z0-9])"
)
_WORD = re.compile(r"[a-z][a-z']{3,29}")
_CJK = re.compile(r"[\u3400-\u9fff]{2,}")
_NOISE = re.compile(
    r"工作|安排|时间|更改|最新|确认|提醒|处理|项目|合同|通知|已经|目前|完成|相关|需要|关于|"
    r"请问|请在|本周|下周|今日|明天|今天|延期|推迟|计划|进度|团队|报告|周报|进展|记录|会议|"
    r"原定|已于|同意|拒绝|周[一二三四五六日]|星期|注意|修改|变更|收到|正常|同事|大家|客户|"
    r"申请|材料|等待|紧急|活动|公司|部门|学校|医院|银行|人员|确认函|以下|我们|因为|部门|支持|"
    r"以及|重启|前往|本次|重要|提醒|例行|每天|周末|发出|更新|邮件|明细|每天|事务"
)
_STOP_WORDS = """
about account action affected after again amount another application approval approved april
attached attachment august available before below between blocked body budget calendar
canceled cancelled change changed changes client completed confidential confirm contact
contract copy customer daily data date deadline december decision delayed details document
draft due earlier email event february file final first follow followup forward friday from
good have home important into invoice issue item january july june last later latest mail
march meeting message missing monday month monthly more need needed next note notes notice
notification november october office only opening order payment pending personal plan please
postponed priority private product progress project quote ready received regarding
registration release reminder report request required response review revised revision risk
sample saturday scheduled school september service should staff stage standup status stays
still subject submitted summary sunday supply support system task team that their these this
those threshold thursday ticket time today tomorrow total tuesday unconfirmed under unless
until update upload urgent user waiting wednesday weekly which will with work would year
your
"""
_STOP = frozenset(_STOP_WORDS.split())
_NEG = re.compile(
    r"拒绝|拒批|驳回|否决|未通过|不通过|不批准|未获批|无法|禁止|不再|不能|撤销|撤回|作废|取消|"
    r"\b(?:denied|declined|rejected|revoked|cancelled|canceled|not|cannot|never|no longer)\b",
    re.IGNORECASE,
)
_POS = re.compile(
    r"已通过|已获批|同意|已批准|已确认|已完成|已支付|已到账|已签收|已续约|已续签|确认无误|核实无误|"
    r"\b(?:approved|confirmed|granted|accepted|paid|settled|delivered|renewed|completed)\b",
    re.IGNORECASE,
)
_CONDITION = re.compile(
    r"前提|取决于|只要|除非|须先|才能|依赖|\b(?:only if|requires?|depends on|pending|unless|blocked by)\b",
    re.IGNORECASE,
)
_DELTA = re.compile(
    r"改为|改到|改期|延至|推迟|更正|修订|撤回|作废|不再|取消|取代|延期|\b(?:revised|rescheduled|instead|moved to|replaces|postponed|cancelled|revoked)\b",
    re.IGNORECASE,
)


def folded(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@dataclass
class Features:
    row: dict
    codes: set
    anchors: dict
    concepts: dict


def features(row):
    # Bound lexical work per observation, including large multi-part documents.
    anchors, concepts, codes = {}, {}, set()
    for field in ("title", "text"):
        raw = row[field][:512]
        if field == "text" and raw == row["title"]:
            continue

        def remember(key, weight):
            if key not in anchors and len(anchors) < 48:
                anchors[key] = weight

        prev = None
        for match in _EN.finditer(raw):
            word = match.group().lower()
            if word in _PREDICATES:
                concepts.setdefault(_PREDICATES[word], (field, match.start(), match.end(), word))
            if prev:
                phrase = prev.group().lower() + " " + word
                if (
                    phrase in _PREDICATES
                    and match.start() - prev.end() <= 4
                    and raw[prev.end() : match.start()].isspace()
                ):
                    concepts.setdefault(
                        _PREDICATES[phrase], (field, prev.start(), match.end(), phrase)
                    )
            prev = match
        for match in _ZH.finditer(raw):
            word = match.group()
            concepts.setdefault(_PREDICATES[word], (field, match.start(), match.end(), word))
        text = folded(raw)
        for ref in _NUMBER.findall(text):
            codes.add("#" + ref)
            remember("#" + ref, 6)
        for name in _NAMED.findall(text):
            if name == _NOISE.sub("", name) and name not in _PREDICATES:
                remember(name, 3)
        for ref in _CODE.findall(text):
            code = ref.replace("_", "-")
            codes.add(code)
            remember(code, 6)
        for word in _WORD.findall(_CODE.sub(" ", text)):
            if word not in _STOP and word not in _PREDICATES:
                remember(word, 3 if field == "title" else 2)
        for part in _CJK.findall(_NOISE.sub(" ", _ZH.sub(" ", text))):
            if len(anchors) >= 48:
                break
            if len(part) == 2:
                remember(part, 2 if field == "title" else 1)
            for i in range(min(32, len(part) - 2)):
                remember(part[i : i + 3], 3 if field == "title" else 2)
    return Features(row, codes, anchors, concepts)


def _quote(row, match):
    field, start, end, _ = match
    return row[field][max(0, start - 24) : end + 20].strip()


def _relation(a, b):
    # Use the local predicate context. A negative clause is never evidence
    # of agreement. A question or condition cannot confirm another record.
    if _CONDITION.search(a) or _CONDITION.search(b):
        return "depends"
    if re.search(r"[?？]|可能|是否|maybe|perhaps", a + " " + b, re.IGNORECASE):
        return "related"
    negative_a, negative_b = bool(_NEG.search(a)), bool(_NEG.search(b))
    if (negative_a and not negative_b and _POS.search(b)) or (
        negative_b and not negative_a and _POS.search(a)
    ):
        return "conflict"
    if _DELTA.search(b):
        return "change"
    if not negative_a and not negative_b and _POS.search(a) and _POS.search(b):
        return "supports"
    return "related"


def match(a, b, shared):
    if a.codes and b.codes and not a.codes & b.codes:
        return None
    strongest = max(min(a.anchors[k], b.anchors[k]) for k in shared)
    coded = bool(a.codes & b.codes)
    common = a.concepts.keys() & b.concepts.keys()
    if not coded and strongest < 2:
        return None
    result = None
    if common:
        group = max(sorted(common), key=lambda g: a.concepts[g][-1] != b.concepts[g][-1])
        left, right = a.concepts[group], b.concepts[group]
        first = _quote(a.row, left)
        second = _quote(b.row, right)
        if coded or (strongest >= 3 and left[-1] != right[-1]):
            relation = _relation(first, second)
            result = {
                "relation": relation,
                "basis": "rule",
                "confidence": 0.93 if coded else 0.82,
                "source_quote": first,
                "target_quote": second,
            }
    return strongest * 10 + int(bool(common)) * 5 + min(4, len(shared)), result


def pairs(rows, *, discover=False):
    """Emit the strongest cross-kind neighbors. Common keys are never joined exhaustively."""
    items = [features(r) for r in rows]
    frequency = Counter(k for item in items for k in item.anchors)
    recent = defaultdict(lambda: deque(maxlen=6))
    timelines = defaultdict(lambda: deque(maxlen=2))
    for j, item in enumerate(items):
        by_id = defaultdict(set)
        for k in item.anchors:
            if k not in item.codes and frequency[k] > max(12, len(items) // 20):
                continue
            bucket = recent[k]
            for i in bucket:
                if items[i].row["kind"] != item.row["kind"]:
                    by_id[i].add(k)
            bucket.append(j)
        best = []
        for i, shared in sorted(
            by_id.items(), key=lambda entry: (len(entry[1]), entry[0]), reverse=True
        )[:24]:
            candidate = match(items[i], item, shared)
            if candidate:
                score, infer = candidate
                best.append((score, i, infer))
        for score, i, infer in sorted(best, reverse=True)[:4]:
            yield items[i].row, item.row, score, infer
        if discover:
            # Time alone is never a rule. Offer up to two nearby cross-kind
            # observations to an explicitly enabled local model only.
            now = datetime.fromisoformat(item.row["at"])
            current = item.row["kind"]
            offered = {entry[1] for entry in best}
            count = 0
            others = (i for kind, slots in timelines.items() if kind != current for i in slots)
            for i in sorted(others, reverse=True):
                prev = items[i]
                if now - datetime.fromisoformat(prev.row["at"]) > timedelta(days=3):
                    break
                if i in offered or (
                    item.codes and prev.codes and item.codes.isdisjoint(prev.codes)
                ):
                    continue
                yield prev.row, item.row, 0, None
                count += 1
                if count == 2:
                    break
            timelines[current].append(j)
