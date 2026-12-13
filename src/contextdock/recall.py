"""Read-only, literal search within the current personal workspace."""

from .conversations import _exists
from .store import Store, clean

# These tables are created lazily. Include only present sources, all in the
# same read transaction. No journal notes, handoffs or ordinary tasks qualify.
_SOURCES = {
    "conversation_turns": """
        SELECT 'conversation', c.task_id, c.text, t.updated_at,
               c.thread_id, COALESCE(t.owner,t.to_agent), t.summary
        FROM conversation_turns c JOIN tasks t ON t.id=c.task_id
        WHERE t.created_by='phone' AND (
            instr(lower(c.text), lower(:query)) OR instr(lower(t.summary), lower(:query))
        )
    """,
    "personal_goals": """
        SELECT 'goal', id, title, created_at, NULL, NULL, NULL
        FROM personal_goals WHERE archived=0 AND instr(lower(title), lower(:query))
    """,
    "personal_todos": """
        SELECT 'todo', id, title, created_at, NULL, NULL, NULL
        FROM personal_todos WHERE title IS NOT NULL AND instr(lower(title), lower(:query))
    """,
    "personal_memories": """
        SELECT 'memory', id, body, created_at, NULL, NULL, NULL
        FROM personal_memories WHERE active_memory(id) AND instr(lower(body), lower(:query))
    """,
}


def search(store: Store, *, query: str) -> dict:
    """Find up to 30 recent matches, including turns outside the history window."""
    if store.agent != "phone":
        raise ValueError("Personal search requires the phone agent")
    query = clean(query, "query", 200)
    with store._transaction() as db:
        sources = [sql for table, sql in _SOURCES.items() if _exists(db, table)]
        if not sources:
            return {"matches": []}
        from .memory_lifecycle import active, stale_turns

        eligible = {entry["id"] for entry in active(db)}
        stale = stale_turns(db)
        db.create_function("active_memory", 1, eligible.__contains__)
        # Only the constant statements above enter the SQL. A bound instr()
        # needle treats wildcard characters and SQL punctuation literally.
        sql = (
            "WITH hits(kind,id,text,stamp,thread_id,agent,answer) AS ("
            + " UNION ALL ".join(sources)
            + ") SELECT kind,id,text,thread_id,agent,answer FROM hits "
            "ORDER BY julianday(stamp) DESC,id DESC,kind LIMIT 30"
        )
        matches = []
        for kind, ident, text, thread, agent, answer in db.execute(sql, {"query": query}):
            item = {"kind": kind, "id": ident, "text": text}
            if kind == "conversation":
                item.update(thread_id=thread, agent=agent, answer=answer)
                if ident in stale:
                    item["stale"] = True
            matches.append(item)
        return {"matches": matches}
