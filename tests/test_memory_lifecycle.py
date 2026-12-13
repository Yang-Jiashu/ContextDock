"""Private memory revisions, provenance invalidation and recovery."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from contextdock import assistant, backup, conversations, personal, vault, worker
from contextdock import memory_lifecycle as life
from contextdock.store import Store


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path)


def edit(store, ident, version, body="Evenings only", kind="preference", expiry=None):
    return life.revise(
        store, memory_id=ident, expected_revision=version, body=body, kind=kind, valid_until=expiry
    )


def test_legacy_record_is_upgraded_on_demand_and_old_requests_cannot_replay(phone):
    payload = {"body": "Mornings", "request_id": "original"}
    original = personal.remember(phone, **payload)
    ident = original["id"]
    assert personal.memories(phone) == [{**original, "body": "Mornings"}]
    assert life.history(phone, memory_id=ident) == life.library(phone)
    with phone._transaction() as db:
        assert not personal._exists(db, "personal_memory_versions")
    fresh = edit(phone, ident, 1, expiry="2099-12-31T08:00:00+08:00")
    assert fresh["valid_until"] == "2099-12-31T00:00:00+00:00"
    assert fresh["kind"] == "preference" and fresh["revision"] == 2
    assert personal.memories(phone) == [fresh]
    assert (
        personal.remember(
            phone,
            body=fresh["body"],
            request_id="latest",
            kind="preference",
            valid_until="2099-12-31T00:00Z",
        )
        == original
    )
    with pytest.raises(ValueError, match="request_id"):
        personal.remember(phone, **payload)
    with pytest.raises(ValueError, match="changed"):
        personal.forget(phone, memory_id=ident, expected_revision=1)
    archived = life.archive(phone, memory_id=ident, expected_revision=2, archived=True)
    assert archived["status"] == "archived" and not personal.memories(phone)
    assert life.archive(phone, memory_id=ident, expected_revision=3, archived=True) == archived
    assert edit(phone, ident, 3)["status"] == "archived"
    restored = life.restore(phone, memory_id=ident, expected_revision=4, revision=1)
    assert restored["body"] == "Mornings" and restored["kind"] == "note"
    assert restored["status"] == "active" and restored["revision"] == 5
    assert [r["revision"] for r in life.history(phone, memory_id=ident)] == [5, 4, 3, 2, 1]
    with pytest.raises(ValueError, match="request_id"):
        personal.remember(phone, **payload)
    assert personal.forget(phone, memory_id=ident, expected_revision=5)["deleted"]
    with pytest.raises(ValueError, match="unavailable"):
        life.history(phone, memory_id=ident)
    with phone._transaction() as db:
        assert not db.execute("SELECT * FROM personal_memory_versions").fetchall()
        assert not db.execute(
            "SELECT * FROM personal_memory_requests WHERE memory_id IS NOT NULL"
        ).fetchall()
    assert life.library(phone) == []


def test_expiry_applies_to_restored_values_and_archived_state(phone):
    expiry = "2001-01-01T00:00Z"
    ident = personal.remember(
        phone, body="Retired conclusion", request_id="old", valid_until=expiry, kind="finding"
    )["id"]
    assert not personal.memories(phone)
    assert life.library(phone)[0]["status"] == "expired"
    assert edit(phone, ident, 1, kind="decision")["status"] == "active"
    life.archive(phone, memory_id=ident, expected_revision=2, archived=True)
    life.archive(phone, memory_id=ident, expected_revision=3, archived=False)
    assert (
        life.restore(phone, memory_id=ident, expected_revision=4, revision=1)["status"] == "expired"
    )
    assert life.restore(phone, memory_id=ident, expected_revision=5, revision=3)["archived"]
    assert not personal.memories(phone)


def test_validation_and_optimistic_concurrent_writes(phone):
    ident = personal.remember(phone, body="Original", request_id="save")["id"]
    for fields in (
        {"body": "password=unsafe"},
        {"kind": "admin"},
        {"expiry": "2027-01-01"},
        {"expiry": True},
        {"expiry": "never"},
    ):
        with pytest.raises(ValueError):
            edit(phone, ident, 1, **fields)
    for bad in (None, -1, True, 2**64, "1"):
        with pytest.raises(ValueError):
            edit(phone, ident, bad)
    with pytest.raises(ValueError):
        life.archive(phone, memory_id=ident, expected_revision=1, archived="false")

    def write(value):
        try:
            return edit(phone, ident, 1, body=value)
        except ValueError as exc:
            assert "changed" in str(exc)
            return None

    with ThreadPoolExecutor(2) as pool:
        winners = list(filter(None, pool.map(write, ("first", "second"))))
    assert len(winners) == 1 and life.library(phone) == winners
    assert len(life.history(phone, memory_id=ident)) == 2


@pytest.mark.parametrize("operation", ["revise", "delete", "archive", "expire"])
def test_followup_turns_and_derived_memories_are_invalidated_transitively(
    phone, tmp_path, operation, monkeypatch
):
    agent = Store(phone.root, "writer", home=phone.root, isolated=True)
    with worker._lease(agent, "codex") as (_, token):

        def fields(text, ids=(), thread=None):
            return {
                "text": text,
                "agent": "writer",
                "lang": "zh" if operation == "archive" else "en",
                "thread_id": thread,
                "memory_ids": list(ids),
            }

        def ask(text, ids=(), thread=None):
            args = fields(text, ids, thread)
            draft = conversations.preview(phone, **args)
            sent = conversations.send(
                phone, **args, digest=draft["digest"], request_id=text, device="test"
            )
            assert agent.claim_dispatch(token=token)
            agent.change_task(sent["task_id"], "finish", f"answer {text}")
            return sent["task_id"]

        expiry = "2099-12-31T23:59:59Z" if operation == "expire" else None
        origin = personal.remember(phone, body="Morning", request_id="origin", valid_until=expiry)[
            "id"
        ]
        first = ask("first", [origin])
        second = ask("second", thread=first)
        middle = personal.remember(
            phone, body="Derived", request_id="middle", source_task_id=second
        )["id"]
        third = ask("third", [middle])
        leaf = personal.remember(phone, body="Leaf", request_id="leaf", source_task_id=third)["id"]
        independent = ask("Morning")
        manual = personal.remember(
            phone, body="Leaf", request_id="manual", source_task_id=independent
        )["id"]
        # Emulate an actual v1 journal: the entire chain predates both v2 tables.
        if operation != "expire":
            with phone._transaction(write=True) as db:
                db.execute("DROP TABLE personal_memory_seen")
                db.execute("DROP TABLE personal_turn_parents")
                if operation == "delete":
                    db.execute("UPDATE tasks SET handoff_id=NULL WHERE id=?", (second,))
            if operation == "archive":
                # First v2 send must use its recorded parents without a duplicate backfill.
                ask("after migration", thread=independent)
        selection = fields("replay", [origin])
        draft = conversations.preview(phone, **selection)
        if operation == "revise":
            edit(phone, origin, 1)
            life.restore(phone, memory_id=origin, expected_revision=2, revision=1)
        elif operation == "delete":
            personal.forget(phone, memory_id=origin)
        elif operation == "archive":
            life.archive(phone, memory_id=origin, expected_revision=1, archived=True)
        else:
            # Expiry must invalidate dependents without an edit, scheduled job or restart.
            class Future(life.datetime):
                @classmethod
                def now(cls, tz=None):
                    return cls(2100, 1, 1, tzinfo=tz)

            monkeypatch.setattr(life, "datetime", Future)
            assert life.history(phone, memory_id=origin)[0]["revision"] == 1
        with pytest.raises(ValueError):
            conversations.send(
                phone, **selection, request_id="replay", digest=draft["digest"], device="test"
            )
        with pytest.raises(ValueError):
            conversations.preview(phone, **fields("test", [leaf]))
        with pytest.raises(ValueError):
            personal.remember(phone, body="new", request_id="danger", source_task_id=second)
        assert "answer" not in conversations.preview(phone, **fields("next", thread=first))["body"]
        assert {m["id"] for m in life.library(phone) if m["status"] == "stale"} == {middle, leaf}
        assert manual in {m["id"] for m in personal.memories(phone)}

    path = tmp_path / "move.contextdock"
    backup.create(tmp_path, path)
    backup.restore(tmp_path / "clone", path)
    clone = assistant.workspace(None, tmp_path / "clone")
    assert life.library(clone) == life.library(phone)
    with clone._transaction() as db:
        assert life.stale_turns(db) == {first, second, third}


def test_backup_rejects_mismatched_history(phone, tmp_path):
    ident = personal.remember(phone, body="Original", request_id="save")["id"]
    edit(phone, ident, 1)
    path = tmp_path / "move.contextdock"
    backup.create(tmp_path, path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE personal_memories SET body='unrelated'")
        db.commit()
    with pytest.raises(ValueError, match="history"):
        backup.restore(tmp_path / "tampered", path)


def test_vault_keeps_revisions_across_lock_and_encrypted_backup(tmp_path, monkeypatch):
    # The vault suite verifies the production KDF separately.
    real = vault.Scrypt
    monkeypatch.setattr(vault, "Scrypt", lambda **args: real(**{**args, "n": 2**10}))
    password = "temporary test password"
    store = vault.open_workspace(tmp_path, password, create=True)
    try:
        ident = personal.remember(
            store, body="Original secret", request_id="save", kind="experience"
        )["id"]
        edit(store, ident, 1)
        revisions = life.history(store, memory_id=ident)
    finally:
        store.close()
    path = tmp_path / "move.cdvault"
    vault.backup(tmp_path, path)
    assert b"Original secret" not in path.read_bytes()
    target = tmp_path / "recovered"
    vault.restore(target, path, password)
    clone = vault.open_workspace(target, password)
    try:
        assert life.history(clone, memory_id=ident) == revisions
    finally:
        clone.close()


def test_worker_cannot_read_or_change_a_private_record(phone):
    writer = Store(phone.root, "writer", home=phone.root, isolated=True)
    ident = personal.remember(phone, body="Personal", request_id="save")["id"]
    for fn in (
        lambda: life.library(writer),
        lambda: life.history(writer, memory_id=ident),
        lambda: edit(writer, ident, 1),
        lambda: personal.memories(writer),
        lambda: personal.forget(writer, memory_id=ident),
    ):
        with pytest.raises(ValueError, match="phone"):
            fn()
    assert life.library(phone)[0]["body"] == "Personal"


def test_v1_migration_respects_clipped_pairs_and_exact_first_v2_selection(phone):
    agent = Store(phone.root, "writer", home=phone.root, isolated=True)
    mid = personal.remember(phone, body="Sensitive context", request_id="save")["id"]
    with worker._lease(agent, "codex") as (_, token):

        def ask(key, text, thread, selected):
            fields = {
                "text": text,
                "agent": "writer",
                "lang": "zh",
                "thread_id": thread,
                "memory_ids": selected,
            }
            draft = conversations.preview(phone, **fields)
            task = conversations.send(
                phone, **fields, digest=draft["digest"], request_id=key, device="test"
            )["task_id"]
            assert agent.claim_dispatch(token=token)
            agent.change_task(task, "finish", key)
            return task, draft["body"]

        first, _ = ask("first", "问" * 2000, None, [mid])
        second, prompt = ask("second", "追" * 2000, first, [])
        assert "近期对话" not in prompt
        with phone._transaction(write=True) as db:
            db.execute("DROP TABLE personal_memory_seen")
            db.execute("DROP TABLE personal_turn_parents")
        third, prompt = ask("third", "总结", first, [])
        assert "second" in prompt and "first" not in prompt
    personal.forget(phone, memory_id=mid)
    with phone._transaction() as db:
        assert life.stale_turns(db) == {first}
        assert [tuple(r) for r in db.execute("SELECT * FROM personal_turn_parents")] == [
            (third, second)
        ]
