"""Disposable term postings for active project decisions, never for private data.

Use the ranker's own normalization and vocabulary. Postings only narrow the
candidates. The ranker always checks the current text in the same snapshot.
"""

import hashlib

from . import project_memory as pm

# Small journals can be scanned more cheaply. Populate on reaching this size
# or on a deliberate maintain --reindex, never on a user read.
_THRESHOLD = 128

# Clients predating the index still update the head. Invalidate cached terms
# inside that transaction so the next reader can fall back to a complete scan.
_TRIGGERS = {
    "project_search_revision": """
CREATE TRIGGER IF NOT EXISTS project_search_revision
AFTER UPDATE OF revision ON project_memories
BEGIN
    DELETE FROM project_search_heads WHERE memory_id=NEW.id;
END""",
    "project_search_edit": """
CREATE TRIGGER IF NOT EXISTS project_search_edit
AFTER UPDATE ON project_memory_versions
BEGIN
    DELETE FROM project_search_heads WHERE memory_id=OLD.memory_id;
END""",
}
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS project_search_heads(
        memory_id INTEGER PRIMARY KEY REFERENCES project_memories(id) ON DELETE CASCADE,
        live_until TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS project_search_expiry ON project_search_heads(live_until)",
    """CREATE TABLE IF NOT EXISTS project_search_terms(
        term BLOB NOT NULL,
        memory_id INTEGER NOT NULL REFERENCES project_search_heads(memory_id) ON DELETE CASCADE,
        PRIMARY KEY(term,memory_id)) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS project_search_by_memory ON project_search_terms(memory_id)",
    *_TRIGGERS.values(),
)


def _key(term):
    # Fixed width even for unusually long words. Hashes are not encryption.
    return hashlib.blake2b(term.encode("utf-8"), digest_size=16).digest()


# One reserved posting per live head distinguishes older writers that
# silently omitted C++, C# and F#. Old clients erase it on a head refresh.
_SYMBOLS = _key("\0language-symbols-v1")


def _ready(db):
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='project_search_heads'"
        ).fetchone()
        is not None
    )


def _insert(db, ident, text, archived, expiry):
    from .memory_rank import _normalize, _terms

    # ISO UTC timestamps sort between the two sentinel values.
    db.execute(
        "INSERT INTO project_search_heads VALUES(?,?)", (ident, "" if archived else expiry or "~")
    )
    if not archived:
        db.executemany(
            "INSERT OR IGNORE INTO project_search_terms VALUES(?,?)",
            ((key, ident) for key in {_SYMBOLS, *map(_key, _terms(_normalize(text)))}),
        )


def rebuild(db, *, force=False):
    if not pm._exists(db):
        return 0
    size = db.execute("SELECT count(*) FROM project_memories").fetchone()[0]
    if size < _THRESHOLD and not force:
        return 0
    for statement in _SCHEMA:
        db.execute(statement)
    db.execute("DELETE FROM project_search_heads")
    for record in db.execute("SELECT m.id,v.body,v.archived,v.valid_until" + pm._LATEST):
        _insert(db, *record)
    return size


def refresh(db, ident):
    if not _ready(db):
        if db.execute("SELECT count(*) FROM project_memories").fetchone()[0] == _THRESHOLD:
            rebuild(db)
        return
    db.execute("DELETE FROM project_search_heads WHERE memory_id=?", (ident,))
    current = pm._current(db, ident)
    _insert(db, ident, current["body"], current["archived"], current["valid_until"])


def shortlist(db, now, query):
    """Supply the complete active population for IDF, including nonmatching rows."""
    from .memory_rank import _PREF, _PROGRESS, _normalize, _query_terms

    if not _ready(db):
        return None
    query = _normalize(query.strip())
    intent = query.strip(" .!?,。！？，")
    if len(query) < 2 or _PREF.fullmatch(intent) or _PROGRESS.fullmatch(intent):
        return None
    terms = {term for variants in _query_terms(query).values() for term in variants}
    if not terms:
        return None
    complete = db.execute(
        "SELECT (SELECT count(*) FROM project_memories) = "
        "(SELECT count(*) FROM project_search_heads)"
    ).fetchone()[0]
    if not complete:
        return None
    size = db.execute(
        "SELECT count(*) FROM project_search_heads WHERE live_until>?", (now,)
    ).fetchone()[0]
    if terms.intersection({"c++", "c#", "f#"}):
        covered = db.execute(
            "SELECT count(*) FROM project_search_terms t JOIN project_search_heads h "
            "ON h.memory_id=t.memory_id WHERE t.term=? AND h.live_until>?",
            (_SYMBOLS, now),
        ).fetchone()[0]
        if covered != size:
            return None
    keys = {_key(term) for term in terms}
    marks = ",".join("?" for _ in keys)
    rows = db.execute(
        "SELECT m.id,v.kind,v.body,v.updated_at"
        + pm._LATEST
        + f" WHERE m.id IN (SELECT memory_id FROM project_search_terms WHERE term IN ({marks})) AND "
        + pm._LIVE
        + " ORDER BY m.id",
        (*keys, now),
    )
    return size, (
        {"id": ident, "kind": kind, "body": body, "updated_at": when}
        for ident, kind, body, when in rows
    )
