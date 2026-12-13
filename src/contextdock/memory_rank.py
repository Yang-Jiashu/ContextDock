"""Private, deterministic memory retrieval. A recommendation is never a grant."""

import math
import re
import unicodedata
from collections import Counter
from heapq import nlargest

from . import memory_lifecycle, memory_links, personal

_WORD = re.compile(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", re.UNICODE)
_STOP = frozenset(
    "the and for what where when how did can you your my with our we is it in a an to of on about "  # noqa: SIM905
    "from please could should do this that as me are has have was were "
    "什么 怎么 一个 一下 可以 帮我 我的 我们 之前 关于 如何 需要 这个 了吗 还有 上次 哪些".split()
)
_PREF = re.compile(r"偏好|我喜欢|我的习惯|\bpreferences?\b|\bwhat do i (?:like|prefer)\b")
_PROGRESS = re.compile(
    r"项目进[度展]|上次(决定|讨论|做到)|下一步|接着做|上次的决定|"
    r"\b(project (?:status|progress)|next steps?|where did we leave off|last decision)\b"
)


def _normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def _terms(text):
    # Overlapping pairs avoid the need for a model, dictionary or network for CJK.
    for word in _WORD.findall(text):
        if "\u3400" <= word[0] <= "\u9fff":
            for i in range(len(word) - 1):
                pair = word[i : i + 2]
                if pair not in _STOP:
                    yield pair
        elif len(word) > 1 and word not in _STOP:
            yield word


def rank(query, rows, *, limit=5, preferences=False):
    """Score only active heads supplied by one workspace. Never trim a note in half."""
    query = _normalize(query.strip())
    if not query or limit < 1:
        return []
    needles = set(list(dict.fromkeys(_terms(query)))[:64])
    # Negative prefilter for long transcripts. All true token matches are
    # substrings, even in a mixed-language query. Tokenize only possible hits.
    phrases = tuple(needles) + (query,)
    want_prefs = _PREF.search(query)
    progress = _PROGRESS.search(query)
    candidates = []
    frequency = Counter()
    count = length = 0
    for row in rows:
        if row.get("status", "active") != "active":
            continue
        text = _normalize(row["body"])
        category = row["kind"]
        count += 1
        if not any(term in text for term in phrases):
            if category == "preference" and (want_prefs or preferences):
                candidates.append((row, 0, {}, False, "preference"))
            elif progress and category in {"decision", "experience", "finding"}:
                candidates.append((row, 0, {}, False, "recent"))
            continue
        words = list(_terms(text))
        hits = Counter(w for w in words if w in needles)
        frequency.update(hits.keys())
        exact = query in text and (len(query) > 1 or query.isalnum())
        if hits or exact:
            reason = "experience" if category == "experience" else "match"
        elif category == "preference" and (want_prefs or preferences):
            reason = "preference"
        elif progress and category in {"decision", "experience", "finding"}:
            reason = "recent"
        else:
            continue
        length += len(words)
        candidates.append((row, len(words), hits, exact, reason))

    def scored(candidate):
        row, size, hits, exact, reason = candidate
        # Saturated frequency + normalized length. A score describes relevance only.
        norm = 0.3 + 0.7 * size * len(candidates) / max(1, length)
        score = sum(
            math.log1p((count - frequency[w] + 0.5) / (frequency[w] + 0.5))
            * (2.2 * n)
            / (n + 1.2 * norm)
            for w, n in hits.items()
        )
        score += (4 if exact else 0) + len(hits) / max(1, len(needles))
        if want_prefs and row["kind"] == "preference":
            score += 2
        return {**row, "score": round(score, 6), "reason": reason}

    return nlargest(
        limit, map(scored, candidates), key=lambda r: (r["score"], r.get("updated_at", ""), r["id"])
    )


def _episodes(db, query):
    """Search completed turns beyond the visible history; exclude retired dependencies."""
    if not personal._exists(db, "conversation_turns"):
        return []
    blocked = memory_lifecycle.stale_turns(db)
    rows = db.execute(
        "SELECT c.task_id,c.thread_id,c.text,t.summary AS answer,"
        "coalesce(t.owner,t.to_agent) AS agent,t.updated_at "
        "FROM conversation_turns c JOIN tasks t ON c.task_id=t.id "
        "WHERE t.created_by='phone' AND t.status='done' AND t.summary IS NOT NULL"
    )
    candidates = (
        dict(row, id=row["task_id"], kind="episode", body=row["text"] + "\n" + row["answer"])
        for row in rows
        if row["task_id"] not in blocked
    )
    fields = ("task_id", "thread_id", "text", "answer", "agent")
    return [{key: hit[key] for key in fields} for hit in rank(query, candidates, limit=2)]


def suggest(store, *, query):
    """Suggest locally. No new history, model calls, reclassification or mutation."""
    if store.agent != "phone":
        raise ValueError("Personal suggestions require the phone agent")
    query = personal._checked(query, "query", 2000)
    with store._transaction() as db:
        rows = memory_lifecycle.active(db)
        by_id = {row["id"]: row for row in rows}
        # Only the personal UI may volunteer a general preference. A project
        # agent looking up an unrelated topic must never get such a fallback.
        matches = rank(query, rows, limit=5, preferences=True)
        direct = [m for m in matches if m["score"] > 0]
        selected = {m["id"] for m in direct}
        if direct and len(direct) < 5:
            related = memory_links.neighbors(db, [m["id"] for m in direct])
            for hit in list(direct):
                for ident in sorted(related[hit["id"]], reverse=True):
                    if ident not in selected and ident in by_id:
                        direct.append(dict(by_id[ident], reason="related", score=0.0))
                        selected.add(ident)
                        break
                if len(direct) == 5:
                    break
        fallback = [m for m in matches if m["reason"] == "preference" and not m["score"]]
        recent = [m for m in matches if m["reason"] == "recent"]
        result = {
            "memories": (direct + fallback[:1] + recent)[:5],
            "episodes": _episodes(db, query),
        }
        if not store.isolated and store.vault is None:
            from . import project_memory

            result["project_memories"] = rank(query, project_memory.active(db), limit=3)
        return result
