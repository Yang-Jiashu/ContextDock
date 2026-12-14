"""Private, deterministic memory retrieval. A recommendation is never a grant."""

import math
import re
import unicodedata
from collections import Counter
from heapq import nlargest

from . import memory_lifecycle, memory_links, personal, project_memory

# Preserve programming language names, including adjacent version numbers
# (C++20) and Chinese prose. Match before the ordinary word alternative.
_WORD = re.compile(r"c\+\+|[cf]#|[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", re.UNICODE)
_STOP = frozenset(
    "the and for what where when how did can you your my with our we is it in a an to of on about "  # noqa: SIM905
    "from after before please could should do this that as me are has have was were many times be may "
    "什么 怎么 一个 一下 可以 帮我 我的 我们 之前 关于 如何 需要 这个 了吗 还有 上次 哪些".split()
)
_PREF = re.compile(
    r"(?:我的)?偏好|我喜欢|我的习惯|(?:what are )?(?:my )?preferences?|what do i (?:like|prefer)"
)
_PROGRESS = re.compile(
    r"项目进[度展]|上次(决定|讨论|做到)|下一步|接着做|上次的决定|"
    r"\b(project (?:status|progress)|(?:what are the )?next steps?|where did we leave off|last decision)\b"
)


# Narrow local aliases. Each group counts at most once, even if a query or
# record contains several of its spellings. No online expansion or stemming.
_GROUPS = (
    ("付款", "支付"),
    ("重试", "再试"),
    ("最多", "上限", "至多"),
    ("登录", "登入"),
    ("回滚", "回退"),
    ("上线", "发布"),
    ("payment", "payments"),
    ("retry", "retries", "retried", "retrying"),
    ("limit", "limits", "limited", "cap", "maximum", "max"),
    ("fail", "fails", "failed", "failure", "failures"),
    ("rollback", "revert"),
    ("login", "signin"),
)
_ALIASES = {word: group for group in _GROUPS for word in group}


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


def _query_terms(query):
    """Group variants under the first query spelling, preserving explanation order."""
    groups = {}
    for word in _terms(query):
        group = _ALIASES.get(word, (word,))
        groups.setdefault(group, word)
        if len(groups) == 64:
            break
    return {word: variants for variants, word in groups.items()}


