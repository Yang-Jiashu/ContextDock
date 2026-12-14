"""Public CLI contracts for handoffs, file coordination and opt-in sharing."""

import hashlib
import io
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from contextdock.cli import main


@pytest.fixture
def cli(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    flags = ["--project", str(project), "--home", str(tmp_path / "store")]

    def run(*args, agent="codex", status=0):
        code = main([*flags, "--agent", agent, *map(str, args)])
        output = capsys.readouterr()
        assert code == status, (args, output.err, output.out)
        if status == 1:
            assert not output.out and output.err
            return output.err
        return json.loads(output.out)

    return run


def test_stdin_handoff_and_task_are_one_retry_safe_operation(cli, monkeypatch):
    body = "已更新 API。\nPlease verify empty inputs."
    files = ["src/main.py", "tests/输入 测试.py"]
    flags = [
        "--to",
        "claude",
        "--file",
        files[0],
        "--file",
        files[1],
        "--task",
        "补测试",
        "--request-id",
        "retry-1",
    ]
    monkeypatch.setattr(sys, "stdin", io.StringIO(body + "\n"))
    result = cli("handoff", "-", *flags)
    for record_type in ("note", "task"):
        assert cli("show", record_type, result[record_type]["id"], agent="claude") == {
            **result,
            "conflicts": [],
        }
    assert "not found" in cli("show", "task", 999, status=1)
    note, task = result["note"], result["task"]
    assert note["body"] == body and note["kind"] == "handoff"
    assert task["title"] == "补测试" and task["handoff_id"] == note["id"]
    assert note["files"] == task["files"] == files
    assert note["to_agent"] == task["to_agent"] == "claude"
    assert cli("handoff", body, *flags) == result
    cli("handoff", "different body", *flags, status=1)
    assert cli("task", "list", "--to", "claude", agent="claude")["tasks"] == [task]
    assert cli("read")["revision"] == 2
    assert cli("handoff", "No task required")["task"] is None


def test_search_combines_all_word_and_field_filters(cli):
    body = "API 修复，等待数据库验证"
    wanted = cli("handoff", body, "--to", "claude", "--file", "src/a.py")["note"]
    cli("handoff", body, "--to", "claude", "--file", "src/a.py", agent="cursor")
    cli("handoff", body, "--to", "cursor", "--file", "src/a.py")
    cli("handoff", body, "--to", "claude", "--file", "src/a.py.bak")
    cli("write", body, "--to", "claude", "--file", "src/a.py", "--kind", "decision")
    cli("handoff", "API", "--to", "claude", "--file", "src/a.py")
    args = [
        "search",
        "api 数据库",
        "--from",
        "codex",
        "--to",
        "claude",
        "--kind",
        "handoff",
        "--file",
        "src/a.py",
    ]
    assert cli(*args, agent="claude")["notes"] == []
    assert cli(*args, "--all-words", agent="claude")["notes"] == [wanted]


def test_claim_overlap_requires_explicit_flag_and_lists_by_owner(cli):
    args = [
        "task",
        "create",
        "Update API",
        "--file",
        "src/api.py",
        "--file",
        "docs/api.md",
        "--to",
        "claude",
        "--request-id",
        "api-1",
    ]
    first = cli(*args)
    assert first["files"] == ["src/api.py", "docs/api.md"]
    assert first["to_agent"] == "claude"
    assert cli(*args)["id"] == first["id"]
    other = cli("task", "create", "Review API", "--file", "./src/api.py", "--to", "codex")
    claimed = cli("task", "claim", first["id"], agent="claude")
    conflict = cli("conflicts", "no-match.py", "./src/api.py")["conflicts"]
    assert conflict == [{"id": first["id"], "owner": "claude", "files": ["src/api.py"]}]
    claim = ("task", "claim", other["id"])
    assert "src/api.py" in cli(*claim, status=1)
    assert cli(*claim, "--allow-overlap")["owner"] == "codex"
    filters = ["task", "list", "--owner", "claude", "--status", "claimed"]
    assert cli(*filters, "--to", "claude")["tasks"] == [claimed]
    assert cli(*filters, "--to", "codex")["tasks"] == []
    cli("task", "release", first["id"], agent="claude")
    cli("task", "finish", other["id"], "Review complete")
    assert cli("conflicts", "src/api.py")["conflicts"] == []


def test_export_preview_refuses_or_explicitly_skips_unsafe_notes(cli, tmp_path):
    path = tmp_path / "portable.json"
    private = "/home/example/my-notes.txt"
    cli("write", "public handoff")
    unsafe = cli("write", f"local draft at {private}")
    args = ("export", path, "--full")
    blocked = cli(*args, "--dry-run")
    assert blocked["blocked"] and blocked["issues"][0]["id"] == unsafe["id"]
    assert private not in str(blocked) and private not in cli(*args, status=1)
    preview = cli(*args, "--dry-run", "--skip-unsafe")
    assert not path.exists()
    assert not preview["blocked"] and preview["skipped"] == 1 and preview["scanned"] == 2
    report = cli(*args, "--skip-unsafe")
    assert report["sha256"] == preview["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert [n["body"] for n in json.loads(path.read_bytes())["notes"]] == ["public handoff"]
    assert len(cli("read")["notes"]) == 2


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_checkpoint_preview_and_interruptible_watch(cli, tmp_path, monkeypatch):
    project = tmp_path / "project"
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    (project / "main.py").write_text("do not publish this text")
    subprocess.run(["git", "add", "-f", "main.py"], cwd=project, check=True)
    preview = cli("checkpoint", "--dry-run")
    assert preview["changed"] and not preview["written"]
    assert cli("read")["revision"] == 0
    cli("watch", "--interval", "0", status=1)

    def stop_after_one_poll(seconds):
        assert seconds == 2.5
        raise KeyboardInterrupt

    monkeypatch.setattr("contextdock.checkpoint.time", SimpleNamespace(sleep=stop_after_one_poll))
    event = cli("watch", "--interval", "2.5", status=130)
    assert event["written"] and event["files"] == ["main.py"]
    assert not cli("checkpoint")["written"]
    notes = cli("read", agent="claude")["notes"]
    assert len(notes) == 1 and notes[0]["id"] == event["note_id"]
    assert "do not publish" not in str(notes)
