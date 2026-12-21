"""Exercise the private attention commands with isolated, attached and encrypted data."""

import io
import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone

import pytest

from contextdock import assistant, cli, goals, personal, vault


@pytest.fixture
def command(tmp_path, capsys):
    def invoke(*args, project=None, fails=False):
        flags = ["--home", str(tmp_path / "home"), "--envelope", "--local-time"]
        if project is not None:
            flags.extend(["--project", str(project)])
        code = cli.main([*flags, "attention", *map(str, args)])
        out, err = capsys.readouterr()
        assert code == int(fails) and not err, (out, err)
        response = json.loads(out)
        assert response["ok"] is not fails
        return response["error" if fails else "result"]

    return invoke


@pytest.fixture
def at():
    tomorrow = datetime.now(timezone(timedelta(hours=8))) + timedelta(days=1)
    return tomorrow.isoformat(timespec="seconds")


def test_private_lifecycle_and_stale_edit(command, tmp_path, monkeypatch, at):
    root = tmp_path / "checkout"
    root.mkdir()
    monkeypatch.chdir(root)
    create = ("create", "出门演示", "--expect", "收到手机通知", "--at", at, "--request-id", "demo")
    watch = command(*create)
    assert watch["revision"] == 1 and not watch["alert"]
    assert command(*create) == watch
    assert command("list")["watches"] == [watch]
    assert datetime.fromisoformat(watch["check_at_local"]) == datetime.fromisoformat(at)
    ident = watch["id"]
    paused = command("pause", ident, "--revision", 1)
    assert paused["status"] == "paused"
    conflict = command("delete", ident, "--revision", 1, fails=True)
    assert conflict["code"] == "watch_changed" and conflict["watch_id"] == ident
    assert conflict["current_revision"] == paused["revision"] and "出门演示" not in str(conflict)
    resumed = command("resume", ident, "--revision", paused["revision"])
    later = datetime.fromisoformat(at) + timedelta(days=1)
    delayed = command(
        "snooze", ident, "--revision", resumed["revision"], "--until", later.isoformat()
    )
    assert datetime.fromisoformat(delayed["check_at"]) == later
    closed = command("resolve", ident, "--revision", delayed["revision"])
    assert closed["status"] == "resolved" and not closed["alert"]
    command("delete", ident, "--revision", closed["revision"])
    assert command("list") == {"watches": []}
    command("show", ident, fails=True)
    command(*create, fails=True)
    assert not list(root.iterdir())


def test_attached_links_and_replacement_stay_private(command, tmp_path, at):
    project = tmp_path / "checkout"
    project.mkdir()
    store = assistant.workspace(project, tmp_path / "home")
    goal = goals.create(
        store, title="Launch", steps=[{"title": "Record demo", "due_at": None}], request_id="g"
    )
    memory = personal.remember(store, body="Private mobile test", request_id="m")
    entry = command(
        "create",
        "Launch",
        "--expect",
        "Recorded demonstration",
        "--at",
        at,
        "--memory",
        memory["id"],
        1,
        "--step",
        goal["id"],
        goal["items"][0],
        project=project,
    )
    detail = command("show", entry["id"], project=project)
    assert detail["memory"] == {"id": memory["id"], "revision": 1}
    assert detail["step"] == {"goal_id": goal["id"], "item_id": goal["items"][0]}
    assert "evidence" in detail
    assert command("list") == {"watches": []}
    updated = command(
        "update",
        entry["id"],
        "--revision",
        1,
        "--intent",
        "New plan",
        "--expect",
        "New result",
        "--at",
        at,
        project=project,
    )
    assert updated["intent"] == "New plan"
    assert updated["memory"] is None and updated["step"] is None
    dismissed = command("dismiss", entry["id"], "--revision", updated["revision"], project=project)
    assert dismissed["status"] == "dismissed" and not dismissed["alert"]
    assert not store.read()["notes"] and not store.list_tasks()["tasks"]


def test_suggest_never_creates_watches(command):
    assert command("suggest") == {"suggestions": []}
    assert command("suggest", "查看个人日程") == {"suggestions": []}
    command("suggest", "x" * 501, fails=True)
    assert command("list") == {"watches": []}


def test_rejected_inputs_leave_no_watch(command, at):
    command("create", "Demo", "--expect", "Check", "--at", "2030-03-04T12:00", fails=True)
    secret = "ghp_" + "x" * 38
    error = command("create", "Demo", "--expect", secret, "--at", at, fails=True)
    assert secret not in str(error)
    command("create", "Demo", "--expect", "Check", "--at", at, "--memory", 999, 1, fails=True)
    assert command("list") == {"watches": []}
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["attention", "delete", "2"])


def test_existing_vault_never_falls_back_to_plaintext(command, tmp_path, monkeypatch, at):
    password = "only for testing"
    home = tmp_path / "home"
    store = vault.open_workspace(home, password, create=True)
    store.close()
    tty = io.StringIO()
    monkeypatch.setattr(sys, "stdin", tty)
    monkeypatch.setattr("getpass.getpass", lambda *_: pytest.fail("unexpected prompt"))
    fields = ("create", "Private decision", "--expect", "Review", "--at", at)
    assert "--vault" in command(*fields, fails=True)["message"]
    command("--vault", *fields, project=tmp_path, fails=True)
    command("--vault", *fields, fails=True)
    monkeypatch.setattr(tty, "isatty", lambda: True)
    monkeypatch.setattr("getpass.getpass", lambda *_: password)
    saved = command("--vault", *fields)
    assert command("--vault", "list")["watches"] == [saved]
    assert not store.path.with_suffix(".sqlite3").exists()
    assert b"Private decision" not in store.path.read_bytes()


def test_module_invocation_uses_private_home(tmp_path, at):
    def invoke(*args):
        result = subprocess.run(
            [sys.executable, "-m", "contextdock", "attention", *args],
            cwd=tmp_path,
            env={**os.environ, "CONTEXTDOCK_HOME": str(tmp_path / "data"), "PYTHONUTF8": "1"},
            capture_output=True,
            timeout=30,
            check=True,
        )
        return json.loads(result.stdout)

    entry = invoke("create", "演示", "--expect", "有可核对的记录", "--at", at)
    assert invoke("list") == {"watches": [entry]}
    assert datetime.fromisoformat(entry["check_at"]).utcoffset() == UTC.utcoffset(None)
    assert not (tmp_path / ".contextdock-id").exists()