def rank(
    query,
    rows,
    *,
    limit=5,
    preferences=False,
    min_score=project_memory.DEFAULT_MIN_SCORE,
    population=None,
):
    """Filter by inclusive score before limiting. Never trim a note in half."""
    if type(min_score) not in (int, float) or not 0 <= min_score < math.inf:
        raise ValueError("min_score must be a finite nonnegative number")
    query = _normalize(query.strip())
    if not query or limit < 1 or (len(query) == 1 and (min_score or not query.isalnum())):
        return []
    groups = _query_terms(query)
    phrases = tuple(word for variants in groups.values() for word in variants) + (query,)
    # Only a standalone intent warrants category-only project results. Asking
    # for the next steps on a named topic must not surface unrelated decisions.
    intent = query.strip(" .!?,。！？，")
    want_prefs = _PREF.fullmatch(intent)
    progress = _PROGRESS.fullmatch(intent)
    candidates = []
    frequency = Counter()
    count = length = 0
    for row in rows:
        if row.get("status", "active") != "active":
            continue
        text = _normalize(row["body"])
        category = row["kind"]
        count += 1
        hits, evidence = {}, {}
        exact = False
        size = 0
        # Cheap negative prefilter for long transcripts.
        if any(term in text for term in phrases):
            words = Counter(_terms(text))
            size = words.total()
            for word, variants in groups.items():
                match = word if word in words else next((v for v in variants if v in words), None)
                if match:
                    hits[word] = words[match]
                    evidence[word] = match
            # Don't reward substrings such as "api" inside "rapid".
            exact = query in text and (
                len(query) == 1 or (bool(groups) and groups.keys() <= words.keys())
            )
        if hits or exact:
            reason = "experience" if category == "experience" else "match"
            frequency.update(hits.keys())
            length += size
        elif category == "preference" and (want_prefs or preferences):
            reason = "preference"
        elif progress and category in {"decision", "experience", "finding"}:
            reason = "recent"
        else:
            continue
        candidates.append((row, size, hits, exact, reason, evidence))

    if population is not None:
        # Indexed candidates omit unrelated rows, which still contribute to IDF.
        count = population

    def scored(candidate):
        row, size, hits, exact, reason, evidence = candidate
        aliases = [{"query": word, "term": term} for word, term in evidence.items() if word != term]
        if not hits:
            # A single-character literal is available only on explicit opt-in.
            match_type = "literal" if exact else reason
            score = (
                project_memory.DEFAULT_MIN_SCORE
                if reason == "recent"
                else 2.0
                if want_prefs
                else 0.0
            )
        else:
            # BM25 saturation is bounded here: one rare word should not make
            # a mostly unrelated answer look like a strong multi-term match.
            norm = 0.3 + 0.7 * size * len(candidates) / max(1, length)
            relevance = sum(
                math.log1p((count - frequency[w] + 0.5) / (frequency[w] + 0.5))
                * (2.2 * n)
                / (n + 1.2 * norm)
                for w, n in hits.items()
            )
            coverage = (len(hits) - 0.125 * len(aliases)) / len(groups)
            if len(hits) == 1 and len(groups) > 1:
                coverage *= 0.5
            score = (4 if exact else 0) + coverage * (2.7 + 3.0 * relevance / (3.0 + relevance))
            match_type = "phrase" if exact else "alias" if aliases else "terms"
        return {
            **row,
            "score": round(score, 6),
            "reason": reason,
            "matched_terms": list(evidence.values()) or ([query] if exact else []),
            "alias_matches": aliases,
            "match_type": match_type,
        }

    matches = (row for row in map(scored, candidates) if row["score"] >= min_score)
    return nlargest(limit, matches, key=lambda r: (r["score"], r.get("updated_at", ""), r["id"]))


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
    return [
        {key: hit[key] for key in fields} for hit in rank(query, candidates, limit=2, min_score=0)
    ]


def suggest(store, *, query):
    """Suggest locally. No new history, model calls, reclassification or mutation."""
    if store.agent != "phone":
        raise ValueError("Personal suggestions require the phone agent")
    query = personal._checked(query, "query", 2000)
    include_project = not store.isolated and store.vault is None
    if len(_normalize(query.strip())) < 2:
        return {
            "memories": [],
            "episodes": [],
            **({"project_memories": []} if include_project else {}),
        }
    with store._transaction() as db:
        rows = memory_lifecycle.active(db)
        by_id = {row["id"]: row for row in rows}
        # Only the personal UI may volunteer a general preference. A project
        # agent looking up an unrelated topic must never get such a fallback.
        matches = rank(query, rows, limit=5, preferences=True, min_score=0)
        direct = [m for m in matches if m["score"] > 0 and m["reason"] != "recent"]
        selected = {m["id"] for m in direct}
        if direct and len(direct) < 5:
            related = memory_links.neighbors(db, [m["id"] for m in direct])
            for hit in list(direct):
                for ident in sorted(related[hit["id"]], reverse=True):
                    if ident not in selected and ident in by_id:
                        direct.append(
                            dict(
                                by_id[ident],
                                reason="related",
                                score=0.0,
                                matched_terms=[],
                                match_type="related",
                                alias_matches=[],
                            )
                        )
                        selected.add(ident)
                        break
                if len(direct) == 5:
                    break
        fallback = [
            m
            for m in matches
            if m["id"] not in selected and m["reason"] == "preference" and not m["score"]
        ]
        recent = [m for m in matches if m["id"] not in selected and m["reason"] == "recent"]
        result = {
            "memories": (direct + fallback[:1] + recent)[:5],
            "episodes": _episodes(db, query),
        }
        if include_project:
            result["project_memories"] = rank(query, project_memory.active(db), limit=3)
        return result
