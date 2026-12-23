"""Evidence links written as case operations run, never reconstructed on graph reads.

History is descriptive only. It cannot authorize a delivery or a calendar edit.
Only fixed labels, counts, timestamps and scoped fingerprints are retained.
"""

from contextlib import contextmanager

from . import stream

_LIMIT = 512


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS case_nodes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL,
        event TEXT NOT NULL, text TEXT NOT NULL, evidence TEXT NOT NULL,
        at TEXT NOT NULL, observed_at TEXT NOT NULL, visible INTEGER NOT NULL,
        UNIQUE(scope,evidence))""")
    db.execute("""CREATE TABLE IF NOT EXISTS case_edges(
        source INTEGER NOT NULL REFERENCES case_nodes(id) ON DELETE CASCADE,
        target INTEGER NOT NULL REFERENCES case_nodes(id) ON DELETE CASCADE,
        relation TEXT NOT NULL, observed_at TEXT NOT NULL, PRIMARY KEY(source,target))""")
    db.execute("CREATE INDEX IF NOT EXISTS case_by_scope ON case_nodes(scope,id)")
    db.execute("CREATE INDEX IF NOT EXISTS case_by_target ON case_edges(target)")


class _Graph:
    def __init__(self, case, db):
        self.db = db
        self.scope = case.scope
        self.now = case.now.isoformat()
        self.visible = case.config.get("personal_graph") is True

    def node(self, event, label, proof, at=None):
        digest = stream._hash([self.scope, event, proof])
        # Under the write transaction, repeated observations need no INSERT
        # (including no AUTOINCREMENT churn). Preserve the first observation.
        row = self.db.execute(
            "SELECT id FROM case_nodes WHERE scope=? AND evidence=?", (self.scope, digest)
        ).fetchone()
        if row:
            return row[0]
        return self.db.execute(
            """INSERT INTO case_nodes(scope,event,text,evidence,at,observed_at,visible)
            VALUES(?,?,?,?,?,?,?)""",
            (self.scope, event, label, digest, at or self.now, self.now, self.visible),
        ).lastrowid

    def link(self, source, target, relation):
        if source and target and source != target:
            self.db.execute(
                # An owner can clear history while an approved operation is
                # in flight. Never fail an accepted delivery on a stale link.
                """INSERT OR IGNORE INTO case_edges
                SELECT a.id,b.id,?,? FROM case_nodes a JOIN case_nodes b ON a.scope=b.scope
                WHERE a.scope=? AND a.id=? AND b.id=?""",
                (relation, self.now, self.scope, source, target),
            )


@contextmanager
def _record(case):
    with stream.transaction(case.private, write=True) as db:
        yield _Graph(case, db)


def _handoff(g, approved):
    decision = g.node("decision", "预算已批准", [approved["memory_id"], approved["fingerprint"]])
    task = g.node("handoff", "交接给核价助手", approved)
    g.link(decision, task, "delegated")
    return task


def published(case, approved):
    with _record(case) as g:
        _handoff(g, approved)


def quote(case, result):
    approved = case.get("approved")
    if not approved:
        return None
    status = result["status"]
    with _record(case) as g:
        task = _handoff(g, approved)
        audit = g.node("audit", "核价助手读回决策", approved)
        g.link(task, audit, "read_back")
        if status == "overdue":
            node = g.node("overdue", "到期仍未收到报价", case.config["due"], case.config["due"])
            g.link(audit, node, "missing")
            return node
        if status in ("blocked", "changed", "verified"):
            label = {
                "blocked": "核价不符，停止提交",
                "changed": "报价来源变化，待复核",
                "verified": "报价逐项核对通过",
            }[status]
            node = g.node(status, label, [approved, result.get("sha256"), result.get("sequence")])
            g.link(audit, node, "checked_against")
            return node
    return None


def delivered(case, op, source, receipt):
    if receipt["status"] != "smtp_accepted":
        return
    label = {
        "client": "客户定稿交给邮件服务器",
        "followup": "催价交给邮件服务器",
        "weekly": "书面同步请求交给邮件服务器",
    }[op]
    with _record(case) as g:
        node = g.node(op, label, receipt["message_id"])
        g.link(source, node, "approved_send")


def _pairs(g, topic, pairs):
    previous = None
    for row in pairs:
        invitation = g.node(
            "invitation",
            "收到邀请",
            [topic, row["sender"], row["invited_at"], row["invitation"]],
            row["invited_at"],
        )
        decline = g.node("decline", "婉拒邀请", [topic, row], row["at"])
        g.link(previous, invitation, "same_correspondent_and_topic")
        g.link(invitation, decline, "declined")
        previous = decline
    return previous


def agenda(case, groups, state=None, sent=None, timeline=()):
    """Pairs can precede any calendar entry. Join only after a unique match."""
    with _record(case) as g:
        latest = {topic: _pairs(g, topic, pairs) for topic, pairs in groups.items() if pairs}
        if not state or state["event"]["cancelled"] or state["meeting"]["cancelled"]:
            return None
        topic = case.selection["topic"]
        event = g.node("commitment", "个人安排", state["event"], state["event"]["start"])
        g.link(latest.get(topic), event, "matched_topic")
        if state["status"] not in ("conflict", "awaiting", "ready"):
            return None
        meeting = g.node(
            "meeting", "与出发时间冲突的会议", state["meeting"], state["meeting"]["start"]
        )
        late = state["late_minutes"]
        title = f"按原计划会迟到 {late} 分钟" if late else "按原计划将错过开场"
        conflict = g.node("conflict", title, [case.meeting_hash, state["route"], late])
        g.link(event, conflict, "at_risk")
        g.link(meeting, conflict, "delays_departure")
        if not sent:
            return conflict
        previous = g.node("weekly", "书面同步请求交给邮件服务器", sent["message_id"], sent["at"])
        g.link(conflict, previous, "approved_send")
        total = len(case.selection["roster"])
        for at, count, withdrawn, changes in timeline:
            event = "withdrawal" if withdrawn else "ready" if count == total else "awaiting"
            label = "有人撤回，保留会议" if withdrawn else "书面同步确认"
            node = g.node(
                event, f"{label} · {count}/{total}", [sent["message_id"], at, changes, count], at
            )
            g.link(previous, node, "revoked" if withdrawn else "reply")
            previous = node
        return previous


def cancelled(case, source, change):
    with _record(case) as g:
        node = g.node("cancelled", "本人批准，已修改本地日历", change["after"])
        g.link(source, node, "approved_cancel")


def synced(case, result):
    if result["status"] != "synced":
        return
    with _record(case) as g:
        node = g.node("cancelled", "本人批准，已修改本地日历", result["after"])
        sync = g.node("synced", "远端日历回读一致", [result["resource_id"], result["after"]])
        g.link(node, sync, "read_back")


def snapshot(case, *, clear=False):
    with stream.transaction(case.private, write=clear) as db:
        if clear:
            removed = db.execute("DELETE FROM case_nodes WHERE scope=?", (case.scope,)).rowcount
            return {"removed": removed}
        rows = db.execute(
            """SELECT id,event,text,evidence,at,observed_at FROM case_nodes
            WHERE scope=? ORDER BY id DESC LIMIT ?""",
            (case.scope, _LIMIT + 1),
        ).fetchall()
        nodes = [
            {**dict(r), "id": f"case:{r['id']}", "kind": "case"} for r in reversed(rows[:_LIMIT])
        ]
        edges = []
        if nodes:
            first = rows[min(_LIMIT, len(rows)) - 1]["id"]
            for row in db.execute(
                """SELECT e.* FROM case_edges e JOIN case_nodes a ON a.id=e.source
                JOIN case_nodes b ON b.id=e.target WHERE a.scope=? AND b.scope=?
                AND e.source>=? AND e.target>=? ORDER BY e.rowid""",
                (case.scope, case.scope, first, first),
            ):
                edges.append(
                    {
                        **dict(row),
                        "source": f"case:{row['source']}",
                        "target": f"case:{row['target']}",
                        "kind": "observed",
                    }
                )
        return {"nodes": nodes, "edges": edges, "limited": len(rows) > _LIMIT}
