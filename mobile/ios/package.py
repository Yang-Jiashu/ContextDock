"""Shared iPhone packaging checks and the public, unsigned preview entry point."""

import os
import plistlib
import stat
import subprocess
import tomllib
import zipfile
from pathlib import Path

IOS = Path(__file__).resolve().parent
BUILD = IOS / "build"


def validate_product(
    app: Path, version: str, *, device: bool, bundle_id: str = "org.contextdock.personal"
) -> str:
    """Reject mixed device and simulator builds before publishing either artifact."""
    info = plistlib.loads((app / "Info.plist").read_bytes())
    expected = {
        "CFBundleExecutable": "ContextDock",
        "CFBundleIdentifier": bundle_id,
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": version,
        "CFBundleSupportedPlatforms": ["iPhoneOS" if device else "iPhoneSimulator"],
    }
    for field, value in expected.items():
        if info.get(field) != value:
            raise ValueError(f"Unexpected {field} in {app}, expected {value}")
    primary = info.get("CFBundleIcons", {}).get("CFBundlePrimaryIcon", {})
    if primary.get("CFBundleIconName") != "AppIcon":
        raise ValueError(f"Missing primary AppIcon in {app}")
    for name in primary.get("CFBundleIconFiles", []):
        if not any(app.glob(f"{name}*.png")):
            raise ValueError(f"Missing compiled launcher icon {name} in {app}")
    number = info.get("CFBundleVersion", "")
    if not number.isdecimal():
        raise ValueError(f"Invalid build number in {app}")
    executable = app / "ContextDock"
    if not os.access(executable, os.X_OK) or not (app / "Assets.car").is_file():
        raise ValueError(f"Incomplete app in {app}")
    arches = ["arm64"] if device else ["arm64", "x86_64"]
    subprocess.run(["xcrun", "lipo", executable, "-verify_arch", *arches], check=True)

    return number


def archive_product(app: Path, out: Path, *, device: bool) -> None:
    prefix = "Payload/ContextDock.app" if device else "ContextDock.app"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(app.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Unexpected link in the app bundle at {path}")
            if path.is_file():
                archive.write(path, prefix + "/" + path.relative_to(app).as_posix())
    with zipfile.ZipFile(out) as archive:
        binary = archive.getinfo(prefix + "/ContextDock")
        if not (binary.external_attr >> 16) & stat.S_IXUSR or archive.testzip():
            raise ValueError(f"Invalid app archive at {out}")


def package(app: Path, out: Path, version: str, *, device: bool) -> str:
    """Keep the public preview free of signing identities and device identifiers."""
    if (app / "embedded.mobileprovision").exists() or (app / "_CodeSignature").exists():
        raise ValueError("Rebuild without signing or an embedded provisioning profile")
    number = validate_product(app, version, device=device)
    archive_product(app, out, device=device)
    arches = ["arm64"] if device else ["arm64", "x86_64"]
    print(f"Verified {out.name} · {version} ({number}) · {', '.join(arches)}")
    return number


if __name__ == "__main__":
    version = tomllib.loads((IOS.parents[1] / "pyproject.toml").read_text())["project"]["version"]
    products = BUILD / "Build" / "Products"
    simulator = package(
        products / "Debug-iphonesimulator" / "ContextDock.app",
        BUILD / "ContextDock-Simulator.zip",
        version,
        device=False,
    )
    device = package(
        products / "Release-iphoneos" / "ContextDock.app",
        BUILD / f"ContextDock-{version}-ios-unsigned.ipa",
        version,
        device=True,
    )
    if simulator != device:
        raise ValueError("Simulator and device products have different build numbers")
