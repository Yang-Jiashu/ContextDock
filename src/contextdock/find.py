"""One read snapshot for finding text in project notes and live memory heads."""

from . import project_memory as pm
from .memory_rank import rank
from .personal import _checked
from .store import _note
from .transfer import annotate_origins


def _notes(db):
    # Text-free metadata changes aren't independent evidence for the query.
    tracked = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_memory_events'"
    ).fetchone()
    exclude = (
        " WHERE NOT EXISTS (SELECT 1 FROM project_memory_events e WHERE e.note_id=n.id)"
        if tracked
        else ""
    )
    for ident, kind, text, when in db.execute(
        "SELECT n.id,n.kind,n.body,n.created_at FROM notes n" + exclude + " ORDER BY n.id DESC"
    ):
        yield {"source": "note", "id": ident, "kind": kind, "body": text, "updated_at": when}


def find(store, query, *, limit=10, min_score=pm.DEFAULT_MIN_SCORE):
    """Rank both sets together. IDs belong to the named source, never to the other set."""
    pm._project(store)
    query = _checked(query, "query", 2000)
    limit = pm._limit(limit)
    with store._transaction() as db:
        now = pm._now()

        def candidates():
            for row in pm._rank_rows(db, now):
                yield {**row, "source": "memory"}
            yield from _notes(db)

        items = rank(query, candidates(), limit=limit, min_score=min_score)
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
