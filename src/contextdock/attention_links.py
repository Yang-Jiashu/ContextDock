"""Local, on-demand leads. Shared words never count as proof or authorize an action."""

from collections import Counter, defaultdict

from . import memory_lifecycle, memory_links, memory_rank, personal

# Bound discovery independently per channel. A pinned reference and its latest
# delivery are always looked up by ID, even outside these recent windows.
_WINDOW = 160
_MAX_EVIDENCE = 6
_MAX_PROPOSALS = 3


def _memories(db, pin):
    if not personal._exists(db, "personal_memories"):
        return []
    ids = {
        row[0]
        for row in db.execute(
            "SELECT id FROM personal_memories ORDER BY id DESC LIMIT ?", (_WINDOW,)
        )
    }
    if pin:
        ids.add(pin)
        if memory_links._exists(db):
            for left, right in db.execute(
                "SELECT source,target FROM personal_memory_links WHERE source=? OR target=? "
                "ORDER BY rowid DESC LIMIT ?",
                (pin, pin, _WINDOW),
            ):
                ids.update((left, right))
    return [
        {
            "type": "memory",
            "id": row["id"],
            "text": row["body"],
            "at": row["updated_at"],
            "kind": row["kind"],
            "revision": row["revision"],
            **{
                k: v for k, v in row.items() if k.startswith("docthinker_") or k == "source_task_id"
            },
        }
        for row in memory_lifecycle.active(db, ids)
    ]


def _steps(db, step):
    if not personal._exists(db, "personal_goal_steps"):
        return []
    rows = db.execute(
        "SELECT s.item_id AS id,g.id AS goal_id,g.title,p.title AS text,p.created_at AS at,p.done "
        "FROM personal_goal_steps s JOIN personal_goals g ON g.id=s.goal_id "
        "JOIN personal_todos p ON p.id=s.item_id WHERE g.archived=0 AND p.title IS NOT NULL "
        "AND ((p.done=0 AND s.item_id IN (SELECT item_id FROM personal_goal_steps "
        "ORDER BY item_id DESC LIMIT ?)) OR (g.id=? AND s.item_id=?)) ORDER BY s.item_id DESC",
        (_WINDOW, step and step["goal_id"], step and step["item_id"]),
    )
    return [dict(row, type="goal", done=bool(row["done"])) for row in rows]


def _turns(db, task_id=None):
    if not personal._exists(db, "conversation_turns"):
        return []
    retired = memory_lifecycle.stale_turns(db)
    rows = db.execute(
        "SELECT c.task_id AS id,c.thread_id,c.text,t.updated_at AS at,t.summary AS answer,"
        "coalesce(t.owner,t.to_agent) AS agent FROM conversation_turns c JOIN tasks t "
        "ON t.id=c.task_id WHERE t.created_by='phone' AND t.status='done' "
        "AND t.summary IS NOT NULL AND (c.task_id=? OR c.task_id IN "
        "(SELECT task_id FROM conversation_turns ORDER BY task_id DESC LIMIT ?)) "
        "ORDER BY c.task_id DESC",
        (task_id, _WINDOW),
    )
    return [dict(row, type="turn") for row in rows if row["id"] not in retired]


def _words(text):
    # Canonicalize only documented aliases. Return the actual wording for display.
    groups = memory_rank._query_terms(memory_rank._normalize(text))
    return {
        variants: word
        for word, variants in groups.items()
        if not word.isnumeric() and len(word) <= 48
    }


def _signal(row):
    # A model's answer may match a search, but is not evidence of the user's interests.
    return _words(row.get("title", "") + " " + row["text"])


def _hit(row, terms, reason="terms"):
    return dict(row, reason=reason, terms=list(terms)[:8])


def evidence(db, *, intent, expectation, step, memory):
    """Review sources in the caller's transaction. Only explicit links are marked as such."""
    steps = _steps(db, step)
    item = step and step["item_id"]
    latest = None
    if any(row["id"] == item for row in steps) and personal._exists(db, "personal_step_runs"):
        latest = db.execute(
            "SELECT max(task_id) FROM personal_step_runs WHERE item_id=?", (item,)
        ).fetchone()[0]
    pin = memory and memory["id"]
    memories = _memories(db, pin)
    revisions = {row["id"]: row["revision"] for row in memories}
    edges = {}
    if pin in revisions and memory["revision"] == revisions[pin]:
        for source, target, kind in memory_links.edges_for(db, [pin], revisions):
            edges[target if source == pin else source] = (source, target, kind)
    query = _words(intent) | _words(expectation)
    selected, related, candidates = [], [], []
    for row in steps + memories + _turns(db, latest):
        words = _signal(row) | _words(row.get("answer", ""))
        terms = [word for key, word in words.items() if key in query]
        ident, kind = row["id"], row["type"]
        if kind == "memory" and ident == pin:
            reason = "linked" if memory["revision"] == row["revision"] else "changed"
            selected.append(_hit(row, terms, reason))
        elif (kind == "goal" and ident == item) or (kind == "turn" and ident == latest):
            selected.append(_hit(row, terms, "linked"))
        elif kind == "memory" and ident in edges:
            source, target, relation = edges[ident]
            related.append(dict(_hit(row, terms, relation), source=source, target=target))
        elif terms and (len(terms) >= 2 or len(query) == 1):
            candidates.append(_hit(row, terms))
    candidates.sort(key=lambda hit: (len(hit["terms"]), hit["at"]), reverse=True)
    return (selected + related[:2] + candidates)[:_MAX_EVIDENCE]


