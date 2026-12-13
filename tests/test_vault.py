"""Opt-in encrypted personal storage with no mutable plaintext SQLite sidecar."""

import getpass
import os
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from contextdock import assistant, backup, cli, goals, personal, remote, vault, worker

_PASSWORD = "for testing only"
_SECRET = "私人日记 — 不应出现在文件中"


@pytest.fixture
def quick_kdf(monkeypatch):
    # Keep repeated negative-path tests cheap. The cross-process test uses the
    # production KDF in both the parent and the independent Python process.
    real = vault.Scrypt

    def faster(salt, length, n, r, p):
        assert (len(salt), length, n, r, p) == (16, 32, 2**17, 8, 1)
        return real(salt=salt, length=length, n=2**10, r=r, p=p)

    monkeypatch.setattr(vault, "Scrypt", faster)


def test_explicit_encrypted_space_and_session_lock(quick_kdf, tmp_path, monkeypatch):
    cwd = tmp_path / "working"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    assert not vault.exists(tmp_path)
    with pytest.raises(ValueError):
        vault.open_workspace(tmp_path, _PASSWORD)
    with pytest.raises(ValueError, match="12"):
        vault.open_workspace(tmp_path, "short", create=True)
    assert not vault.exists(tmp_path)
    store = vault.open_workspace(tmp_path, _PASSWORD, create=True)
    assert vault.exists(tmp_path)
    assert store.isolated and store.path.suffix == ".cdvault"
    if os.name == "posix":
        assert not store.path.stat().st_mode & 0o077
    # SQLite 3.37 on Jammy names deserialized memdb handles "x". Newer
    # releases return an empty name. Compare with an independent in-memory
    # round trip and check that neither handle creates a file in the cwd.
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.execute("CREATE TABLE marker (id INTEGER)")
        reference.deserialize(reference.serialize())
        memdb = reference.execute("PRAGMA database_list").fetchone()
        assert memdb[2] in ("", "x")
    with store._transaction() as db:
        assert tuple(db.execute("PRAGMA database_list").fetchone()) == memdb
        assert db.execute("PRAGMA temp_store").fetchone()[0] == 2
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "memory"
    before = store.path.read_bytes()
    store.write(_SECRET)
    after = store.path.read_bytes()
    nonce = slice(vault._PREFIX, vault._HEADER)
    assert before[nonce] != after[nonce]
    assert store.read()["notes"][0]["body"] == _SECRET
    assert store.path.read_bytes() == after
    store.close()
    with pytest.raises(ValueError, match="locked"):
        store.read()
    with pytest.raises(ValueError, match="already exists"):
        vault.open_workspace(tmp_path, _PASSWORD, create=True)
    with pytest.raises(ValueError, match="Incorrect"):
        vault.open_workspace(tmp_path, "wrong password")
    assert store.path.read_bytes() == after
    restored = vault.open_workspace(tmp_path, _PASSWORD)
    assert restored.read()["notes"][0]["body"] == _SECRET
    for file in store.path.parent.iterdir():
        assert file.name in ("assistant.cdvault", "assistant.cdvault.lock")
        data = file.read_bytes()
        assert _SECRET.encode() not in data and _PASSWORD.encode() not in data
        assert b"SQLite format 3" not in data
    damaged = bytearray(after)
    damaged[-1] ^= 1
    store.path.write_bytes(damaged)
    with pytest.raises(ValueError, match="damaged"):
        restored.write("not allowed")
    assert store.path.read_bytes() == damaged
    assert not list(cwd.iterdir())


def test_failed_transactions_never_publish_and_never_leak(quick_kdf, tmp_path, monkeypatch):
    store = vault.open_workspace(tmp_path, _PASSWORD, create=True)
    raw = store.path.read_bytes()
    with pytest.raises(RuntimeError), store._transaction(write=True) as db:
        store._add(db, _SECRET, "note", [])
        raise RuntimeError("abort")
    assert store.path.read_bytes() == raw

    def full(src, dest):
        assert dest == store.path and _SECRET.encode() not in Path(src).read_bytes()
        raise OSError("disk full")

    monkeypatch.setattr(vault.os, "replace", full)
    with pytest.raises(ValueError, match="Cannot save"):
        store.write(_SECRET)
    assert store.path.read_bytes() == raw
    assert not store.read()["notes"]
    assert len(list(store.path.parent.iterdir())) == 2


