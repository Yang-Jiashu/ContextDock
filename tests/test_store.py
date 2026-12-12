import json
import shutil
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from contextdock.cli import main
from contextdock.store import Store


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "state"))
    return Store(tmp_path, "codex")


def test_safety_and_duplicate_writes(journal):
    item = journal.write("请查看代码", files=["docs/intro.md"], request_id="stable")
    assert item == journal.write("请查看代码", files=["docs/intro.md"], request_id="stable")
    with pytest.raises(ValueError):
        journal.write("不同内容", request_id="stable")
    for path in ["../other", "x/../../a", "C:\\outside", "/absolute"]:
        with pytest.raises(ValueError):
            journal.write("note", files=[path])
    for value in ["", " ", "s" * 4001, "-----BEGIN PRIVATE KEY-----", "sk-" + "x" * 30]:
        with pytest.raises(ValueError):
            journal.write(value)
    assert journal.read()["revision"] == 1
    assert not list(journal.root.glob("docs/*"))


def test_paging_and_unicode(journal):
    start = journal.read()["next_after"]
    journal.write("发布前必须验证数据库回滚", kind="decision")
    journal.write("请复查结果", to_agent="codex")
    for i in range(10):
        journal.write(f"100%通过 ＡＢＣ_{i}", files=["lib/调用.py"])
    state = journal.read(limit=3)
    assert [n["id"] for n in state["notes"]] == [12, 11, 10]
    assert state["history_truncated"]
    assert {n["id"] for n in state["highlights"]} == {1, 2}
    assert [n["id"] for n in journal.search("abc_1")["notes"]] == [4]
    hits = journal.search("100%", limit=3)
    assert journal.search("调用", before=hits["next_before"])["notes"][0]["id"] == 9
    assert not journal.search("%_")["notes"]
    ids = []
    while True:
        page = journal.read(start, limit=4)
        ids.extend(n["id"] for n in page["notes"])
        start = page["next_after"]
        if not page["has_more"]:
            break
    assert ids == list(range(1, 13))
    assert journal.read(start)["notes"] == []
    with pytest.raises(ValueError):
        journal.read(start + 1)


def test_tasks_and_atomic_failure(journal):
    first = journal.create_task("第一条")
    journal.create_task("第二条")
    latest = journal.list_tasks("open", 1)
    assert latest["next_before"] == 2
    assert journal.list_tasks("open", before=latest["next_before"])["tasks"] == [first]
    with sqlite3.connect(journal.path) as db:
        db.execute("""CREATE TRIGGER reject_update BEFORE UPDATE ON tasks
          BEGIN SELECT RAISE(FAIL,'simulate failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        journal.change_task(first["id"], "claim")
    assert journal.read()["revision"] == 2
    assert len(journal.list_tasks("open")["tasks"]) == 2


def test_parallel_writers_and_dedup(journal):
    def write(i):
        db = Store(journal.root, "codex")
        return db.write("same" if i % 2 else str(i), request_id="replayed" if i % 2 else str(i))

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(write, range(40)))
    assert len({n["id"] for n in results}) == 21
    assert journal.read()["revision"] == 21


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_git_worktrees_share_memory_even_from_subdirectory(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "store"))
    repo = tmp_path / "分支"
    tree = tmp_path / "linked"
    repo.mkdir()

    def git(*args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    git("init")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-m",
        "init",
    )
    git("worktree", "add", "--detach", str(tree))
    (tree / "nested").mkdir()
    first = Store(repo, "codex")
    first.write("cross-worktree")
    second = Store(tree / "nested", "claude")
    assert second.path == first.path
    assert second.read()["notes"][0]["body"] == "cross-worktree"
    assert not list(repo.glob("*.sqlite*"))


def test_cli_flow(journal, capsys):
    def run(*args):
        assert main(["--project", str(journal.root), *args]) == 0
        return capsys.readouterr().out

    run("write", "中文交接", "--kind", "handoff", "--to", "codex")
    run("task", "create", "测试")
    assert json.loads(run("task", "list"))["tasks"][0]["status"] == "open"
    run("task", "claim", "1")
    run("task", "finish", "1", "验证通过")
    brief = run("brief")
    assert "验证通过" in brief and "中文交接" in brief
    assert json.loads(run("search", "中文"))["notes"][0]["agent"] == "human"
    assert main(["--project", str(journal.root), "task", "claim", "1"]) == 1
    assert "done" in capsys.readouterr().err
