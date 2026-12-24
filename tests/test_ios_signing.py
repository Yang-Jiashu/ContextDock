"""Portable checks on the iOS distribution policy. No Apple credentials or devices."""

import base64
import importlib.util
import os
import plistlib
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

IOS = Path(__file__).resolve().parents[1] / "mobile/ios"


def load(name):
    spec = importlib.util.spec_from_file_location("ios_" + name, IOS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


signing, packaging = load("sign_adhoc"), load("package")
TEAM = "T" * 10
BUNDLE = "invalid.example.fixture"
APP_ID = f"{TEAM}.{BUNDLE}"
PHONE = "0" * 8 + "-" + "1" * 16
UUID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def profile():
    return {
        "UUID": UUID,
        "Platform": ["iOS"],
        "ExpirationDate": datetime.now(UTC).replace(tzinfo=None) + timedelta(days=2),
        "TeamIdentifier": [TEAM],
        "ApplicationIdentifierPrefix": [TEAM],
        "ProvisionedDevices": [PHONE],
        "DeveloperCertificates": [b"test data"],
        "Entitlements": {
            "application-identifier": APP_ID,
            "com.apple.developer.team-identifier": TEAM,
            "get-task-allow": False,
        },
    }


def test_no_implicit_unsigned_fallback(monkeypatch):
    for name in signing.NAMES:
        monkeypatch.delenv("CD_IOS_" + name, raising=False)
    assert signing.credentials(True) is None
    with pytest.raises(ValueError):
        signing.credentials(False)
    for check in (False, True):
        monkeypatch.setenv("CD_IOS_P12_PASSWORD", "fixture")
        with pytest.raises(ValueError):
            signing.credentials(check)
        assert "CD_IOS_P12_PASSWORD" not in os.environ


def test_credential_scope_and_identifier_validation(monkeypatch):
    for bundle in ("invalid.*", "../outside", BUNDLE):
        for name in signing.NAMES:
            monkeypatch.setenv("CD_IOS_" + name, "fixture")
        monkeypatch.setenv("CD_IOS_TEAM_ID", TEAM)
        monkeypatch.setenv("CD_IOS_BUNDLE_ID", bundle)
        if bundle == BUNDLE:
            assert signing.credentials(False)["BUNDLE_ID"] == bundle
        else:
            with pytest.raises(ValueError):
                signing.credentials(False)
        assert not any("CD_IOS_" + name in os.environ for name in signing.NAMES)


def test_only_registered_devices(profile):
    assert signing.profile_id(profile, TEAM, BUNDLE, PHONE) == APP_ID
    with pytest.raises(ValueError, match="Unregistered"):
        signing.profile_id(profile, TEAM, BUNDLE, "F" * 40)
    with pytest.raises(ValueError, match="authorize"):
        signing.certificate_matches(b"other", profile, TEAM, "selector")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("TeamIdentifier", ["B" * 10]),
        ("ProvisionedDevices", []),
        ("ProvisionedDevices", ["malformed"]),
        ("ProvisionsAllDevices", True),
        ("ExpirationDate", datetime(2020, 1, 1)),
        ("UUID", "../escape"),
        ("Platform", ["macOS"]),
        ("ApplicationIdentifierPrefix", ["*"]),
    ],
)
def test_reject_unsupported_profiles(profile, name, value):
    profile[name] = value
    with pytest.raises(ValueError):
        signing.profile_id(profile, TEAM, BUNDLE)


@pytest.mark.parametrize(
    "field,value",
    [
        ("application-identifier", TEAM + ".*"),
        ("com.apple.developer.team-identifier", "B" * 10),
        ("get-task-allow", True),
        ("beta-reports-active", True),
    ],
)
def test_reject_wrong_identity_and_dist_type(profile, field, value):
    grants = profile["Entitlements"]
    signing.signed_entitlements(grants, APP_ID, TEAM)
    grants[field] = value
    with pytest.raises(ValueError):
        signing.profile_id(profile, TEAM, BUNDLE)
    with pytest.raises(ValueError):
        signing.signed_entitlements(grants, APP_ID, TEAM)


def test_reject_capabilities_the_companion_does_not_request(profile):
    grants = profile["Entitlements"]
    signing.signed_entitlements(dict(grants, **{"keychain-access-groups": [APP_ID]}), APP_ID, TEAM)
    for field in ({"keychain-access-groups": ["*"]}, {"aps-environment": "production"}):
        with pytest.raises(ValueError):
            signing.signed_entitlements(grants | field, APP_ID, TEAM)


