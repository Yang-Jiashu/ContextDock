"""Private DocThinker integration. Optional interoperability tests use a real installation."""

import gc
import json
import sqlite3
import time
from contextlib import closing

import pytest

from contextdock import assistant, backup, cli, memory_lifecycle, personal, vault

SESSION = "#00001"


def row(body="Prefer primary sources", **extra):
    return {
        "session_id": SESSION,
        "id": "a",
        "kind": "preference",
        "status": "active",
        "confirmed_by_user": True,
        "text": body,
        "revision": 1,
        "valid_from": 1,
        **extra,
    }


def research(path, *items):
    path.write_text(
        json.dumps({"schema_version": 2, "session_id": SESSION, "memories": items}),
        encoding="utf-8",
    )
    return path


def invoke(path, *args, digest=None, scope="research", session=SESSION, home=None, project=False):
    base = ["--home", str(home or (path.parent / "private"))]
    if project:
        base.extend(["--project", str(path.parent)])
    argv = base + [
        "docthinker",
        "preview" if digest is None else "import",
        str(path),
        "--scope",
        scope,
    ]
    if session is not None:
        argv.extend(["--session", session])
    if digest is not None:
        argv.extend(["--confirm", digest])
    return cli.run(cli.parser().parse_args([*argv, *args]))


def test_preview_is_read_only_scoped_selective_and_bound_to_destination(tmp_path):
    p = research(
        tmp_path / "page.json",
        row(),
        row("仅选择这个", id="b", kind="decision"),
        row(id="c", confirmed_by_user=False),
        row(id="d", status="archived"),
        row(id="e", redacted=True),
        row(id="f", valid_from=time.time() + 300),
        row(id="g", valid_until=time.time() - 15),
        row(id="h", historical=True),
    )
    assert [r["id"] for r in invoke(p)["items"]] == ["a", "b"]
    assert invoke(p, "--limit", "1")["more"]
    assert [r["id"] for r in invoke(p, "--offset", "1")["items"]] == ["b"]
    with pytest.raises(ValueError):
        invoke(p, "--cognitions")
    with pytest.raises(ValueError):
        invoke(p, "--offset", "-1")
    review = invoke(p, "--id", "b")
    assert [m["id"] for m in review["items"]] == ["b"]
    assert invoke(p, "--query", "选择")["items"] == review["items"]
    with pytest.raises(ValueError):
        invoke(p, project=True)
    with pytest.raises(ValueError):
        invoke(p, session="#00002")
    with pytest.raises(ValueError):
        invoke(p, "--id", "c")
    with pytest.raises(ValueError):
        invoke(p, "--id", "a", digest=review["digest"])
    with pytest.raises(ValueError):
        invoke(p, "--id", "b", digest=review["digest"], home=tmp_path / "other")
    research(p, row("Now a different answer", id="b"))
    with pytest.raises(ValueError):
        invoke(p, "--id", "b", digest=review["digest"])
    assert not (tmp_path / "private").exists()


@pytest.mark.parametrize(
    "item",
    [
        row("a" * 501),
        row("password=do_not_log_me"),
        row("Don't\x00use"),
        row(revision=True),
        row(id=""),
        row(id="invalid\n"),
        row(id=[]),
        row(memory_id="other"),
        row(session_id="other"),
        row(valid_until="not a date"),
        row(kind="system"),
        row(kind=[]),
        row("invalid\ud800"),
    ],
)
def test_bad_row_cannot_leak_or_partially_import(tmp_path, item):
    p = research(tmp_path / "page.json", row("okay", id="b"), item)
    with pytest.raises(ValueError) as err:
        invoke(p)
    assert "do_not_log_me" not in str(err.value)
    assert not (tmp_path / "private").exists()


