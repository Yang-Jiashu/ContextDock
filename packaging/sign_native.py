"""Publish a native build on an ephemeral hosted runner. No secrets in logs."""

import base64
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

WINDOWS = ("CD_WINDOWS_PFX_B64", "CD_WINDOWS_PFX_PASSWORD")
MAC = (
    "CD_MAC_P12_B64",
    "CD_MAC_P12_PASSWORD",
    "CD_APPLE_API_KEY_B64",
    "CD_APPLE_KEY_ID",
    "CD_APPLE_ISSUER_ID",
)


def credentials(platform):
    names = {"darwin": MAC, "win32": WINDOWS}[platform]
    # Do not pass secrets to the build process or any child by default.
    values = {key: os.environ.pop(key, "") for key in WINDOWS + MAC}
    result = {key: values[key] for key in names}
    if not any(result.values()):
        return None
    if not all(result.values()):
        raise ValueError("Incomplete publisher credentials")
    return result


def run(*args, extra=None, timeout=120):
    # Signing tools can echo arguments, keychain details and certificate data.
    # Do not inherit stdout/stderr or let an exception include a command line.
    result = subprocess.run(
        args,
        env={**os.environ, **(extra or {})},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        timeout=timeout,
    )
    if result.returncode:
        raise ValueError("Publisher tool failed")
    return result.stdout.decode("utf-8", errors="replace")


def decode(value):
    return base64.b64decode(value.strip(), validate=True)


@contextmanager
def keychain(folder, config, *, identity_prefix="Developer ID Application"):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs12

    # Re-wrap the P12 with a disposable password. security import needs the
    # temporary password on its command line, never the original password.
    key, cert, chain = pkcs12.load_key_and_certificates(
        decode(config[MAC[0]]), config[MAC[1]].encode()
    )
    if key is None or cert is None:
        raise ValueError("No signing identity")
    temporary = secrets.token_hex(24)
    repack = (
        serialization.PrivateFormat.PKCS12.encryption_builder()
        .key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC)
        .hmac_hash(hashes.SHA1())
        .build(temporary.encode())
    )
    p12 = folder / "identity.p12"
    p12.write_bytes(pkcs12.serialize_key_and_certificates(b"Signing", key, cert, chain, repack))
    tool = "/usr/bin/security"
    path = str(folder / "build.keychain-db")
    previous = shlex.split(run(tool, "list-keychains", "-d", "user"))
    password = secrets.token_hex(24)
    run(tool, "create-keychain", "-p", password, path)
    try:
        run(tool, "unlock-keychain", "-p", password, path)
        run(tool, "import", p12, "-k", path, "-P", temporary, "-T", "/usr/bin/codesign")
        p12.unlink()
        run(
            tool,
            "set-key-partition-list",
            "-S",
            "apple-tool:,apple:,codesign:",
            "-s",
            "-k",
            password,
            path,
        )
        run(tool, "list-keychains", "-d", "user", "-s", path, *previous)
        identities = run(tool, "find-identity", "-v", "-p", "codesigning", path)
        matches = re.findall(
            r'([A-Fa-f0-9]{40}) "' + re.escape(identity_prefix) + r": ", identities
        )
        if len(matches) != 1:
            raise ValueError(f"Expected a single valid {identity_prefix} identity")
        yield matches[0]
    finally:
        try:
            run(tool, "list-keychains", "-d", "user", "-s", *previous)
        finally:
            run(tool, "delete-keychain", path)


def notarize(binary, folder, config):
    key_id, issuer = config[MAC[3]], config[MAC[4]]
    if not re.fullmatch(r"[A-Za-z0-9]{10}", key_id) or not re.fullmatch(
        r"[A-Fa-f0-9]{8}(?:-[A-Fa-f0-9]{4}){3}-[A-Fa-f0-9]{12}", issuer
    ):
        raise ValueError("Invalid App Store Connect key ID or issuer")
    key = folder / f"AuthKey_{key_id}.p8"
    key.write_bytes(decode(config[MAC[2]]))
    archive = folder / "submission.zip"
    run("/usr/bin/ditto", "-c", "-k", "--keepParent", binary, archive)
    reply = run(
        "/usr/bin/xcrun",
        "notarytool",
        "submit",
        archive,
        "--wait",
        "--key",
        key,
        "--key-id",
        key_id,
        "--issuer",
        issuer,
        "--output-format",
        "json",
        timeout=1200,
    )
    if json.loads(reply).get("status") != "Accepted":
        raise ValueError("Notarization failed")
    # Apple cannot staple a ticket to a raw single-file CLI. Gatekeeper
    # consults the service online instead.
    run("/usr/sbin/spctl", "--assess", "--type", "execute", "--verbose=4", binary)


def sign_macos(folder, config):
    from freeze import build

    with keychain(folder, config) as identity:
        binary = build(identity=identity)
        run("/usr/bin/codesign", "--verify", "--strict", "--verbose=2", binary)
    notarize(binary, folder, config)
    return binary


def sign_windows(config):
    from freeze import build

    binary = build()
    run(
        "pwsh.exe",
        "-NoProfile",
        "-NonInteractive",
        "-File",
        Path(__file__).with_name("sign_windows.ps1"),
        binary,
        extra=config,
    )
    return binary


def checksum(binary):
    with binary.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    binary.with_name(binary.name + ".sha256").write_text(
        f"{digest}  {binary.name}\n", encoding="ascii", newline="\n"
    )


def main():
    config = credentials(sys.platform)
    if not config:
        if os.environ.get("CD_REQUIRE_PUBLISHER_SIGNATURE", "").strip().lower() not in (
            "",
            "false",
            "0",
        ):
            raise ValueError(
                "A publisher signature is required. No publisher credentials configured."
            )
        print(
            "::warning::No publisher credentials configured. Building without a publisher signature."
        )
        from freeze import build

        build()
        return
    if sys.platform == "darwin":
        with tempfile.TemporaryDirectory() as directory:
            binary = sign_macos(Path(directory), config)
        print("Developer ID signature and Apple notarization verified.")
    else:
        binary = sign_windows(config)
        print("Authenticode signature and timestamp verified.")
    checksum(binary)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - prevent credential-bearing details from entering CI logs
        sys.exit(
            "Native build or publisher verification failed. Check signing configuration. No unsigned fallback."
        )
