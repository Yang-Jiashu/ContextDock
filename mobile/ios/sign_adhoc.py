"""Build a private Ad Hoc IPA for registered iPhones on an isolated Mac."""

import argparse
import base64
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

IOS = Path(__file__).resolve().parent
ROOT = IOS.parents[1]
NAMES = ("P12_B64", "P12_PASSWORD", "PROFILE_B64", "TEAM_ID", "BUNDLE_ID", "DEVICE_UDID")
UDID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{8}-[a-f0-9]{16})", re.IGNORECASE)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def credentials(check_build):
    config = {name: os.environ.pop("CD_IOS_" + name, "") for name in NAMES}
    if check_build:
        require(not any(config.values()), "Build check cannot use credentials")
        return None
    require(all(config[n] for n in NAMES[:-1]), "Incomplete iOS signing credentials")
    require(re.fullmatch("[A-Z0-9]{10}", config["TEAM_ID"]), "Invalid team ID")
    require(
        re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", config["BUNDLE_ID"]),
        "Invalid bundle ID",
    )
    return config


def profile_id(profile, team, bundle, device=""):
    """Only explicit iOS distribution profiles for registered devices qualify."""
    require("iOS" in profile["Platform"], "Profile does not cover iOS")
    require(profile["TeamIdentifier"] == [team], "Wrong team")
    require(profile["ExpirationDate"].replace(tzinfo=UTC) > datetime.now(UTC), "Expired profile")
    devices = profile.get("ProvisionedDevices")
    require(
        not profile.get("ProvisionsAllDevices")
        and isinstance(devices, list)
        and devices
        and all(UDID.fullmatch(d) for d in devices),
        "Expected Ad Hoc registration",
    )
    if device:
        require(device.lower() in {d.lower() for d in devices}, "Unregistered iPhone")
    require(
        re.fullmatch(r"[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}", profile["UUID"]),
        "Invalid profile UUID",
    )
    (prefix,) = profile["ApplicationIdentifierPrefix"]
    require(re.fullmatch("[A-Z0-9]{10}", prefix), "Invalid App ID prefix")
    app_id = f"{prefix}.{bundle}"
    grants = profile["Entitlements"]
    require(
        grants.get("application-identifier") == app_id
        and grants.get("com.apple.developer.team-identifier") == team
        and grants.get("get-task-allow") is False
        and not grants.get("beta-reports-active"),
        "Wrong app or distribution type",
    )
    return app_id


def signed_entitlements(values, app_id, team):
    # No extensions, associated domains, native push or shared keychain access.
    require(
        values.get("application-identifier") == app_id
        and values.get("com.apple.developer.team-identifier") == team
        and values.get("get-task-allow", False) is False
        and values.get("keychain-access-groups", [app_id]) == [app_id]
        and values.keys()
        <= {
            "application-identifier",
            "com.apple.developer.team-identifier",
            "get-task-allow",
            "keychain-access-groups",
        },
        "Unexpected app entitlements",
    )


def certificate_matches(der, profile, team, identity):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    require(der in profile["DeveloperCertificates"], "Profile does not authorize this identity")
    cert = x509.load_der_x509_certificate(der)
    ous = cert.subject.get_attributes_for_oid(x509.NameOID.ORGANIZATIONAL_UNIT_NAME)
    now = datetime.now(UTC)
    require(
        [ou.value for ou in ous] == [team]
        and cert.not_valid_before_utc <= now < cert.not_valid_after_utc
        # security find-identity uses a SHA-1 selector. Compare the full DER above too.
        and cert.fingerprint(hashes.SHA1()).hex().upper() == identity.upper(),
        "Certificate mismatch",
    )


def run(folder, *args):
    # Never display tool output containing identifiers, profiles or signing details.
    result = subprocess.run(
        args, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=1200, check=False
    )
    require(result.returncode == 0, "Native signing tool failed")
    return result.stdout


@contextmanager
def installed_profile(directory, uuid, raw):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid}.mobileprovision"
    # Never replace or remove an existing local profile.
    if path.exists():
        require(path.read_bytes() == raw, "Conflicting installed profile")
        yield
        return
    output = path.open("xb")
    try:
        with output:
            output.write(raw)
        yield
    finally:
        path.unlink(missing_ok=True)


