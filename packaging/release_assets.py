"""Assemble checked CI artifacts for an existing ContextDock release draft."""

import argparse
import gzip
import hashlib
import json
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLATFORMS = ("windows-x86_64", "macos-arm64", "macos-x86_64", "linux-x86_64")


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def check_run(numbers, workflow, tag):
    """Use the first green build of the exact release commit on main or its tag."""
    if (
        not isinstance(numbers, list)
        or not numbers
        or not all(type(n) is int and n > 0 for n in numbers)
    ):
        raise ValueError("Invalid run IDs")
    commit = command("git", "rev-parse", tag + "^{commit}")
    command("git", "merge-base", "--is-ancestor", commit, "HEAD")
    for _ in range(60):
        pending = False
        for number in numbers:
            run = json.loads(
                command("gh", "api", f"repos/{{owner}}/{{repo}}/actions/runs/{number}")
            )
            if (
                run["event"] not in ("push", "workflow_dispatch")
                or run["head_branch"] not in ("main", tag.removeprefix("refs/tags/"))
                or run["path"] != f".github/workflows/{workflow}.yml"
                or run["head_repository"]["id"] != run["repository"]["id"]
                or run["head_sha"] != commit
            ):
                raise ValueError(f"Run {number} does not match {workflow} for {tag}")
            if run["status"] != "completed":
                pending = True
            elif run["conclusion"] == "success":
                print(f"Verified {workflow} run {number} at {commit}", flush=True)
                return number
        if not pending:
            break
        time.sleep(15)
    raise ValueError(f"No successful {workflow} run for {tag}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def native(folder, out, stem, platform):
    windows = platform.startswith("windows-")
    binary = f"contextdock-{platform}" + (".exe" if windows else "")
    exe = folder / binary
    checksum = folder / (binary + ".sha256")
    if checksum.read_text("ascii").strip() != f"{digest(exe)}  {binary}":
        raise ValueError(f"Failed checksum for {binary}")
    exe.chmod(0o755)
    shutil.copyfile(ROOT / "packaging" / "README.md", folder / "INSTALL.md")
    files = [exe, checksum, folder / "LICENSES.txt", folder / "INSTALL.md"]
    name = f"{stem}-{platform}"
    if windows:
        with zipfile.ZipFile(out / (name + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for path in files:
                item = zipfile.ZipInfo(path.name)
                item.external_attr = (0o100755 if path == exe else 0o100644) << 16
                z.writestr(item, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    else:
        # Keep the four-file archive stable for existing verified updaters.
        desktop_tar(out / (name + ".tar.gz"), files)
        if platform.startswith("macos-"):
            from mac_app import check_zip

            bundle = folder / (binary + "-app.zip")
            check_zip(bundle, stem.removeprefix("ContextDock-"))
            shutil.copyfile(bundle, out / (name + "-app.zip"))
        elif platform == "linux-x86_64":
            icon = folder / "contextdock.png"
            shutil.copyfile(ROOT / "src/contextdock/icon-512.png", icon)
            desktop_tar(
                out / (name + "-desktop.tar.gz"),
                [*files, icon, ROOT / "packaging/install-desktop.sh"],
            )


def desktop_tar(target, files):
    with (
        gzip.GzipFile(target, "wb", mtime=0) as stream,
        tarfile.open(fileobj=stream, mode="w") as archive,
    ):
        for path in files:
            item = tarfile.TarInfo(path.name)
            item.mode = (
                0o755 if path in (files[0], ROOT / "packaging/install-desktop.sh") else 0o644
            )
            item.size = path.stat().st_size
            with path.open("rb") as source:
                archive.addfile(item, source)


def brand_kit(out, stem):
    """Bundle editable artwork, launcher icons and share cards for this release."""
    sources = {
        "LICENSE": "LICENSE",
        "NOTICE": "NOTICE",
        "dori.svg": "docs/brand/dori.svg",
        "dori-transparent.svg": "docs/brand/dori-transparent.svg",
        "dori-white.svg": "docs/brand/dori-white.svg",
        "lockup.svg": "docs/brand/lockup.svg",
        "lockup-ivory.svg": "docs/brand/lockup-ivory.svg",
        "dori.icns": "packaging/dori.icns",
        "dori.ico": "packaging/dori.ico",
        "frost-badge.png": "src/contextdock/frost-badge.png",
        "frost-touch.png": "src/contextdock/frost-touch.png",
        "frost-maskable.png": "src/contextdock/frost-maskable.png",
        "dori-square.png": "mobile/ios/App/Assets.xcassets/AppIcon.appiconset/AppIcon.png",
        "cover-zh.png": "docs/showcase/cover-zh.png",
        "cover-zh-mobile.png": "docs/showcase/cover-zh-mobile.png",
        "cover-en.png": "docs/showcase/cover-en.png",
        "cover-en-mobile.png": "docs/showcase/cover-en-mobile.png",
    }
    for item in ("dori", "dori-transparent", "social-zh", "social-en"):
        sources[item + ".png"] = f"packaging/release-{item}.png"
    name = stem + "-Dori"
    with zipfile.ZipFile(out / (name + ".zip"), "w") as archive:
        for filename, path in sources.items():
            entry = zipfile.ZipInfo(f"{name}/{filename}")
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, (ROOT / path).read_bytes(), zipfile.ZIP_DEFLATED)


def ios_product(path: Path, version: str, *, device: bool) -> str:
    """Reject stale, swapped or provisioned iOS artifacts before uploading them."""
    platform = "iPhoneOS" if device else "iPhoneSimulator"
    app = "Payload/ContextDock.app/" if device else "ContextDock.app/"
    with zipfile.ZipFile(path) as package:
        entries = package.infolist()
        if len(entries) != len(set(package.namelist())) or any(
            not entry.filename.startswith(app)
            or ".." in entry.filename.split("/")
            or "\\" in entry.filename
            or stat.S_ISLNK(entry.external_attr >> 16)
            or entry.filename.endswith(".mobileprovision")
            or "/_CodeSignature/" in entry.filename
            for entry in entries
        ):
            raise ValueError(f"Unexpected bundle layout in {path.name}")
        info = plistlib.loads(package.read(app + "Info.plist"))
        expected = {
            "CFBundleIdentifier": "org.contextdock.personal",
            "CFBundleShortVersionString": version,
            "CFBundleSupportedPlatforms": [platform],
            "CFBundleExecutable": "ContextDock",
            "CFBundlePackageType": "APPL",
        }
        binary = package.getinfo(app + "ContextDock")
        build = info.get("CFBundleVersion", "")
        if (
            any(info.get(key) != value for key, value in expected.items())
            or not isinstance(build, str)
            or not build.isdecimal()
            or not binary.file_size
            or not ((binary.external_attr >> 16) & stat.S_IXUSR)
            or not package.getinfo(app + "Assets.car").file_size
        ):
            raise ValueError(f"Wrong {platform} product in {path.name}")
        return build


def collect_ios(run_id: int, version: str, out: Path) -> tuple[str, str]:
    stem = f"ContextDock-{version}-ios"
    ipa, simulator = stem + "-unsigned.ipa", stem + "-simulator.zip"
    with tempfile.TemporaryDirectory() as work:
        for artifact in ("Device", "Simulator"):
            command(
                "gh",
                "run",
                "download",
                str(run_id),
                "-n",
                f"ContextDock-iOS-{artifact}",
                "-D",
                work,
            )
        device_path = Path(work) / ipa
        simulator_path = Path(work) / "ContextDock-Simulator.zip"
        if ios_product(device_path, version, device=True) != ios_product(
            simulator_path, version, device=False
        ):
            raise ValueError("The iPhone and simulator builds must match")
        shutil.copyfile(device_path, out / ipa)
        shutil.copyfile(simulator_path, out / simulator)
    return ipa, simulator


def prepare(out):
    manifest = json.loads((ROOT / "packaging/release.json").read_text())
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or manifest["tag"] != "v" + version:
        raise ValueError("Tag and package version must agree")
    tag = "refs/tags/" + manifest["tag"]
    stem = "ContextDock-" + version
    for workflow in ("android", "ios", "ci"):
        manifest[workflow] = check_run(manifest[workflow], workflow, tag)
    out.mkdir(exist_ok=False)
    command(
        "git", "archive", "--format=zip", "--prefix=" + stem + "/", "-o", out / (stem + ".zip"), tag
    )
    command(
        "gh",
        "run",
        "download",
        str(manifest["android"]),
        "-n",
        "ContextDock-Android-Preview",
        "-D",
        out,
    )
    ios_assets = collect_ios(manifest["ios"], version, out)
    with tempfile.TemporaryDirectory() as work:
        command("gh", "run", "download", str(manifest["ci"]), "-D", work)
        for platform in PLATFORMS:
            name = "contextdock-" + platform + (".exe" if platform.startswith("windows-") else "")
            native(Path(work) / name, out, stem, platform)
        quick = stem + "-Quickstart.zip"
        shutil.copyfile(Path(work) / "ContextDock-Quickstart" / quick, out / quick)
    wheel = f"contextdock-{version}-py3-none-any.whl"
    with zipfile.ZipFile(out / quick) as archive:
        (out / wheel).write_bytes(archive.read(f"{stem}-Quickstart/{wheel}"))
    command(sys.executable, ROOT / "packaging/release_starter.py", out)
    brand_kit(out, stem)
    movie = stem + "-MemoryGraph.mp4"
    shutil.copyfile(ROOT / "docs/brand/ContextDock-MemoryGraph.mp4", out / movie)
    expected = {
        f"{stem}-{platform}" + (".zip" if platform.startswith("windows") else ".tar.gz")
        for platform in PLATFORMS
    }
    expected.update(
        {
            wheel,
            stem + "-macos-arm64-app.zip",
            stem + "-macos-x86_64-app.zip",
            stem + "-linux-x86_64-desktop.tar.gz",
            movie,
            quick,
            stem + ".zip",
            stem + "-Starter.zip",
            stem + "-Dori.zip",
            stem + "-android-test.apk",
            *ios_assets,
            "Personal-Guide.zh-CN.html",
            "Personal-Agent.zh-CN.html",
        }
    )
    if {path.name for path in out.iterdir()} != expected:
        raise ValueError("Unexpected release file set")
    for path in out.iterdir():
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"Unexpected asset {path.name}")
        if path.suffix in (".apk", ".ipa", ".zip", ".whl"):
            with zipfile.ZipFile(path) as archive:
                if archive.testzip():
                    raise ValueError(f"Invalid archive {path.name}")
    checksums = "".join(f"{digest(p)}  {p.name}\n" for p in sorted(out.iterdir()))
    (out / "SHA256SUMS").write_text(checksums, encoding="utf-8")
    print(checksums)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    prepare(parser.parse_args().output.resolve())
