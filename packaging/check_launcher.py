"""Offline checks for the packaged launchers and the native Tk runtime."""

import argparse
import importlib.util
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = {
    "win32": "Start-Windows.cmd",
    "darwin": "Start-macOS.command",
    "linux": "Start-Linux.sh",
}


def check_menus(entry: Path) -> None:
    """Check menu routing without installing packages, opening windows or starting servers."""
    spec = importlib.util.spec_from_file_location("quickstart", entry)
    launcher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(launcher)
    for replies, expected in (
        (["1", "0"], ["personal", "--open"]),
        (["2", "3"], ["personal", "--remote", "--worker", "codex", "--worker", "claude"]),
        (["1", "4", "local:8b"], ["personal", "--open", "--worker", "ollama"]),
        (["2", "5"], ["personal", "--remote", "--worker", "dsh"]),
        (["1", "6"], ["personal", "--open", "--worker", "deepseek"]),
        (["2", "7"], ["personal", "--remote", "--worker", "api"]),
        (["3"], ["desktop"]),
        (["4", ""], ["demo", "--regression"]),
        (["5"], ["personal", "--remote", "--read-only"]),
        (["8"], [str(entry.resolve().with_name("attention_demo.py")), "--serve"]),
    ):
        with (
            patch.dict(os.environ),
            patch.object(launcher, "install"),
            patch.object(launcher.subprocess, "run") as run,
            patch("builtins.input", side_effect=replies),
            redirect_stdout(StringIO()),
        ):
            os.environ.pop("CONTEXTDOCK_OLLAMA_MODEL", None)
            launcher.main()
            prefix = [] if replies[0] == "8" else ["-m", "contextdock", "--lang", "zh"]
            run.assert_called_once_with(
                [str(launcher.PYTHON), "-I", "-X", "utf8", *prefix, *expected],
                cwd=launcher.ENV,
                check=True,
            )
            if "ollama" in expected:
                assert os.environ["CONTEXTDOCK_OLLAMA_MODEL"] == "local:8b"


def check_quickstart() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    package = f"ContextDock-{version}-Quickstart"
    wheel = f"contextdock-{version}-py3-none-any.whl"
    assets = {
        "README.md",
        "LICENSE",
        "NOTICE",
        "launch.py",
        "attention_demo.py",
        wheel,
        *SCRIPTS.values(),
    }
    with tempfile.TemporaryDirectory(prefix="ContextDock check ") as tmp:
        work = Path(tmp)
        with zipfile.ZipFile(ROOT / "dist" / f"{package}.zip") as archive:
            assert sorted(archive.namelist()) == sorted(f"{package}/{item}" for item in assets)
            for info in archive.infolist():
                assert stat.S_ISREG(info.external_attr >> 16)
                if info.filename.endswith((".sh", ".command")):
                    assert (info.external_attr >> 16) & stat.S_IXUSR
                    assert b"\r" not in archive.read(info)
                archive.extract(info, work)
        folder = work / package
        assert (folder / wheel).read_bytes() == (ROOT / "dist" / wheel).read_bytes()
        demo = folder / "attention_demo.py"
        assert demo.read_bytes() == (ROOT / "examples/attention_demo.py").read_bytes()
        home = work / "temporary home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PIP_NO_INDEX="1")
        script = folder / SCRIPTS[sys.platform]
        if os.name == "nt":
            cmd = [Path(os.environ["SystemRoot"]) / "System32/cmd.exe", "/d", "/c", "call", script]
        else:
            cmd = ["/bin/sh", script]

        # Cancel at the first installation prompt. A missing wheel, broken
        # path quoting or a silent installation must never look like success.
        result = subprocess.run(
            cmd, cwd=work, input=b"0\n", capture_output=True, env=env, timeout=30, check=True
        )
        assert b"First installation" in result.stdout
        assert not (home / ".contextdock").exists()
        check_menus(folder / "launch.py")
        # Exercise the bundled example against the installed wheel without opening a browser.
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", str(demo)],
            cwd=work,
            env=env,
            stdout=subprocess.PIPE,
            timeout=30,
            check=True,
        )
        assert b"reply_stale" in result.stdout and b"step_done" in result.stdout
        assert not (home / ".contextdock").exists()
        print(f"Verified {script.name}, bundled wheel, watch demo and menu routing")


def check_binary(binary: Path) -> None:
    """Check Tk without requiring a window server or starting the user's assistant."""
    import tkinter

    from PyInstaller.archive.readers import CArchiveReader
    from PyInstaller.utils.hooks.tcl_tk import tcltk_info

    runtime = tkinter.Tcl().eval("info patchlevel")
    assert tcltk_info.available and not tcltk_info.is_macos_system_framework
    archive = CArchiveReader(str(binary.resolve(strict=True)))
    files = {path.replace("\\", "/") for path in archive.toc}
    assert {"pyi_rth__tkinter", "_tcl_data/init.tcl", "_tk_data/tk.tcl"} <= files
    assert any(Path(name).name.startswith("_tkinter.") for name in files)
    modules = archive.open_embedded_archive("PYZ.pyz").toc
    assert {"contextdock.desktop", "tkinter", "tkinter.ttk", "tkinter.font"} <= modules.keys()
    print(f"Verified bundled Tk components for {binary.name}, build host Tcl {runtime}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    args = parser.parse_args()
    if args.binary:
        check_binary(args.binary)
    else:
        check_quickstart()