def test_source_revision_updates_one_id_and_respects_local_edits_and_forgetting(tmp_path):
    p = research(tmp_path / "page.json", row())
    digest = invoke(p)["digest"]
    assert invoke(p, digest=digest)["items"][0]["action"] == "created"
    assert invoke(p, digest=invoke(p)["digest"])["items"][0]["action"] == "unchanged"
    assert not (tmp_path / "private" / "personal" / "assistant.cdvault").exists()
    store = assistant.workspace(None, tmp_path / "private")
    assert store.read()["notes"] == []
    (m,) = memory_lifecycle.library(store)
    assert m["kind"] == "preference" and m["docthinker_id"] == "a"
    assert m["docthinker_scope"] == "research" and m["docthinker_version"] == 1
    research(p, row("Use the new preference", revision=2, valid_until=time.time() + 600))
    assert invoke(p, digest=invoke(p)["digest"])["items"][0]["action"] == "revised"
    assert invoke(p, digest=invoke(p)["digest"])["items"][0]["action"] == "unchanged"
    (cur,) = memory_lifecycle.library(store)
    assert cur["revision"] == cur["docthinker_version"] == 2
    assert cur["body"] == "Use the new preference"
    assert cur["valid_until"] is not None
    assert m["id"] == cur["id"]
    backup.create(tmp_path / "private", tmp_path / "data.bak")
    backup.restore(tmp_path / "copy", tmp_path / "data.bak")
    assert memory_lifecycle.library(assistant.workspace(None, tmp_path / "copy")) == [cur]
    memory_lifecycle.revise(
        store,
        memory_id=m["id"],
        expected_revision=2,
        body="My local edit",
        kind="note",
        valid_until=None,
    )
    research(p, row("First row must roll back", id="new"), row("New remote", revision=3))
    with pytest.raises(ValueError, match="Local edit"):
        invoke(p, digest=invoke(p)["digest"])
    (edited,) = memory_lifecycle.library(store)
    assert edited["body"] == "My local edit"
    personal.forget(store, memory_id=m["id"])
    with pytest.raises(ValueError):
        invoke(p, digest=invoke(p)["digest"])
    assert memory_lifecycle.library(store) == []


def test_vault_never_falls_back_to_unencrypted(tmp_path, monkeypatch):
    home = tmp_path / "private"
    p = research(tmp_path / "research.json", row("Nonpublic memory text"))
    password = "Test encryption only"
    monkeypatch.setattr(cli, "_passphrase", lambda *_args, **_kwargs: password)
    vault.open_workspace(home, password, create=True).close()
    with pytest.raises(ValueError, match="--vault"):
        invoke(p)
    review = invoke(p, "--vault")
    invoke(p, "--vault", digest=review["digest"])
    store = vault.open_workspace(home, password)
    try:
        assert memory_lifecycle.library(store)[0]["body"] == "Nonpublic memory text"
    finally:
        store.close()
    assert not (home / "personal" / "assistant.sqlite3").exists()
    assert b"Nonpublic memory text" not in (home / "personal" / "assistant.cdvault").read_bytes()


def test_bad_sqlite_sources_are_not_converted(tmp_path):
    from contextdock.docthinker_bridge import _snapshot

    db = tmp_path / "wrong.db"
    with closing(sqlite3.connect(db)) as con:
        con.execute("CREATE TABLE unrelated(a)")
    before = db.read_bytes()
    with pytest.raises(ValueError, match="long-horizon"):
        _snapshot(db, tmp_path / "other.db")
    assert db.read_bytes() == before


def test_source_and_destination_must_be_distinct(tmp_path):
    dest = tmp_path / "private" / "personal" / "assistant.sqlite3"
    dest.parent.mkdir(parents=True)
    research(dest, row())
    before = dest.read_bytes()
    with pytest.raises(ValueError, match="separate"):
        invoke(dest, home=tmp_path / "private")
    assert dest.read_bytes() == before


def test_vault_checks_for_changes_while_waiting_for_unlock(tmp_path, monkeypatch):
    p = research(tmp_path / "research.json", row())
    password = "Test encryption only"
    home = tmp_path / "private"
    vault.open_workspace(home, password, create=True).close()
    digest = invoke(p, "--vault")["digest"]

    def unlock(*_args, **_kwargs):
        research(p, row("Changed before unlock"))
        return password

    monkeypatch.setattr(cli, "_passphrase", unlock)
    with pytest.raises(ValueError, match="changed"):
        invoke(p, "--vault", digest=digest)


