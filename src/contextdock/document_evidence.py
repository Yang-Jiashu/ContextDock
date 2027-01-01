"""Resolve explicitly selected local citations for Dori, without indexing the library."""

import asyncio
import json
import os
import re
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path

_REF = re.compile(r"oc:([0-9a-f]{32}):([0-9a-f]{32})")
_INVALID = "Invalid or mismatched OpenCoconut evidence."
_MISSING = "Check the reference in OpenCoconut and try again on this device."


def _require(condition):
    if not condition:
        raise ValueError(_INVALID)


def _text(value, limit):
    _require(isinstance(value, str) and len(value) <= limit)
    _require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", value))
    return value


def _index(value):
    _require(type(value) is int and 0 <= value <= 16_777_216)
    return value


def _location(anchor):
    """Check v1 coordinates. Never return file names, fragments or digests."""
    _require(isinstance(anchor, dict))
    kind = anchor.get("kind")
    if kind == "source" or (kind == "html" and "file" in anchor):
        name = _text(anchor.get("file"), 1024)
        _require(not re.search(r"[:\\\r\n\t]", name))
        _require(all(p and not p.startswith(".") for p in name.split("/")))
        _require(kind == "source" or name.lower().endswith(".html"))
    if kind == "source":
        points = []
        for key in ("from", "to"):
            point = anchor.get(key)
            _require(isinstance(point, dict))
            points.append((_index(point.get("line")), _index(point.get("ch"))))
        _require(points[0] < points[1])
        return f"LaTeX · {points[0][0] + 1}"
    _require(re.fullmatch("[0-9a-f]{64}", _text(anchor.get("edition"), 64)))
    if kind == "html":
        _text(anchor.get("fragment", ""), 160)
        return f"HTML · {_index(anchor.get('index')) + 1}"
    _require(kind == "pdf" and _index(anchor.get("page")) > 0)
    box = anchor.get("box")
    _require(isinstance(box, list) and len(box) == 4)
    _require(all(type(n) in (int, float) and 0 <= n <= 1 for n in box))
    _require(box[0] < box[2] and box[1] < box[3])
    return f"PDF · {anchor['page']}"


def _project_item(ref, record):
    _, project, key = ref.split(":")
    _require(isinstance(record, dict) and record.get("schema") == "opencoconut.evidence.v1")
    _require(record.get("document_id") == "opencoconut:" + project)
    _require(record.get("id") == key and record.get("ref") == ref)
    quote = _text(record.get("quote"), 2000)
    note = _text(record.get("note", ""), 400)
    anchors = record.get("anchors")
    _require(isinstance(anchors, list) and 1 <= len(anchors) <= 3)
    locations = [_location(a) for a in anchors]
    kinds = {a["kind"] for a in anchors}
    _require(len(kinds) == len(anchors))
    _require(quote.strip() or (kinds == {"pdf"} and note.strip()))
    return {"ref": ref, "quote": quote, "note": note, "locations": locations}


def _state_dir():
    # Match OpenCoconut's existing-installation rule. Never fall back to an old
    # copy of a deleted record if the current state directory already exists.
    base = {"darwin": "Library/Application Support", "win32": "AppData/Local"}
    parent = Path.home() / base.get(sys.platform, ".local/state")
    current = parent / "OpenCoconut"
    return current if current.is_dir() else parent / "OpenOverleaf"


