"""Private project companion migrations are explicit, authenticated and non-merging."""

import io
import json
import os

import pytest

from contextdock import (
    assistant,
    attached_backup,
    backup,
    backup_crypto,
    cli,
    conversations,
    goals,
    memory_lifecycle,
    memory_links,
    personal,
    project_backup,
    project_memory,
    reminders,
    transfer,
    worker,
)
from contextdock.store import Store

_KEY = "private migration test passphrase"
_SHARED = "shared project test passphrase"
_PRIVATE = "仅保存在项目助手中的私密资料"
_TODO = "私人复核计划"


@pytest.fixture(autouse=True)
def fast_kdf(monkeypatch):
    # The project and personal archive suites exercise the production KDF.
    original = backup_crypto.Scrypt

    def faster(**kwargs):
        assert kwargs["n"] == 2**17
        return original(**{**kwargs, "n": 2**10})

    monkeypatch.setattr(backup_crypto, "Scrypt", faster)


def _store(tmp_path, machine):
    folder = tmp_path / machine / "same-name"
    folder.mkdir(parents=True, exist_ok=True)
    return assistant.workspace(folder, tmp_path / machine / "state")


def _pair(tmp_path, store):
    project, private = tmp_path / "shared.cdenc", tmp_path / "assistant.cdenc"
    project_backup.save(store, project, _SHARED)
    attached_backup.save(store, private, _KEY)
    return project, private


def test_three_separate_migrations_preserve_each_scope(tmp_path):
    attached, target = _store(tmp_path, "old"), _store(tmp_path, "new")
    global_space = assistant.workspace(None, attached.path.parent)
    personal.remember(global_space, body="global only", request_id="global")
    personal.remember(attached, body=_PRIVATE, request_id="local")
    reminders.add(attached, title=_TODO, request_id="todo")
    attached.write("shared notes")
    project_memory.publish(attached, "shared rule", kind="decision")
    ordinary = tmp_path / "global.cdenc"
    backup.create(attached.path.parent, ordinary, passphrase=_KEY)
    project, private = _pair(tmp_path, attached)
    assert _PRIVATE.encode() not in private.read_bytes()
    if os.name == "posix":
        assert not private.stat().st_mode & 0o077

    plain = tmp_path / "shared.contents"
    backup_crypto.unseal(project, plain, _SHARED, magic=project_backup._MAGIC)
    public = tmp_path / "review.json"
    transfer.export_bundle(attached, public)
    for item in (plain, public):
        assert (
            _PRIVATE.encode() not in item.read_bytes() and _TODO.encode() not in item.read_bytes()
        )
    companion = tmp_path / "private.contents"
    backup_crypto.unseal(private, companion, _KEY, magic=attached_backup._MAGIC)
    assert _PRIVATE.encode() in companion.read_bytes()
    for text in (b"shared rule", b"shared notes", b"global only"):
        assert text not in companion.read_bytes()

    backup.restore(target.path.parent, ordinary, passphrase=_KEY)
    project_backup.restore(target, project, _SHARED)
    shared_before = target.read()
    assert personal.memories(target) == []
    assert goals.snapshot(target) == ([], [])
    preview = attached_backup.restore(target, private, _KEY, dry_run=True)
    assert preview["memories"] == preview["todos"] == 1
    assert _PRIVATE not in str(preview)
    assert personal.memories(target) == []
    assert attached_backup.restore(target, private, _KEY) == {**preview, "dry_run": False}
    assert personal.memories(target) == personal.memories(attached)
    assert goals.snapshot(target) == goals.snapshot(attached)
    assert target.read() == shared_before
    assert project_memory.page(target)["memories"] == project_memory.page(attached)["memories"]
    assert personal.memories(assistant.workspace(None, target.path.parent)) == personal.memories(
        global_space
    )
    with pytest.raises(ValueError, match="already"):
        attached_backup.restore(target, private, _KEY)
    assert target.read() == shared_before


def test_turns_tombstones_and_goal_links_survive_without_task_replay(tmp_path):
    phone, target = _store(tmp_path, "old"), _store(tmp_path, "new")
    author = Store(phone.root, "writer", home=phone.path.parent)
    goal = goals.create(
        phone, title="goal", steps=[{"title": "one", "due_at": None}], request_id="g"
    )
    saved = personal.remember(phone, body="short", request_id="a")
    memory_lifecycle.revise(
        phone,
        memory_id=saved["id"],
        expected_revision=1,
        body="shorter",
        kind="preference",
        valid_until=None,
    )
    with worker._lease(author, "codex") as (_, token):
        fields = {
            "agent": "writer",
            "text": "Review",
            "thread_id": None,
            "lang": "en",
            "memory_ids": [saved["id"]],
            "step": {"goal_id": goal["id"], "item_id": goal["items"][0]},
        }
        draft = conversations.preview(phone, **fields)
        sent = conversations.send(
            phone, **fields, digest=draft["digest"], request_id="turn", device="local"
        )
        task = sent["task_id"]
        assert author.claim_dispatch(token=token)
        author.change_task(task, "finish", "Reviewed")
        source = personal.remember(phone, body="reviewed", request_id="b", source_task_id=task)
        memory_links.link(
            phone,
            source=saved["id"],
            target=source["id"],
            kind="supports",
            source_revision=2,
            target_revision=1,
        )
        gone = personal.remember(phone, body="forget", request_id="c")
        personal.forget(phone, memory_id=gone["id"])
        pending = phone.create_task("In progress")
        author.change_task(pending["id"], "claim")
        project, private = _pair(tmp_path, phone)
    assert project_backup.restore(target, project, _SHARED)["reopened"] == 1
    attached_backup.restore(target, private, _KEY)
    assert conversations.history(target) == conversations.history(phone)
    assert goals.snapshot(target) == goals.snapshot(phone)
    assert memory_lifecycle.history(target, memory_id=saved["id"]) == memory_lifecycle.history(
        phone, memory_id=saved["id"]
    )
    assert personal.memory_source(target, memory_id=source["id"])["answer"] == "Reviewed"
    with pytest.raises(ValueError):
        personal.remember(target, body="forget", request_id="c")
    assert personal.remember(target, body="new", request_id="d")["id"] > gone["id"]
    with target._transaction() as db:
        assert db.execute("SELECT count(*) FROM personal_memory_links").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM personal_step_runs").fetchone()[0] == 1
        assert not worker.active_workers(db)
        assert not db.execute("SELECT 1 FROM dispatches").fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchone()


