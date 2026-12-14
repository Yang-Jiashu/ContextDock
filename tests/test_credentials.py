"""Synthetic examples only. Reject unsafe writes and fail closed on old snapshots."""

import asyncio
import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from contextdock import memory_lifecycle, personal, project_memory
from contextdock.cli import main
from contextdock.context import Context
from contextdock.server import build_server
from contextdock.store import CredentialError, Store, clean
from contextdock.transfer import export_bundle, import_bundle

_JWT = "eyJ" + "a" * 16 + "." + "b" * 16 + "." + "c" * 16
_SLACK = "xoxb-" + "q" * 28


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "checkout"
    root.mkdir()
    return Store(root, "reviewer", home=tmp_path / "data")


@pytest.mark.parametrize(
    "value",
    [
        "数据库密码是 Passw0rd123",
        "密码是必填项123",
        "password is required123",
        "password=required",
        "密码：必填项",
        "A password is required. API_KEY=example",
        "密码是必填项。\n数据库密码是 Passw0rd123",
        "密钥： not-a-key",
        "令牌 ＝ test",
        "生产" + _JWT + "请保管",
        _SLACK,
        "xoxp-" + "q" * 28,
        "AKIA" + "A" * 16,
        "ASIA" + "B" * 16,
        "AWS_SECRET_ACCESS_KEY = dummy",
        "ghp_" + "a" * 30,
        "github_pat_" + "t" * 30,
        "sk-" + "x" * 22,
        "AIza" + "b" * 35,
        "Authorization: Bearer " + "a" * 14,
        '{"access_token": "fake"}',
        "API_KEY=example",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
    ],
)
def test_same_guard_without_disclosure(project, value):
    phone = Store(project.root, "phone", home=project.path.parent)
    for operation in (
        lambda: project.write(value),
        lambda: project.handoff(value, task_title="Check"),
        lambda: project.create_task(value),
        lambda: project_memory.publish(project, value),
        lambda: personal.remember(phone, body=value, request_id="test"),
    ):
        with pytest.raises(CredentialError, match="credential") as caught:
            operation()
        assert value not in str(caught.value)
    assert project.revision() == 0
    assert not personal.memories(phone)


@pytest.mark.parametrize(
    "text",
    [
        "确认数据库密码是否已轮换",
        "密码是必填项。",
        "密码是必填字段",
        "A password is required.",
        "Password is required",
        "登录失败时，用户可重置密码。",
        "Rotate the API key tomorrow. Do not commit credentials.",
        "task-" + "a" * 32,
        "Upgrade to 2.1.0 and document JWT verification",
        "See docs/access_token.md",
        "Full-width text stays unchanged ＡＢＣ",
    ],
)
def test_safe_prose_kept_verbatim(text):
    assert clean(text, "body", 1000) == text


def test_project_metadata_and_completion(project):
    for kwargs in ({"files": [f"src/{_JWT}"]}, {"to_agent": _SLACK}, {"request_id": _SLACK}):
        with pytest.raises(CredentialError):
            project.write("Ordinary text", **kwargs)
    project.create_task("Review")
    claimed = project.change_task(1, "claim")
    with pytest.raises(CredentialError):
        project.change_task(1, "finish", _JWT)
    assert project.get("task", 1)["task"] == claimed
    assert _JWT not in str(project.read())


def test_error_length_counts_unicode_without_echo(project):
    text = "文" * 1001
    with pytest.raises(ValueError, match=r"1000.*1001") as error:
        project_memory.publish(project, text)
    assert text not in str(error.value)


def test_interfaces_never_echo_synthetic_credential(project, capsys):
    flags = ["--project", str(project.root), "--home", str(project.path.parent)]
    assert main([*flags, "write", _JWT]) == 1
    out, err = capsys.readouterr()
    assert not out and "credential" in err and _JWT not in err
    ctx = Context(project.root, "writer", home=project.path.parent)
    for op in ("publish", "memory_publish"):
        response = ctx.request({"v": 1, "op": op, "body": _JWT})
        assert not response["ok"] and _JWT not in str(response)

    async def exchange():
        server = build_server(project)
        for tool in ("context_write", "context_handoff", "memory_publish"):
            with pytest.raises(ToolError) as caught:
                await server.call_tool(tool, {"body": _JWT})
            assert _JWT not in str(caught.value)

    asyncio.run(exchange())
    assert project.revision() == 0