def test_profile_cleanup_and_existing_profile_is_never_overwritten(tmp_path):
    file = tmp_path / f"{UUID}.mobileprovision"
    with pytest.raises(RuntimeError), signing.installed_profile(tmp_path, UUID, b"fixture"):
        assert file.read_bytes() == b"fixture"
        raise RuntimeError("interrupted")
    assert not file.exists()
    file.write_bytes(b"local")
    with signing.installed_profile(tmp_path, UUID, b"local"):
        assert file.exists()
    with pytest.raises(ValueError), signing.installed_profile(tmp_path, UUID, b"different"):
        pytest.fail("Conflicting profile reused")
    assert file.read_bytes() == b"local"


def test_xcode_profile_substitution_aborts_before_packaging(profile, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    calls = []

    @contextmanager
    def keychain(folder, config, *, identity_prefix):
        assert identity_prefix == "Apple Distribution"
        yield "test-selector"

    def run(folder, tool, *args):
        if tool == "/usr/bin/security":
            return plistlib.dumps(profile)
        assert tool == "/usr/bin/xcodebuild"
        calls.append(args)
        assert "CODE_SIGN_STYLE=Manual" in args and "CODE_SIGNING_ALLOWED=YES" in args
        assert f"PROVISIONING_PROFILE_SPECIFIER={UUID}" in args
        assert f"PRODUCT_BUNDLE_IDENTIFIER={BUNDLE}" in args
        assert "CODE_SIGN_IDENTITY=test-selector" in args
        assert "fixture-password" not in args
        target = tmp_path / "build/Build/Products/Release-iphoneos/ContextDock.app"
        target.mkdir(parents=True)
        (target / "embedded.mobileprovision").write_bytes(b"unexpected")

    monkeypatch.setattr(signing, "run", run)
    with pytest.raises(ValueError, match="embedded profile"):
        signing.sign(
            tmp_path,
            {
                "PROFILE_B64": base64.b64encode(b"fixture"),
                "P12_B64": "fixture",
                "P12_PASSWORD": "fixture-password",
                "TEAM_ID": TEAM,
                "BUNDLE_ID": BUNDLE,
                "DEVICE_UDID": PHONE,
            },
            SimpleNamespace(MAC=["key", "password"], keychain=keychain),
        )
    assert len(calls) == 1
    assert not list(tmp_path.rglob(UUID + ".mobileprovision"))


@pytest.mark.parametrize("private", ["embedded.mobileprovision", "_CodeSignature"])
def test_profile_and_signature_never_reach_public_artifact(tmp_path, private):
    (tmp_path / private).touch()
    with pytest.raises(ValueError, match="Rebuild"):
        packaging.package(tmp_path, tmp_path / "public.ipa", "1.0", device=True)
    assert not (tmp_path / "public.ipa").exists()


@pytest.mark.parametrize(
    ("device", "bundle"),
    [(False, "org.contextdock.personal"), (True, "org.contextdock.personal"), (True, BUNDLE)],
)
def test_product_requires_declared_frost_launcher(tmp_path, monkeypatch, device, bundle):
    # The Ad Hoc app has a different bundle ID but uses the same primary icon.
    app = tmp_path / "Payload" / "ContextDock.app"
    app.mkdir(parents=True)
    primary = {"CFBundleIconName": "AppIcon", "CFBundleIconFiles": ["AppIcon60x60"]}
    info = {
        "CFBundleExecutable": "ContextDock",
        "CFBundleIdentifier": bundle,
        "CFBundlePackageType": "APPL",
        "CFBundleVersion": "1",
        "CFBundleShortVersionString": "1.0",
        "CFBundleSupportedPlatforms": ["iPhoneOS" if device else "iPhoneSimulator"],
        "CFBundleIcons": {"CFBundlePrimaryIcon": primary},
    }
    (app / "Assets.car").write_bytes(b"fixture")
    exe = app / "ContextDock"
    exe.touch(mode=0o755)
    launcher = app / "AppIcon60x60@2x.png"
    launcher.touch()
    checked = []
    monkeypatch.setattr(
        packaging, "subprocess", SimpleNamespace(run=lambda cmd, check: checked.append(cmd))
    )

    def validate():
        (app / "Info.plist").write_bytes(plistlib.dumps(info))
        return packaging.validate_product(app, "1.0", device=device, bundle_id=bundle)

    assert validate() == "1"
    launcher.unlink()
    with pytest.raises(ValueError, match="compiled launcher icon"):
        validate()
    primary["CFBundleIconName"] = "OldIcon"
    with pytest.raises(ValueError, match="primary AppIcon"):
        validate()
    assert len(checked) == 1
