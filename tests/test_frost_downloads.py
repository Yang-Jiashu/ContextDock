"""Check the launchers that accompany each platform's standalone update archive."""

import hashlib
import importlib.util
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

from contextdock import __version__

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "packaging"


def load(name):
    spec = importlib.util.spec_from_file_location(name, KIT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mac = load("mac_app")
assets = load("release_assets")


def test_all_desktop_icons_match_master():
    with Image.open(KIT / "release-dori.png") as original:
        master = original.convert("RGBA")
    with Image.open(KIT / "dori.ico") as win, Image.open(KIT / "dori.icns") as apple:
        assert win.ico.sizes() == {(n, n) for n in (16, 24, 32, 48, 64, 128, 256)}
        assert apple.size == master.size
        assert apple.convert("RGBA").tobytes() == master.tobytes()
        for size in win.ico.sizes():
            target = master.resize(size, Image.Resampling.LANCZOS)
            diff = ImageChops.difference(win.ico.getimage(size).convert("RGBA"), target)
            assert max(ImageStat.Stat(diff).mean) < 1, size


def test_brand_kit_ships_frost_artwork(tmp_path):
    assets.brand_kit(tmp_path, "Sample")
    with zipfile.ZipFile(tmp_path / "Sample-Dori.zip") as kit:
        for name in ("dori.ico", "dori.icns"):
            assert kit.read("Sample-Dori/" + name) == (KIT / name).read_bytes()
        for name in ("frost-touch.png", "frost-badge.png", "frost-maskable.png"):
            assert kit.read("Sample-Dori/" + name) == (ROOT / "src/contextdock" / name).read_bytes()


def binary(folder, platform):
    folder.mkdir()
    exe = folder / ("contextdock-" + platform)
    exe.write_bytes(b"test executable")
    exe.chmod(0o755)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (folder / (exe.name + ".sha256")).write_text(f"{digest}  {exe.name}\n", encoding="ascii")
    (folder / "LICENSES.txt").write_text("Sample Notices", encoding="utf-8")
    return exe


@pytest.mark.skipif(sys.platform == "win32", reason="Mac launch permissions require Unix")
@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_mac_bundle_preserves_cli_and_refuses_wrong_icon(tmp_path, monkeypatch, arch):
    monkeypatch.setitem(sys.modules, "mac_app", mac)
    platform = "macos-" + arch
    folder = tmp_path / "build"
    exe = binary(folder, platform)
    app = mac.assemble(exe, tmp_path, __version__)
    archive = folder / (exe.name + "-app.zip")

    def pack():
        with zipfile.ZipFile(archive, "w") as z:
            for file in app.rglob("*"):
                if file.is_file():
                    z.write(file, file.relative_to(tmp_path).as_posix())

    pack()
    stem = "ContextDock-" + __version__
    assets.native(folder, tmp_path, stem, platform)
    output = tmp_path / f"{stem}-{platform}-app.zip"
    assert output.read_bytes() == archive.read_bytes()
    with zipfile.ZipFile(output) as z:
        assert z.read("ContextDock.app/Contents/MacOS/ContextDock") == exe.read_bytes()
    with tarfile.open(tmp_path / f"{stem}-{platform}.tar.gz") as t:
        assert len(t.getmembers()) == 4
    (app / "Contents/Resources/Frost.icns").write_bytes(b"outdated icon")
    pack()
    with pytest.raises(ValueError, match="Invalid Mac"):
        mac.check_zip(archive, __version__)


@pytest.mark.skipif(sys.platform != "linux", reason="Freedesktop app launcher")
def test_linux_desktop_installs_without_changing_updater_layout(tmp_path):
    folder = tmp_path / "input"
    exe = binary(folder, "linux-x86_64")
    assets.native(folder, tmp_path, "Test", "linux-x86_64")
    with tarfile.open(tmp_path / "Test-linux-x86_64.tar.gz") as cli:
        assert set(cli.getnames()) == {exe.name, exe.name + ".sha256", "INSTALL.md", "LICENSES.txt"}
    extract = tmp_path / "extract"
    with tarfile.open(tmp_path / "Test-linux-x86_64-desktop.tar.gz") as desk:
        assert desk.getmember("install-desktop.sh").mode == 0o755
        for item in desk:
            assert item.isfile() and item.name == Path(item.name).name
            extract.mkdir(exist_ok=True)
            (extract / item.name).write_bytes(desk.extractfile(item).read())
    xdg = tmp_path / "用户 files"
    env = dict(os.environ, XDG_DATA_HOME=str(xdg))
    launcher = extract / "install-desktop.sh"
    for _ in range(2):
        subprocess.run(["sh", launcher], check=True, env=env)
    command = xdg / "contextdock/contextdock"
    assert command.read_bytes() == exe.read_bytes() and os.access(command, os.X_OK)
    name = "org.contextdock.ContextDock"
    desktop = (xdg / "applications" / (name + ".desktop")).read_text("utf-8")
    assert f'Exec="{command}"' in desktop and f"Icon={name}\n" in desktop
    logo = xdg / "icons/hicolor/512x512/apps" / (name + ".png")
    assert logo.read_bytes() == (ROOT / "src/contextdock/icon-512.png").read_bytes()
    (extract / exe.name).write_bytes(b"changed")
    assert subprocess.run(["sh", launcher], check=False, env=env).returncode != 0
    assert command.read_bytes() == exe.read_bytes()