def test_unsafe_legacy_history_can_be_retired_but_not_reactivated_or_shared(project, tmp_path):
    path = tmp_path / "handoff.json"
    project.write("Shared note")
    project_memory.publish(project, "Original")
    with project._transaction(write=True) as db:
        db.execute("UPDATE notes SET body=? WHERE id=1", (_JWT,))
        db.execute("UPDATE project_memory_versions SET body=?", (_SLACK,))
    assert project.get("note", 1)["note"]["body"] == _JWT
    project_memory.change(project, "archive", 1, 1)
    with pytest.raises(CredentialError):
        project_memory.change(project, "restore", 1, 2, from_revision=1)
    assert project_memory.get(project, 1)["memory"]["status"] == "archived"
    preview = export_bundle(project, path, dry_run=True)
    assert preview["blocked"] and preview["flagged"] == 2
    assert preview["memories_skipped"] == 1
    assert all(issue["reason"] == "credential" for issue in preview["issues"])
    assert _JWT not in str(preview) and _SLACK not in str(preview)
    with pytest.raises(ValueError, match="credential"):
        export_bundle(project, path)
    assert not path.exists()
    export_bundle(project, path, skip_unsafe=True)
    data = path.read_text(encoding="utf-8")
    assert _JWT not in data and _SLACK not in data


@pytest.mark.parametrize("target", ["note", "path", "memory"])
def test_unsafe_v1_and_v2_import_refuses_before_mutation(project, tmp_path, target):
    file = tmp_path / "share.json"
    project.write("Useful note")
    project_memory.publish(project, "Reviewed")
    export_bundle(project, file, notes_only=target != "memory")
    data = json.loads(file.read_bytes())
    if target == "note":
        data["notes"][0]["body"] = _JWT
    elif target == "path":
        data["notes"][0]["files"] = [f"src/{_SLACK}.py"]
    else:
        data["memories"][0]["versions"][0]["body"] = _JWT
    file.write_text(json.dumps(data), encoding="utf-8")
    destination = tmp_path / "other"
    destination.mkdir()
    other = Store(destination, "user", home=tmp_path / "other-home")
    for dry_run in (True, False):
        with pytest.raises(ValueError, match="credential") as caught:
            import_bundle(other, file, dry_run=dry_run)
        assert _JWT not in str(caught.value) and _SLACK not in str(caught.value)
    assert other.revision() == 0


def test_cli_plaintext_requires_explicit_scope(project, tmp_path, capsys):
    path = tmp_path / "share.json"
    flags = [
        "--project",
        str(project.root),
        "--home",
        str(project.path.parent),
        "export",
        str(path),
    ]
    project.write("Shared note")
    project_memory.publish(project, "Retired content")
    project_memory.change(project, "correct", 1, 1, body="Current content")
    for opts in ([], ["--skip-unsafe"]):
        assert main([*flags, *opts]) == 1
        out, err = capsys.readouterr()
        assert not out and "--full" in err and "--notes-only" in err
        assert "content" not in err and not path.exists()
    for opts in ([], ["--full"], ["--notes-only"]):
        assert main([*flags, *opts, "--dry-run"]) == 0
        out, err = capsys.readouterr()
        assert not err and json.loads(out)["dry_run"]
        assert "content" not in out and "Shared note" not in out and not path.exists()
    with pytest.raises(SystemExit):
        main([*flags, "--full", "--notes-only"])
    assert not path.exists()
    capsys.readouterr()
    assert main([*flags, "--notes-only"]) == 0
    assert "content" not in path.read_text(encoding="utf-8")
    path.unlink()
    assert main([*flags, "--full"]) == 0
    assert "Retired content" in path.read_text(encoding="utf-8")
    assert "Current content" in path.read_text(encoding="utf-8")


def test_private_legacy_credentials_can_be_archived_but_not_reactivated(project):
    phone = Store(project.root, "phone", home=project.path.parent)
    personal.remember(phone, body="Legacy memory", request_id="save")
    with phone._transaction(write=True) as db:
        db.execute("UPDATE personal_memories SET body=?", (_JWT,))
    memory_lifecycle.archive(phone, memory_id=1, expected_revision=1, archived=True)
    with pytest.raises(CredentialError):
        memory_lifecycle.restore(phone, memory_id=1, expected_revision=2, revision=1)
    with pytest.raises(CredentialError):
        memory_lifecycle.archive(phone, memory_id=1, expected_revision=2, archived=False)
    assert not personal.memories(phone)
