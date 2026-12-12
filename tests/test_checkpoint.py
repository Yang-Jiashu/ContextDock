import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

import contextdock.checkpoint as git_status
from contextdock.checkpoint import checkpoint, watch
from contextdock.store import Store

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git required")


def git(root: Path, *args):
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "journals"))
    root = tmp_path / "仓库"
    root.mkdir()
    git(root, "init")
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    (root / "main.py").write_text("initial\n")
    git(root, "add", "main.py")
    git(root, "commit", "-m", "private message")
    return Store(root, "codex")


def test_clean_changes_restore_commit_and_branch(journal):
    root = journal.root
    original = checkpoint(journal)
    assert original["branch"] == "main" and not original["changed"]
    assert journal.read()["notes"] == []
    path = root / "main.py"
    path.write_text("hidden file contents\n")
    preview = checkpoint(journal, dry_run=True)
    assert preview["changed"] and not preview["written"]
    assert journal.read()["revision"] == 0
    assert checkpoint(journal)["files"] == ["main.py"]
    assert not checkpoint(Store(root, "claude"))["written"]
    path.write_text("edited again\n")
    assert not checkpoint(journal)["changed"]  # File contents are deliberately not sampled.
    git(root, "restore", "main.py")
    restored = checkpoint(journal)
    assert restored["files"] == [] and restored["written"]
    path.write_text("hidden file contents\n")
    assert checkpoint(journal)["written"]
    git(root, "add", "main.py")
    assert checkpoint(journal)["written"]
    git(root, "commit", "-m", "private message")
    committed = checkpoint(journal)
    assert committed["head"] != original["head"] and committed["written"]
    git(root, "switch", "-c", "feature")
    assert checkpoint(journal)["branch"] == "feature"
    notes = journal.read()["notes"]
    assert len(notes) == 6 and all(n["kind"] == "progress" for n in notes)
    assert "private message" not in str(notes) and "hidden file contents" not in str(notes)
    assert str(root) not in str(notes)


def test_filtered_names_and_limit(journal):
    root = journal.root
    checkpoint(journal)
    (root / "untracked.py").write_text("untracked")
    private = [
        ".env",
        "credentials.json",
        "cert.pem",
        "api_key.txt",
        "vault/password.txt",
        "chat.jsonl",
        "private/conversation.md",
        ".codex/config.toml",
        "AGENTS.md",
        ".cursor/mcp.json",
        "GEMINI.md",
        "opencode.json",
        "CLAUDE.md",
        "memory.sqlite3",
        ".contextdock/index",
        "sk-" + "a" * 32,
    ]
    for name in private:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("sample")
    git(root, "add", "-f", "--", *private)
    assert not checkpoint(journal)["changed"]
    assert not journal.read()["notes"]
    for i in range(25):
        (root / f"{i:02} new.txt").write_text("new")
    git(root, "add", "--", "*.txt")
    data = checkpoint(journal)
    assert data["count"] == 25
    assert data["files"] == [f"{i:02} new.txt" for i in range(20)]
    git(root, "switch", "-c", "private/classified")
    assert checkpoint(journal)["branch"] == "(hidden)"
    assert "classified" not in str(journal.read()["notes"])


