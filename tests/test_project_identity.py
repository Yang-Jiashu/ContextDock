"""Real directories, real SQLite files, and the public v2 project APIs."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from contextdock import assistant, project_memory, transfer
from contextdock.checkpoint import checkpoint
from contextdock.cli import main
from contextdock.context import Context
from contextdock.project_identity import recover
from contextdock.store import Store


@pytest.fixture
def folders(tmp_path):
    project = tmp_path / "原项目"
    project.mkdir()
    return project, tmp_path / "data"


def seed(path, home):
    store = Store(path, "alice", home=home)
    for i in range(3):
        project_memory.publish(store, f"决策 {i}", kind="decision", request_id=str(i))
    project_memory.change(store, "correct", 1, 1, body="支付失败最多重试两次")
    return store


def test_move_keeps_journal_history_cursor_and_tasks(folders, tmp_path):
    old, home = folders
    first = seed(old, home)
    task = first.create_task("确认支付策略")
    first.write("原始笔记", request_id="stable")
    bundle = tmp_path / "before.json"
    transfer.export_bundle(first, bundle)
    before = project_memory.page(first, memory_id=1)
    new = old.rename(tmp_path / "重命名后")
    other = Store(new, "bob", home=home)
    assert other.path == first.path and other.workspace_id == first.workspace_id
    assert other.project == new.name
    assert project_memory.page(other, memory_id=1) == before
    assert len(project_memory.page(other)["memories"]) == 3
    assert other.list_tasks()["tasks"] == [task]
    assert transfer.import_bundle(other, bundle)["imported"] == 0
    assert len(list(home.glob("*.sqlite3"))) == 1
    reply = Context(new, "bob", home=home).request(
        {"v": 1, "op": "memory_recall", "query": "支付", "scope": first.workspace_id}
    )
    assert reply["result"]["memories"][0]["revision"] == 2
    assert Store(new, "alice", home=home).write("原始笔记", request_id="stable")["id"] == 6
    # A fresh project at the vacated path cannot acquire the moved journal.
    old.mkdir()
    fresh = Store(old, "bob", home=home)
    assert fresh.workspace_id != other.workspace_id and fresh.revision() == 0
    assert not project_memory.page(fresh)["memories"]
    assert Store(new, "alice", home=home).revision() == 6


def test_v200_path_database_is_adopted_in_place(folders, tmp_path):
    root, home = folders
    # No registry and no marker, just a database named as in v2.0.0.
    legacy = hashlib.sha256(os.fsencode(os.path.normcase(str(root.resolve())))).hexdigest()
    source = seed(root, home)
    assert source.path.name == f"{legacy}.sqlite3"
    (home / "project-bindings.db").unlink()
    (root / ".contextdock-id").unlink()
    bound = Store(root, "new", home=home)
    assert bound.path == source.path
    moved = Store(root.rename(tmp_path / "move"), "new", home=home)
    assert moved.workspace_id == source.workspace_id and moved.revision() == 4
    assert project_memory.get(moved, 1)["memory"]["revision"] == 2


def test_copied_marker_requires_explicit_local_link_or_separation(folders, tmp_path, capsys):
    root, home = folders
    first = seed(root, home)
    clone = shutil.copytree(root, tmp_path / "copy")
    flags = ["--project", str(clone), "--home", str(home)]
    assert main([*flags, "memory", "list"]) == 1
    result = capsys.readouterr()
    assert not result.out and "project link" in result.err and "project separate" in result.err
    assert len(list(home.glob("*.sqlite3"))) == 1
    assert main([*flags, "project", "link", "--from", str(tmp_path / "wrong")]) == 1
    capsys.readouterr()
    assert main([*flags, "project", "link", "--from", str(root)]) == 0
    assert json.loads(capsys.readouterr().out)["database"] == str(first.path)
    assert main([*flags, "memory", "list"]) == 0
    assert len(json.loads(capsys.readouterr().out)["result"]["memories"]) == 3
    independent = shutil.copytree(root, tmp_path / "independent")
    assert main(["--project", str(independent), "--home", str(home), "project", "separate"]) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == 0
    assert Store(independent, "bob", home=home).path != first.path
    with pytest.raises(ValueError, match="already"):
        Store(independent, "bob", home=home, link_from=root)
    assert Store(clone, "bob", home=home).workspace_id == first.workspace_id


def test_cross_volume_style_copy_then_delete(folders, tmp_path):
    root, home = folders
    first = seed(root, home)
    new = shutil.copytree(root, tmp_path / "other")
    shutil.rmtree(root)
    with pytest.raises(ValueError, match="cross-volume"):
        Store(new, "bob", home=home)
    restored = Store(new, "bob", home=home, link_from=root)
    assert restored.path == first.path and restored.revision() == 4


def test_marker_must_not_select_files_or_recreate_missing_databases(folders, tmp_path):
    root, home = folders
    marker = root / ".contextdock-id"
    marker.write_text("../../assistant.sqlite3", encoding="ascii")
    with pytest.raises(ValueError, match="marker"):
        Store(root, "alice", home=home)
    assert marker.read_text() == "../../assistant.sqlite3"
    marker.unlink()
    first = seed(root, home)
    value = marker.read_bytes()
    assert not any(str(v).encode() in value for v in (tmp_path, first.path, first.workspace_id))
    marker.unlink()
    with pytest.raises(ValueError, match="marker"):
        Store(root, "alice", home=home)
    marker.write_bytes(value)
    first.path.unlink()
    with pytest.raises(ValueError, match="journal"):
        Store(root, "alice", home=home)
    assert not first.path.exists()


def test_marker_symlink_is_never_followed(folders, tmp_path):
    root, home = folders
    target = tmp_path / "other"
    target.write_bytes(b"b" * 32 + b"\n")
    try:
        (root / ".contextdock-id").symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="marker"):
        Store(root, "reader", home=home)
    assert target.read_bytes() == b"b" * 32 + b"\n"


def test_concurrent_first_open_is_one_identity(folders):
    root, home = folders

    def write(i):
        store = Store(root, f"agent-{i}", home=home)
        store.write(f"update {i}")
        return store.workspace_id

    with ThreadPoolExecutor(8) as pool:
        scopes = list(pool.map(write, range(16)))
    assert len(set(scopes)) == 1
    assert Store(root, "check", home=home).revision() == 16


def test_private_space_and_export_preview_do_not_mark_checkout(folders, tmp_path, capsys):
    root, home = folders
    private = assistant.workspace(None, home)
    assert private.path.name == "assistant.sqlite3"
    assert not (private.root / ".contextdock-id").exists()
    assert not (private.root / "project-bindings.db").exists()
    flags = ["--project", str(root), "--home", str(home)]
    assert main([*flags, "export", str(tmp_path / "notes.json"), "--dry-run"]) == 0
    capsys.readouterr()
    assert not list(root.iterdir())
    first = seed(root, home)
    isolated = Store(root, "alice", home=tmp_path / "different-home")
    assert isolated.revision() == 0 and isolated.workspace_id != first.workspace_id


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_git_marker_stays_out_of_status_and_independent_clone(folders, tmp_path):
    root, home = folders

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True)

    git("init", "-q")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.org",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-qm",
        "init",
    )
    first = seed(root, home)
    assert (root / ".git/contextdock-id").is_file() and not git("status", "--porcelain")
    clone = tmp_path / "clone"
    git("clone", "-q", str(root), str(clone))
    assert Store(clone, "bob", home=home).revision() == 0
    moved = root.rename(tmp_path / "git-renamed")
    sub = moved / "nested"
    sub.mkdir()
    assert Store(sub, "bob", home=home).path == first.path


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_standalone_project_moved_under_git_keeps_its_scope(folders, tmp_path):
    root, home = folders
    original = seed(root, home)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    parent = Store(repo, "parent", home=home)
    parent.write("Parent only")
    moved = root.rename(repo / "standalone")
    sub = moved / "src"
    sub.mkdir()
    ordinary = repo / "ordinary"
    ordinary.mkdir()

    nested = Store(moved, "alice", home=home)
    assert nested.workspace_id == original.workspace_id
    assert project_memory.page(nested) == project_memory.page(original)
    assert Store(sub, "alice", home=home).root == moved.resolve()
    Store(sub, "alice", home=home).write("Nested only")
    assert Store(ordinary, "parent", home=home).path == parent.path
    assert [n["body"] for n in parent.read()["notes"]] == ["Parent only"]
    with pytest.raises(ValueError, match="Git"):
        checkpoint(nested)
    # Git would also discover the enclosing repo through an incomplete .git.
    (moved / ".git").mkdir()
    with pytest.raises(ValueError, match="Git"):
        checkpoint(nested, dry_run=True)
    restored = moved.rename(tmp_path / "outside")
    assert Store(restored, "alice", home=home).read()["notes"][0]["body"] == "Nested only"


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_nested_copy_or_bad_marker_cannot_fall_back_to_git_parent(folders, tmp_path):
    root, home = folders
    original = seed(root, home)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    copy = shutil.copytree(root, repo / "nested")
    with pytest.raises(ValueError, match="Copied project marker"):
        Store(copy, "bob", home=home)
    assert Store(copy, "bob", home=home, link_from=root).path == original.path
    (copy / ".contextdock-id").write_bytes(b"bad marker")
    with pytest.raises(ValueError, match="marker"):
        Store(copy, "bob", home=home)
    assert not (repo / ".git/contextdock-id").exists()


def test_moved_project_without_marker_does_not_silently_start_over(folders, tmp_path):
    root, home = folders
    seed(root, home)
    new = root.rename(tmp_path / "moved")
    marker = new / ".contextdock-id"
    data = marker.read_bytes()
    marker.unlink()
    with pytest.raises(ValueError, match="marker"):
        Store(new, "bob", home=home)
    assert not marker.exists() and len(list(home.glob("*.sqlite3"))) == 1
    marker.write_bytes(data)
    assert Store(new, "bob", home=home).revision() == 4


def test_reserved_name_preview_has_no_persistent_side_effects(folders, tmp_path, capsys):
    root, home = folders
    first = seed(root, home)
    new = root.rename(tmp_path / "moved")
    assert Store(new, "bob", home=home).path == first.path
    root.mkdir()
    flags = ["--home", str(home), "--project", str(root)]
    for _ in range(2):
        assert main([*flags, "export", str(tmp_path / "preview.json"), "--dry-run"]) == 0
        assert json.loads(capsys.readouterr().out)["notes"] == 0
    assert not list(root.iterdir()) and list(home.glob("*.sqlite3")) == [first.path]


def test_explicit_modes_never_reuse_unrelated_legacy_journal(folders, tmp_path):
    root, home = folders
    seed(root, home)
    other = shutil.copytree(root, tmp_path / "other")
    stem = hashlib.sha256(os.fsencode(os.path.normcase(str(other.resolve())))).hexdigest()
    legacy = home / f"{stem}.sqlite3"
    legacy.write_bytes(b"existing data")
    for args in ({"link_from": root}, {"separate": True}):
        with pytest.raises(ValueError, match="already has local data"):
            Store(other, "bob", home=home, **args)
    assert legacy.read_bytes() == b"existing data"


def test_nonwritable_checkout_retains_path_based_access(folders, monkeypatch):
    import errno

    from contextdock import project_identity

    root, home = folders

    def deny(path):
        raise PermissionError(errno.EACCES, "read-only checkout")

    with monkeypatch.context() as patch:
        patch.setattr(project_identity, "_new_marker", deny)
        with pytest.warns(RuntimeWarning, match="path-based"):
            first = seed(root, home)
        assert not list(root.iterdir())
    assert Store(root, "bob", home=home).path == first.path


@pytest.fixture
def legacy_move(folders, tmp_path):
    old, home = folders
    source = seed(old, home)
    source.create_task("部署检查")
    (old / ".contextdock-id").unlink()
    (home / "project-bindings.db").unlink()
    new = old.rename(tmp_path / "新目录 #100%")
    return old, new, home, source


def test_recover_cli_preview_confirmation_and_replay(legacy_move, capsys):
    old, new, home, source = legacy_move
    args = ["--home", str(home), "--project", str(new), "project", "recover", "--from", str(old)]
    before = source.path.read_bytes()
    assert main(args) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview == {
        "dry_run": True,
        "digest": preview["digest"],
        "database": str(source.path),
        "notes": 5,
        "tasks": 1,
        "memories": 3,
        "revisions": 4,
        "replaced_empty_binding": False,
    }
    assert main([*args, "--confirm", "0" * 64]) == 1
    assert "Preview recovery" in capsys.readouterr().err
    assert list(home.iterdir()) == [source.path]
    assert not list(new.iterdir())
    confirm = [*args, "--confirm", preview["digest"]]
    assert main(confirm) == 0
    assert json.loads(capsys.readouterr().out) == {**preview, "dry_run": False}
    assert source.path.read_bytes() == before
    assert main(confirm) == 1
    restored = Store(new, "bob", home=home)
    assert restored.path == source.path and restored.origin_project == old.name
    assert restored.workspace_id == source.workspace_id
    assert restored.list_tasks()["tasks"][0]["title"] == "部署检查"
    assert project_memory.page(restored, memory_id=1) == project_memory.page(source, memory_id=1)


@pytest.mark.parametrize("bound", [False, True])
def test_recover_empty_destination_without_deleting_it(legacy_move, bound):
    old, new, home, source = legacy_move
    previous = Store(new, "bob", home=home)
    if not bound:
        (new / ".contextdock-id").unlink()
        (home / "project-bindings.db").unlink()
    before = previous.path.read_bytes()
    plan = recover(new, home, old)
    assert plan["replaced_empty_binding"] is bound
    recover(new, home, old, confirm=plan["digest"])
    assert Store(new, "bob", home=home).path == source.path
    assert previous.path.read_bytes() == before


def test_recover_refuses_changed_source_or_destination(legacy_move):
    old, new, home, source = legacy_move
    preview = recover(new, home, old)
    source.write("new note")
    with pytest.raises(ValueError, match="outdated"):
        recover(new, home, old, confirm=preview["digest"])
    assert list(home.iterdir()) == [source.path]
    dest = Store(new, "bob", home=home)
    current = recover(new, home, old)
    dest.write("keep this note")
    with pytest.raises(ValueError, match="local data"):
        recover(new, home, old, confirm=current["digest"])
    assert Store(new, "bob", home=home).path == dest.path
    assert dest.revision() == 1 and source.revision() == 6


def test_recover_rejects_claimed_source_and_existing_old_directory(folders, tmp_path):
    old, home = folders
    source = seed(old, home)
    new = tmp_path / "after"
    new.mkdir()
    with pytest.raises(ValueError, match="still exists"):
        recover(new, home, old)
    moved = old.rename(tmp_path / "already moved")
    with pytest.raises(ValueError, match="Already registered"):
        recover(new, home, old)
    assert Store(moved, "alice", home=home).path == source.path
    assert not list(new.iterdir())


def test_recover_rejects_missing_or_personal_journals(legacy_move):
    old, new, home, source = legacy_move
    with pytest.raises(ValueError, match="Missing"):
        recover(new, home, old.with_name("wrong"))
    private = home / "personal"
    private.mkdir()
    with pytest.raises(ValueError, match="private"):
        recover(private, home, old)
    conn = sqlite3.connect(source.path)
    try:
        conn.execute("CREATE TABLE personal_memories(body TEXT)")
    finally:
        conn.close()
    with pytest.raises(ValueError, match="personal"):
        recover(new, home, old)
    assert list(home.glob("*.sqlite3")) == [source.path]
    assert not list(new.iterdir())


def test_recover_rejects_linked_marker_registry_and_journal(legacy_move):
    old, new, home, source = legacy_move
    sibling = home / "second-link"
    sibling.hardlink_to(source.path)
    with pytest.raises(ValueError, match="unlinked"):
        recover(new, home, old)
    sibling.unlink()
    marker = new / ".contextdock-id"
    marker.write_bytes(b"e" * 32 + b"\n")
    sibling.hardlink_to(marker)
    with pytest.raises(ValueError, match="marker"):
        recover(new, home, old)
    sibling.unlink()
    sibling.touch()
    (home / "project-bindings.db").hardlink_to(sibling)
    with pytest.raises(ValueError, match="registry"):
        recover(new, home, old)


def test_recover_refuses_gaps_in_memory_history(legacy_move):
    old, new, home, source = legacy_move
    with source._transaction(write=True) as db:
        db.execute("DELETE FROM project_memory_versions WHERE memory_id=1 AND revision=1")
    with pytest.raises(ValueError, match="memory history"):
        recover(new, home, old)
    assert not list(new.iterdir())


def test_recover_after_failed_first_registration(legacy_move):
    old, new, home, source = legacy_move
    registry = home / "project-bindings.db"
    registry.touch()
    preview = recover(new, home, old)
    assert registry.stat().st_size == 0
    recover(new, home, old, confirm=preview["digest"])
    assert Store(new, "alice", home=home).path == source.path