def _origins(db, rows):
    """Do not count a turn and its saved answer, selected memory or step as independent."""
    origins = []
    for row in rows:
        kind, ident = row["type"], row["id"]
        if kind == "goal":
            origins.append({("goal", row["goal_id"])})
        elif kind == "turn":
            origins.append({("thread", row["thread_id"])})
        else:
            origins.append({("memory", ident)})
    tasks = {
        row.get("source_task_id", row["id"])
        for row in rows
        if row["type"] == "turn" or "source_task_id" in row
    }
    if not tasks:
        return origins
    slots = ",".join("?" * len(tasks))
    threads = dict(
        db.execute(
            f"SELECT task_id,thread_id FROM conversation_turns WHERE task_id IN ({slots})",
            tuple(tasks),
        )
    )
    # A follow-up question may echo an earlier turn's selected memory or step,
    # even when the current turn has not explicitly selected that source.
    lineage = defaultdict(set)
    for thread in threads.values():
        lineage[thread].add(("thread", thread))
    if personal._exists(db, "personal_memory_uses"):
        for task, memory in db.execute(
            f"SELECT task_id,memory_id FROM personal_memory_uses WHERE task_id IN ({slots})",
            tuple(tasks),
        ):
            lineage[threads[task]].add(("memory", memory))
    if personal._exists(db, "personal_step_runs"):
        for task, goal in db.execute(
            "SELECT r.task_id,s.goal_id FROM personal_step_runs r "
            f"JOIN personal_goal_steps s ON r.item_id=s.item_id WHERE r.task_id IN ({slots})",
            tuple(tasks),
        ):
            lineage[threads[task]].add(("goal", goal))
    for row, keys in zip(rows, origins):
        if row["type"] == "turn" or "source_task_id" in row:
            keys.update(lineage[threads[row.get("source_task_id", row["id"])]])
    return origins


def _matches(rows, signals, origins, wanted):
    postings = defaultdict(list)
    for i, words in enumerate(signals):
        for term in words:
            postings[term].append(i)
    pairs = []
    for i, row in enumerate(rows):
        if row["type"] == "turn":
            continue
        overlaps = Counter(j for term in signals[i] for j in postings[term] if j > i)
        for j, count in overlaps.items():
            if count < 2 or signals[i].keys() == signals[j].keys() or origins[i] & origins[j]:
                continue
            if wanted and not wanted.keys() & signals[i].keys() & signals[j].keys():
                continue
            # Prefer a link across channels, then a goal and memory that can both be pinned.
            priority = (
                row["type"] != rows[j]["type"],
                row["type"] == "goal",
                rows[j]["type"] == "memory",
                count,
            )
            pairs.append((priority, i, j))
    pairs.sort(key=lambda pair: pair[0], reverse=True)
    return pairs


def suggest(store, *, query=""):
    """Find recurring topics anchored to an open goal step or an active memory."""
    from .attention import dismissed

    wanted = _words(personal._checked(query, "query", 500)) if query != "" else {}
    with personal._private(store) as db:
        if query and not wanted:
            return []
        dismissed_steps, dismissed_memories = dismissed(db)
        steps = [s for s in _steps(db, None) if s["id"] not in dismissed_steps]
        memories = [
            m for m in _memories(db, None) if (m["id"], m["revision"]) not in dismissed_memories
        ]
        if not steps and not memories:
            return []
        rows = steps + memories + _turns(db)
        origins = _origins(db, rows)
    signals = [_signal(row) for row in rows]
    chosen, proposals = set(), []
    for _, i, j in _matches(rows, signals, origins, wanted):
        if chosen & (origins[i] | origins[j]):
            continue
        primary, peer = rows[i], rows[j]
        is_step = primary["type"] == "goal"
        memory = next((r for r in (primary, peer) if r["type"] == "memory"), None)
        common = signals[i].keys() & signals[j].keys()
        # Combine related mentions instead of producing one proposal per pair.
        chosen.update(origins[i], origins[j])
        indices = [i, j]
        for k, words in enumerate(signals):
            if common <= words.keys() and chosen.isdisjoint(origins[k]):
                if any(words.keys() == signals[other].keys() for other in indices):
                    continue
                indices.append(k)
                chosen.update(origins[k])
                if len(indices) == _MAX_EVIDENCE:
                    break
        hits = [
            _hit(rows[k], (v for key, v in signals[k].items() if key in common)) for k in indices
        ]
        # A draft title must not silently duplicate a private memory body.
        intent = primary.get("title") or " · ".join(hits[0]["terms"][:4])
        proposals.append(
            {
                "intent": intent if len(intent) <= 160 else intent[:159] + "…",
                "step": {"goal_id": primary["goal_id"], "item_id": primary["id"]}
                if is_step
                else None,
                "memory": {"id": memory["id"], "revision": memory["revision"]} if memory else None,
                "evidence": hits,
            }
        )
        if len(proposals) == _MAX_PROPOSALS:
            break
    return proposals
