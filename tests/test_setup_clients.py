import json
import os
import shutil
import subprocess
import sys
import tomllib

import pytest

from contextdock.setup_clients import setup_clients

CLIENTS = ["codex", "claude", "cursor"]


def test_setup_dry_run_never_writes(tmp_path):
    result = setup_clients(tmp_path, CLIENTS, instructions=True, dry_run=True)
    assert result["dry_run"] is True
    assert len(result["changed"]) == 6
    assert not list(tmp_path.iterdir())


def test_merge_repeat_and_instructions(tmp_path, monkeypatch):
    monkeypatch.delenv("CONTEXTDOCK_HOME", raising=False)
    root = tmp_path / "项目 with spaces"
    (root / ".codex").mkdir(parents=True)
    codex = root / ".codex/config.toml"
    claude = root / ".mcp.json"
    cursor = root / ".cursor/mcp.json"
    codex.write_bytes(b'# keep me\r\n[mcp_servers.other]\r\ncommand = "echo"')
    claude.write_text('{"other":7,"mcpServers":{"custom":{"url":"https://example.org"}}}')
    (root / "AGENTS.md").write_bytes(b"Existing rules\r\n")
    first = setup_clients(root, CLIENTS + ["codex"])
    assert len(first["changed"]) == 3
    assert (root / "AGENTS.md").read_bytes() == b"Existing rules\r\n"
    assert not (root / "CLAUDE.md").exists()
    assert codex.read_bytes().startswith(b"# keep me\r\n")
    codex_data = tomllib.loads(codex.read_text(encoding="utf-8"))["mcp_servers"]
    assert codex_data["other"]["command"] == "echo"
    claude_data = json.loads(claude.read_bytes())
    assert claude_data["other"] == 7
    assert claude_data["mcpServers"]["custom"]["url"] == "https://example.org"
    for name, servers in (
        ("codex", codex_data),
        ("claude", claude_data["mcpServers"]),
        ("cursor", json.loads(cursor.read_bytes())["mcpServers"]),
    ):
        spec = servers["contextdock"]
        assert spec["command"] == os.path.abspath(sys.executable)
        assert spec["args"] == [
            "-P",
            "-m",
            "contextdock",
            "--project",
            str(root.resolve()),
            "--agent",
            name,
            "serve",
        ]
    second = setup_clients(root, CLIENTS, instructions=True)
    assert second["changed"] == ["AGENTS.md", "CLAUDE.md", ".cursor/rules/contextdock.mdc"]
    third = setup_clients(root, CLIENTS, instructions=True)
    assert third["changed"] == []
    assert len(third["unchanged"]) == 6
    assert (root / "AGENTS.md").read_bytes().startswith(b"Existing rules\r\n")
    assert "alwaysApply: true" in (root / ".cursor/rules/contextdock.mdc").read_text()
    for path in second["changed"]:
        assert (root / path).read_text().count("contextdock:start") == 1


@pytest.mark.parametrize(
    "original",
    [
        '{"mcpServers":{"contextdock":{"command":"other"}}}',
        '{"mcpServers":null}',
        '{"mcpServers":{},"mcpServers":{}}',
        "[]",
        "{broken",
    ],
)
def test_json_conflict_prevents_partial_write(tmp_path, original):
    target = tmp_path / ".mcp.json"
    target.write_text(original)
    with pytest.raises(ValueError):
        setup_clients(tmp_path, CLIENTS, instructions=True)
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_text() == original


@pytest.mark.parametrize(
    "original", ['[mcp_servers.contextdock]\ncommand="other"', "mcp_servers={}"]
)
def test_toml_conflict_preserves_file(tmp_path, original):
    target = tmp_path / ".codex/config.toml"
    target.parent.mkdir()
    target.write_text(original)
    with pytest.raises(ValueError):
        setup_clients(tmp_path, ["codex"])
    assert target.read_text() == original


def test_symlink_does_not_escape_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    try:
        (root / ".codex").symlink_to(outside, target_is_directory=True)
        (root / "CLAUDE.md").symlink_to(outside / "file")
    except OSError:
        pytest.skip("Cannot create symlinks on this platform")
    for client in ["codex", "claude"]:
        with pytest.raises(ValueError, match="symlink"):
            setup_clients(root, [client], instructions=True)
    assert not (root / ".mcp.json").exists()
    assert not list(outside.iterdir())


