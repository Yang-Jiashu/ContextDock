"""Local, review-first case coordinator. No action is performed by check/watch."""

import hashlib
import json
import os
import secrets
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import (
    assistant,
    case_advice,
    case_agenda,
    case_budget,
    case_delivery,
    case_graph,
    case_inbox,
    project_memory,
    reminders,
    stream,
)
from .store import Store, clean, name

_SCHEMA = "CREATE TABLE IF NOT EXISTS case_state (scope TEXT, k TEXT, v TEXT NOT NULL, PRIMARY KEY(scope,k))"


def _read(path, limit=2_000_000):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular local file: {path.name}")
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"File too large: {path.name}")
    return data


def _replace(path, previous, contents):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(contents.encode())
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if _read(path) != previous:
            raise ValueError("Calendar changed. Review again.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _instant(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Time zone required")
    return result


class Case:
    def __init__(self, args, private, project):
        self.args = args
        self.private = private
        self.project = project
        self.root = args.directory.resolve(strict=True)
        self.config = json.loads(_read(self.root / "config.json", 65536))
        self.scope = stream._hash([project.workspace_id, name(self.config["id"])])
        self.transport = self.config["transport"]
        if args.at and (
            self.transport["mode"] != "loopback"
            or self.transport["host"] not in ("127.0.0.1", "::1")
        ):
            raise ValueError("Replay is restricted to local test delivery")
        self.now = _instant(args.at) if args.at else datetime.now(UTC)
        if self.config.get("personal_alerts") not in (None, True, False):
            raise ValueError("Choose true or false for personal_alerts")

        if type(self.config.get("personal_graph", False)) is not bool:
            raise ValueError("Choose true or false for personal_graph")
        self.binding = stream._hash([str(self.root), self.config, bool(args.at)])
        with stream.transaction(private, write=True) as db:
            db.execute(_SCHEMA)
            case_graph.initialize(db)
            db.execute(
                "INSERT OR IGNORE INTO case_state VALUES(?,?,?)",
                (self.scope, "binding", json.dumps(self.binding)),
            )
        if self.get("binding") != self.binding:
            raise ValueError(
                "Case configuration changed. Use the original settings or a new case ID."
            )

    def get(self, key):
        with stream.transaction(self.private) as db:
            row = db.execute(
                "SELECT v FROM case_state WHERE scope=? AND k=?", (self.scope, key)
            ).fetchone()
            return json.loads(row[0]) if row else None

    def put(self, key, value, *, once=False):
        with stream.transaction(self.private, write=True) as db:
            verb = "IGNORE" if once else "REPLACE"
            return (
                db.execute(
                    f"INSERT OR {verb} INTO case_state VALUES(?,?,?)",
                    (self.scope, key, json.dumps(value, ensure_ascii=False)),
                ).rowcount
                == 1
            )

    def review(self, key, payload, digest=None):
        record = stream._hash([self.binding, payload])
        if digest is None:
            token = secrets.token_hex(32)
            self.put(key, [record, token, time.time()])
            return {"status": "preview", "digest": token, **payload}
        previous = self.get(key)
        if (
            not previous
            or previous[0] != record
            or previous[1] != digest
            or not 0 <= time.time() - previous[2] < 600
        ):
            raise ValueError("Approval expired or evidence changed. Review again.")

    def propose(self):
        if self.get("approved"):
            raise ValueError("Budget already approved")
        budget, trace = case_advice.propose(self.config, self.args.model, self.args.port)
        # Keep free-form instructions and the model trace out of the shared journal.
        body = clean(json.dumps(budget, ensure_ascii=False, separators=(",", ":")), "budget", 1000)
        self.put("draft", body)
        preview = self.review("plan", {"body": body, "project": str(self.project.root)})
        return {**preview, "budget": budget, "inference": trace}

    def apply(self):
        body = self.get("draft")
        self.review("plan", {"body": body, "project": str(self.project.root)}, self.args.confirm)
        key = "case-" + self.scope
        record = project_memory.publish(self.project, body, kind="decision", request_id=key)[
            "memory"
        ]
        task = self.project.handoff(
            f"核对报价，以项目决策 #{record['id']} 为准。", to_agent="auditor", request_id=key
        )["note"]
        approved = {
            "memory_id": record["id"],
            "handoff_id": task["id"],
            "fingerprint": stream._hash(body),
        }
        self.put("approved", approved, once=True)
        case_graph.published(self, approved)
        return {
            "status": "published",
            "writer": self.project.agent,
            "to": task["to_agent"],
            **approved,
        }

    def budget(self):
        approved = self.get("approved")
        if not approved:
            return None
        task = self.project.get("note", approved["handoff_id"])["note"]
        doc = project_memory.get(self.project, approved["memory_id"])["memory"]
        if (
            task["kind"] != "handoff"
            or task["to_agent"] != self.project.agent
            or task["body"] != f"核对报价，以项目决策 #{doc['id']} 为准。"
            or doc["status"] != "active"
            or doc["revision"] != 1
            or stream._hash(doc["body"]) != approved["fingerprint"]
        ):
            raise ValueError(
                "Project decision or handoff changed. Verify the new terms before continuing."
            )
        return json.loads(doc["body"])

    def action(self, operation):
        return f"{self.scope}:{operation}"

    def receipt(self, operation):
        return case_delivery.status(self.private, self.action(operation))

    def quote(self, budget):
        result = self._quote(budget)
        self.source_node = case_graph.quote(self, result)
        return result

    def _quote(self, budget):
        if not budget:
            return {"status": "unapproved"}
        accepted = self.receipt("client")
        if accepted and accepted["status"] == "smtp_accepted":
            return {"status": "submitted", "receipt": accepted}
        directory = self.root / "inbox"
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("Connect a local inbox directory before checking quotes")
        # An upstream export writes each complete message as an increasing local
        # sequence. Do not rely on sender-controlled Date headers to order corrections.
        messages = []
        for entry in directory.glob("*.eml"):
            if not entry.stem.isascii() or not entry.stem.isdecimal() or len(entry.stem) > 18:
                raise ValueError("Use numeric receipt sequence numbers for EML files")
            messages.append((int(entry.stem), entry))
        if len({n for n, _ in messages}) != len(messages):
            raise ValueError("Duplicate receipt sequence number")
        old = self.get("latest")
        if not messages and old is None:
            state = "overdue" if self.now >= _instant(self.config["due"]) else "waiting"
            return {"status": state}
        if not messages or (old and max(messages)[0] < old[0]):
            return {"status": "changed"}
        seq, file = max(messages)
        raw = _read(file, 524288)
        fingerprint = hashlib.sha256(raw).hexdigest()
        # Compare and advance under one lock, including parallel watch/check clients.
        with stream.transaction(self.private, write=True) as db:
            row = db.execute(
                "SELECT v FROM case_state WHERE scope=? AND k='latest'", (self.scope,)
            ).fetchone()
            if row:
                seen, previous = json.loads(row[0])
                if seq < seen or (seq == seen and fingerprint != previous):
                    return {"status": "changed"}
            db.execute(
                "INSERT OR REPLACE INTO case_state VALUES(?, 'latest', ?)",
                (self.scope, json.dumps([seq, fingerprint])),
            )
        try:
            result = case_budget.verify_quote(budget, raw, sender=self.config["supplier"])
        except ValueError as exc:
            return {"status": "blocked", "reason": str(exc), "sha256": fingerprint, "sequence": seq}
        return {"status": "verified", "sequence": seq, **result}

    def agenda(self):
        self.calendar = self.root / "calendar.ics"
        if "agenda" not in self.config:
            return {"status": "quiet"}
        self.ics = _read(self.calendar)
        self.chat_raw = _read(self.root / "chat.jsonl")
        self.records = [json.loads(line) for line in self.chat_raw.splitlines() if line.strip()]
        base = self.config["agenda"].copy()
        base.pop("requested_at", None)
        base.pop("requested_sequence", None)
        if "topic" in base:
            topics = {base["topic"]}
        else:
            topics = {
                row["topic"]
                for row in self.records
                if row.get("topic") and _instant(row["at"]) <= self.now
            }
        if len(topics) > 128:
            raise ValueError("Select the relevant topic in agenda settings")
        candidates = []
        text = self.ics.decode()
        groups = {}
        records = case_agenda._records(self.records, self.now)
        for topic in sorted(topics):
            groups[topic] = case_agenda._missed({**base, "topic": topic}, records, self.now)
            matched = case_agenda.discover(
                {**base, "topic": topic},
                text,
                self.records,
                self.now,
                inferred_topic="topic" not in base,
            )
            if matched:
                candidates.append(matched)
        if len(candidates) != 1:
            case_graph.agenda(self, groups)
            return {"status": "quiet", "reason": "no_unique_match"}
        self.selection = candidates[0]
        state = case_agenda.evaluate(self.selection, text, self.records, self.now)
        self.meeting_hash = stream._hash([state["meeting"], state["event"], self.selection])
        sent = self.get("requested")
        self.reply_fingerprint = None
        timeline = []
        if sent and sent["binding"] == self.meeting_hash:
            if self.config.get("trusted_reply_export") is True:
                # A dedicated channel excludes confirmations typed in a chat.
                self.records = [
                    r for r in self.records if r.get("kind") not in ("confirm", "reject")
                ]
                self.reply_args = (
                    self.root / "replies",
                    self.config["participants"],
                    sent["message_id"],
                    state["meeting"],
                )
                votes, self.reply_fingerprint = case_inbox.read(*self.reply_args, self.now)
                self.records.extend(votes)
            self.selection.update(requested_at=sent["at"], requested_sequence=sent["sequence"])
            state = case_agenda.evaluate(
                self.selection, text, self.records, self.now, timeline=timeline
            )
        else:
            sent = None
        self.source_node = case_graph.agenda(self, groups, state, sent, timeline)
        return state

    def check(self):
        result = {"alerts": [], "at": self.now.isoformat()}

        def notify(key, item, message):
            alert_id = stream._hash([self.scope, key, item])
            if self.put("alert:" + alert_id, True, once=True):
                alert = {"kind": key, "message": message, "at": result["at"]}
                if self.config.get("personal_alerts") is True:
                    # The existing reminder service handles private display and Web Push.
                    # Its wake-up clock is wall time even in an isolated replay.
                    due = reminders._stamp(reminders._now() + timedelta(seconds=5))
                    entry = reminders.add(
                        self.private, title=message[:240], due_at=due, request_id=alert_id
                    )
                    alert["todo_id"] = entry["id"]
                result["alerts"].append(alert)

        if "budget" in self.config:
            budget = self.budget()
            quote = self.quote(budget)
            result.update(quote=quote, agent=self.project.agent, handoff=self.get("approved"))
            status = quote["status"]
            if status == "overdue" and not self.receipt("followup"):
                notify("missing_quote", self.config["due"], "报价到期未收到。要先催一下供应商吗？")
            if status in ("blocked", "changed"):
                notify("quote_mismatch", quote, "报价与确认版本不符，已阻止发送。请复核原件。")
            if status == "verified":
                notify("verified", quote, "报价已逐项核对，可以预览给客户的邮件。")
        agenda = result["agenda"] = self.agenda()
        if agenda.get("notify"):
            notify("conflict", self.meeting_hash, agenda["reason"] + agenda["suggestion"])
        if agenda.get("can_cancel"):
            notify("ready", self.meeting_hash, "成员已全部确认，是否取消本地会议？")
        return result

    def envelope(self, op):
        cfg = self.config
        mail = {"action_id": self.action(op), "sender": cfg["sender"]}
        if op in ("client", "followup"):
            budget = self.budget()
            evidence = self.quote(budget)
            if op == "followup":
                if evidence["status"] != "overdue":
                    raise ValueError("No overdue quote to request")
                mail.update(
                    to=[cfg["supplier"]],
                    subject=case_budget.subject(budget),
                    body=f"您好，麻烦按确认版发送最终报价单，合计 {budget['total']:,} {budget['currency']}。今天要定稿，辛苦了。",
                )
            else:
                if evidence["status"] != "verified":
                    raise ValueError("Current quote not verified. Client submission blocked.")
                mail.update(
                    to=[cfg["client"]],
                    subject=f"[{budget['id']} v{budget['revision']}] 方案与报价",
                    body=f"您好，方案和报价单见附件，合计 {budget['total']:,} {budget['currency']}。",
                    attachments=case_budget.materials(budget),
                )
            mail["evidence"] = stream._hash([self.binding, budget, evidence])
        elif op == "weekly":
            agenda = self.agenda()
            if not agenda.get("can_propose"):
                raise ValueError("No current meeting eligible for a written update")
            people = cfg["participants"]
            if (self.root / "weekly.txt").exists():
                update = clean(
                    _read(self.root / "weekly.txt", 16000).decode(), "weekly update", 4000
                )
            else:
                # Only explicitly nominated progress reports may enter the draft.
                entries = [
                    n
                    for n in self.project.read(limit=50)["notes"]
                    if n["kind"] == "progress" and n["to_agent"] == "weekly"
                ][:8]
                update = clean(
                    "\n".join(f"· {n['body']}" for n in reversed(entries)), "weekly update", 4000
                )
            meeting = agenda["meeting"]
            mail.update(
                to=[people[v] for v in self.selection["roster"]],
                subject=f"{meeting['summary']} · 书面进展确认",
                body=update
                + f"\n\n本次会议能否改为书面同步？请用纯文本单独回复「确认」或「拒绝」。未确认前会议照常。\n{meeting['uid']} / v{meeting['sequence']}",
                evidence=stream._hash(
                    [self.binding, self.meeting_hash, agenda["missed"], agenda["route"]]
                ),
            )
            self.request = {"binding": self.meeting_hash, "sequence": meeting["sequence"]}
        else:
            raise ValueError("Unknown delivery action")
        return mail

    def dispatch(self, op):
        mail = self.envelope(op)
        if self.args.confirm is None:
            return case_delivery.preview(self.private, mail, transport=self.transport)
        receipt = case_delivery.send(
            self.private, mail, transport=self.transport, digest=self.args.confirm
        )
        if op == "weekly":
            sent = self.now.isoformat() if self.args.at else receipt["accepted_at"]
            self.put(
                "requested",
                {**self.request, "at": sent, "message_id": receipt["message_id"]},
                once=True,
            )
        case_graph.delivered(self, op, self.source_node, receipt)
        return receipt

    def cancel(self):
        state = self.agenda()
        if not state.get("can_cancel"):
            raise ValueError("All current participants must consent before local cancellation")
        review = {
            "meeting": state["meeting"],
            "confirmed": state["confirmed"],
            "path": str(self.calendar),
            "effect": "local ICS only",
            "sources": stream._hash([self.ics.hex(), self.chat_raw.hex(), self.reply_fingerprint]),
        }
        preview = self.review("cancel", review, self.args.confirm)
        if preview:
            return preview
        revised = case_agenda.cancel(
            self.selection,
            self.ics.decode(),
            self.records,
            self.now,
            approved_sequence=state["meeting_sequence"],
        )
        if _read(self.root / "chat.jsonl") != self.chat_raw:
            raise ValueError("Replies changed. Review again.")
        if (
            self.reply_fingerprint
            and case_inbox.read(*self.reply_args, self.now)[1] != self.reply_fingerprint
        ):
            raise ValueError("Conference replies changed. Review again.")
        _replace(self.calendar, self.ics, revised)
        self.put(
            "local_change",
            {
                "before": hashlib.sha256(self.ics).hexdigest(),
                "after": hashlib.sha256(revised.encode()).hexdigest(),
            },
        )
        case_graph.cancelled(self, self.source_node, self.get("local_change"))
        updated = self.agenda()
        return {
            "status": updated["status"],
            "meeting": updated["meeting"],
            "effect": "local ICS only",
            "route": state["route"],
        }

    def run(self):
        op = self.args.operation
        if op == "graph":
            return case_graph.snapshot(self, clear=self.args.clear)
        if op == "propose":
            return self.propose()
        if op == "apply":
            return self.apply()
        if op in ("watch", "check"):
            return self.check()
        if op == "suggest":
            return case_advice.suggest(self.agenda(), self.args.model, self.args.port)
        if op == "receipts":
            return {key: self.receipt(key) for key in ("followup", "client", "weekly")}
        if op == "cancel":
            return self.cancel()
        if op == "sync":
            from urllib.parse import urlsplit

            from . import case_sync

            url = urlsplit(os.environ.get("CONTEXTDOCK_CALENDAR_URL", ""))
            if self.args.at and (url.scheme != "http" or url.hostname != "127.0.0.1"):
                raise ValueError("Replay calendar sync requires the local test server")
            result = case_sync.sync(self.private, self.scope, self.root, confirm=self.args.confirm)
            case_graph.synced(self, result)
            return result
        return self.dispatch(op)


def step(args):
    role = "writer" if args.operation in ("propose", "apply") else "auditor"
    with (
        closing(assistant.workspace(None, args.home)) as private,
        closing(Store(args.project, role, home=args.home)) as project,
    ):
        return Case(args, private, project).run()