def _signature(path):
    for entry in (path.parent.parent, path.parent, path):
        info = entry.lstat()
        expected = stat.S_ISREG if entry == path else stat.S_ISDIR
        if (
            not expected(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(_MISSING)
    # Immutable reads cannot consult a live journal. Refuse rather than
    # observing an in-progress update or creating WAL sidecars.
    for suffix in ("-journal", "-wal", "-shm"):
        if os.path.lexists(str(path) + suffix):
            raise ValueError("OpenCoconut evidence is being updated. Try again.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(project, refs):
    path = _state_dir() / "document-memory" / (project + ".sqlite")
    found = {}
    try:
        before = _signature(path)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 128 * 1024)
            _require(
                db.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='evidence'"
                ).fetchone()
            )
            for ref in refs:
                key = ref.rsplit(":", 1)[1]
                rows = db.execute("SELECT body FROM evidence WHERE id=? LIMIT 2", (key,)).fetchall()
                if not rows:
                    raise ValueError(_MISSING)
                _require(len(rows) == 1 and isinstance(rows[0][0], str))
                found[ref] = _project_item(ref, json.loads(rows[0][0]))
        if before != _signature(path):
            raise ValueError("OpenCoconut evidence changed. Please retry.")
    except (OSError, sqlite3.Error, RecursionError, json.JSONDecodeError):
        raise ValueError(_MISSING) from None
    return found


class _Selection:
    """An ephemeral DocThinker recall backend restricted to the submitted references."""

    def __init__(self, kb):
        self.kb = kb
        self.hits = None

    def build_recall_plan(self, query, **kwargs):
        return {"layers": ["long_horizon"]}

    def retrieve(self, session_id, query, *, scopes, top_k, min_confidence):
        if session_id != self.kb.name or "session" not in scopes:
            return []
        self.hits = [
            row.id for row in self.kb.query(query) if row.confidence_score >= min_confidence
        ][:top_k]
        return [{"ref": ref} for ref in self.hits]

    def build_instruction(self, matches, *, limit):
        # A paper excerpt must not become a standing instruction.
        return ""

    def reason_over_memory(self, query, matches, *, plan=None):
        return {}


async def _docthinker(items, query):
    from docthinker.knowledge_base import KnowledgeBase, KnowledgeEntry
    from docthinker.memory_core import AgentMemoryBackends, AgentMemoryCore, MemoryPolicy

    kb = KnowledgeBase(name="contextdock-selection", kb_type="document")
    for ref, item in items.items():
        kb.add_entry(
            KnowledgeEntry(
                id=ref,
                content=item["quote"],
                entry_type="excerpt",
                source="OpenCoconut",
                metadata={"note": item["note"]},
            )
        )
    backend = _Selection(kb)
    agent = AgentMemoryCore(
        backends=AgentMemoryBackends(long_horizon=backend),
        policy=MemoryPolicy(
            enabled_layers=("long_horizon",),
            allow_memory_writes=False,
            long_horizon_scopes=("session",),
            long_horizon_top_k=len(items),
        ),
    )
    reply = await agent.recall(session_id=kb.name, query=query)
    hits = [row["ref"] for row in reply.long_horizon_matches]
    # The memory core may catch backend errors and return an empty bundle.
    _require(hits == backend.hits and all(ref in items for ref in hits))
    return {"matches": hits}


async def _workplace(items):
    from workplace_thinker import WorkplaceInsightHarness

    result = await WorkplaceInsightHarness(enable_memory=False).analyze_structured(
        uploaded_texts=[{"source": ref, "text": item["quote"]} for ref, item in items.items()],
        use_llm=False,
        use_memory=False,
        save_to_memory=False,
    )
    evidence = {}
    for event in result["evidence"]:
        ref, ident = event["source_ref"], _text(event["id"], 128)
        text = _text(event["text"], 2000)
        _require(ref in items and text.strip() and text in items[ref]["quote"])
        _require(ident and ident not in evidence)
        evidence[ident] = {"source_ref": ref, "text": text}

    def grounded(rows, fields):
        for row in rows:
            ids = row.get("evidence_ids")
            if isinstance(ids, list) and ids and all(key in evidence for key in ids):
                yield {**{field: _text(row[field], 200) for field in fields}, "evidence_ids": ids}

    people = list(grounded(result["people"], ("id", "label")))
    names = {person["id"] for person in people}
    edges = grounded(result["relationships"], ("source", "target", "type", "label"))
    relationships = [e for e in edges if e["source"] in names and e["target"] in names]
    return {"people": people, "relationships": relationships, "evidence": evidence}


def run(data: dict) -> dict:
    """Read only requested identifiers. No project scan, path input or persistent import."""
    if not isinstance(data, dict) or set(data) - {"items", "action", "query"}:
        raise ValueError("Expected a document evidence request.")
    action, refs = data.get("action"), data.get("items")
    if action not in ("preview", "docthinker", "workplace"):
        raise ValueError("Unknown document evidence action.")
    if (
        not isinstance(refs, list)
        or not 1 <= len(refs) <= 10
        or not all(isinstance(ref, str) and _REF.fullmatch(ref) for ref in refs)
        or len(set(refs)) != len(refs)
    ):
        raise ValueError("Supply 1–10 distinct OpenCoconut references.")
    query = _text(data.get("query", ""), 400).strip()
    if action == "docthinker" and not query:
        raise ValueError("Enter a DocThinker search term.")
    groups = {}
    for ref in refs:
        groups.setdefault(ref.split(":")[1], []).append(ref)
    found = {
        ref: item for project, keys in groups.items() for ref, item in _read(project, keys).items()
    }
    items = {ref: found[ref] for ref in refs}
    output = {"items": list(items.values())}
    if action == "preview":
        return output
    if action == "workplace" and any(not item["quote"].strip() for item in items.values()):
        raise ValueError("WorkplaceThinker requires a quoted passage for each reference.")
    name = "DocThinker" if action == "docthinker" else "WorkplaceThinker"
    try:
        task = _docthinker(items, query) if action == "docthinker" else _workplace(items)
        output.update(asyncio.run(task))
    except ImportError:
        raise ValueError(
            f"Install {name} and its dependencies in ContextDock's Python environment."
        ) from None
    except Exception:  # noqa: BLE001 - external package errors can include private text and paths
        raise ValueError(
            f"{name} could not analyze these excerpts. Check the local package."
        ) from None
    return output
