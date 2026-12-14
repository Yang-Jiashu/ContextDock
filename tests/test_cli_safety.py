"""Exercise destructive-looking CLI operations against disposable local workspaces."""

import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from contextdock.cli import main


@pytest.fixture
def cli(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda *_: pytest.fail("unexpected interactive prompt"))

    def run(project, *args, home=None, failed=False):
        home = home or tmp_path / "state"
        flags = ["--lang", "en", "--project", str(project), "--home", str(home), "--agent", "test"]
        code = main([*flags, *map(str, args)])
        out, err = capsys.readouterr()
        if failed:
            assert code == 1 and err and not out
            return err
        assert code == 0, err
        return json.loads(out)

    return run


def test_unlink_copy_preview_relink_and_separate(tmp_path, cli):
    root = tmp_path / "original"
    root.mkdir()
    cli(root, "write", "Initial check")
    original = cli(root, "info")
    copy = shutil.copytree(root, tmp_path / "副本")
    link = ("project", "link", "--from", root)
    unlink = ("project", "unlink", "--from", root)
    assert cli(copy, *link)["database"] == original["database"]
    cli(copy, "write", "Shared follow-up")
    notes = cli(root, "read")["notes"]
    assert {n["body"] for n in notes} == {"Initial check", "Shared follow-up"}
    marker = (copy / ".contextdock-id").read_bytes()
    before = (tmp_path / "state/project-bindings.db").read_bytes()
    preview = cli(copy, *unlink, "--dry-run")
    assert preview["dry_run"] and preview["journal_preserved"] and not preview["unlinked"]
    assert (tmp_path / "state/project-bindings.db").read_bytes() == before
    assert cli(copy, "read")["notes"] == notes

    # Swapping source and destination would strand the original. Both orders
    # involving the same physical directory must fail as well.
    cli(root, "project", "unlink", "--from", copy, failed=True)
    cli(root, *unlink, failed=True)
    cli(copy, "project", "unlink", "--from", copy, failed=True)
    assert cli(copy, "read")["notes"] == notes
    assert cli(copy, *unlink) == {**preview, "dry_run": False, "unlinked": True}
    assert (copy / ".contextdock-id").read_bytes() == marker
    assert cli(root, "read")["notes"] == notes
    assert cli(root, "info")["database"] == original["database"]
    assert "project link" in cli(copy, "read", failed=True)
    cli(copy, *unlink, failed=True)
    assert len(list((tmp_path / "state").glob("*.sqlite3"))) == 1

    assert cli(copy, *link)["database"] == original["database"]
    assert cli(copy, "read")["notes"] == notes
    cli(copy, *unlink)
    separate = cli(copy, "project", "separate")
    assert separate["database"] != original["database"] and separate["revision"] == 0
    cli(copy, "write", "Separate work")
    for flags in (("--dry-run",), ()):
        cli(copy, *unlink, *flags, failed=True)
    assert [n["body"] for n in cli(copy, "read")["notes"]] == ["Separate work"]
    assert cli(root, "read")["notes"] == notes


def test_unlink_requires_matching_original_and_registered_home(tmp_path, cli):
    root = tmp_path / "original"
    other = tmp_path / "other"
    root.mkdir()
    other.mkdir()
    cli(root, "write", "Keep me")
    cli(other, "write", "Other project")
    copy = shutil.copytree(root, tmp_path / "copy")
    cli(copy, "project", "link", "--from", root)
    empty = tmp_path / "empty"
    cli(copy, "project", "unlink", "--from", root, home=empty, failed=True)
    assert not empty.exists()
    cli(copy, "project", "unlink", "--from", other, failed=True)
    assert cli(copy, "read")["notes"] == cli(root, "read")["notes"]
    assert cli(other, "read")["notes"][0]["body"] == "Other project"


class _NoRead(io.StringIO):
    def read(self, *args):
        pytest.fail("stdin must be opt-in")

    readline = read