def test_selective_copy_leaves_original_plain_workspace_untouched(quick_kdf, tmp_path):
    phone = assistant.workspace(None, tmp_path)
    phone.write("before import")
    personal.remember(phone, body=_SECRET, request_id="memory")
    goals.create(phone, title="测试", steps=[{"title": "第一步", "due_at": None}], request_id="g")
    original = phone.path.read_bytes()
    with pytest.raises(ValueError, match="Import"):
        vault.open_workspace(tmp_path, _PASSWORD, import_existing=True)
    with pytest.raises(ValueError, match="--vault"):
        backup.create(tmp_path, tmp_path / "personal.cdvault")
    encrypted = vault.open_workspace(tmp_path, _PASSWORD, create=True, import_existing=True)
    assert phone.workspace_id != encrypted.workspace_id
    assert personal.memories(phone) == personal.memories(encrypted)
    assert goals.snapshot(phone) == goals.snapshot(encrypted)
    encrypted.write("after import")
    assert phone.path.read_bytes() == original
    assert phone.read()["revision"] == 1 and encrypted.read()["revision"] == 2
    with pytest.raises(ValueError):
        vault.open_workspace(tmp_path, _PASSWORD, create=True, import_existing=True)
    assert phone.path.read_bytes() == original

    fresh = tmp_path / "invalid-import"
    invalid = assistant.workspace(None, fresh)
    with invalid._transaction(write=True) as db:
        db.execute("CREATE TABLE unknown(value TEXT)")
    with pytest.raises(ValueError, match="tables"):
        vault.open_workspace(fresh, _PASSWORD, create=True, import_existing=True)
    assert not vault.exists(fresh)


def test_locked_backup_and_authenticated_restore_strip_unfinished_work(quick_kdf, tmp_path):
    phone = vault.open_workspace(tmp_path, _PASSWORD, create=True)
    task = phone.create_task("unfinished task", to_agent="writer")
    phone.write(_SECRET)
    with phone._transaction(write=True) as db:
        db.execute("CREATE TABLE worker_leases(agent, engine, token, expires)")
        db.execute("INSERT INTO worker_leases VALUES('writer','codex','sensitive',5000000000)")
        db.execute(
            "INSERT INTO dispatches VALUES(?,?,'phone',5000000000)",
            (task["id"], task["revision"]),
        )
    phone.close()
    copy = tmp_path / "copy.cdvault"
    fresh = tmp_path / "new"
    assert vault.backup(tmp_path, copy) == {"path": str(copy)}
    assert copy.read_bytes() == phone.path.read_bytes()
    with pytest.raises(ValueError, match="exists"):
        vault.backup(tmp_path, copy)
    with pytest.raises(ValueError, match="Incorrect"):
        vault.restore(fresh, copy, "wrong")
    assert not vault.exists(fresh)
    result = vault.restore(fresh, copy, _PASSWORD)
    saved = vault.open_workspace(fresh, _PASSWORD)
    assert result == {"path": str(saved.path)}
    assert saved.read()["notes"][0]["body"] == _SECRET
    assert saved.path.read_bytes() != copy.read_bytes()
    with saved._transaction() as db:
        assert not worker.active_workers(db)
        assert not db.execute("SELECT * FROM dispatches").fetchone()
    with pytest.raises(ValueError, match="exists"):
        vault.restore(fresh, copy, _PASSWORD)


def test_workers_use_same_encrypted_space(quick_kdf, tmp_path, monkeypatch):
    phone = vault.open_workspace(tmp_path, _PASSWORD, create=True)
    monkeypatch.setattr(worker, "_command", lambda *args: ["dummy"])
    monkeypatch.setattr(worker, "_answer", lambda *args: _SECRET)
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.02)
    with worker.worker_group(phone, ["codex=a", "claude=b"]) as alive:
        for label, engine in [("a", "codex"), ("b", "claude")]:
            task = phone.create_task("Check spec", to_agent=label)
            phone.route_task(task["id"], task["revision"], device="test", engine=engine)
        deadline = time.monotonic() + 5
        while len(phone.list_tasks(status="done")["tasks"]) != 2:
            assert alive() and time.monotonic() < deadline
            time.sleep(0.02)
    assert {t["owner"]: t["summary"] for t in phone.read()["tasks"]} == {"a": _SECRET, "b": _SECRET}
    assert not (phone.path.parent / "assistant.sqlite3").exists()
    assert _SECRET.encode() not in phone.path.read_bytes()


