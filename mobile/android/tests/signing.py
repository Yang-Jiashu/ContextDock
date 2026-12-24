"""Linux SDK integration check using a disposable fixture. No artifact survives."""

import base64
import hashlib
import os
import secrets
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ANDROID = Path(__file__).resolve().parents[1]
ROOT = ANDROID.parents[1]
PACKAGE = "io.github.yangjiashu.contextdock"
ALIAS = "ci-validation-only"


def check_apk_artwork(apk):
    """Check the compiled resources, including possible density-specific overrides."""
    mark = ET.parse(ROOT / "docs/brand/dori.svg").find("{*}path").get("d")
    shared = ROOT / "src/contextdock"
    with zipfile.ZipFile(apk) as archive:
        files = archive.namelist()
        for name, png in (("dori", "icon-512.png"), ("wordmark", "wordmark.png")):
            # build.sh uses aapt2 --no-crunch so the supplied PNG is preserved exactly.
            (entry,) = [item for item in files if item.endswith(f"/{name}.png")]
            assert "/drawable-nodpi" in entry and archive.read(entry) == (shared / png).read_bytes()
        (status,) = [item for item in files if item.endswith("/status.xml")]
        compiled = archive.read(status)
        assert any(mark.encode(enc) in compiled for enc in ("utf-8", "utf-16-le"))
        assert "res/drawable-v33/logo.xml" in files


def main():
    env = {k: v for k, v in os.environ.items() if not k.startswith("CD_ANDROID_")}
    sdk = env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT")
    tools = Path(env.get("ANDROID_BUILD_TOOLS", f"{sdk}/build-tools/35.0.0"))
    with tempfile.TemporaryDirectory(prefix="cd-android-signing-") as directory:
        root = Path(directory)
        project = root / "mobile/android"
        shutil.copytree(ANDROID / "src", project / "src")
        shutil.copytree(ANDROID / "res", project / "res")
        for name in ("AndroidManifest.xml", "build.sh"):
            shutil.copy2(ANDROID / name, project)
        artwork = Path("src/contextdock")
        (root / artwork).mkdir(parents=True)
        for name in ("icon-512.png", "wordmark.png"):
            shutil.copy2(ROOT / artwork / name, root / artwork / name)
        key = root / "throwaway.p12"
        secret = secrets.token_hex(24)
        fixture = dict(env, CD_ANDROID_STORE_PASSWORD=secret, CD_ANDROID_KEY_ALIAS=ALIAS)
        options = ["-keystore", key, "-alias", ALIAS, "-storepass:env", "CD_ANDROID_STORE_PASSWORD"]
        subprocess.run(
            [
                "keytool",
                "-genkeypair",
                "-storetype",
                "PKCS12",
                *options,
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "1",
                "-dname",
                "CN=Disposable CI Fixture Only",
            ],
            env=fixture,
            check=True,
        )
        cert = subprocess.check_output(["keytool", "-exportcert", *options], env=fixture)
        pin = hashlib.sha256(cert).hexdigest()
        data = base64.b64encode(key.read_bytes()).decode()
        encoded = dict(fixture, CD_ANDROID_KEYSTORE_B64=data, CD_ANDROID_CERT_SHA256=pin)
        local = dict(
            fixture,
            CD_ANDROID_KEYSTORE_PATH=str(key),
            CD_ANDROID_CERT_SHA256=bytes.fromhex(pin).hex(":").upper(),
            CD_ANDROID_KEY_PASSWORD=secret,
        )

        def build(values, *, preview=False, fail=False):
            cmd = ["bash", "build.sh"] + ([] if preview else ["--release"])
            result = subprocess.run(
                cmd,
                check=False,
                cwd=project,
                env=values,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=180,
            )
            if secret in result.stdout or data in result.stdout:
                raise RuntimeError("Fixture material in build output")
            if fail:
                if not result.returncode or list(project.glob("build/*.apk")):
                    raise RuntimeError("Invalid signing inputs produced an APK")
                return
            if result.returncode:
                raise RuntimeError(result.stdout)
            (apk,) = (project / "build").glob("*.apk")
            expected = PACKAGE if preview else PACKAGE + ".release"
            suffix = "-android-test.apk" if preview else "-android-release.apk"
            assert apk.name.endswith(suffix)
            manifest = subprocess.check_output([tools / "aapt2", "dump", "badging", apk], text=True)
            assert f"package: name='{expected}'" in manifest
            assert f"launchable-activity: name='{PACKAGE}.MainActivity'" in manifest
            assert "application-debuggable" not in manifest
            tree = subprocess.check_output(
                [tools / "aapt2", "dump", "xmltree", "--file", "AndroidManifest.xml", apk],
                text=True,
            )
            assert f"{PACKAGE}.AlertService" in tree or (preview and ".AlertService" in tree)
            signed = subprocess.check_output(
                [tools / "apksigner", "verify", "--print-certs", apk], text=True
            )
            assert (f"Signer #1 certificate SHA-256 digest: {pin}" in signed) != preview
            check_apk_artwork(apk)
            apk.unlink()

        build(env, fail=True)
        build(encoded, preview=True, fail=True)
        build(dict(encoded, CD_ANDROID_CERT_SHA256="0" * 64), fail=True)
        build(dict(encoded, CD_ANDROID_STORE_PASSWORD="incorrect"), fail=True)
        build(dict(encoded, CD_ANDROID_KEY_PASSWORD="incorrect"), fail=True)
        build(encoded)
        build(local)
        build(env, preview=True)
    print("PASS ephemeral Android signing validation, including signer continuity and rejection")


if __name__ == "__main__":
    main()
