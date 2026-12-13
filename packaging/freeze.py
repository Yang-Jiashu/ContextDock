"""Build the native one-file CLI for this OS and CPU, with a SHA-256 sidecar."""

import hashlib
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

from notices import collect

ROOT = Path(__file__).resolve().parents[1]


def build(*, identity: str | None = None) -> Path:
    system = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}[platform.system()]
    cpu = platform.machine().lower()
    cpu = {"amd64": "x86_64", "aarch64": "arm64"}.get(cpu, cpu)
    name = f"contextdock-{system}-{cpu}"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    notices = dist / "LICENSES.txt"
    collect(ROOT, notices)
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "PyInstaller",
                "--onefile",
                "--noupx",
                "--noconfirm",
                # PyInstaller must sign the embedded libraries with the same
                # Developer ID as the hardened one-file launcher.
                *(["--codesign-identity", identity] if identity else []),
                *(["--icon", str(ROOT / "packaging/dori.ico")] if system == "windows" else []),
                "--name",
                name,
                "--distpath",
                str(dist),
                "--workpath",
                work,
                "--specpath",
                work,
                "--python-option",
                "X utf8",
                "--add-data",
                f"{notices}:.",
                "--collect-data",
                "contextdock",
                "--copy-metadata",
                "mcp",
                "--hidden-import",
                "anyio._backends._asyncio",
                str(ROOT / "packaging" / "entry.py"),
            ],
            cwd=ROOT,
            check=True,
        )
    executable = dist / (name + (".exe" if system == "windows" else ""))
    with executable.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    (dist / (executable.name + ".sha256")).write_text(
        f"{digest}  {executable.name}\n", encoding="ascii", newline="\n"
    )
    return executable


if __name__ == "__main__":
    print(build())