@pytest.mark.skipif(not shutil.which("codex") or not shutil.which("git"), reason="CLI unavailable")
def test_trusted_codex_project_discovery(tmp_path):
    # Use an isolated CLI home. Never trust a project in the user's own settings.
    home = tmp_path / "home"
    home.mkdir()
    root = tmp_path / "project"
    root.mkdir()
    env = {**os.environ, "HOME": str(home), "CODEX_HOME": str(home)}
    subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True, timeout=10)
    path_literal = json.dumps(str(root.resolve()), ensure_ascii=False)
    (home / "config.toml").write_text(
        f'[projects.{path_literal}]\ntrust_level = "trusted"\n', encoding="utf-8"
    )
    setup_clients(root, ["codex"])
    result = subprocess.run(
        ["codex", "mcp", "list", "--json"],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        timeout=20,
    )
    server = next(item for item in json.loads(result.stdout) if item["name"] == "contextdock")
    assert server["enabled"]
    assert server["transport"]["type"] == "stdio"
    assert server["transport"]["args"][-2:] == ["codex", "serve"]


def test_custom_state_directory_shared_by_all_clients(tmp_path, monkeypatch):
    data = tmp_path / "单独的共享目录"
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(data))
    setup_clients(tmp_path, CLIENTS)
    configs = [
        tomllib.loads((tmp_path / ".codex/config.toml").read_text(encoding="utf-8"))["mcp_servers"],
        json.loads((tmp_path / ".mcp.json").read_bytes())["mcpServers"],
        json.loads((tmp_path / ".cursor/mcp.json").read_bytes())["mcpServers"],
    ]
    for config in configs:
        assert config["contextdock"]["args"][3:5] == ["--home", str(data.resolve())]


def test_more_clients_merge_existing_and_share_instructions(tmp_path, monkeypatch):
    monkeypatch.delenv("CONTEXTDOCK_HOME", raising=False)
    clients = [*CLIENTS, "gemini", "vscode", "opencode"]
    vscode = tmp_path / ".vscode/mcp.json"
    gemini = tmp_path / ".gemini/settings.json"
    opencode = tmp_path / "opencode.json"
    for path in (vscode, gemini):
        path.parent.mkdir()
    vscode.write_text('{"inputs":[],"servers":{"foo":{"command":"echo"}}}')
    gemini.write_text('{"theme":"blue","mcpServers":{"foo":{"command":"echo"}}}')
    opencode.write_text(
        '{"model":"demo","mcp":{"servers":{"foo":{"type":"local","command":["echo"]}}}}'
    )
    result = setup_clients(tmp_path, clients, instructions=True)
    assert len(result["changed"]) == 11
    for name in ("AGENTS.md", "GEMINI.md", ".github/copilot-instructions.md"):
        assert (tmp_path / name).read_text().count("contextdock:start") == 1
    vs = json.loads(vscode.read_bytes())
    ge = json.loads(gemini.read_bytes())
    oc = json.loads(opencode.read_bytes())
    assert vs["inputs"] == [] and ge["theme"] == "blue" and oc["model"] == "demo"
    assert vs["servers"]["foo"] == ge["mcpServers"]["foo"] == {"command": "echo"}
    assert oc["mcp"]["servers"]["foo"]["command"] == ["echo"]
    command = os.path.abspath(sys.executable)
    args = ["-P", "-m", "contextdock", "--project", str(tmp_path.resolve()), "--agent"]
    assert vs["servers"]["contextdock"] == {
        "type": "stdio",
        "command": command,
        "args": [*args, "vscode", "serve"],
    }
    assert ge["mcpServers"]["contextdock"] == {
        "command": command,
        "args": [*args, "gemini", "serve"],
    }
    assert oc["mcp"]["servers"]["contextdock"] == {
        "type": "local",
        "command": [command, *args, "opencode", "serve"],
    }
    repeated = setup_clients(tmp_path, clients, instructions=True)
    assert repeated["changed"] == []
    assert len(repeated["unchanged"]) == 11


