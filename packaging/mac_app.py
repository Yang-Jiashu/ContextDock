"""Build the Finder download alongside the unchanged one-file CLI on macOS."""

import argparse
import os
import plistlib
import shutil
import stat
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def assemble(binary: Path, folder: Path, version: str) -> Path:
    app = folder / "ContextDock.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    resources.mkdir(parents=True)
    (contents / "MacOS").mkdir()
    shutil.copy2(binary, contents / "MacOS/ContextDock")
    shutil.copyfile(ROOT / "packaging/dori.icns", resources / "Frost.icns")
    shutil.copyfile(binary.with_name("LICENSES.txt"), resources / "LICENSES.txt")
    info = {
        "CFBundleIdentifier": "org.contextdock.desktop",
        "CFBundleName": "ContextDock",
        "CFBundleExecutable": "ContextDock",
        "CFBundleIconFile": "Frost.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": version,
        "CFBundleShortVersionString": version,
        "NSHighResolutionCapable": True,
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    return app


def check_zip(path: Path, version: str) -> None:
    base = "ContextDock.app/Contents/"
    with zipfile.ZipFile(path) as z:
        info = plistlib.loads(z.read(base + "Info.plist"))
        if (
            info.get("CFBundleShortVersionString") != version
            or info.get("CFBundleIdentifier") != "org.contextdock.desktop"
            or info.get("CFBundleExecutable") != "ContextDock"
            or info.get("CFBundleIconFile") != "Frost.icns"
            or z.read(base + "Resources/Frost.icns") != (ROOT / "packaging/dori.icns").read_bytes()
            or not z.getinfo(base + "Resources/LICENSES.txt").file_size
            or not z.getinfo(base + "MacOS/ContextDock").file_size
            or not (z.getinfo(base + "MacOS/ContextDock").external_attr >> 16) & stat.S_IXUSR
            or len(z.namelist()) != len(set(z.namelist()))
            or any(
                not entry.filename.startswith(base)
                or ".." in entry.filename.split("/")
                or "\\" in entry.filename
                or not stat.S_ISREG(entry.external_attr >> 16)
                for entry in z.infolist()
            )
            or z.testzip()
        ):
            raise ValueError(f"Invalid Mac desktop bundle in {path.name}")


def build(binary: Path):
    from sign_native import credentials, keychain, notarize, run

    config = credentials("darwin")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        app = assemble(binary, folder, version)
        if config:
            with keychain(folder, config) as identity:
                run(
                    "/usr/bin/codesign",
                    "--force",
                    "--options",
                    "runtime",
                    "--timestamp",
                    "--sign",
                    identity,
                    app,
                )
            notarize(app, folder, config)
            run("/usr/bin/xcrun", "stapler", "staple", app)
        else:
            if os.environ.get("CD_REQUIRE_PUBLISHER_SIGNATURE", "").strip().lower() not in (
                "",
                "false",
                "0",
            ):
                raise ValueError("A Mac publisher signature is required")
            run("/usr/bin/codesign", "--force", "--sign", "-", app)
            print("::warning::Finder build uses local ad hoc signing only.")
        run("/usr/bin/codesign", "--verify", "--strict", app)
        exe = app / "Contents/MacOS/ContextDock"
        output = subprocess.check_output([exe, "--version"], text=True, timeout=90)
        if output.strip() != f"ContextDock {version}":
            raise ValueError("Unexpected desktop executable")
        out = binary.with_name(binary.name + "-app.zip")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted(app.rglob("*")):
                if path.is_file():
                    z.write(path, path.relative_to(folder).as_posix())
        check_zip(out, version)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    build(parser.parse_args().executable.resolve(strict=True))