def test_interop_with_installed_docthinker(tmp_path):
    backend = pytest.importorskip("docthinker.memory_core").SQLiteLongHorizonBackend
    path = tmp_path / "long_horizon_memory.db"
    db = backend(path)
    for sid, body in (
        ("chat-1", "I prefer reading the checklist on my phone before each release."),
        ("chat-2", "I prefer long-form articles on my tablet each morning."),
    ):
        assert (
            db.consolidate(
                sid,
                "Remember this preference",
                body,
                concepts=["preference"],
                scope="session",
                timestamp=time.time(),
            )
            is not None
        )
    gc.collect()
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    args = ["--query", "checklist"]
    scope = {"scope": "session", "session": "chat-1"}
    first = invoke(path, *args, **scope)
    (item,) = first["items"]
    assert item["match"] == "direct" and "checklist" in item["body"]
    assert not invoke(path, *args, scope="session", session="chat-2")["items"]
    invoke(path, *args, **scope, digest=first["digest"])
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    updated = "I prefer reading the new checklist on my desktop before each release."
    db.update_insight(item["id"], {"summary": updated}, "chat-1")
    gc.collect()
    with pytest.raises(ValueError, match="changed"):
        invoke(path, *args, **scope, digest=first["digest"])
    invoke(path, *args, **scope, digest=invoke(path, *args, **scope)["digest"])
    (stored,) = memory_lifecycle.library(assistant.workspace(None, tmp_path / "private"))
    assert stored["body"] == updated and stored["docthinker_version"] == 2
    db.delete_insight(item["id"], "chat-1")
    gc.collect()
    assert not invoke(path, **scope)["items"]


def test_interop_with_docthinker_research_export(tmp_path):
    research_store = pytest.importorskip("docthinker.server.research_store").ResearchStore
    db = research_store(tmp_path, boot_id="fixture")
    memory = db.create_memory(SESSION, "decision", "记录发布时使用的原始测试命令")
    p = tmp_path / "memories.json"
    p.write_text(json.dumps(db.export_memories(SESSION)), encoding="utf-8")
    review = invoke(p)
    assert review["items"][0]["id"] == memory["id"]
    invoke(p, digest=review["digest"])
    (m,) = memory_lifecycle.library(assistant.workspace(None, tmp_path / "private"))
    assert (m["kind"], m["body"]) == ("decision", "记录发布时使用的原始测试命令")


def test_cognition_has_conditions_and_requires_active_evidence(tmp_path):
    backend = pytest.importorskip("docthinker.memory_core").SQLiteLongHorizonBackend
    path = tmp_path / "long_horizon_memory.db"
    db = backend(path)
    evidence = db.consolidate(
        "chat",
        "Remember this preference",
        "I prefer reading the checklist on my phone before each release.",
        concepts=["preference"],
        scope="user",
        timestamp=time.time(),
    )
    cognition = db.create_cognition(
        "chat",
        "Short checklists work well.",
        evidence_memory_ids=[evidence["id"]],
        conditions=["Before a mobile release"],
        scope="user",
    )
    scope = {"scope": "user", "session": None}
    out = invoke(path, "--cognitions", "--query", "checklists", **scope)
    (item,) = out["items"]
    assert item["id"] == cognition["id"]
    assert item["evidence_ids"] == [evidence["id"]]
    assert "Before a mobile release" in item["body"]
    assert not invoke(path, "--cognitions", scope="project", session=None)["items"]
    invoke(path, "--cognitions", "--query", "checklists", **scope, digest=out["digest"])
    (m,) = memory_lifecycle.library(assistant.workspace(None, tmp_path / "private"))
    assert m["kind"] == "finding" and item["body"] == m["body"]
    db.delete_insight(evidence["id"], "chat")
    assert not invoke(path, "--cognitions", **scope)["items"]
