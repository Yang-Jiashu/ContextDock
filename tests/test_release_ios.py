"""Check the exact iPhone files included in public release downloads."""

import importlib.util
import plistlib
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "release_assets", Path(__file__).resolve().parents[1] / "packaging" / "release_assets.py"
)
assets = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(assets)


def product(path, *, device=True, platform=None, version="2.3.0", build="13", extra=None):
    app = ("Payload/" if device else "") + "ContextDock.app/"
    platform = platform or ("iPhoneOS" if device else "iPhoneSimulator")
    info = {
        "CFBundleIdentifier": "org.contextdock.personal",
        "CFBundleVersion": build,
        "CFBundleShortVersionString": version,
        "CFBundleSupportedPlatforms": [platform],
        "CFBundleExecutable": "ContextDock",
        "CFBundlePackageType": "APPL",
    }
    with zipfile.ZipFile(path, "w") as archive:
        binary = zipfile.ZipInfo(app + "ContextDock")
        binary.external_attr = 0o100755 << 16
        archive.writestr(binary, b"fixture")
        archive.writestr(app + "Assets.car", b"icons")
        archive.writestr(app + "Info.plist", plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
        if extra:
            archive.writestr(app + extra, b"unexpected")


@pytest.mark.parametrize(
    "overrides",
    [
        {"platform": "iPhoneSimulator"},
        {"version": "2.2.0"},
        {"build": ""},
        {"extra": "embedded.mobileprovision"},
        {"extra": "../wrong-file"},
        {"extra": "_CodeSignature/CodeResources"},
        {"device": False},
    ],
)
def test_reject_swapped_or_obsolete_device_artifacts(tmp_path, overrides):
    path = tmp_path / "test.ipa"
    product(path, **overrides)
    with pytest.raises(ValueError):
        assets.ios_product(path, "2.3.0", device=True)


@pytest.mark.parametrize("build", ["13", "14"])
def test_publish_both_products_from_the_same_build(tmp_path, monkeypatch, build):
    def download(*args):
        assert args[:5] == ("gh", "run", "download", "123", "-n") and args[6] == "-D"
        work = Path(args[7])
        if args[5] == "ContextDock-iOS-Device":
            product(work / "ContextDock-2.3.0-ios-unsigned.ipa")
        else:
            assert args[5] == "ContextDock-iOS-Simulator"
            product(work / "ContextDock-Simulator.zip", device=False, build=build)

    monkeypatch.setattr(assets, "command", download)
    if build == "14":
        with pytest.raises(ValueError, match="must match"):
            assets.collect_ios(123, "2.3.0", tmp_path)
        assert not list(tmp_path.iterdir())
    else:
        names = assets.collect_ios(123, "2.3.0", tmp_path)
        assert names == (
            "ContextDock-2.3.0-ios-unsigned.ipa",
            "ContextDock-2.3.0-ios-simulator.zip",
        )
        assert sorted(names) == sorted(p.name for p in tmp_path.iterdir())
