"""Attention data travels privately, including forgotten references and retry keys."""

import json
import sqlite3
from contextlib import closing

import pytest

from contextdock import (
    assistant,
    attached_backup,
    attention,
    backup,
    backup_crypto,
    goals,
    personal,
    project_backup,
    reminders,
    transfer,
    vault,
)

_KEY = "watch migration test only"
_INTENT = "拍手机实测"
_EXPECTATION = "收到一段锁屏通知的实拍录像"
_AT = "2030-09-02T11:00:00.000Z"


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    # The separate crypto and vault suites exercise production parameters.
    real = backup_crypto.Scrypt

    def faster(**kwargs):
        assert kwargs["n"] == 2**17
        return real(**{**kwargs, "n": 2**10})

    for module in (vault, backup_crypto):
        monkeypatch.setattr(module, "Scrypt", faster)


def _watch(store, **kwargs):
    params = {
        "intent": _INTENT,
        "expectation": _EXPECTATION,
        "request_id": "record",
        "check_at": _AT,
    }
    return attention.create(store, **{**params, **kwargs})


def _linked(store):
    memory = personal.remember(store, body="prefer an actual recording", request_id="m")
    goal = goals.create(
        store,
        title="demo",
        steps=[{"title": "check the phone", "due_at": None}],
        request_id="g",
    )
    return _watch(
        store,
        step={"goal_id": goal["id"], "item_id": goal["items"][0]},
        memory={"id": memory["id"], "revision": 1},
    )


def _project(tmp_path, name):
    project = tmp_path / name / "demo"
    project.mkdir(parents=True)
    return assistant.workspace(project, tmp_path / name / "home")


@pytest.mark.parametrize("encrypted", [False, True])
def test_personal_watches_survive_migration_and_deletion(tmp_path, encrypted):
    old, new = tmp_path / "old", tmp_path / "new"
    source = assistant.workspace(None, old)
    linked = _linked(source)
    hidden = {"intent": "forgotten-intent", "expectation": "secret-old", "request_id": "old"}
    removed = _watch(source, **hidden)
    attention.act(source, watch_id=removed["id"], expected_revision=1, action="delete")
    attention.act(source, watch_id=linked["id"], expected_revision=1, action="pause")
    path = tmp_path / "private.data"
    password = _KEY if encrypted else None
    saved = backup.create(old, path, passphrase=password)
    assert b"forgotten-intent" not in path.read_bytes() and b"secret-old" not in path.read_bytes()
    assert (_INTENT.encode() in path.read_bytes()) != encrypted
    copied = backup.restore(new, path, passphrase=password)
    assert saved["watches"] == copied["watches"] == 1
    assert _EXPECTATION not in str(saved) + str(copied)
    target = assistant.workspace(None, new)
    assert attention.list_watches(target) == attention.list_watches(source)
    with pytest.raises(ValueError):
        _watch(target, **hidden)
    assert _watch(target, request_id="new")["id"] > removed["id"]
    attention.act(target, watch_id=linked["id"], expected_revision=2, action="resume")
    reminders.set_done(target, item_id=linked["step"]["item_id"], done=True)
    assert attention.detail(target, watch_id=linked["id"])["status"] == "covered"


