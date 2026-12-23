"""Bounded views distinguishing explicit links and tentative semantic matches."""

import hashlib
import json
import re
import time
from collections import defaultdict, deque
from itertools import islice, zip_longest

from . import memory_lifecycle, memory_links, stream, stream_graph
from .store import Store, clean

_MAX_NODES = 80
_MAX_EDGES = 160
_MAX_HOPS = 4
_MAX_NEIGHBORS = 24
_MAX_MATCHES = 12
# Allow 128 bytes per edge (two IDs of at most 26 ASCII characters) and
# 1 KiB for the envelope, focus and match IDs. Never return partial text.
_NODE_BYTES = 256 * 1024 - _MAX_EDGES * 128 - 1024

# The personal tables are created lazily. Neither a phone-authored task nor a
# matching handoff is a conversation unless conversation_turns says it is.
_NODES = {
    "signal": ("stream_edges", stream_graph.NODES),
    "case": (
        "case_nodes",
        """SELECT id,text,at,observed_at,observed_at AS stamp,event
        FROM case_nodes WHERE visible=1""",
    ),
    "goal": (
        "personal_goals",
        """
        SELECT id,title AS text,created_at AS stamp FROM personal_goals WHERE archived=0
    """,
    ),
    "memory": (
        "personal_memories",
        """
        SELECT id,body AS text,created_at AS stamp FROM personal_memories
    """,
    ),
    "todo": (
        "personal_todos",
        """
        SELECT id,title AS text,created_at AS stamp,done,due_at,active_at AS version
        FROM personal_todos WHERE title IS NOT NULL
    """,
    ),
    "turn": (
        "conversation_turns",
        """
        SELECT c.task_id AS id,c.text,t.updated_at AS stamp,c.thread_id,
               COALESCE(t.owner,t.to_agent) AS agent,t.revision AS version,
               CASE WHEN t.status='open' AND d.task_id IS NULL THEN 'expired'
                    ELSE t.status END AS status,t.summary AS answer
        FROM conversation_turns c JOIN tasks t ON c.task_id=t.id
        LEFT JOIN dispatches d ON d.task_id=t.id AND d.revision=t.revision AND d.expires>:now
        WHERE t.created_by='phone'
    """,
    ),
    "thread": (
        "conversation_turns",
        """
        SELECT t.id,t.title AS text,t.updated_at AS stamp
        FROM conversation_turns c JOIN tasks t ON c.task_id=t.id
        WHERE c.thread_id=c.task_id AND t.created_by='phone'
    """,
    ),
}

# Each statement exposes only the two actual endpoint IDs. A removed to-do
# also breaks its run links. Archiving leaves ordinary reminders intact.
_LINKS = {
    "topic": (
        "signal",
        "signal",
        "stream_edges",
        "SELECT source AS a,target AS b FROM stream_edges",
    ),
    "observed": (
        "case",
        "case",
        "case_edges",
        """SELECT e.source AS a,e.target AS b FROM case_edges e
        JOIN case_nodes a ON e.source=a.id JOIN case_nodes b ON e.target=b.id
        WHERE a.visible=1 AND b.visible=1 AND a.scope=b.scope""",
    ),
    "step": (
        "goal",
        "todo",
        "personal_goal_steps",
        """
        SELECT s.goal_id AS a,s.item_id AS b,s.position
        FROM personal_goal_steps s JOIN personal_goals g ON g.id=s.goal_id
        JOIN personal_todos p ON p.id=s.item_id WHERE g.archived=0 AND p.title IS NOT NULL
    """,
    ),
    "run": (
        "todo",
        "turn",
        "personal_step_runs",
        """
        SELECT r.item_id AS a,r.task_id AS b FROM personal_step_runs r
        JOIN personal_goal_steps s ON s.item_id=r.item_id
        JOIN personal_goals g ON g.id=s.goal_id JOIN personal_todos p ON p.id=s.item_id
        WHERE g.archived=0 AND p.title IS NOT NULL
    """,
    ),
    "turn": (
        "thread",
        "turn",
        "conversation_turns",
        """
        SELECT thread_id AS a,task_id AS b FROM conversation_turns
    """,
    ),
    "source": (
        "turn",
        "memory",
        "personal_memory_sources",
        """
        SELECT s.source_task_id AS a,s.memory_id AS b FROM personal_memory_sources s
        JOIN tasks t ON t.id=s.source_task_id WHERE t.status='done' AND t.summary IS NOT NULL
    """,
    ),
    "used": (
        "memory",
        "turn",
        "personal_memory_uses",
        """
        SELECT memory_id AS a,task_id AS b FROM personal_memory_uses
    """,
    ),
}


