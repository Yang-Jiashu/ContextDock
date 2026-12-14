"""One read snapshot for finding text in project notes and live memory heads."""

from . import project_memory as pm
from .memory_rank import rank
from .personal import _checked
from .store import _note, _task
from .task_events import task_for_event
from .transfer import _has_origins, annotate_origins


def _notes(db, transitions):
    # Text-free metadata changes aren't independent evidence for the query.
    tracked = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_memory_events'"
    ).fetchone()
    exclude = (
        " WHERE NOT EXISTS (SELECT 1 FROM project_memory_events e WHERE e.note_id=n.id)"
        if tracked
        else ""
    )
    # Only group verified local changes. An imported task with the same ID
    # belongs to another journal, and a free-text progress note is evidence.
    origins = _has_origins(db)
    imported = "o.local_id" if origins else "NULL"
    join = " LEFT JOIN transfer_origins o ON n.id=o.local_id" if origins else ""
    tasks = None
    for row in db.execute(
        f"SELECT n.*, {imported} AS imported FROM notes n" + join + exclude + " ORDER BY n.id DESC"
    ):
        item = {
            "source": "note",
            "id": row["id"],
            "kind": row["kind"],
            "body": row["body"],
            "updated_at": row["created_at"],
        }
        if row["kind"] == "progress" and not row["imported"] and row["body"].startswith("Task #"):
            if tasks is None:
                tasks = {
                    t["id"]: _task(t)
                    for t in db.execute("SELECT id,revision,files,title,summary FROM tasks")
                }
            task = task_for_event(_note(row), tasks)
            if task:
                if row["id"] != task["revision"]:
                    continue
                # Preserve authored completion summaries as first-class results.
                if not task["summary"]:
                    transitions.append(item)
                    continue
        yield item


def find(store, query, *, limit=10, min_score=pm.DEFAULT_MIN_SCORE):
    """Rank both sets together. IDs belong to the named source, never to the other set."""
    pm._project(store)
    query = _checked(query, "query", 2000)
    limit = pm._limit(limit)
    with store._transaction() as db:
        now = pm._now()

        transitions = []

        def candidates():
            for row in pm._rank_rows(db, now):
                yield {**row, "source": "memory"}
            yield from _notes(db, transitions)

        items = rank(query, candidates(), limit=limit, min_score=min_score)
        # Status-only rows fill unused slots. They must not skew the document
        # frequencies of a decision or push its linked handoff off the page.
        if transitions and len(items) < limit:
            items.extend(rank(query, transitions, limit=limit - len(items), min_score=min_score))
        notes = []
        for hit in items:
            if hit["source"] == "memory":
                hit.update(pm._item(pm._current(db, hit["id"]), now))
            else:
                hit.pop("updated_at")
                hit.update(
                    _note(db.execute("SELECT * FROM notes WHERE id=?", (hit["id"],)).fetchone())
                )
                notes.append(hit)
        annotate_origins(db, notes)
    return {"project": store.project, "items": items}