def test_watch_survives_import_and_encrypted_vault_restore(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    original = assistant.workspace(None, old)
    _linked(original)
    with closing(vault.open_workspace(old, _KEY, create=True, import_existing=True)) as locked:
        assert attention.list_watches(locked) == attention.list_watches(original)
        _watch(locked, intent="vault-only", request_id="locked")
        expected = attention.list_watches(locked)
    assert len(attention.list_watches(original)) == 1
    copy = tmp_path / "snapshot.cdvault"
    vault.backup(old, copy)
    assert _INTENT.encode() not in copy.read_bytes() and b"vault-only" not in copy.read_bytes()
    vault.restore(new, copy, _KEY)
    with closing(vault.open_workspace(new, _KEY)) as restored:
        assert attention.list_watches(restored) == expected
    assert not backup._personal(new).exists()


def test_attached_restore_uses_private_archive_only(tmp_path):
    source, target = _project(tmp_path, "old"), _project(tmp_path, "fresh")
    source.write("public progress")
    linked = _linked(source)
    memory_id = linked["memory"]["id"]
    personal.forget(source, memory_id=memory_id)
    project, private = tmp_path / "shared.cdenc", tmp_path / "attached.cdenc"
    project_backup.save(source, project, _KEY)
    shared = tmp_path / "shared.json"
    transfer.export_bundle(source, shared)
    raw = tmp_path / "shared.txt"
    backup_crypto.unseal(project, raw, _KEY, magic=project_backup._MAGIC)
    for blob in [shared.read_bytes(), raw.read_bytes()]:
        assert b"personal_watches" not in blob
        assert _INTENT.encode() not in blob and _EXPECTATION.encode() not in blob
    attached_backup.save(source, private, _KEY)
    assert _INTENT.encode() not in private.read_bytes()
    project_backup.restore(target, project, _KEY)
    assert attention.list_watches(target) == []
    preview = attached_backup.restore(target, private, _KEY, dry_run=True)
    assert preview["watches"] == 1
    assert _EXPECTATION not in str(preview)
    assert attention.list_watches(target) == []
    attached_backup.restore(target, private, _KEY)
    assert attention.list_watches(target) == attention.list_watches(source)
    assert personal.remember(target, body="new evidence", request_id="next")["id"] > memory_id
    assert attention.list_watches(target)[0]["status"] == "unavailable"


def test_attached_legacy_layout_stays_compatible(tmp_path):
    source, target = _project(tmp_path, "old"), _project(tmp_path, "fresh")
    personal.remember(source, body="legacy", request_id="old")
    project, private = tmp_path / "shared.cdenc", tmp_path / "legacy.cdenc"
    project_backup.save(source, project, _KEY)
    attached_backup.save(source, private, _KEY)
    raw = tmp_path / "v1.txt"
    backup_crypto.unseal(private, raw, _KEY, magic=attached_backup._MAGIC)
    header, *sections = raw.read_bytes().splitlines()
    assert json.loads(header)[0] == "contextdock.attached.backup.v1"
    assert all(b"personal_watches" not in row for row in sections)
    project_backup.restore(target, project, _KEY)
    attached_backup.restore(target, private, _KEY)
    assert personal.memories(source) == personal.memories(target)
    assert attention.list_watches(target) == []
    assert _watch(target)["id"] == 1


@pytest.mark.parametrize(
    "update",
    ["check_at='bad-time'", "goal_id=2", "item_id=2", "memory_id=2", "memory_revision=2"],
)
def test_invalid_personal_watch_prevents_new_workspace(tmp_path, update):
    source = assistant.workspace(None, tmp_path)
    _linked(source)
    snapshot = tmp_path / "copied"
    backup.create(tmp_path, snapshot)
    with closing(sqlite3.connect(snapshot)) as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(f"UPDATE personal_watches SET {update}")
        db.commit()
    destination = tmp_path / "new"
    with pytest.raises(ValueError):
        backup.restore(destination, snapshot)
    assert not backup._personal(destination).exists()


def test_incomplete_attached_watches_roll_back_earlier_sections(tmp_path):
    source, target = _project(tmp_path, "old"), _project(tmp_path, "fresh")
    _linked(source)
    project, private = tmp_path / "shared.cdenc", tmp_path / "private.cdenc"
    project_backup.save(source, project, _KEY)
    project_backup.restore(target, project, _KEY)
    attached_backup.save(source, private, _KEY)
    raw, broken = tmp_path / "v2.txt", tmp_path / "broken.cdenc"
    backup_crypto.unseal(private, raw, _KEY, magic=attached_backup._MAGIC)
    header, *sections = raw.read_bytes().splitlines()
    assert json.loads(header)[0] == "contextdock.attached.backup.v2"
    assert json.loads(sections[-2]) == ["personal_watches", 1]
    raw.write_bytes(b"\n".join([header, *sections[:-2], b'["personal_watches",null]', b""]))
    backup_crypto.seal(raw, broken, _KEY, magic=attached_backup._MAGIC)
    with pytest.raises(ValueError):
        attached_backup.restore(target, broken, _KEY)
    assert not personal.memories(target) and not attention.list_watches(target)
    attached_backup.restore(target, private, _KEY)
    assert attention.list_watches(target) == attention.list_watches(source)