def _key(value):
    if isinstance(value, str) and len(value) <= 26:
        match = re.fullmatch(
            r"(goal|todo|thread|turn|memory|case|signal):([1-9][0-9]{0,18})", value
        )
        if match and int(match[2]) < 2**63:
            return match[1], int(match[2])
    raise ValueError("Invalid graph ID")


def _check_phone(store):
    if store.agent != "phone":
        raise ValueError("Personal graph requires the phone agent")


def _trim_edges(nodes, edges):
    """Retain all direct focus links and a breadth-first tree per component."""
    neighbors = defaultdict(list)
    for index, edge in enumerate(edges):
        a, b = edge["source"], edge["target"]
        neighbors[a].append((b, index))
        neighbors[b].append((a, index))

    # The first node is the focus. The forest needs at most 79 edges. Only
    # "used" and "source" can link the same node pair in both directions,
    # leaving room for one extra edge per immediate neighbor within 160.
    keep = {index for _, index in neighbors[nodes[0]["id"]]}
    seen = set()
    for node in nodes:
        root = node["id"]
        if root in seen:
            continue
        seen.add(root)
        queue = deque([root])
        while queue:
            for other, index in neighbors[queue.popleft()]:
                if other not in seen:
                    seen.add(other)
                    keep.add(index)
                    queue.append(other)
    # Fill remaining slots in the original order, preserving goal step positions.
    for index in range(len(edges)):
        if len(keep) >= _MAX_EDGES:
            break
        keep.add(index)
    return [edge for index, edge in enumerate(edges) if index in keep]


