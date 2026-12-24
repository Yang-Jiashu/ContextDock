"""Local topic and tentative semantic links maintained with each authorized snapshot.

No global timeline or inferred motive. A topic match means only that two
different source types used the same distinctive subject. No copies of input
content are stored, and a revoked or unhealthy source loses its edges.
"""

import heapq
import json
import re
import unicodedata

from . import personal, semantic, stream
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


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS stream_edges(
        source INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        target INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        source_version INTEGER NOT NULL, target_version INTEGER NOT NULL,
        observed_at TEXT NOT NULL, PRIMARY KEY(source,target))""")
    db.execute("CREATE INDEX IF NOT EXISTS stream_target ON stream_edges(target)")
    db.execute("""CREATE TABLE IF NOT EXISTS stream_semantics(
        source INTEGER NOT NULL, target INTEGER NOT NULL, evidence TEXT NOT NULL,
        PRIMARY KEY(source,target), FOREIGN KEY(source,target)
        REFERENCES stream_edges(source,target) ON DELETE CASCADE)""")
    db.execute("""CREATE TABLE IF NOT EXISTS stream_link_feedback(
        source INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        target INTEGER NOT NULL REFERENCES stream_records(id) ON DELETE CASCADE,
        source_version INTEGER NOT NULL,target_version INTEGER NOT NULL,
        PRIMARY KEY(source,target))""")


def _records(db):
    return [
        dict(r)
        for r in db.execute("""SELECT r.id,r.version,s.kind,r.at,r.title,r.text,r.topic,r.source AS _feed
        FROM stream_records r JOIN stream_sources s ON s.id=r.source
        WHERE s.error=0 AND s.kind!='personal' ORDER BY r.at,r.id""")
    ]


def _versions(a, b):
    return a["id"], b["id"], a["version"], b["version"]


def _span(row, quote):
    # Store only offsets. Never persist free-form output from a model.
    if not isinstance(quote, str) or not 2 <= len(quote.strip()) <= 120 or len(quote) > 120:
        raise ValueError("Invalid evidence")
    for field in ("title", "text"):
        start = row[field].find(quote)
        if start >= 0:
            return [field, start, start + len(quote)]
    raise ValueError("Evidence no longer present")


def _encode(a, b, data):
    return json.dumps(
        {
            "basis": data["basis"],
            "relation": data["relation"],
            "confidence": data["confidence"],
            **({"discovered": True} if data.get("discovered") else {}),
            "source": _span(a, data["source_quote"]),
            "target": _span(b, data["target_quote"]),
        },
        sort_keys=True,
    )


def _unpack(data, a, b):
    evidence = json.loads(data)
    for prefix, row in (("source", a), ("target", b)):
        field, start, end = evidence.pop(prefix)
        evidence[prefix + "_quote"] = row[field][start:end]
        evidence[prefix + "_version"] = row["version"]
    return {**evidence, "kind": "semantic"}


def _rejected(db):
    return {tuple(r) for r in db.execute("SELECT * FROM stream_link_feedback")}


def _existing(db):
    return {
        (a, b, va, vb): meta
        for a, b, va, vb, meta in db.execute("""SELECT source,target,
         source_version,target_version,evidence FROM stream_edges
         LEFT JOIN stream_semantics USING(source,target)""")
    }


def _insert(db, versions, meta, stamp):
    db.execute("INSERT INTO stream_edges VALUES(?,?,?,?,?)", (*versions, stamp))
    if meta:
        db.execute("INSERT INTO stream_semantics VALUES(?,?,?)", (*versions[:2], meta))


def refresh(db):
    _schema(db)
    existing = _existing(db)
    rejected = _rejected(db)
    recent, edges = {}, {}
    rows = _records(db)
    by_id = {r["id"]: r for r in rows}
    seen = set()
    for row in rows:
        topic = _topic(row["topic"])
        key = (row["_feed"], row["at"], row["title"], topic)
        if not topic or key in seen:
            continue
        seen.add(key)
        by_type = recent.setdefault(topic, {})
        for other, prev in reversed(by_type.items()):
            if other != row["kind"]:
                versions = _versions(prev, row)
                if versions not in rejected:
                    edges[versions] = None
                break
        by_type.pop(row["kind"], None)
        by_type[row["kind"]] = row
    from . import matter_graph

    for a, b, detail in matter_graph.links(stream._attach_context(db, rows)):
        versions = _versions(a, b)
        if versions not in rejected:
            edges[versions] = _encode(a, b, detail)
    model_links = {}
    for versions, meta in existing.items():
        a, b = versions[:2]
        if (
            meta
            and json.loads(meta)["basis"] == "model"
            and a in by_id
            and b in by_id
            and _versions(by_id[a], by_id[b]) == versions
            and versions not in rejected
        ):
            model_links[versions] = meta
    discover = any(json.loads(m).get("discovered") for m in model_links.values())
    for a, b, _, infer in semantic.pairs(rows, discover=discover):
        versions = _versions(a, b)
        if versions in model_links:
            edges.setdefault(versions, model_links[versions])
        if not infer:
            continue
        if versions not in rejected and versions not in edges:
            edges[versions] = _encode(a, b, infer)
    db.executemany(
        "DELETE FROM stream_edges WHERE source=? AND target=?",
        (v[:2] for v in existing if v not in edges or existing[v] != edges[v]),
    )
    stamp = _now()
    for v in sorted(edges):
        if v not in existing or existing[v] != edges[v]:
            _insert(db, v, edges[v], stamp)


def candidates(store, limit=20, *, discover=False, exclude=None):
    """Offer live, as-yet unlinked pairs for explicit local model review."""
    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("Select 1–500 candidate pairs")
    with stream.transaction(store) as db:
        if not personal._exists(db, "stream_sources"):
            return []
        rows = _records(db)
        skip = (
            {
                tuple(r)
                for r in db.execute(
                    "SELECT source,target,source_version,target_version FROM stream_edges"
                )
            }
            if personal._exists(db, "stream_edges")
            else set()
        )
        if personal._exists(db, "stream_link_feedback"):
            skip.update(_rejected(db))
    picks = heapq.nlargest(
        limit,
        (
            (score, b["at"], a["id"], b["id"], a, b)
            for a, b, score, _ in semantic.pairs(rows, discover=discover)
            if _versions(a, b) not in skip and not (exclude and exclude(a, b))
        ),
    )

    def public(row):
        return {k: v for k, v in row.items() if k != "_feed"}

    return [{"source": public(a), "target": public(b)} for *_, a, b in picks]


def apply_model(store, edges, *, discover=False):
    if not isinstance(edges, list) or len(edges) > 500:
        raise ValueError("Expected at most 500 model links")
    accepted = 0
    with stream.transaction(store, True) as db:
        _schema(db)
        rows = _records(db)
        allowed = {
            _versions(a, b): (a, b, score)
            for a, b, score, _ in semantic.pairs(rows, discover=discover)
        }
        skip = _rejected(db) | set(_existing(db))
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            versions = tuple(
                edge.get(k) for k in ("source", "target", "source_version", "target_version")
            )
            score = edge.get("confidence")
            if (
                not all(type(n) is int for n in versions)
                or versions not in allowed
                or versions in skip
                or type(score) not in (int, float)
                or not 0.75 <= score <= 1
                or edge.get("relation")
                not in ("related", "conflict", "supports", "change", "depends")
            ):
                continue
            try:
                a, b, score_pair = allowed[versions]
                meta = _encode(a, b, {**edge, "basis": "model", "discovered": score_pair == 0})
            except (ValueError, KeyError):
                continue
            _insert(db, versions, meta, _now())
            accepted += 1
            skip.add(versions)
    return {"accepted": accepted, "ignored": len(edges) - accepted}


def clear_model(store):
    with stream.transaction(store, True) as db:
        _schema(db)
        old = [v[:2] for v, m in _existing(db).items() if m and json.loads(m)["basis"] == "model"]
        db.executemany("DELETE FROM stream_edges WHERE source=? AND target=?", old)
        refresh(db)
        return {"removed": len(old)}


def _ident(value):
    if isinstance(value, str) and re.fullmatch(r"(?:signal:)?[1-9][0-9]{0,18}", value):
        value = int(value.removeprefix("signal:"))
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Invalid graph ID")
    return value


def reject(store, source, target, source_version=None, target_version=None):
    a, b = _ident(source), _ident(target)
    with stream.transaction(store, True) as db:
        _schema(db)
        row = db.execute(
            "SELECT source_version,target_version FROM stream_edges WHERE source=? AND target=?",
            (a, b),
        ).fetchone()
        if not row or (
            (source_version, target_version) != (None, None)
            and (_ident(source_version), _ident(target_version)) != tuple(row)
        ):
            raise ValueError("Graph link unavailable or changed")
        db.execute("INSERT OR REPLACE INTO stream_link_feedback VALUES(?,?,?,?)", (a, b, *row))
        db.execute("DELETE FROM stream_edges WHERE source=? AND target=?", (a, b))
        return {"rejected": True}


def restore(store, source, target):
    a, b = _ident(source), _ident(target)
    with stream.transaction(store, True) as db:
        _schema(db)
        if not db.execute(
            "DELETE FROM stream_link_feedback WHERE source=? AND target=?", (a, b)
        ).rowcount:
            raise ValueError("No matching rejected link")
        refresh(db)
        return {"restored": True}


def _semantic_links(db, ids=None):
    if not personal._exists(db, "stream_semantics"):
        return
    where = ""
    if ids is not None:
        if not ids:
            return
        slots = ",".join("?" * len(ids))
        where = f" AND e.source IN ({slots}) AND e.target IN ({slots})"
    rows = db.execute(
        """SELECT e.source,e.target,e.observed_at,m.evidence,
        a.title,a.text,a.version,a.topic,b.title,b.text,b.version,b.topic,b.at
        FROM stream_edges e JOIN stream_semantics m USING(source,target)
        JOIN stream_records a ON e.source=a.id JOIN stream_records b ON e.target=b.id
        JOIN stream_sources sa ON a.source=sa.id JOIN stream_sources sb ON b.source=sb.id
        WHERE sa.error=0 AND sb.error=0 AND a.version=e.source_version AND b.version=e.target_version"""
        + where
        + " ORDER BY e.rowid DESC",
        (list(ids) * 2 if ids is not None else []),
    )
    for src, dst, stamp, meta, at, ax, av, ap, bt, bx, bv, bp, target_at in rows:
        data = _unpack(
            meta, {"title": at, "text": ax, "version": av}, {"title": bt, "text": bx, "version": bv}
        )
        yield (
            src,
            dst,
            {"source": f"signal:{src}", "target": f"signal:{dst}", "observed_at": stamp, **data},
            (at, bt, ap, bp, target_at),
        )


_PREFIX = re.compile(r"^\[?([a-z]{2,10}[-_]\d{2,12})\]?\s+")


def live_topics(db, topics, limit=3):
    """Match all agenda topics in a single pass. No persisted evidence copies."""
    keys = {t: _topic(t) for t in topics}
    wanted = set(keys.values()) - {None}
    if not wanted:
        return {}
    exact, coded, codes = {}, {}, {}
    for _, _, data, (at, bt, ap, bp, target_at) in _semantic_links(db):
        names = {_topic(t) for t in (at, bt, ap, bp)} - {None}
        edge = {**data, "source_title": at, "target_title": bt, "target_at": target_at}
        for key in names & wanted:
            group = exact.setdefault(key, [])
            if len(group) < limit:
                group.append(edge)
        # Match a bare intent to a single numbered subject. Never collapse
        # distinct case numbers or use a partial title match.
        for n in names:
            if not (m := _PREFIX.match(n)):
                continue
            key = n[m.end() :]
            if key not in wanted or _PREFIX.match(key):
                continue
            codes.setdefault(key, set()).add(m[1])
            group = coded.setdefault(key, [])
            if len(group) < limit and (not group or group[-1] is not edge):
                group.append(edge)
    return {
        t: exact.get(key, coded.get(key, []) if len(codes.get(key, ())) == 1 else [])
        for t, key in keys.items()
    }


def live_related(db, topic, limit=3):
    return live_topics(db, [topic], limit).get(topic, [])


def enrich(db, edges, ids=None):
    mapping = {(d["source"], d["target"]): d for _, _, d, _ in _semantic_links(db, ids)}
    return [
        mapping.get((e["source"], e["target"]), e) if e["kind"] == "topic" else e for e in edges
    ]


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
        return {"nodes": nodes, "edges": enrich(db, edges)}
