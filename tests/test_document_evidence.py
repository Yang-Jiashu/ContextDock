"""Synthetic OpenCoconut stores and in-process doubles for optional local adapters."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from contextdock import document_evidence as documents

PROJECT = "a" * 32
OTHER = "b" * 32
PDF = {"kind": "pdf", "edition": "f" * 64, "page": 3, "box": [0, 0.2, 0.4, 0.8]}
HTML = {
    "kind": "html",
    "edition": "e" * 64,
    "fragment": "internal",
    "index": 0,
    "file": "paper.html",
}
SOURCE = {
    "kind": "source",
    "file": "chapters/main.tex",
    "from": {"line": 6, "ch": 1},
    "to": {"line": 6, "ch": 15},
}


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)


def record(n=1, project=PROJECT, **overrides):
    key = f"{n:032x}"
    data = {
        "schema": "opencoconut.evidence.v1",
        "id": key,
        "document_id": f"opencoconut:{project}",
        "ref": f"oc:{project}:{key}",
        "quote": "Ana and Bo",
        "note": "Reader note",
        "anchors": [PDF, SOURCE, HTML],
    }
    return {**data, **overrides}


def save(*rows, state=None, project=PROJECT):
    folder = (state or documents._state_dir().with_name("OpenCoconut")) / "document-memory"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{project}.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE evidence(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.executemany(
            "INSERT INTO evidence VALUES (?,?)",
            [(r["id"], json.dumps(r, ensure_ascii=False)) for r in rows],
        )
    return path


def call(*rows, action="preview", **options):
    return documents.run({"action": action, "items": [r["ref"] for r in rows], **options})


def test_preview_provenance_order_and_no_writes(monkeypatch):
    a, b, c = record(), record(2, OTHER), record(3, quote="", anchors=[PDF])
    path = save(a, c, record(4, anchors=[]))
    save(b, project=OTHER)
    before = path.read_bytes(), path.stat().st_mtime_ns
    connect = Mock(wraps=sqlite3.connect)
    with monkeypatch.context() as checks:
        checks.setattr(sqlite3, "connect", connect)
        checks.setattr(Path, "iterdir", lambda p: pytest.fail("No directory scan"))
        checks.setattr(Path, "open", lambda *args: pytest.fail("No manuscript access"))
        items = call(a, b, c)["items"]
    assert [row["ref"] for row in items] == [a["ref"], b["ref"], c["ref"]]
    assert items[0] == {
        "ref": a["ref"],
        "quote": "Ana and Bo",
        "note": "Reader note",
        "locations": ["PDF · 3", "LaTeX · 7", "HTML · 1"],
    }
    assert items[-1]["quote"] == "" and items[-1]["note"] == "Reader note"
    assert connect.call_count == 2
    for args, kwargs in connect.call_args_list:
        assert kwargs["uri"] and "mode=ro" in args[0] and "immutable=1" in args[0]
    assert before == (path.read_bytes(), path.stat().st_mtime_ns)


@pytest.mark.parametrize(
    ("platform", "parent"),
    [
        ("darwin", "Library/Application Support"),
        ("win32", "AppData/Local"),
        ("linux", ".local/state"),
    ],
)
def test_legacy_install_is_used_only_until_current_install_exists(
    tmp_path, monkeypatch, platform, parent
):
    row = record()
    save(row, state=tmp_path / parent / "OpenOverleaf")
    monkeypatch.setattr(documents, "sys", SimpleNamespace(platform=platform))
    assert call(row)["items"][0]["ref"] == row["ref"]
    (tmp_path / parent / "OpenCoconut").mkdir()
    with pytest.raises(ValueError):
        call(row)
    assert not (tmp_path / parent / "OpenCoconut/document-memory").exists()


def test_no_unbound_or_duplicate_ids_and_no_arbitrary_path(monkeypatch):
    monkeypatch.setattr(
        sqlite3, "connect", lambda *args, **kw: pytest.fail("Invalid request opened a DB")
    )
    row = record()
    ref = row["ref"]
    for refs in (
        [],
        [ref] * 2,
        [ref.upper()],
        [ref + "\n"],
        ["../file"],
        [None],
        ref,
        [record(i)["ref"] for i in range(11)],
    ):
        with pytest.raises(ValueError):
            documents.run({"items": refs, "action": "preview"})
    for opts in (
        {"action": "publish"},
        {"action": "docthinker", "query": "  "},
        {"path": "/tmp/library"},
        {"action": "docthinker", "query": "a" * 401},
    ):
        with pytest.raises(ValueError):
            call(row, **opts)


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "v2"},
        {"document_id": "opencoconut:" + OTHER},
        {"ref": record(3)["ref"]},
        {"quote": "q" * 2001},
        {"note": "n" * 401},
        {"quote": ""},
        {"anchors": [PDF, PDF]},
        {"anchors": [dict(SOURCE, file="../paper.tex")]},
        {"anchors": [dict(HTML, index=True)]},
        {"anchors": [dict(PDF, box=[0.5, 0, 0.4, 1])]},
        {"anchors": [dict(PDF, edition="invalid")]},
    ],
)
def test_broken_row_fails_closed_before_agent_is_called(change, monkeypatch):
    bad = record(2, **change)
    save(record(), bad)
    monkeypatch.setattr(documents, "_workplace", lambda items: pytest.fail("Invalid input"))
    with pytest.raises(ValueError):
        call(record(), record(2), action="workplace")


def test_missing_or_busy_database_and_redirects_are_not_read(tmp_path):
    with pytest.raises(ValueError):
        call(record())
    assert not list(tmp_path.iterdir())
    path = save(record())
    journal = Path(str(path) + "-journal")
    journal.touch()
    with pytest.raises(ValueError):
        call(record())
    journal.unlink()
    outside = path.rename(tmp_path / "other.sqlite")
    try:
        path.symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks unavailable")
    with pytest.raises(ValueError):
        call(record())


def test_missing_packages_do_not_block_local_preview(monkeypatch):
    save(record())
    monkeypatch.setitem(sys.modules, "docthinker.knowledge_base", None)
    monkeypatch.setitem(sys.modules, "workplace_thinker", None)
    assert call(record())["items"][0]["quote"] == "Ana and Bo"
    for agent in ("docthinker", "workplace"):
        with pytest.raises(ValueError, match="Install"):
            call(record(), action=agent, query="Ana")


def test_docthinker_only_selected_rows_are_visible(monkeypatch):
    a, b = record(), record(2, note="other")
    save(a, b, record(3, quote="Hidden match"))

    class Library:
        def __init__(self, name, kb_type):
            self.name, self.entries = name, []

        def add_entry(self, entry):
            self.entries.append(entry)

        def query(self, query):
            return [e for e in self.entries if query in e.metadata["note"]]

    async def recall(*, session_id, query):
        config = factory.call_args.kwargs
        assert not config["policy"].allow_memory_writes
        backend = config["backends"].long_horizon
        assert [entry.id for entry in backend.kb.entries] == [a["ref"], b["ref"]]
        opts = {"scopes": ["session"], "top_k": 2, "min_confidence": 0.35}
        assert backend.retrieve("other", query, **opts) == []
        matches = backend.retrieve(session_id, query, **opts)
        assert backend.build_instruction(matches, limit=2) == ""
        return SimpleNamespace(long_horizon_matches=matches)

    factory = Mock(return_value=SimpleNamespace(recall=recall))
    monkeypatch.setitem(
        sys.modules,
        "docthinker.knowledge_base",
        SimpleNamespace(
            KnowledgeBase=Library,
            KnowledgeEntry=lambda **kw: SimpleNamespace(confidence_score=1, **kw),
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "docthinker.memory_core",
        SimpleNamespace(
            AgentMemoryCore=factory,
            AgentMemoryBackends=SimpleNamespace,
            MemoryPolicy=SimpleNamespace,
        ),
    )
    assert call(a, b, action="docthinker", query="Reader")["matches"] == [a["ref"]]
    assert call(a, b, action="docthinker", query="absent")["matches"] == []


def test_workplace_only_observed_text_and_grounded_results(monkeypatch):
    row = record()
    save(row, record(2, quote="", anchors=[PDF]))
    event = {"id": "event", "source_ref": row["ref"], "text": row["quote"], "secret": "private"}
    people = [{"id": name, "label": name, "evidence_ids": ["event"]} for name in ("Ana", "Bo")]
    edge = {
        "source": "Ana",
        "target": "Bo",
        "label": "Together",
        "type": "mentions",
        "evidence_ids": ["event"],
    }
    data = {
        "evidence": [event],
        "people": people + [{"evidence_ids": ["unrelated"]}],
        "relationships": [edge, dict(edge, source="missing")],
    }
    analyze = AsyncMock(return_value=data)
    factory = Mock(return_value=SimpleNamespace(analyze_structured=analyze))
    monkeypatch.setitem(
        sys.modules, "workplace_thinker", SimpleNamespace(WorkplaceInsightHarness=factory)
    )
    result = call(row, action="workplace")
    factory.assert_called_once_with(enable_memory=False)
    analyze.assert_awaited_once_with(
        uploaded_texts=[{"source": row["ref"], "text": row["quote"]}],
        use_llm=False,
        use_memory=False,
        save_to_memory=False,
    )
    assert result["evidence"] == {"event": {"source_ref": row["ref"], "text": row["quote"]}}
    assert result["people"] == people and result["relationships"] == [edge]
    with pytest.raises(ValueError):
        call(record(2), action="workplace")
    analyze.assert_awaited_once()
    for change in ({"text": "private"}, {"source_ref": record(2)["ref"]}):
        data["evidence"] = [dict(event, **change)]
        with pytest.raises(ValueError) as exc:
            call(row, action="workplace")
        assert "private" not in str(exc.value)
