"""Real SQLite transactions and independent CLI processes against one project."""

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from contextdock import assistant, project_memory, store
from contextdock.store import Store


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("CONTEXTDOCK_JOURNAL_MODE", raising=False)
    root = tmp_path / "Project 共享"
    root.mkdir()
    return Store(root, "first", home=tmp_path / "home")


def cli(project, *args):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "contextdock",
            "--home",
            str(project.path.parent),
            "--project",
            str(project.root),
            "--agent",
            "peer",
            *args,
        ],
        check=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "PYTHONPATH": str(Path(store.__file__).resolve().parents[1]),
        },
        cwd=project.root,
        timeout=22,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_project_read_connections_are_query_only(project):
    for write in (True, False):
        with project._transaction(write=write) as db:
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
            assert db.execute("PRAGMA query_only").fetchone()[0] == int(not write)
            assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            if not write:
                with pytest.raises(sqlite3.OperationalError, match="readonly"):
                    db.execute("DELETE FROM tasks")


def test_cli_reads_while_journal_and_registry_are_locked(project):
    task = project.create_task("Review")
    project_memory.publish(project, "Check permissions first", kind="decision")
    registry = project.path.parent / "project-bindings.db"
    with closing(sqlite3.connect(registry)) as index, project._transaction(write=True) as db:
        # BEGIN IMMEDIATE excludes any competing writer. Both CLI processes
        # must finish before the locks are released and see only committed data.
        index.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE tasks SET title='Uncommitted'")
        assert json.loads(cli(project, "task", "list"))["tasks"] == [task]
        summary = cli(project, "brief")
        assert "Check permissions first" in summary
        assert "Uncommitted" not in summary
        db.rollback()


def test_overlapping_cli_task_writes_during_snapshot(project):
    with project._transaction() as reader:
        assert reader.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0
        with ThreadPoolExecutor(4) as pool:
            futures = [pool.submit(cli, project, "task", "create", f"Test {i}") for i in range(4)]
            tasks = [json.loads(f.result()) for f in futures]
        assert sorted(t["id"] for t in tasks) == [1, 2, 3, 4]
        assert reader.execute("SELECT count(*) FROM tasks").fetchone()[0] == 0
    assert len(project.list_tasks()["tasks"]) == project.revision() == 4


def test_writer_timeout_is_bounded_and_retryable(project, monkeypatch):
    monkeypatch.setattr(store, "_BUSY_SECONDS", 0.05)
    with (
        project._transaction(write=True),
        pytest.raises(sqlite3.OperationalError, match="Journal busy"),
    ):
        project.create_task("Retry", request_id="once")
    assert project.revision() == 0
    assert project.create_task("Retry", request_id="once")["id"] == 1


def test_mode_migration_on_write_does_not_modify_existing_journal_on_read(project, monkeypatch):
    root, home = project.root, project.path.parent
    monkeypatch.setenv("CONTEXTDOCK_JOURNAL_MODE", "delete")
    Store(root, "old", home=home).write("Before")
    monkeypatch.delenv("CONTEXTDOCK_JOURNAL_MODE")
    reopened = Store(root, "next", home=home)
    assert reopened.revision() == 1
    with reopened._transaction() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    reopened.write("After")
    with reopened._transaction() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert reopened.revision() == 2


def test_personal_storage_retains_rollback_journal(tmp_path):
    private = assistant.workspace(None, tmp_path)
    with private._transaction() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"


def test_preview_closed_and_live_wal(project, tmp_path):
    project.write("Committed")
    home = project.path.parent
    original = {file.name: file.read_bytes() for file in home.iterdir()}

    def preview(scratch):
        scratch.mkdir()
        copy = Store(project.root, "peer", home=home, project_preview=scratch)
        assert copy.path.parent == scratch and copy.revision() == 1

    preview(tmp_path / "closed")
    assert {file.name: file.read_bytes() for file in home.iterdir()} == original
    with project._transaction(write=True) as db:
        project._add(db, "Uncommitted", "note", [])
        preview(tmp_path / "live")
        db.rollback()
    assert {file.name: file.read_bytes() for file in home.iterdir()} == original


def test_unsupported_schema_is_never_switched_to_wal(project):
    with closing(sqlite3.connect(project.path)) as db:
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("PRAGMA user_version=88")
    prior = project.path.read_bytes()
    with pytest.raises(ValueError, match="Unknown schema"):
        Store(project.root, "peer", home=project.path.parent)
    assert project.path.read_bytes() == prior


def test_bad_mode_rejected_before_registration(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_JOURNAL_MODE", "off")
    with pytest.raises(ValueError, match="wal or delete"):
        Store(tmp_path, "bad", home=tmp_path / "invalid")
    assert not list(tmp_path.iterdir())
