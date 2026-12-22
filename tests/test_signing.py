"""Exercise release signing paths without a publisher account or network."""

import base64
import hashlib
import importlib.util
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs12

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"
spec = importlib.util.spec_from_file_location("sign_native", PACKAGING / "sign_native.py")
signing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(signing)
MAC, WINDOWS = signing.MAC, signing.WINDOWS
FINGERPRINT = "ABCDEF01" * 5
MAC_CONFIG = dict(
    zip(
        MAC,
        (
            "unused",
            "test-password",
            base64.b64encode(b"example").decode(),
            "A123456789",
            "11111111-2222-3333-4444-555555555555",
        ),
    )
)


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.delenv("CD_REQUIRE_PUBLISHER_SIGNATURE", raising=False)
    for name in WINDOWS + MAC:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_missing_credentials_warn_but_partial_credentials_never_build(
    monkeypatch, capsys, platform
):
    built = []
    monkeypatch.setattr(signing, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setitem(sys.modules, "freeze", SimpleNamespace(build=lambda: built.append(True)))
    signing.main()
    assert built == [True]
    assert "without a publisher signature" in capsys.readouterr().out
    for name in WINDOWS if platform == "win32" else MAC:
        monkeypatch.setenv(name, "secret")
        with pytest.raises(ValueError, match="Incomplete publisher credentials"):
            signing.main()
        assert name not in os.environ
    assert built == [True]
    assert not capsys.readouterr().out


def test_windows_final_digest_and_secret_scope(monkeypatch, tmp_path):
    binary = tmp_path / "app.exe"
    config = dict.fromkeys(WINDOWS, "test-only")
    for name, value in config.items():
        monkeypatch.setenv(name, value)

    def build():
        assert not set(WINDOWS).intersection(os.environ)
        binary.write_bytes(b"unsigned")
        signing.checksum(binary)
        return binary

    def sign(*args, extra):
        assert args[-1] == binary
        assert args[-2] == PACKAGING / "sign_windows.ps1"
        assert "test-only" not in str(args)
        assert extra == config
        binary.write_bytes(b"signed")

    monkeypatch.setitem(sys.modules, "freeze", SimpleNamespace(build=build))
    monkeypatch.setattr(signing, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(signing, "run", sign)
    signing.main()
    digest = hashlib.sha256(b"signed").hexdigest()
    assert (tmp_path / "app.exe.sha256").read_bytes() == f"{digest}  app.exe\n".encode()


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell on Windows runner")
def test_signing_script_parses_without_execution():
    subprocess.run(
        [
            "pwsh.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            (
                "$ErrorActionPreference = 'Stop'; "
                "[scriptblock]::Create((Get-Content -Raw ./sign_windows.ps1)) | Out-Null"
            ),
        ],
        cwd=PACKAGING,
        check=True,
    )


def test_signing_tool_error_does_not_echo_inputs(monkeypatch, capsys):
    def fail(*args, **kwargs):
        assert kwargs["capture_output"]
        return SimpleNamespace(returncode=1, stdout=b"private", stderr=b"private")

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(ValueError) as exc:
        signing.run("private")
    assert "private" not in str(exc.value)
    assert "private" not in str(capsys.readouterr())


def test_macos_sign_before_notarizing_and_check_gatekeeper(monkeypatch, tmp_path):
    binary = tmp_path / "app"
    calls = []

    @contextmanager
    def keychain(folder, config):
        yield FINGERPRINT

    def build(*, identity):
        assert identity == FINGERPRINT
        binary.write_bytes(b"signed")
        return binary

    def run(*args, **kwargs):
        calls.append(args)
        return '{"status":"Accepted"}'

    monkeypatch.setitem(sys.modules, "freeze", SimpleNamespace(build=build))
    monkeypatch.setattr(signing, "keychain", keychain)
    monkeypatch.setattr(signing, "run", run)
    assert signing.sign_macos(tmp_path, MAC_CONFIG) == binary
    assert [Path(call[0]).name for call in calls] == ["codesign", "ditto", "xcrun", "spctl"]
    assert "--strict" in calls[0]
    assert calls[1][-2] == binary
    assert calls[2][1:4] == ("notarytool", "submit", calls[1][-1])
    assert "--wait" in calls[2]
    assert calls[3][-1] == binary
    assert (tmp_path / "AuthKey_A123456789.p8").read_bytes() == b"example"


@pytest.mark.parametrize("response", ['{"status":"Invalid"}', '{"status":"In Progress"}', "{}", ""])
def test_macos_requires_explicit_acceptance(monkeypatch, tmp_path, response):
    monkeypatch.setattr(signing, "run", lambda *a, **kw: response)
    with pytest.raises(ValueError):
        signing.notarize(tmp_path / "app", tmp_path, MAC_CONFIG)


def test_macos_rejects_invalid_key_id(tmp_path):
    with pytest.raises(ValueError, match="Invalid App Store"):
        signing.notarize(tmp_path / "app", tmp_path, {**MAC_CONFIG, MAC[3]: "../outside"})
    assert not list(tmp_path.iterdir())


def test_keychain_rewrap_and_cleanup_on_build_failure(monkeypatch, tmp_path):
    # Use a throwaway test certificate only for the local PKCS#12 roundtrip.
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + timedelta(hours=1))
        .sign(key, hashes.SHA256())
    )
    p12 = pkcs12.serialize_key_and_certificates(
        b"Test",
        key,
        certificate,
        [],
        serialization.BestAvailableEncryption(MAC_CONFIG[MAC[1]].encode()),
    )
    config = {**MAC_CONFIG, MAC[0]: base64.b64encode(p12).decode()}
    calls = []

    def security(tool, command, *args):
        assert config[MAC[1]] not in args
        calls.append((command, *args))
        if command == "import":
            password = args[args.index("-P") + 1].encode()
            _, cert, _ = pkcs12.load_key_and_certificates(args[0].read_bytes(), password)
            assert cert == certificate
        if command == "find-identity":
            return f'1) {FINGERPRINT} "Developer ID Application: Test"'
        return '"existing keychain"'

    monkeypatch.setattr(signing, "run", security)
    with (
        pytest.raises(RuntimeError, match="build failed"),
        signing.keychain(tmp_path, config) as identity,
    ):
        assert identity == FINGERPRINT
        assert not (tmp_path / "identity.p12").exists()
        raise RuntimeError("build failed")
    assert calls[-2] == ("list-keychains", "-d", "user", "-s", "existing keychain")
    assert calls[-1] == ("delete-keychain", str(tmp_path / "build.keychain-db"))


@pytest.mark.parametrize("platform", ["win32", "darwin"])
@pytest.mark.parametrize("value", ["true", "1", "yes", "invalid"])
def test_release_requires_publisher_credentials_before_build(monkeypatch, platform, value):
    monkeypatch.setattr(signing, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setenv("CD_REQUIRE_PUBLISHER_SIGNATURE", value)
    monkeypatch.setitem(
        sys.modules, "freeze", SimpleNamespace(build=lambda: pytest.fail("unsigned"))
    )
    with pytest.raises(ValueError, match="publisher signature is required"):
        signing.main()