def test_unborn_branch_and_non_git(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    db = Store(root, "codex", home=tmp_path / "cache")
    with pytest.raises(ValueError, match="Git"):
        checkpoint(db)
    git(root, "init")
    assert checkpoint(db)["head"] == "(initial)"
    git(root, "commit", "--allow-empty", "-m", "hello")
    assert checkpoint(db)["written"]


def test_each_worktree_keeps_its_own_baseline(journal, tmp_path):
    root = journal.root
    linked = tmp_path / "linked"
    git(root, "worktree", "add", "--detach", str(linked))
    other = Store(linked, "claude")
    assert not checkpoint(journal)["written"]
    assert not checkpoint(other)["written"]
    for repo in [root, linked]:
        (repo / "main.py").write_text("different\n")
    assert checkpoint(journal)["written"] and checkpoint(other)["written"]
    assert not checkpoint(journal)["written"] and not checkpoint(other)["written"]
    assert journal.read()["revision"] == 2


def test_multiple_processes_publish_once(journal):
    (journal.root / "main.py").write_text("concurrent test")
    cmd = (
        "from contextdock.checkpoint import checkpoint;"
        "from contextdock.store import Store;from pathlib import Path;"
        "print(checkpoint(Store(Path.cwd(),'codex'))['written'])"
    )
    workers = [
        subprocess.Popen(
            [sys.executable, "-c", cmd],
            cwd=journal.root,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        for _ in range(4)
    ]
    outputs = [worker.communicate(timeout=20)[0].strip() for worker in workers]
    assert all(worker.returncode == 0 for worker in workers)
    assert outputs.count("True") == 1 and journal.read()["revision"] == 1


def test_watch_outputs_transitions_only(journal, monkeypatch, capsys):
    for interval in [0, -5, 3601, float("nan")]:
        with pytest.raises(ValueError):
            watch(journal, interval)
    calls = []

    def sleep(interval):
        calls.append(interval)
        if len(calls) == 1:
            (journal.root / "main.py").write_text("watch")
        if len(calls) == 3:
            raise KeyboardInterrupt

    # Keep subprocess's own sleep intact while Git is running under load.
    monkeypatch.setattr(git_status, "time", SimpleNamespace(sleep=sleep))
    with pytest.raises(KeyboardInterrupt):
        watch(journal, 1.5)
    assert calls == [1.5] * 3
    assert json.loads(capsys.readouterr().out)["note_id"] == 1


@pytest.mark.parametrize("restore", [False, True])
def test_slow_git_scan_cannot_publish_stale_snapshot(journal, monkeypatch, restore):
    """The second writer may move A -> B or A -> B -> A during the first scan."""
    root = journal.root
    faster = Store(root, "fast")
    checkpoint(journal)
    (root / "main.py").write_text("dirty")
    scanned = Event()
    resume = Event()
    snapshot = git_status._snapshot

    def slow_git(store):
        result = snapshot(store)
        if store is journal and not scanned.is_set():
            scanned.set()
            assert resume.wait(10)
        return result

    monkeypatch.setattr(git_status, "_snapshot", slow_git)
    with ThreadPoolExecutor(max_workers=1) as pool:
        slow = pool.submit(checkpoint, journal)
        try:
            assert scanned.wait(10)
            (root / "other.py").write_text("added")
            git(root, "add", "other.py")
            assert checkpoint(faster)["written"]
            if restore:
                git(root, "restore", "--staged", "other.py")
                git(root, "restore", "main.py")
                assert checkpoint(faster)["written"]
        finally:
            resume.set()
        observed = slow.result(timeout=10)
    assert not observed["written"]
    assert observed["files"] == ([] if restore else ["main.py", "other.py"])
    assert not checkpoint(faster)["written"]
    assert journal.read()["revision"] == (2 if restore else 1)


def test_checkpoint_upgrades_existing_baseline_in_place(journal):
    checkpoint(journal)
    with journal._transaction(write=True) as db:
        db.execute("ALTER TABLE git_checkpoints RENAME TO original")
        db.execute("CREATE TABLE git_checkpoints(tree BLOB PRIMARY KEY, fingerprint BLOB NOT NULL)")
        db.execute("INSERT INTO git_checkpoints SELECT tree, fingerprint FROM original")
        db.execute("DROP TABLE original")
    assert not checkpoint(journal)["written"]
    (journal.root / "main.py").write_text("new update")
    assert checkpoint(journal)["written"]
    with journal._transaction() as db:
        assert db.execute("SELECT generation FROM git_checkpoints").fetchone()[0] == 1
    assert not checkpoint(journal)["written"]