class _Projection:
    def __init__(self, db, *, selected=None, eligible=False, local=False):
        self.db = db
        self.now = time.time()
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        # Enforce stream permission in this same snapshot, including direct
        # record IDs, focus, search and draft revalidation after revocation.
        if not eligible or (not local and stream._settings(db).get("mobile") != "on"):
            tables.discard("stream_edges")
        self.sources = {k: sql for k, (table, sql) in _NODES.items() if table in tables}
        self.links = {
            k: (src, dst, sql)
            for k, (src, dst, table, sql) in _LINKS.items()
            if table in tables and src in self.sources and dst in self.sources
        }
        # A graph snapshot and its draft preview must see the same eligibility
        # rules as recall, even on a v1 journal without revision tables.
        ids = None if selected is None else [i for kind, i in selected if kind == "memory"]
        active = memory_lifecycle.active(db, ids) if "memory" in self.sources else []
        self.memories = {m["id"]: m["revision"] for m in active}
        self.memory_kinds = {m["id"]: m["kind"] for m in active}
        self.linked = "personal_memory_links" in tables
        self.stale = memory_lifecycle.stale_turns(db)
        if "used" in self.links and "personal_memory_versions" in tables:
            # Uses recorded before the upgrade refer only to revision 1.
            revision = "1"
            if "personal_memory_seen" in tables:
                revision = (
                    "COALESCE((SELECT s.revision FROM personal_memory_seen s "
                    "WHERE s.memory_id=u.memory_id AND s.task_id=u.task_id),1)"
                )
            self.links["used"] = (
                "memory",
                "turn",
                (
                    "SELECT u.memory_id AS a,u.task_id AS b FROM personal_memory_uses u "
                    "WHERE COALESCE((SELECT MAX(v.revision) FROM personal_memory_versions v "
                    f"WHERE v.memory_id=u.memory_id),1)={revision}"
                ),
            )
        self.nodes = {}
        self.remaining = _NODE_BYTES
        self.limited = False

    def add(self, key, *, required=False):
        if key in self.nodes:
            return False
        if len(self.nodes) >= _MAX_NODES:
            self.limited = True
            return False
        kind, ident = key
        sql = self.sources.get(kind)
        row = (
            sql
            and self.db.execute(
                f"SELECT * FROM ({sql}) WHERE id=:id", {"id": ident, "now": self.now}
            ).fetchone()
        )
        if not row or (kind == "memory" and ident not in self.memories):
            if required:
                raise ValueError("Graph record unavailable")
            return False
        fields = dict(row)
        if kind == "memory":
            fields.update(
                memory_revision=self.memories[ident], memory_kind=self.memory_kinds[ident]
            )
        if kind == "turn" and ident in self.stale:
            fields["stale"] = True
        # Bind the original data and status, including task revisions, without
        # exposing a dispatch token, request hash, or any unrelated metadata.
        revision = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:24]
        fields.pop("stamp")
        fields.pop("version", None)
        if kind == "todo":
            fields["done"] = bool(fields["done"])
        fields.update(id=f"{kind}:{ident}", kind=kind, revision=revision)
        size = len(json.dumps(fields, ensure_ascii=False).encode()) + 2
        if size > self.remaining:
            if required:
                raise ValueError("Graph record too large")
            self.limited = True
            return False
        self.remaining -= size
        self.nodes[key] = fields
        return True

    def search(self, query):
        if not self.sources:
            return []
        parts = []
        for kind, sql in self.sources.items():
            term = "instr(lower(text),lower(:q))"
            if kind == "turn":
                term += " OR instr(lower(answer),lower(:q))"
            parts.append(f"SELECT '{kind}' AS kind,id,stamp FROM ({sql}) WHERE {term}")
        sql = " UNION ALL ".join(parts)
        rows = self.db.execute(
            f"SELECT kind,id FROM ({sql}) ORDER BY julianday(stamp) DESC,id DESC,kind",
            {"q": query, "now": self.now},
        )
        hits = []
        for kind, ident in rows:
            if kind == "memory" and ident not in self.memories:
                continue
            if len(hits) == _MAX_MATCHES:
                self.limited = True
                break
            hits.append((kind, ident))
        return hits

    def eligible(self, target, rows):
        # Apply the neighborhood cap after filtering inactive attachments.
        for (ident,) in rows:
            if target != "memory" or ident in self.memories:
                yield target, ident

    def recent(self):
        # Give linked goals and memories a place even after a burst of new,
        # disconnected chats. Then interleave recent records of each kind.
        roots = []
        for kind in ("step", "source", "used", "run", "observed", "topic"):
            if kind in self.links:
                src, dst, sql = self.links[kind]
                column = "b" if kind in ("source", "observed", "topic") else "a"
                target = dst if column == "b" else src
                rows = self.db.execute(
                    f"SELECT DISTINCT {column} FROM ({sql}) ORDER BY {column} DESC"
                )
                roots.extend(islice(self.eligible(target, rows), 2))
        if self.linked:
            # Display linked memories even if newer, unconnected notes fill
            # the recent list. Ignore links pinned to inactive versions.
            for a, b, va, vb in self.db.execute(
                "SELECT source,target,source_revision,target_revision FROM personal_memory_links "
                "ORDER BY rowid DESC"
            ):
                if self.memories.get(a) == va and self.memories.get(b) == vb:
                    roots.extend([("memory", a), ("memory", b)])
                    break
        buckets = []
        for kind, sql in self.sources.items():
            if kind == "memory":
                keys = sorted(self.memories, reverse=True)[: _MAX_NODES + 1]
                buckets.append([("memory", i) for i in keys])
                continue
            # Resume old threads that are active again. Fetch their turns via
            # the same bounded neighborhood used when focusing a thread.
            field = "thread_id" if kind == "turn" else "id"
            target = "thread" if kind == "turn" else kind
            rows = self.db.execute(
                f"SELECT {field} FROM ({sql}) ORDER BY id DESC LIMIT :n",
                {"now": self.now, "n": _MAX_NODES + 1},
            )
            buckets.append([(target, row[0]) for row in rows])
        roots.extend(key for group in zip_longest(*buckets) for key in group if key)
        return list(dict.fromkeys(roots))

    def neighbors(self, key):
        node, ident = key
        if node == "memory" and self.linked:
            direct = memory_links.edges_for(self.db, [ident], self.memories)
            for offset, (a, b, _) in enumerate(direct):
                if offset == _MAX_NEIGHBORS:
                    self.limited = True
                    break
                yield "memory", b if a == ident else a
        for kind, (src, dst, sql) in self.links.items():
            if node not in (src, dst):
                continue
            if src == dst:
                sql = f"SELECT a,b FROM ({sql}) UNION ALL SELECT b,a FROM ({sql})"
            if node == src:
                here, other, target = "a", "b", dst
            else:
                here, other, target = "b", "a", src
            order = "position" if kind == "step" else f"{other} DESC"
            rows = self.db.execute(
                f"SELECT {other} FROM ({sql}) WHERE {here}=? ORDER BY {order}",
                (ident,),
            )
            for offset, neighbor in enumerate(self.eligible(target, rows)):
                if offset == _MAX_NEIGHBORS:
                    self.limited = True
                    break
                yield neighbor

    def expand(self, roots, center=None):
        queue = deque()
        for key in roots:
            if self.add(key, required=key == center):
                queue.append((key, 0))
        while queue:
            key, depth = queue.popleft()
            for neighbor in self.neighbors(key):
                if neighbor in self.nodes:
                    continue
                if depth >= _MAX_HOPS:
                    self.limited = True
                elif self.add(neighbor):
                    queue.append((neighbor, depth + 1))

    def result(self):
        # Resolve all direct edges *between* selected records, even for an old
        # turn outside its thread's most recent neighbors. Both endpoint sets
        # are bounded by _MAX_NODES, so this never scans an unbounded result.
        edges = []
        for kind, (src, dst, sql) in self.links.items():
            left = [i for k, i in self.nodes if k == src]
            right = [i for k, i in self.nodes if k == dst]
            if not left or not right:
                continue
            a, b = ",".join("?" * len(left)), ",".join("?" * len(right))
            order = "a,position" if kind == "step" else "a,b"
            rows = self.db.execute(
                f"SELECT a,b FROM ({sql}) WHERE a IN ({a}) AND b IN ({b}) ORDER BY {order}",
                [*left, *right],
            )
            for source, target in rows:
                edges.append(
                    {"source": f"{src}:{source}", "target": f"{dst}:{target}", "kind": kind}
                )
        if self.linked:
            ids = [i for k, i in self.nodes if k == "memory"]
            for a, b, kind in memory_links.edges_for(self.db, ids, self.memories, induced=True):
                edges.append({"source": f"memory:{a}", "target": f"memory:{b}", "kind": kind})
        nodes = list(self.nodes.values())
        if len(edges) > _MAX_EDGES:
            self.limited = True
            edges = _trim_edges(nodes, edges)
        if "topic" in self.links:
            ids = [i for k, i in self.nodes if k == "signal"]
            edges = stream_graph.enrich(self.db, edges, ids)
            # Semantic quotes are optional in a large projection. Keep the
            # original payload bound and never mislabel a hypothesis as fact.
            for index, e in enumerate(edges):
                if e["kind"] != "semantic":
                    continue
                extra = max(0, len(json.dumps(e, ensure_ascii=False).encode()) + 2 - 128)
                if self.remaining >= extra:
                    self.remaining -= extra
                else:
                    self.limited = True
                    edges[index] = {key: e[key] for key in ("source", "target", "kind")}
        return {"nodes": nodes, "edges": edges}


