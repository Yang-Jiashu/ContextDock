"""Whole-project encrypted migration across separate journals and data homes."""

import pytest

from contextdock import backup_crypto, personal, project_backup, project_memory, transfer
from contextdock.store import Store

_KEY = "a long migration passphrase"


def _open(tmp_path, computer):
    folder = tmp_path / computer
    folder.mkdir(exist_ok=True)
    return Store(folder, "writer", home=tmp_path / (computer + "-home"))


@pytest.fixture
def pair(tmp_path):
    return _open(tmp_path, "甲"), _open(tmp_path, "beta"), tmp_path / "project.cdenc"


def test_move_full_history_retry_keys_and_claims(tmp_path, pair):
    source, target, file = pair
    note = source.write("Shared material", request_id="shared")
    project_memory.publish(source, "原始决策", kind="decision", source_note=note["id"])
    project_memory.change(source, "correct", 1, 1, body="已修订")
    project_memory.change(source, "archive", 1, 2)
    project_memory.publish(source, "past", valid_until="2099-01-01T00:00:00Z")
    project_memory.publish(source, "erased text", request_id="forgotten")
    project_memory.change(source, "forget", 3, 1)
    source.create_task("Finished", request_id="done")
    source.change_task(1, "claim")
    done = source.change_task(1, "finish", "ok")
    source.create_task("Unfinished", files=["src/a.py"])
    claimed = source.change_task(2, "claim")
    pending = source.create_task("Waiting")
    phone = Store(source.root, "phone", home=tmp_path / "甲-home")
    personal.remember(phone, body="private text", request_id="private")
    with source._transaction(write=True) as db:
        db.execute(
            "UPDATE project_memory_versions SET valid_until='2000-01-01T00:00:00.000+00:00' WHERE memory_id=2"
        )
        db.execute("UPDATE task_claims SET token='lease-secret'")
        db.execute(
            "INSERT INTO dispatches VALUES(3,?,'device-secret',9999999999)", (pending["revision"],)
        )
        db.execute("CREATE TABLE unrelated(value)")
        db.execute("INSERT INTO unrelated VALUES('unrelated data')")

    result = project_backup.save(source, file, _KEY)
    assert result["memories"] == 2 and result["revisions"] == 4
    assert result["reopened"] == 1 and result["tasks"] == 3
    assert b"Shared material" not in file.read_bytes()
    assert not backup_crypto.encrypted(file)  # separate authenticated domain from personal backups
    raw = tmp_path / "audit"
    backup_crypto.unseal(file, raw, _KEY, magic=project_backup._MAGIC)
    payload = raw.read_bytes()
    assert b"Shared material" in payload
    for forbidden in [
        b"erased text",
        b"private text",
        b"lease-secret",
        b"device-secret",
        b"unrelated",
    ]:
        assert forbidden not in payload

    assert project_backup.restore(target, file, _KEY, dry_run=True) == {**result, "dry_run": True}
    assert target.revision() == 0 and target.origin_project == "beta"
    assert project_backup.restore(target, file, _KEY) == {**result, "dry_run": False}
    assert target.origin_project == "甲"
    target = _open(tmp_path, "beta")
    assert target.origin_project == "甲"
    assert target.revision() == source.revision() + 1
    assert project_memory.page(target, memory_id=1) == project_memory.page(source, memory_id=1)
    assert project_memory.get(target, 1)["memory"]["status"] == "archived"
    assert project_memory.get(target, 2)["memory"]["status"] == "expired"
    assert target.write("Shared material", request_id="shared") == note
    assert target.create_task("Finished", request_id="done") == done
    assert target.get("task", 3)["task"] == pending
    reopened = target.get("task", 2)["task"]
    assert reopened["status"] == "open" and reopened["owner"] is None
    assert reopened["task_version"] == claimed["task_version"] + 1
    assert reopened["revision"] == target.revision()
    with target._transaction() as db:
        assert not db.execute("SELECT 1 FROM dispatches").fetchone()
        assert not db.execute("SELECT 1 FROM task_claims WHERE token IS NOT NULL").fetchone()
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='unrelated'").fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchone()
    with pytest.raises(ValueError, match="key already used"):
        project_memory.publish(target, "erased text", request_id="forgotten")
    assert project_memory.publish(target, "next")["memory"]["id"] == 4
    target.change_task(2, "claim")
    with pytest.raises(ValueError, match="Reclaimed"):
        target.change_task(2, "finish", "stale")
    assert source.get("task", 2)["task"] == claimed
    with pytest.raises(ValueError, match="empty project"):
        project_backup.restore(target, file, _KEY)
    with target._transaction(write=True) as db:
        db.execute("DELETE FROM project_journal_origin")
    with pytest.raises(ValueError, match="journal origin"):
        _open(tmp_path, "beta")


