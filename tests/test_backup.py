"""Portable, private and non-replayable personal snapshots."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from contextdock import (
    assistant,
    backup,
    cli,
    conversations,
    goals,
    ollama,
    personal,
    reminders,
    worker,
)
from contextdock.store import Store


def test_move_goals_memories_and_chats_without_reauthorizing_work(tmp_path, monkeypatch):
    home = tmp_path / "source"
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(home))
    phone = assistant.workspace(None, None)
    agent = Store(phone.root, "writer", home=phone.root, isolated=True)
    file = tmp_path / "我的助理 100% #1.contextdock"
    fresh = tmp_path / "destination"
    memory = personal.remember(phone, body="短回复", request_id="save")
    forgotten = personal.remember(phone, body="private-forgotten", request_id="forget")
    personal.forget(phone, memory_id=forgotten["id"])
    goal = goals.create(
        phone, title="计划", steps=[{"title": "开始", "due_at": None}], request_id="goal"
    )
    removed = reminders.add(phone, title="private-removed", request_id="removed")
    reminders.remove(phone, item_id=removed["id"])
    model = ollama.Model("private-model:8b", "c" * 64)
    with worker._lease(agent, "ollama", model=model) as (_, token):
        for state in ("done", "claimed", "pending"):
            fields = {
                "agent": "writer",
                "text": state,
                "memory_ids": [memory["id"]],
                "thread_id": None,
                "lang": "zh",
            }
            if state == "pending":
                fields["step"] = {"goal_id": goal["id"], "item_id": goal["items"][0]}
            draft = conversations.preview(phone, **fields)
            result = conversations.send(
                phone, **fields, request_id=state, device="private-device", digest=draft["digest"]
            )
            if state != "pending":
                assert agent.claim_dispatch(token=token)
                if state == "done":
                    agent.change_task(result["task_id"], "finish", "完成")
        report = backup.create(None, file)
        assert report["tasks"] == 3 and report["memories"] == report["todos"] == 1
        assert report["path"] == str(file.resolve())
        if os.name == "posix":
            assert not file.stat().st_mode & 0o077
        data = file.read_bytes()
        for hidden in [
            token,
            "private-device",
            "private-model",
            "private-forgotten",
            "private-removed",
        ]:
            assert hidden.encode() not in data
        with phone._transaction() as db:
            assert worker.active_workers(db) == {"writer"}
            assert db.execute("SELECT COUNT(*) FROM dispatches").fetchone()[0] == 1
            assert (
                db.execute("SELECT COUNT(*) FROM tasks WHERE status='claimed'").fetchone()[0] == 1
            )

    report2 = backup.restore(fresh, file)
    clone = assistant.workspace(None, fresh)
    assert report2 == {**report, "path": str(clone.path)}
    assert file.read_bytes() == data
    assert personal.memories(clone) == personal.memories(phone)
    assert goals.snapshot(clone) == goals.snapshot(phone)
    turns = [thread["turns"][0] for thread in conversations.history(clone)]
    assert [turn["status"] for turn in turns] == ["expired", "expired", "done"]
    assert turns[-1]["answer"] == "完成"
    with clone._transaction() as db:
        assert not worker.active_workers(db)
        assert not db.execute("SELECT * FROM dispatches").fetchone()
        assert db.execute("SELECT count(*) FROM personal_step_runs").fetchone()[0] == 1
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    new_agent = Store(clone.root, "writer", home=clone.root, isolated=True)
    assert new_agent.claim_dispatch() is None
    with worker._lease(new_agent, "ollama", model=model) as (_, new_token):
        assert new_agent.claim_dispatch(token=new_token) is None
    with pytest.raises(ValueError):
        personal.remember(clone, body="private-forgotten", request_id="forget")
    assert personal.remember(clone, body="new", request_id="new")["id"] > forgotten["id"]
    reminders.set_done(clone, item_id=goal["items"][0], done=True)
    assert goals.list_goals(clone)[0]["completed"]
    backup.create(fresh, tmp_path / "second.contextdock")


def test_backup_includes_committed_wal_but_not_uncommitted_changes(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    file = tmp_path / "snapshot"
    with closing(sqlite3.connect(phone.path)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        writer.execute("PRAGMA wal_autocheckpoint=0")
        phone.write("committed")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE notes SET body='pending'")
        backup.create(tmp_path, file)
        writer.rollback()
    with closing(sqlite3.connect(file)) as db:
        assert db.execute("SELECT body FROM notes").fetchall() == [("committed",)]


def test_cli_refuses_project_and_existing_databases(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "source"))
    file = tmp_path / "test.contextdock"
    assert cli.main(["backup", str(file)]) != 0
    assert not file.exists() and not (tmp_path / "source").exists()
    store = assistant.workspace(None, None)
    store.write("private contents")
    assert cli.main(["--project", str(tmp_path), "backup", str(file)]) != 0
    assert not file.exists()
    assert cli.main(["backup", str(file)]) == 0
    original = file.read_bytes()
    assert cli.main(["backup", str(file)]) != 0
    assert cli.main(["restore", str(file)]) != 0
    assert file.read_bytes() == original
    dest = tmp_path / "new"
    assert cli.main(["--home", str(dest), "restore", str(file)]) == 0
    assert cli.main(["--home", str(dest), "restore", str(file)]) != 0
    assert "private contents" not in repr(capsys.readouterr())


@pytest.mark.parametrize(
    "bad", ["raw", "corrupt", "foreign", "trigger", "active", "schema", "version", "sidecar"]
)
def test_restore_refuses_unrecognized_or_live_files(tmp_path, bad):
    phone = assistant.workspace(None, tmp_path)
    phone.write("hello")
    file = tmp_path / "snapshot"
    fresh = tmp_path / "fresh"
    backup.create(tmp_path, file)
    if bad == "raw":
        file = phone.path
    elif bad == "corrupt":
        file.write_bytes(b"corrupt")
    elif bad == "sidecar":
        Path(str(file) + "-wal").touch()
    else:
        with closing(sqlite3.connect(file)) as db:
            db.execute(
                {
                    "foreign": "PRAGMA application_id=123",
                    "version": "PRAGMA user_version=9",
                    "active": "INSERT INTO dispatches VALUES (1,1,'device',5000000000)",
                    "schema": "ALTER TABLE notes ADD COLUMN future TEXT",
                    "trigger": "CREATE TRIGGER unwanted AFTER INSERT ON notes BEGIN DELETE FROM tasks; END",
                }[bad]
            )
            db.commit()
    with pytest.raises(ValueError):
        backup.restore(fresh, file)
    assert not (fresh / "personal" / "assistant.sqlite3").exists()


def test_never_replace_a_concurrently_created_destination(tmp_path, monkeypatch):
    assistant.workspace(None, tmp_path)
    file = tmp_path / "snapshot"
    backup.create(tmp_path, file)
    fresh = tmp_path / "fresh"
    link = os.link

    def racing_link(source, destination):
        destination.write_bytes(b"concurrent")
        link(source, destination)

    monkeypatch.setattr(backup.os, "link", racing_link)
    with pytest.raises(ValueError, match="already exists"):
        backup.restore(fresh, file)
    dest = fresh / "personal" / "assistant.sqlite3"
    assert dest.read_bytes() == b"concurrent"
    assert list(dest.parent.iterdir()) == [dest]


def test_busy_destination_and_failed_publication_leave_no_partial_file(tmp_path, monkeypatch):
    assistant.workspace(None, tmp_path)
    file = tmp_path / "snapshot"
    backup.create(tmp_path, file)
    fresh = tmp_path / "fresh"
    folder = fresh / "personal"
    folder.mkdir(parents=True)
    sidecar = folder / "assistant.sqlite3-journal"
    sidecar.write_bytes(b"recovery")
    with pytest.raises(ValueError):
        backup.restore(fresh, file)
    assert sidecar.read_bytes() == b"recovery"
    sidecar.unlink()

    def fail(source, destination):
        raise OSError("no space")

    monkeypatch.setattr(backup.os, "link", fail)
    with pytest.raises(ValueError):
        backup.restore(fresh, file)
    assert not list(folder.iterdir())


def test_no_redirect_through_a_link(tmp_path):
    assistant.workspace(None, tmp_path)
    file = tmp_path / "snapshot"
    backup.create(tmp_path, file)
    other = tmp_path / "elsewhere"
    other.mkdir()
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    try:
        (fresh / "personal").symlink_to(other, target_is_directory=True)
        (tmp_path / "alias").symlink_to(file)
    except OSError:
        pytest.skip("No symlink support")
    with pytest.raises(ValueError):
        backup.restore(fresh, file)
    with pytest.raises(ValueError):
        backup.restore(other, tmp_path / "alias")
    assert not list(other.iterdir())
