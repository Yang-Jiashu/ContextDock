"""Private, explicitly authored links between two active memory revisions."""

from . import personal

_LINKS = """
CREATE TABLE IF NOT EXISTS personal_memory_links (
    source INTEGER NOT NULL REFERENCES personal_memories(id) ON DELETE CASCADE,
    target INTEGER NOT NULL REFERENCES personal_memories(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('related','supports')),
    source_revision INTEGER NOT NULL CHECK (source_revision > 0),
    target_revision INTEGER NOT NULL CHECK (target_revision > 0),
    PRIMARY KEY (source, target), CHECK (source != target)
)
"""
_INDEX = """CREATE INDEX IF NOT EXISTS personal_memory_links_target
ON personal_memory_links(target, source)"""


def _exists(db):
    return personal._exists(db, "personal_memory_links")


def _active(db, ids=None):
    from .memory_lifecycle import active

    return {m["id"]: m["revision"] for m in active(db, ids)}


def _change(store, source, target, kind, source_revision, target_revision, *, remove):
    if (
        any(
            type(n) is not int or not 1 <= n < 2**63
            for n in (source, target, source_revision, target_revision)
        )
        or source == target
        or kind not in ("related", "supports")
    ):
        raise ValueError("Invalid memory link")
    with personal._private(store, write=True) as db:
        expected = {source: source_revision, target: target_revision}
        actual = _active(db, [source, target])
        if actual != expected:
            from .errors import MemoryVersionConflict

            for ident, revision in actual.items():
                if revision != expected[ident]:
                    raise MemoryVersionConflict(ident, revision)
            raise ValueError("Memory changed. Reload the graph.")
        if remove and not _exists(db):
            return {"changed": False}
        db.execute(_LINKS)
        db.execute(_INDEX)
        # One relation per pair, even for directional support. Change a relation
        # only by removing it first. An edit leaves an old row inert until
        # reconnection, with no text retained in this table.
        row = db.execute(
            "SELECT source,target,kind,source_revision,target_revision FROM personal_memory_links "
            "WHERE (source=? AND target=?) OR (source=? AND target=?)",
            (source, target, target, source),
        ).fetchone()
        if row:
            a, b, label, ra, rb = row
            if (ra, rb) == (expected[a], expected[b]):
                if label != kind or (kind == "supports" and a != source):
                    raise ValueError("An existing link has a different relation. Reload the graph.")
                if not remove:
                    return {"changed": False}
            elif remove:
                return {"changed": False}
            db.execute("DELETE FROM personal_memory_links WHERE source=? AND target=?", (a, b))
        elif remove:
            return {"changed": False}
        if not remove:
            db.execute(
                "INSERT INTO personal_memory_links VALUES (?,?,?,?,?)",
                (source, target, kind, source_revision, target_revision),
            )
        return {"changed": True}


def link(store, *, source, target, kind, source_revision, target_revision):
    return _change(store, source, target, kind, source_revision, target_revision, remove=False)


def unlink(store, *, source, target, kind, source_revision, target_revision):
    return _change(store, source, target, kind, source_revision, target_revision, remove=True)


def edges_for(db, ids, revisions, *, induced=False):
    """Touch only edges incident on given IDs, or entirely within them."""
    if not ids or not _exists(db):
        return
    ids = list(ids)
    placeholders = ",".join("?" * len(ids))
    op = "AND" if induced else "OR"
    # Show the newest connection even when a large neighborhood is capped.
    # A draft needs a stable order independent of the order links were added.
    order = "source DESC,target DESC" if induced else "rowid DESC"
    rows = db.execute(
        "SELECT source,target,kind,source_revision,target_revision FROM personal_memory_links "
        f"WHERE source IN ({placeholders}) {op} target IN ({placeholders}) "
        f"ORDER BY {order}",
        ids + ids,
    )
    for source, target, kind, src_rev, dst_rev in rows:
        if revisions.get(source) == src_rev and revisions.get(target) == dst_rev:
            yield source, target, kind


def neighbors(db, ids):
    """Return one-hop neighbors in either direction. Never transit inactive memories."""
    ids = set(ids)
    result = {key: set() for key in ids}
    if ids and _exists(db):
        revisions = _active(db)
        keys = sorted(ids.intersection(revisions))
        for start in range(0, len(keys), 400):
            for source, target, _ in edges_for(db, keys[start : start + 400], revisions):
                if source in result:
                    result[source].add(target)
                if target in result:
                    result[target].add(source)
    return result
