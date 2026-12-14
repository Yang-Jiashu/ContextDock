"""Independent task versions coexist with journal cursors and legacy claims."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from contextdock import assistant, backup, vault
from contextdock.store import Store, TaskVersionConflict
from contextdock.worker import _lease


@pytest.fixture
def owner(tmp_path):
    return Store(tmp_path, "alice", home=tmp_path / "home")


def test_task_clock_ignores_interleaved_work_and_stale_errors_return_both_tokens(owner):
    first = owner.create_task("One", request_id="one")
    second = owner.create_task("Two")
    assert (first["revision"], second["revision"]) == (1, 2)
    assert first["task_version"] == second["task_version"] == 1

    claim = owner.change_task(first["id"], "claim", expected_task_version=1)
    assert (claim["revision"], claim["task_version"]) == (3, 2)
    assert owner.create_task("One", request_id="one") == claim
    owner.write("Other activity")
    for stale in (
        {"expected_revision": 2},
        {"expected_task_version": 1},
        {"expected_task_version": 2, "expected_revision": 2},
        {"expected_task_version": 1, "expected_revision": 3},
    ):
        with pytest.raises(TaskVersionConflict) as caught:
            owner.change_task(first["id"], "finish", "Stale", **stale)
        error = caught.value
        assert (error.task_id, error.task_version, error.revision) == (1, 2, 3)
        assert "task_version=2" in str(error) and "revision=3" in str(error)
        assert owner.revision() == 4
    done = owner.change_task(
        first["id"], "finish", "Updated", expected_task_version=2, expected_revision=3
    )
    assert (done["revision"], done["task_version"]) == (5, 3)
    assert owner.get("task", second["id"])["task"] == second
    assert owner.read(after=3)["next_after"] == 5


@pytest.mark.parametrize("value", [True, False, 0, -1, 1.0, 2**63, "1"])
def test_invalid_version_is_rejected_without_side_effects(owner, value):
    task = owner.create_task("One")
    with pytest.raises(ValueError, match="task version"):
        owner.change_task(task["id"], "claim", expected_task_version=value)
    assert owner.get("task", 1)["task"] == task
    assert owner.revision() == 1


def test_same_named_reclaim_old_claim_and_foreign_owner_cannot_finish(owner):
    peer = Store(owner.root, "alice", home=owner.path.parent)
    other = Store(owner.root, "bob", home=owner.path.parent)
    task = owner.handoff("Input", task_title="Review")["task"]
    assert task["task_version"] == 1 and task["revision"] == 2
    old = owner.change_task(task["id"], "claim", expected_revision=2)
    released = owner.change_task(task["id"], "release", expected_task_version=old["task_version"])
    current = peer.change_task(task["id"], "claim", expected_task_version=released["task_version"])
    assert current["task_version"] == 4
    with pytest.raises(TaskVersionConflict):
        owner.change_task(task["id"], "finish", "Old", expected_task_version=old["task_version"])
    with pytest.raises(ValueError, match="Reclaimed"):
        owner.change_task(task["id"], "finish", "Old")
    with pytest.raises(ValueError, match="owner"):
        other.change_task(task["id"], "finish", "Wrong owner", expected_task_version=4)
    assert (
        peer.change_task(task["id"], "finish", "OK", expected_task_version=4)["task_version"] == 5
    )


def test_one_winner_when_two_clients_use_the_same_version(owner):
    peer = Store(owner.root, "bob", home=owner.path.parent)
    task = owner.create_task("Review")

    def claim(client):
        try:
            return client.change_task(task["id"], "claim", expected_task_version=1)["owner"]
        except TaskVersionConflict as exc:
            assert exc.task_version == 2
            return None

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(claim, (owner, peer)))
    assert outcomes.count(None) == 1
    assert owner.revision() == 2
    assert owner.get("task", task["id"])["task"]["owner"] in outcomes


def test_assignment_dispatch_lease_expiry_and_recovery_update_only_one_task(owner):
    phone = Store(owner.root, "phone", home=owner.path.parent)
    task = phone.create_task("A", to_agent="bob")
    another = phone.create_task("B")
    with _lease(owner, "codex") as (_, token):
        routed = phone.route_task(task["id"], task["revision"], to_agent=owner.agent)
        assert routed["task_version"] == 2
        dispatched = phone.route_task(task["id"], routed["revision"], device="test")
        assert dispatched["task_version"] == 3
        with pytest.raises(TaskVersionConflict) as caught:
            phone.preview_dispatch(task["id"], routed["revision"])
        assert caught.value.revision == dispatched["revision"]
        claim = owner.claim_dispatch(token=token)["task"]
        assert claim["task_version"] == 4
        with owner._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET expires=0")
        with pytest.raises(ValueError, match="expired"):
            owner.change_task(task["id"], "finish", "Late", expected_task_version=4)
        with _lease(owner, "claude"):
            assert owner.claim_dispatch() is None
            recovered = owner.get("task", task["id"])["task"]
            assert recovered["status"] == "open" and recovered["task_version"] == 5
            assert owner.get("task", another["id"])["task"] == another


def test_reopened_backup_retains_versions_and_releases_old_claims_once(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    phone.create_task("In flight")
    phone.create_task("Done")
    phone.change_task(1, "claim")
    phone.change_task(2, "claim")
    done = phone.change_task(2, "finish", "Verified")
    bundle = tmp_path / "snapshot.contextdock"
    backup.create(tmp_path, bundle)
    assert phone.get("task", 1)["task"]["task_version"] == 2
    home = tmp_path / "new"
    backup.restore(home, bundle)
    restored = assistant.workspace(None, home)
    restored_task = restored.get("task", 1)["task"]
    assert restored_task["status"] == "open" and restored_task["task_version"] == 3
    assert restored.get("task", 2)["task"] == done
    assert restored.change_task(1, "claim", expected_task_version=3)["task_version"] == 4


def _legacy_layout(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DROP TRIGGER task_version_changed")
        db.execute("ALTER TABLE tasks DROP COLUMN task_version")


def test_legacy_baseline_is_idempotent_and_claim_revision_survives_upgrade(owner):
    owner.write("Interleaved")
    task = owner.create_task("Existing")
    claim = owner.change_task(task["id"], "claim")
    _legacy_layout(owner.path)
    original_revision = owner.revision()
    for _ in range(2):
        reopened = Store(owner.root, owner.agent, home=owner.path.parent)
        assert reopened.get("task", task["id"])["task"] == {**claim, "task_version": 1}
        assert reopened.revision() == original_revision
    done = reopened.change_task(
        task["id"], "finish", "Completed", expected_revision=claim["revision"]
    )
    assert done["task_version"] == 2


@pytest.mark.skipif(not hasattr(sqlite3.Connection, "serialize"), reason="SQLite serialization")
def test_v200_personal_file_and_backup_import_into_vault_and_fresh_home(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    task = phone.create_task("Pre-upgrade")
    bundle = tmp_path / "old.contextdock"
    backup.create(tmp_path, bundle)
    _legacy_layout(phone.path)
    _legacy_layout(bundle)
    fresh = tmp_path / "fresh"
    backup.restore(fresh, bundle)
    restored = assistant.workspace(None, fresh)
    assert restored.get("task", task["id"])["task"] == task
    secret = "disposable integration phrase"
    with closing(vault.open_workspace(tmp_path, secret, create=True, import_existing=True)) as app:
        assert app.get("task", task["id"])["task"] == task
        app.change_task(task["id"], "claim", expected_task_version=1)
    with closing(vault.open_workspace(tmp_path, secret)) as app:
        assert app.get("task", task["id"])["task"]["task_version"] == 2


def test_restore_rejects_an_unrelated_trigger_using_the_counter_name(tmp_path):
    assistant.workspace(None, tmp_path).create_task("Unchanged")
    bundle = tmp_path / "snapshot.contextdock"
    backup.create(tmp_path, bundle)
    with closing(sqlite3.connect(bundle)) as db, db:
        db.execute("DROP TRIGGER task_version_changed")
        db.execute(
            "CREATE TRIGGER task_version_changed AFTER INSERT ON notes BEGIN DELETE FROM tasks; END"
        )
    dest = tmp_path / "fresh"
    with pytest.raises(ValueError, match="Unexpected object"):
        backup.restore(dest, bundle)
    assert not (dest / "personal" / "assistant.sqlite3").exists()