@pytest.mark.parametrize("operation", ["backup", "restore"])
@pytest.mark.parametrize("tty", [False, True])
def test_no_interactive_or_echoed_fallback(tmp_path, cli, monkeypatch, operation, tty):
    root = tmp_path / "checkout"
    root.mkdir()
    stream = _NoRead()
    stream.isatty = lambda: tty
    monkeypatch.setattr("sys.stdin", stream)
    # Neither a pipe without the explicit flag nor a terminal with it can
    # initiate an interactive prompt or consume a single input byte.
    flags = ["--passphrase-stdin"] if tty else []
    err = cli(root, "project", operation, tmp_path / "move.enc", *flags, failed=True)
    assert "--passphrase-stdin" in err
    assert list(tmp_path.iterdir()) == [root] and not list(root.iterdir())


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"short\n",
        b" " * 20,
        b"not-valid-utf8-\xff\n",
        b"no-nulls-allowed\0x",
        "字".encode() * 1366,
    ],
)
def test_invalid_pipe_creates_no_journal_or_output(tmp_path, cli, monkeypatch, payload):
    root = tmp_path / "checkout"
    root.mkdir()
    for operation in ("backup", "restore"):
        monkeypatch.setattr("sys.stdin", io.BytesIO(payload))
        err = cli(
            root, "project", operation, tmp_path / "move.enc", "--passphrase-stdin", failed=True
        )
        assert "not-valid-utf8" not in err and "no-nulls-allowed" not in err
    assert list(tmp_path.iterdir()) == [root] and not list(root.iterdir())


def test_real_piped_backup_and_restore_preserve_utf8(tmp_path, cli):
    src, dst = tmp_path / "A", tmp_path / "B"
    src.mkdir()
    dst.mkdir()
    cli(src, "write", "Private transfer fixture")
    archive = tmp_path / "work.cdenc"
    new_home = tmp_path / "new-home"
    password = "测试专用口令 only a fixture".encode()

    def pipe(root, home, *args, key=password, ending=b"\n"):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "contextdock",
                "--lang",
                "en",
                "--home",
                str(home),
                "--project",
                str(root),
                "project",
                *map(str, args),
                "--passphrase-stdin",
            ],
            cwd=tmp_path,
            env={**os.environ, "PYTHONUTF8": "1"},
            input=key + ending,
            capture_output=True,
            check=False,
            timeout=30,
        )
        assert key not in result.stdout + result.stderr
        return result

    saved = pipe(src, tmp_path / "state", "backup", archive, ending=b"\r\n")
    assert saved.returncode == 0 and json.loads(saved.stdout)["notes"] == 1
    assert (
        password not in archive.read_bytes()
        and b"Private transfer fixture" not in archive.read_bytes()
    )
    for flags in (("--dry-run",), ()):
        wrong = pipe(dst, new_home, "restore", archive, *flags, key=b"intentionally wrong")
        assert wrong.returncode == 1 and b"passphrase" in wrong.stderr
        assert not new_home.exists() and not list(dst.iterdir())
    preview = pipe(dst, new_home, "restore", archive, "--dry-run")
    assert preview.returncode == 0 and json.loads(preview.stdout)["dry_run"]
    assert not new_home.exists() and not list(dst.iterdir())
    restored = pipe(dst, new_home, "restore", archive, ending=b"")
    assert restored.returncode == 0 and not json.loads(restored.stdout)["dry_run"]
    assert cli(dst, "read", home=new_home)["notes"] == cli(src, "read")["notes"]


def test_missing_home_environment_never_creates_the_default_store(tmp_path, monkeypatch, capsys):
    root = tmp_path / "checkout"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.delenv("CONTEXTDOCK_HOME", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "user"))
    monkeypatch.setattr("contextdock.cli.Store", lambda *a, **kw: pytest.fail("opened a project"))
    assert main(["serve", "--require-home-env"]) == 1
    assert "CONTEXTDOCK_HOME" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == [root] and not list(root.iterdir())
