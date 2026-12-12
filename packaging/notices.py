"""Collect the project license and third-party notices from this build's environment."""

import platform
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def packages():
    """Follow active requirements, including extras such as PyJWT[crypto]."""
    pending = [Requirement("contextdock"), Requirement("pyinstaller")]
    seen = set()
    selected = {}
    while pending:
        requirement = pending.pop()
        name = canonicalize_name(requirement.name)
        package = selected.setdefault(name, distribution(name))
        for extra in {""} | requirement.extras:
            if (name, extra) in seen:
                continue
            seen.add((name, extra))
            for text in package.requires or ():
                dependency = Requirement(text)
                if dependency.marker is None or dependency.marker.evaluate({"extra": extra}):
                    pending.append(dependency)
    selected.pop("contextdock")  # Always take this project's files from the checkout.
    return [selected[key] for key in sorted(selected)]


def collect(root: Path, target: Path) -> None:
    parts = []

    def add(label, path):
        data = Path(path).read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
        parts.append(f"===== {label} =====\n\n{text.strip()}\n")

    for name in ("NOTICE", "LICENSE"):
        add("ContextDock " + name, root / name)

    stdlib = Path(sysconfig.get_path("stdlib"))
    candidates = [stdlib / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"]
    license_file = next((p for p in candidates if p.is_file()), None)
    if not license_file:
        raise FileNotFoundError(f"Missing CPython license. Checked {candidates}")
    add("Python " + platform.python_version(), license_file)

    parts.append("Python dependencies and build tools (including the PyInstaller bootloader)\n")
    for package in packages():
        files = sorted(
            path
            for path in package.files or ()
            if path.name.lower().startswith(
                ("license", "licence", "copyright", "copying", "notice", "authors")
            )
            and not path.name.endswith((".py", ".pyc"))
        )
        if not files:
            raise FileNotFoundError(f"Missing license for {package.name} {package.version}")
        for path in files:
            add(f"{package.name} {package.version} / {path}", path.locate())

    # Linux may also bundle native libraries from the build host.
    for name in (
        "libgcc-s1",
        "libstdc++6",
        "libtcl8.6",
        "libtk8.6",
        "libx11-6",
        "libxau6",
        "libxdmcp6",
        "libxext6",
        "libxft2",
        "libxrender1",
        "libxss1",
        "libfreetype6",
        "libfontconfig1",
        "libpng16-16t64",
        "libpng16-16",
        "libuuid1",
        "libbrotli1",
        "libtinfo6",
        "libncursesw6",
        "libzstd1",
        "libreadline8t64",
        "libreadline8",
        "libffi8",
        "libssl3",
        "libssl3t64",
        "libsqlite3-0",
        "libbz2-1.0",
        "libexpat1",
        "liblzma5",
        "zlib1g",
    ):
        notice = Path("/usr/share/doc") / name / "copyright"
        if notice.is_file():
            add(f"Build host native library notice / {name}", notice)
    target.write_text("\n".join(parts), encoding="utf-8", newline="\n")
