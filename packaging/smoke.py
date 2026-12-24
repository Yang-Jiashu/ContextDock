"""Verify the bundled assets, generated MCP launch command and two-agent demo."""

import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader


def check_windows_icon(binary: Path) -> None:
    """Compare every embedded Windows RT_ICON resource to the shipping ICO."""
    import pefile  # Installed with PyInstaller on Windows.

    raw = Path(__file__).with_name("dori.ico").read_bytes()
    expected = []
    for index in range(struct.unpack_from("<H", raw, 4)[0]):
        size, offset = struct.unpack_from("<II", raw, 6 + index * 16 + 8)
        expected.append(raw[offset : offset + size])
    with pefile.PE(str(binary), fast_load=True) as image:
        image.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        entries = image.DIRECTORY_ENTRY_RESOURCE.entries
        icons = next(e.directory.entries for e in entries if e.id == 3)
        actual = []
        for icon in icons:
            resource = icon.directory.entries[0].data.struct
            actual.append(image.get_data(resource.OffsetToData, resource.Size))
        assert sorted(actual) == sorted(expected), "Wrong Windows executable icon"


def check(binary: Path) -> None:
    if binary.suffix == ".exe":
        check_windows_icon(binary)
    with binary.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    checksum = binary.with_name(binary.name + ".sha256").read_text(encoding="ascii")
    assert checksum.strip() == f"{digest}  {binary.name}"

    archive = CArchiveReader(str(binary))
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    for module in (
        "api_provider",
        "case_graph",
        "collector",
        "google_source",
        "autonomy",
        "autonomy_cli",
        "autonomy_clock",
        "link_review",
        "secretary_recall",
        "semantic",
        "secretary",
        "secretary_backup",
        "secretary_clock",
        "secretary_preferences",
        "stream_graph",
        "stream",
        "stream_sources",
        "stream_model",
        "stream_focus",
        "stream_questions",
        "stream_constraints",
        "stream_restoration",
        "stream_advice",
        "stream_limits",
        "stream_review",
        "stream_resolution",
        "stream_mind",
        "stream_actions",
        "stream_alerts",
        "stream_cli",
        "attention",
        "attention_cli",
        "attention_links",
        "attention_intake",
        "attention_workplace",
        "attention_horizon",
        "claude_gateway",
        "codex_gateway",
        "deepseek_harness",
        "engine_manager",
        "providers",
    ):
        assert "contextdock." + module in modules, module
    for name in (
        "dashboard.html",
        "phone-client.js",
        "phone.js",
        "phone.css",
        "personal.css",
        "secretary.css",
        "secretary.js",
        "stream.css",
        "stream.js",
        "attention.css",
        "attention.js",
        "dock.css",
        "appearance.js",
        "moonrise.webp",
        "moonrise-small.webp",
        "daybreak.webp",
        "daybreak-small.webp",
        "activity.js",
        "connect-guide.js",
        "connect-guide.css",
        "dock.js",
        "goals.css",
        "goals.js",
        "graph.css",
        "graph-pack.js",
        "graph-view.js",
        "graph.js",
        "continuity.js",
        "memory-source.js",
        "memory-library.js",
        "memory-library.css",
        "actions.css",
        "actions.js",
        "capture.css",
        "capture.js",
        "personal.js",
        "relay.js",
        "relay.css",
        "personal-push.js",
        "personal.html",
        "remote.css",
        "remote-client.js",
        "remote-ui.js",
        "manifest.webmanifest",
        "sw.js",
        "icon-192.png",
        "icon-512.png",
        "wordmark.png",
        "frost-touch.png",
        "frost-badge.png",
        "frost-maskable.png",
    ):
        asset = next(k for k in archive.toc if k.replace("\\", "/") == f"contextdock/{name}")
        source = Path(__file__).resolve().parents[1] / "src/contextdock" / name
        assert archive.extract(asset) == source.read_bytes()

    remote = Path(__file__).resolve().parents[1] / "examples/check_remote_cli.py"
    subprocess.run([sys.executable, str(remote), str(binary)], check=True, timeout=100)

    with tempfile.TemporaryDirectory() as work:
        project = Path(work) / "中文 project"
        project.mkdir()
        state = Path(work) / "state"
        env = dict(os.environ, CONTEXTDOCK_HOME=str(state), CONTEXTDOCK_LANG="zh")
        env.pop("PYTHONPATH", None)

        def run(*args):
            return subprocess.check_output(
                [str(binary), *args], cwd=project, env=env, encoding="utf-8", timeout=90
            )

        assert "--deadline" in run("autonomy", "grant", "--help")
        assert "--discover" in run("stream", "relate", "--help")
        assert "--outcome" in run("secretary", "checkpoint", "--help")
        assert "--worker" in run("remote", "--help")
        worker_help = run("worker", "--help")
        for engine in ("codex", "claude", "dsh", "deepseek", "api", "ollama", "stdio"):
            assert engine in worker_help, engine
        profiles = json.loads(run("provider", "list"))["profiles"]
        assert {p["name"] for p in profiles} == {"api", "deepseek"}
        assert "desktop" in run("desktop", "--help")
        assert "--remote" in run("personal", "--help")
        licenses = run("--licenses")
        assert licenses == binary.with_name("LICENSES.txt").read_text(encoding="utf-8")
        for marker in ("ContextDock LICENSE", "Python 3.", "mcp 1.", "Bootloader Exception"):
            assert marker in licenses, marker
        portable = json.loads(run("config"))["mcpServers"]["contextdock"]
        assert portable["command"] == "contextdock"
        assert "--require-home-env" in portable["args"] and str(project) not in portable["args"]
        run("init", "codex", "--absolute-paths")
        config = tomllib.loads((project / ".codex/config.toml").read_text(encoding="utf-8"))
        server = config["mcp_servers"]["contextdock"]
        assert Path(server["command"]).samefile(binary)
        assert server["args"][-1] == "serve" and "-m" not in server["args"]
        run("--agent", "codex", "write", "请继续", "--kind", "handoff")
        notes = json.loads(run("--agent", "claude", "read"))["notes"]
        assert notes[0]["body"] == "请继续" and notes[0]["agent"] == "codex"
        demo = run("demo")
        assert "codex" in demo and "claude" in demo and "done" in demo, demo
        assert "2/3" in run("demo", "--regression").splitlines()[-1]
        print(f"Passed standalone CLI, Unicode, dashboard and MCP smoke tests: {binary.name}")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(strict=True))