@pytest.mark.parametrize("with_home", [False, True])
def test_frozen_executable_has_no_module_args(tmp_path, monkeypatch, with_home):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    executable = str(tmp_path / "program files" / "contextdock")
    monkeypatch.setattr(sys, "executable", executable)
    monkeypatch.delenv("CONTEXTDOCK_HOME", raising=False)
    home = tmp_path / "shared state" if with_home else None
    clients = [*CLIENTS, "vscode", "gemini", "opencode"]
    setup_clients(tmp_path, clients, home=home)
    specs = [
        tomllib.loads((tmp_path / ".codex/config.toml").read_text(encoding="utf-8"))["mcp_servers"],
        json.loads((tmp_path / ".mcp.json").read_bytes())["mcpServers"],
        json.loads((tmp_path / ".cursor/mcp.json").read_bytes())["mcpServers"],
        json.loads((tmp_path / ".vscode/mcp.json").read_bytes())["servers"],
        json.loads((tmp_path / ".gemini/settings.json").read_bytes())["mcpServers"],
        json.loads((tmp_path / "opencode.json").read_bytes())["mcp"]["servers"],
    ]
    for name, spec in zip(clients, specs, strict=True):
        args = ["--home", str(home.resolve())] if home else []
        args.extend(["--project", str(tmp_path.resolve()), "--agent", name, "serve"])
        entry = spec["contextdock"]
        if name == "opencode":
            assert entry["command"] == [executable, *args]
        else:
            assert entry["command"] == executable and entry["args"] == args


def test_opencode_legacy_map(tmp_path):
    path = tmp_path / "opencode.json"
    path.write_text('{"mcp":{"existing":{"type":"local","command":["demo"]}}}')
    setup_clients(tmp_path, ["opencode"])
    result = json.loads(path.read_bytes())["mcp"]
    assert set(result) == {"existing", "contextdock"}
    assert result["contextdock"]["type"] == "local"
    assert setup_clients(tmp_path, ["opencode"])["changed"] == []


@pytest.mark.parametrize(
    ("client", "name", "text"),
    [
        ("vscode", ".vscode/mcp.json", '{// local comment\n"servers": {}}'),
        ("gemini", ".gemini/settings.json", '{"mcpServers":{"contextdock":{"httpUrl":"demo"}}}'),
        ("opencode", "opencode.jsonc", '{ // keep this file\n"mcp": {} }'),
        ("opencode", "opencode.json", '{"mcp":{"servers":{"contextdock":{"type":"remote"}}}}'),
        ("opencode", "opencode.json", '{"mcp":{"servers":null}}'),
        ("opencode", "opencode.json", '{"mcp":{"servers":{},"contextdock":{"command":["demo"]}}}'),
    ],
)
def test_preserve_jsonc_and_conflicting_settings(tmp_path, client, name, text):
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    with pytest.raises(ValueError):
        setup_clients(tmp_path, ["codex", client], instructions=True)
    assert not (tmp_path / ".codex").exists()
    assert not (tmp_path / "AGENTS.md").exists()
    assert path.read_text() == text
    if name.endswith(".jsonc"):
        assert not (tmp_path / "opencode.json").exists()


def test_preserve_old_python_launch(tmp_path):
    setup_clients(tmp_path, ["claude", "opencode"])
    for path in (tmp_path / ".mcp.json", tmp_path / "opencode.json"):
        path.write_bytes(path.read_bytes().replace(b'"-P",', b""))
    result = setup_clients(tmp_path, ["claude", "opencode"])
    assert result["unchanged"] == [".mcp.json", "opencode.json"]


def test_project_module_cannot_shadow_installed_package(tmp_path):
    (tmp_path / "contextdock.py").write_text('raise RuntimeError("shadowed")')
    setup_clients(tmp_path, ["codex"], home=tmp_path / "journal")
    conf = tomllib.loads((tmp_path / ".codex/config.toml").read_text(encoding="utf-8"))
    spec = conf["mcp_servers"]["contextdock"]
    # Preserve the generated invocation, changing only the command to a one-shot query.
    result = subprocess.run(
        [spec["command"], *spec["args"][:-1], "info"],
        cwd=tmp_path,
        capture_output=True,
        check=True,
        timeout=15,
    )
    assert json.loads(result.stdout)["agent"] == "codex"