@pytest.mark.parametrize(
    "failure",
    [
        "same-name",
        "unrestored",
        "changed",
        "busy",
        "conflict",
        "tamper",
        "password",
        "archive",
        "legacy",
        "broken",
    ],
)
def test_wrong_targets_and_broken_archives_leave_no_partial_rows(tmp_path, failure):
    phone, target = _store(tmp_path, "original"), _store(tmp_path, "new")
    personal.remember(phone, body=_PRIVATE, request_id="local")
    reminders.add(phone, title=_TODO, request_id="todo")
    project, private = _pair(tmp_path, phone)
    key = _KEY
    if failure == "same-name":
        project = tmp_path / "other.cdenc"
        project_backup.save(_store(tmp_path, "unrelated"), project, _SHARED)
    if failure == "legacy":
        old = tmp_path / "old"
        backup_crypto.unseal(project, old, _SHARED, magic=project_backup._MAGIC)
        old.write_bytes(
            b'["contextdock.project.backup.v1","same-name"]\n' + old.read_bytes().split(b"\n", 1)[1]
        )
        project = tmp_path / "v1.cdenc"
        backup_crypto.seal(old, project, _SHARED, magic=project_backup._MAGIC)
    if failure != "unrestored":
        project_backup.restore(target, project, _SHARED)
    if failure == "changed":
        target.write("new progress")
    elif failure == "busy":
        with target._transaction(write=True) as db:
            db.execute("CREATE TABLE worker_leases(agent, token, engine, expires)")
    elif failure == "conflict":
        reminders.add(target, title="keep this", request_id="existing")
    elif failure == "tamper":
        private.write_bytes(private.read_bytes()[:-1])
    elif failure == "password":
        key = "the wrong passphrase"
    elif failure == "archive":
        private, key = project, _SHARED
    elif failure == "broken":
        raw = tmp_path / "raw"
        backup_crypto.unseal(private, raw, _KEY, magic=attached_backup._MAGIC)
        raw.write_bytes(raw.read_bytes() + b"trailing")
        private = tmp_path / "broken.cdenc"
        backup_crypto.seal(raw, private, _KEY, magic=attached_backup._MAGIC)
    before = target.read(), goals.snapshot(target)
    with pytest.raises(ValueError):
        attached_backup.restore(target, private, key)
    assert (target.read(), goals.snapshot(target)) == before
    with target._transaction() as db:
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='personal_memories'"
        ).fetchone()


def test_cli_explicit_project_pipe_no_private_preview_or_empty_registration(
    tmp_path, monkeypatch, capsys
):
    source = _store(tmp_path, "old")
    private = tmp_path / "secret.cdenc"
    shared = tmp_path / "shared.cdenc"
    personal.remember(source, body=_PRIVATE, request_id="saved")
    project_backup.save(source, shared, _SHARED)

    def run(root, home, op, *flags, ok=True):
        monkeypatch.setattr("sys.stdin", io.StringIO(_KEY + "\n"))
        scope = ["--project", str(root)] if root else []
        code = cli.main(
            [
                "--home",
                str(home),
                *scope,
                op,
                "--attached",
                str(private),
                "--passphrase-stdin",
                *flags,
            ]
        )
        result = capsys.readouterr()
        assert code == (0 if ok else 1), result
        assert _PRIVATE not in repr(result) and _KEY not in repr(result)
        return json.loads(result.out) if ok else None

    run(None, source.path.parent, "backup", ok=False)
    assert not private.exists()
    assert run(source.root, source.path.parent, "backup")["memories"] == 1
    run(source.root, source.path.parent, "backup", ok=False)
    dest, home = tmp_path / "renamed", tmp_path / "new-state"
    dest.mkdir()
    run(dest, home, "restore", ok=False)
    assert not home.exists() and not list(dest.iterdir())
    target = assistant.workspace(dest, home)
    project_backup.restore(target, shared, _SHARED)
    assert run(dest, home, "restore", "--dry-run")["dry_run"]
    assert not personal.memories(target)
    assert not run(dest, home, "restore")["dry_run"]
    assert personal.memories(target) == personal.memories(source)


def test_no_isolated_or_nonassistant_access(tmp_path):
    phone = _store(tmp_path, "old")
    for store in (
        assistant.workspace(None, tmp_path / "home"),
        Store(phone.root, "editor", home=phone.path.parent),
    ):
        with pytest.raises(ValueError, match="attached"):
            attached_backup.save(store, tmp_path / "out.cdenc", _KEY)
    assert not (tmp_path / "out.cdenc").exists()