def test_serialized_writes_across_handles_and_processes(tmp_path):
    phone = vault.open_workspace(tmp_path, _PASSWORD, create=True)
    viewer = vault.open_workspace(tmp_path, _PASSWORD)
    script = """
from contextdock import vault
import sys
client = vault.open_workspace(sys.argv[1], input())
print("ready", flush=True)
input()
for i in range(12):
    client.write(f"other {i}")
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        child.stdin.write(_PASSWORD + "\n")
        child.stdin.flush()
        assert child.stdout.readline().strip() == "ready"
        child.stdin.write("\n")
        child.stdin.flush()
        with ThreadPoolExecutor(max_workers=4) as pool:
            writes = [pool.submit((phone, viewer)[i % 2].write, f"local {i}") for i in range(24)]
            for future in writes:
                future.result(timeout=15)
        assert child.wait(timeout=15) == 0
    assert viewer.read()["revision"] == phone.read()["revision"] == 36


def test_no_plaintext_fallback_when_sqlite_unsupported(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite3, "Connection", object)
    with pytest.raises(ValueError, match="SQLite"):
        vault.open_workspace(tmp_path, _PASSWORD, create=True)
    assert not list(tmp_path.iterdir())


def test_cli_encrypted_session_lifecycle_and_copy(quick_kdf, tmp_path, monkeypatch, capsys):
    opened = []

    def serve(store, **options):
        opened.append(store)
        if len(opened) == 1:
            store.write(_SECRET)
        else:
            assert store.read()["notes"][0]["body"] == _SECRET

    monkeypatch.setattr(remote, "serve_remote", serve)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: _PASSWORD)
    home = ["--home", str(tmp_path)]
    new = ["--home", str(tmp_path / "new")]
    target = str(tmp_path / "session.cdvault")
    assert cli.main(home + ["personal", "--import-existing"]) != 0
    assert cli.main(home + ["personal", "--vault"]) != 0
    assert cli.main(home + ["personal", "--create-vault"]) == 0
    with pytest.raises(ValueError, match="locked"):
        opened[0].read()
    assert cli.main(home + ["backup", "--vault", target]) == 0
    assert cli.main(new + ["restore", "--vault", target]) == 0
    assert cli.main(new + ["personal", "--vault"]) == 0
    assert len(opened) == 2
    output = repr(capsys.readouterr())
    assert _SECRET not in output and _PASSWORD not in output


def test_desktop_owner_shares_vault_without_plaintext_fallback(quick_kdf, tmp_path, monkeypatch):
    from contextdock import desktop

    opened = []

    def serve(store, **options):
        opened.append(store)
        if options["edit"]:
            store.write(_SECRET)
        else:
            assert store.read()["notes"][0]["body"] == _SECRET

    monkeypatch.setattr(remote, "serve_remote", serve)

    def session(**options):
        owner = desktop._Session(
            local=not options.get("read_only"), engines=[], lang="en", home=tmp_path, **options
        )
        owner.thread.start()
        owner.thread.join(timeout=8)
        assert not owner.thread.is_alive() and owner.unlock is None
        return owner

    owner = session(unlock={"passphrase": _PASSWORD, "create": True})
    assert owner.events.get_nowait() == ("ended", None)
    viewer = session(read_only=True, shared=owner.vault_store)
    assert viewer.events.get_nowait() == ("ended", None)
    assert opened == [owner.vault_store, owner.vault_store]
    owner.lock_vault()
    with pytest.raises(ValueError, match="locked"):
        opened[0].read()
    failed = session(unlock={"passphrase": "wrong passphrase"})
    assert failed.events.get_nowait()[1] and len(opened) == 2
    assert not (tmp_path / "personal" / "assistant.sqlite3").exists()
