import json
import shutil
import subprocess

import pytest

from contextdock.brief import brief
from contextdock.cli import main
from contextdock.setup_clients import CLIENTS
from contextdock.store import Store


def test_compact_handoff_prioritizes_targeted_messages(tmp_path):
    store = Store(tmp_path, "codex", home=tmp_path / "store")
    original = store.write("验证旧版兼容性", kind="handoff", to_agent="codex")
    for n in range(10):
        store.write(f"Decision {n}: " + "x" * 3900, kind="decision")
    record = store.read(limit=5)
    assert original in record["highlights"]
    for budget in (500, 1000, 4000, 32000):
        for lang in ("zh", "en"):
            summary = brief(record, lang, budget)
            assert len(summary) <= budget and "验证旧版兼容性" in summary
            assert summary.count("验证旧版兼容性") == 1
    with pytest.raises(ValueError):
        brief(record, max_chars=499)


def test_cli_export_and_origin(tmp_path, capsys):
    source, dest = tmp_path / "A", tmp_path / "B"
    source.mkdir()
    dest.mkdir()
    bundle = str(tmp_path / "handoff.contextdock.json")

    def cli(project, *args):
        assert main(["--project", str(project), "--home", str(tmp_path / "s"), *args]) == 0
        return json.loads(capsys.readouterr().out)

    cli(source, "write", "下一步核对权重")
    cli(source, "export", bundle, "--full")
    assert cli(dest, "import", bundle, "--dry-run")["imported"] == 1
    assert cli(dest, "read")["notes"] == []
    cli(dest, "import", bundle)
    assert cli(dest, "import", bundle)["skipped"] == 1
    for cmd in [("read",), ("search", "核对")]:
        assert cli(dest, *cmd)["notes"][0]["origin"] == {"project": "A", "id": 1}


@pytest.mark.skipif(not shutil.which("git"), reason="requires git")
def test_init_and_doctor(tmp_path, capsys):
    repo = tmp_path / "root"
    sub = repo / "sub"
    sub.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    def run(*args):
        assert main(["--project", str(sub), "--home", str(tmp_path / "data"), *args]) == 0
        return json.loads(capsys.readouterr().out)

    assert run("init", *CLIENTS)["shared_root"] == str(repo.resolve())
    assert run("doctor")["includes_parent"]
    assert set(run("doctor")["client_configs"].values()) == {"configured"}
    (sub / ".mcp.json").write_text("broken")
    assert run("doctor")["client_configs"]["claude"] == "review config"


def test_generic_config_is_read_only_and_ignores_local_packages(tmp_path, capsys):
    import sys

    home = tmp_path / "store"
    (tmp_path / "contextdock.py").write_text("raise SystemExit(19)")
    assert (
        main(
            [
                "--project",
                str(tmp_path),
                "--home",
                str(home),
                "--agent",
                "reviewer",
                "config",
                "--absolute-paths",
            ]
        )
        == 0
    )
    launch = json.loads(capsys.readouterr().out)["mcpServers"]["contextdock"]
    assert not home.exists()
    assert launch["command"] == sys.executable
    assert launch["args"][-3:] == ["--agent", "reviewer", "serve"]
    result = subprocess.check_output(
        [launch["command"], *launch["args"][:-1], "info"], cwd=tmp_path
    )
    assert json.loads(result)["agent"] == "reviewer"