def test_restore_preserves_imports_and_deduplication(tmp_path, pair):
    source, target, file = pair
    third = _open(tmp_path, "upstream")
    third.write("from upstream")
    public = tmp_path / "handoff.json"
    transfer.export_bundle(third, public)
    assert transfer.import_bundle(source, public)["imported"] == 1
    project_backup.save(source, file, _KEY)
    project_backup.restore(target, file, _KEY)
    assert target.get("note", 1) == source.get("note", 1)
    assert transfer.import_bundle(target, public)["imported"] == 0


@pytest.mark.parametrize("label", ["演示\u3000项目", "👩\u200d💻 team"])
def test_unicode_origin_survives_rename_export_and_encrypted_restore(tmp_path, label):
    source = _open(tmp_path, label)
    source.write("original note")
    project_memory.publish(source, "original decision", kind="decision", source_note=1)
    before = tmp_path / "before.json"
    transfer.export_bundle(source, before)
    new_root = source.root.rename(tmp_path / "renamed")
    moved = Store(new_root, "writer", home=source.path.parent)
    assert moved.origin_project == label
    archive = tmp_path / "archive.cdenc"
    project_backup.save(moved, archive, _KEY)
    target = _open(tmp_path, "receiver")
    project_backup.restore(target, archive, _KEY)
    reopened = _open(tmp_path, "receiver")
    assert reopened.origin_project == label
    assert project_memory.page(reopened) == project_memory.page(moved)
    transfer.export_bundle(reopened, tmp_path / "after.json")
    result = transfer.import_bundle(reopened, before)
    assert result["imported"] == result["memories_imported"] == 0
    assert result["memories_skipped"] == 1


def test_rejects_wrong_password_tampering_and_wrong_envelope(pair, tmp_path):
    source, target, file = pair
    source.write("journal")
    with pytest.raises(ValueError, match="12 characters"):
        project_backup.save(source, file, "short")
    project_backup.save(source, file, _KEY)
    data = file.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        project_backup.save(source, file, _KEY)
    assert file.read_bytes() == data
    prior = set(target.path.parent.iterdir())
    with pytest.raises(ValueError, match="Incorrect passphrase"):
        project_backup.restore(target, file, "a different passphrase")
    for bad in [data[:-1], data[:-1] + bytes([data[-1] ^ 1]), backup_crypto._MAGIC + data[8:]]:
        file.write_bytes(bad)
        with pytest.raises(ValueError):
            project_backup.restore(target, file, _KEY)
    # Forging a personal header cannot make the project ciphertext authenticate.
    with pytest.raises(ValueError, match="Incorrect passphrase"):
        backup_crypto.unseal(file, tmp_path / "forged", _KEY)
    assert target.revision() == 0 and set(target.path.parent.iterdir()) == prior
    private = Store(tmp_path, "writer", isolated=True, home=tmp_path)
    with pytest.raises(ValueError, match="project workspace"):
        project_backup.restore(private, file, _KEY)
    with pytest.raises(ValueError, match="project workspace"):
        project_backup.save(private, tmp_path / "private", _KEY)


def test_authenticated_invalid_records_rollback_schema_and_data(pair, tmp_path):
    source, target, file = pair
    source.write("one")
    project_memory.publish(source, "active")
    plain = tmp_path / "raw"
    with plain.open("wb") as stream:
        project_backup._dump(source, stream)
    # An authenticated file may still come from an incompatible or broken producer.
    # Invalid final sequence data must roll back all preceding inserts and DDL.
    plain.write_bytes(plain.read_bytes().rsplit(b"\n", 2)[0] + b"\n[0,0,0]\n")
    backup_crypto.seal(plain, file, _KEY, magic=project_backup._MAGIC)
    with pytest.raises(ValueError, match="Invalid or incomplete"):
        project_backup.restore(target, file, _KEY)
    assert target.revision() == 0
    with target._transaction() as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE 'project_%'"
        ).fetchone()


def test_snapshot_allows_local_text_but_rejects_damaged_memory_history(pair):
    source, _, file = pair
    source.write("A journal can legitimately contain a path such as /Users/me/report")
    project_memory.publish(source, "v1")
    project_memory.change(source, "correct", 1, 1, body="v2")
    with source._transaction(write=True) as db:
        db.execute("DELETE FROM project_memory_versions WHERE revision=1")
    with pytest.raises(ValueError, match="Invalid or incomplete"):
        project_backup.save(source, file, _KEY)
    assert not file.exists()


def test_archive_cannot_target_the_live_journal(pair):
    source, _, _ = pair
    with pytest.raises(ValueError, match="separate"):
        project_backup.save(source, source.path, _KEY)
    with pytest.raises(ValueError, match="separate"):
        project_backup.save(source, str(source.path) + "-wal", _KEY)
