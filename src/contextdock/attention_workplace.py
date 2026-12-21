"""Review WorkplaceThinker analysis JSON without importing its runtime or memory profile."""

import re
import unicodedata

from .store import clean

_CONTRACT = "one_information_bundle_to_evidence_grounded_graph"
_INVALID = "Expected a WorkplaceThinker analysis with work objects and cited evidence."

# One observed sentence may produce several work nodes. Prefer a check of the
# outcome over a generic date. The labels and questions are ours, never text
# from generated hypotheses, actor profiles, action scripts or relationship edges.
_CHECKS = {
    "acceptance": (
        ("核对验收结果", "验收标准和实测结果记录在哪里？"),
        ("Check acceptance", "Where are the acceptance criteria and test results recorded?"),
    ),
    "deliverable": (
        ("核对交付", "交付物是否已发出，接收方确认了吗？"),
        ("Check delivery", "Has the deliverable been sent and acknowledged?"),
    ),
    "approval": (
        ("核对审批", "是否有可查的审批记录，适用范围是什么？"),
        ("Check approval", "Is there a written approval and what does it cover?"),
    ),
    "decision": (
        ("核对决策", "最终决定和生效时间是否已有共同记录？"),
        ("Check a decision", "Are the final decision and effective date recorded?"),
    ),
    "task": (
        ("跟进任务", "下一步和完成标准是否已经确认？"),
        ("Follow up on a task", "Have the next step and completion criteria been confirmed?"),
    ),
    "deadline": (
        ("核对时间", "当前截止时间和到期要交的结果是什么？"),
        ("Check a deadline", "What is due and when is the current deadline?"),
    ),
}


def _index(items, prefix, limit):
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError(_INVALID)
    result = {}
    for item in items:
        ident = item.get("id") if isinstance(item, dict) else None
        if not isinstance(ident, str) or not re.fullmatch(prefix + "_[0-9a-f]{10}", ident):
            raise ValueError(_INVALID)
        if ident in result:
            raise ValueError("Duplicate WorkplaceThinker ID. Review the original analysis.")
        result[ident] = item
    return result


def _eligible(item):
    return item.get("status") in (None, "observed", "active") and not any(
        item.get(flag) for flag in ("redacted", "excluded", "deleted")
    )


def _quote(event):
    if (
        event.get("kind") != "text"
        or event.get("source_type") not in ("chat", "upload")
        or event.get("directness") != "direct_observation"
        or event.get("sensitivity") != "low"
        or event.get("visibility") not in ("unknown", "public")
        or event.get("channel") not in ("unknown", "group_chat", "meeting", "email", "document")
        or not isinstance(event.get("source"), str)
        or len(event["source"]) > 512
        or not event["source"].strip()
        or not _eligible(event)
    ):
        return None
    text = event.get("text")
    # Omit long records rather than losing a qualification at the end of a quote.
    if not isinstance(text, str) or not 0 < len(text) <= 220 or not text.strip():
        return None
    if any(unicodedata.category(char) in ("Cc", "Cf", "Cs") for char in text):
        return None
    return clean(text, "workplace evidence", 220)


def candidates(data: dict) -> list[dict]:
    """One neutral verification question per directly cited work event, never a claim."""
    if not isinstance(data, dict) or not data:
        raise ValueError(_INVALID)
    harness, graph = data.get("harness"), data.get("work_graph")
    if (
        not isinstance(harness, dict)
        or harness.get("contract") != _CONTRACT
        or not isinstance(graph, dict)
    ):
        raise ValueError(_INVALID)
    nodes = _index(graph.get("nodes"), "work", 40)
    events = _index(data.get("evidence"), "ev", 120)
    found = {}
    for category, prompts in _CHECKS.items():
        for ident, node in nodes.items():
            if (
                node.get("type") != "work_object"
                or node.get("category") != category
                or not _eligible(node)
            ):
                continue
            refs = node.get("evidence_ids")
            if not isinstance(refs, list) or len(refs) != 1 or not isinstance(refs[0], str):
                continue
            ref = refs[0]
            if ref in found or ref not in events:
                continue
            event = events[ref]
            quote = _quote(event)
            if quote is None:
                continue
            zh = bool(re.search("[\u3400-\u9fff]", quote))
            intent, question = prompts[0 if zh else 1]
            # Upload source names and session metadata can contain private file paths.
            source = event["source"]
            if not re.fullmatch(r"(?:chat|upload)_[0-9]{1,6}", source):
                source = event["source_type"]
            found[ref] = {
                "source_id": ident,
                "intent": intent,
                "expectation": f"「{quote}」{question}" if zh else f"“{quote}” {question}",
                "evidence": [f"{ref} · {source} · {quote}"],
            }
    return list(found.values())