def build(folder, *flags):
    run(
        folder,
        "/usr/bin/xcodebuild",
        "-project",
        "ContextDock.xcodeproj",
        "-scheme",
        "ContextDock",
        "-sdk",
        "iphoneos",
        "-destination",
        "generic/platform=iOS",
        "-configuration",
        "Release",
        "-derivedDataPath",
        "build",
        "ARCHS=arm64",
        *flags,
        "build",
    )
    return folder / "build/Build/Products/Release-iphoneos/ContextDock.app"


def sign(folder, config, signer):
    raw = base64.b64decode(config["PROFILE_B64"].strip(), validate=True)
    path = folder / "distribution.mobileprovision"
    path.write_bytes(raw)
    profile = plistlib.loads(run(folder, "/usr/bin/security", "cms", "-D", "-i", path))
    team, bundle = config["TEAM_ID"], config["BUNDLE_ID"]
    app_id = profile_id(profile, team, bundle, config["DEVICE_UDID"])
    # Xcode 16+ uses this location. Avoid downloading profiles or modifying device lists.
    directory = Path.home() / "Library/Developer/Xcode/UserData/Provisioning Profiles"
    mac = {signer.MAC[0]: config["P12_B64"], signer.MAC[1]: config["P12_PASSWORD"]}
    with (
        signer.keychain(folder, mac, identity_prefix="Apple Distribution") as identity,
        installed_profile(directory, profile["UUID"], raw),
    ):
        app = build(
            folder,
            "CODE_SIGNING_ALLOWED=YES",
            "CODE_SIGNING_REQUIRED=YES",
            "CODE_SIGN_STYLE=Manual",
            f"CODE_SIGN_IDENTITY={identity}",
            f"DEVELOPMENT_TEAM={team}",
            f"PRODUCT_BUNDLE_IDENTIFIER={bundle}",
            f"PROVISIONING_PROFILE_SPECIFIER={profile['UUID']}",
        )
    require((app / "embedded.mobileprovision").read_bytes() == raw, "Unexpected embedded profile")
    tool = "/usr/bin/codesign"
    run(folder, tool, "--verify", "--strict", "--deep", "-R=anchor apple generic", app)
    run(folder, tool, "--display", "--extract-certificates", app)
    certificate_matches((folder / "codesign0").read_bytes(), profile, team, identity)
    values = plistlib.loads(run(folder, tool, "--display", "--entitlements", "-", app))
    signed_entitlements(values, app_id, team)
    return app


def main(check_build):
    config = credentials(check_build)
    require(sys.platform == "darwin", "Requires macOS")
    sys.path[:0] = [str(IOS), str(ROOT / "packaging")]
    import package
    import sign_native

    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    package.BUILD.mkdir(exist_ok=True)
    output = package.BUILD / f"ContextDock-{version}-ios-adhoc.ipa"
    if config:
        require(not output.exists(), "Move the last IPA before signing again")
    # Keep credentials, profile and isolated derived data outside the checkout.
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        for directory in ("App", "Core"):
            shutil.copytree(IOS / directory, folder / directory)
        shutil.copyfile(IOS / "project.yml", folder / "project.yml")
        run(folder, "xcodegen", "generate")
        if check_build:
            app = build(folder, "CODE_SIGNING_ALLOWED=NO")
            package.package(app, folder / "check.ipa", version, device=True)
            print("iPhone Release build check passed. No signing or installation performed.")
            return
        app = sign(folder, config, sign_native)
        package.validate_product(app, version, device=True, bundle_id=config["BUNDLE_ID"])
        with tempfile.TemporaryDirectory(dir=package.BUILD) as stage:
            candidate = Path(stage) / output.name
            package.archive_product(app, candidate, device=True)
            candidate.chmod(0o600)
            # Same filesystem, no overwrite and no partial IPA on failure.
            os.link(candidate, output)
    print(f"Verified private Ad Hoc IPA: {output.name}. Keep it private.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-build", action="store_true", help="Build without any credentials")
    os.umask(0o077)
    try:
        main(parser.parse_args().check_build)
    except Exception:  # noqa: BLE001 - tool errors may include private account details
        sys.exit("iOS build or signing failed. Check Xcode, output path, identity and profile.")
