"""Local topic links maintained transactionally with each authorized snapshot.

No global timeline or inferred motive. A topic match means only that two
different source types used the same distinctive subject. No copies of input
content are stored, and a revoked or unhealthy source loses its edges.
"""

import re
import unicodedata

from . import personal, stream
from .store import _now

NODES = """
    SELECT r.id,r.title AS text,r.at,r.at AS stamp,r.version,s.kind AS origin
    FROM stream_records r JOIN stream_sources s ON s.id=r.source
    WHERE s.error=0 AND s.kind!='personal' AND r.id IN (
      SELECT source FROM stream_edges UNION SELECT target FROM stream_edges
    )
"""
_GENERIC = re.compile(
    r"\b(?:no subject|untitled|reminder|invitation|meeting|weekly|monthly|daily|update|"
    r"status|notes?|reports?|sync|team|calendar|follow up|follow-up|summary|"
    r"out[ -]of[ -]office|working from home|happy birthday|birthday|stand[ -]?up|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|mon|tue|wed|thu|fri|sat|sun|am|pm|"
    r"january|february|march|april|may|june|july|august|september|october|november|december)\b"
    r"|(?:每周例行|每周|例行|居家办公|生日快乐|无主题|未命名|提醒|邀请|通知|会议|周会|例会|晨会|同步|日报|周报|月报|工作汇报|进度|更新|日历|日程|纪要|总结|安排|星期[一二三四五六日天]|[年月日])"
)


def _topic(raw):
    # Upstream topics can be truncated to 100 characters. Shared prefixes
    # are insufficient evidence. Dates, short labels and boilerplate are too.
    if not raw or len(raw) >= 100:
        return None
    text = " ".join(unicodedata.normalize("NFKC", raw).casefold().split())
    distinct = _GENERIC.sub("", text)
    letters = [c for c in distinct if c.isalpha()]
    if len(letters) >= 6 or sum("\u3400" <= c <= "\u9fff" for c in letters) >= 3:
        return text
    return None


def refresh(db):
    db.execute("""CREATE TABLE IF NOT EXISTS stream_edges(
        source INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        target INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        source_version INTEGER NOT NULL, target_version INTEGER NOT NULL,
        observed_at TEXT NOT NULL, PRIMARY KEY(source,target))""")
    db.execute("CREATE INDEX IF NOT EXISTS stream_target ON stream_edges(target)")
    existing = {
        tuple(r)
        for r in db.execute("SELECT source,target,source_version,target_version FROM stream_edges")
    }
    # At most 5,000 cached records. Connect each to its nearest earlier
    # counterpart of another type instead of forming a quadratic clique.
    recent, seen, edges = {}, set(), set()
    for ident, version, kind, source, at, title, raw in db.execute("""
        SELECT r.id,r.version,s.kind,r.source,r.at,r.title,r.topic
        FROM stream_records r JOIN stream_sources s ON s.id=r.source
        WHERE s.error=0 AND s.kind!='personal' ORDER BY r.at,r.id"""):
        topic = _topic(raw)
        key = (source, at, title, topic)
        if not topic or key in seen:
            continue
        seen.add(key)
        by_type = recent.setdefault(topic, {})
        for other, (prev, rev) in reversed(by_type.items()):
            if other != kind:
                edges.add((prev, ident, rev, version))
                break
        by_type.pop(kind, None)
        by_type[kind] = (ident, version)
    db.executemany(
        "DELETE FROM stream_edges WHERE source=? AND target=?", (e[:2] for e in existing - edges)
    )
    stamp = _now()
    db.executemany(
        "INSERT INTO stream_edges VALUES(?,?,?,?,?)",
        ((*e, stamp) for e in sorted(edges - existing)),
    )


def snapshot(store):
    with stream.transaction(store) as db:
        if not personal._exists(db, "stream_edges"):
            return {"nodes": [], "edges": []}
        nodes = [
            {**dict(r), "kind": "signal", "id": f"signal:{r['id']}"}
            for r in db.execute(NODES + " ORDER BY r.at,r.id")
        ]
        edges = [
            {
                "source": f"signal:{a}",
                "target": f"signal:{b}",
                "kind": "topic",
                "observed_at": stamp,
            }
            for a, b, stamp in db.execute(
                "SELECT source,target,observed_at FROM stream_edges ORDER BY rowid"
            )
        ]
        return {"nodes": nodes, "edges": edges}
