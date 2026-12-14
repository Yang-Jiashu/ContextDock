"""On-demand integrity checks and compaction for a local, unencrypted project."""

import sqlite3
from contextlib import closing


def _measure(db):
    if (
        db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError(
            "Database integrity check failed. Preserve the original and review a backup."
        )
    size = db.execute("PRAGMA page_size").fetchone()[0]
    return {
        "bytes": size * db.execute("PRAGMA page_count").fetchone()[0],
        "free_bytes": size * db.execute("PRAGMA freelist_count").fetchone()[0],
    }


def maintain(store, *, vacuum=False, reindex=False):
    if store.isolated or store.vault is not None:
        raise ValueError("Use maintain only on a shared project journal.")
    indexed = None
    if reindex:
        from .project_search import rebuild

        with store._transaction(write=True) as db:
            indexed = rebuild(db, force=True)
    uri = store.path.as_uri() + ("?mode=rw" if vacuum else "?mode=ro")
    with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        journal = db.execute("PRAGMA journal_mode").fetchone()[0]
        before = _measure(db)
        if vacuum:
            # VACUUM requires autocommit. SQLite coordinates live connections.
            if journal == "wal" and db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise ValueError("Project busy. Close other clients before compacting.")
            db.execute("VACUUM")
            if journal == "wal" and db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise ValueError(
                    "Compaction finished but WAL checkpoint is busy. Close other clients and recheck."
                )
        after = _measure(db) if vacuum else before
    return {
        "integrity": "ok",
        "journal_mode": journal,
        "vacuumed": vacuum,
        "indexed_memories": indexed,
        "before": before,
        "after": after,
        "reclaimed_bytes": max(0, before["bytes"] - after["bytes"]),
    }