def graph(store: Store, *, query: str, focus: str, local=False) -> dict:
    """Return a literal search, a focused neighborhood or a mixed recent view."""
    _check_phone(store)
    if query != "":
        query = clean(query, "query", 200)
    center = _key(focus) if focus != "" else None
    with store._transaction() as db:
        view = _Projection(db, eligible=stream.eligible(store), local=local)
        hits = view.search(query) if query else []
        if query or center:
            # Seed all matches before traversing a high-degree conversation.
            view.expand([center, *hits] if center else hits, center)
        else:
            roots = view.recent()
            for start in range(0, len(roots), 16):
                view.expand(roots[start : start + 16])
        result = view.result()
        return {
            **result,
            "focus": next(iter(view.nodes.values()))["id"] if view.nodes else "",
            "matches": [view.nodes[key]["id"] for key in hits if key in view.nodes],
            "limited": view.limited,
        }


def graph_sources(store: Store, *, ids: list[str], local=False) -> dict:
    """Revalidate a selection without exposing its unselected neighbors."""
    _check_phone(store)
    if not isinstance(ids, list) or not 1 <= len(ids) <= 6:
        raise ValueError("Select between 1 and 6 graph records")
    keys = [_key(value) for value in ids]
    if len(set(keys)) != len(keys):
        raise ValueError("Select distinct graph records")
    with store._transaction() as db:
        view = _Projection(db, selected=keys, eligible=stream.eligible(store), local=local)
        for key in keys:
            view.add(key, required=True)
            if view.nodes[key].get("stale"):
                raise ValueError("This answer references outdated memory. Reload the graph.")
        return view.result()
