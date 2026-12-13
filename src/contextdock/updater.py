"""Verify an official standalone archive and stage it alongside the current installation."""

import asyncio
import gzip
import hashlib
import os
import platform
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib
from pathlib import Path

import httpx

from . import updates

_LIMIT = 160 * 1024 * 1024
_CHUNK = 256 * 1024
_INVALID = "Invalid or incomplete ContextDock release. Check the official release page."
_FAILED = "Could not prepare the update. Check connectivity, disk space and folder permissions."


def platform_name():
    if not getattr(sys, "frozen", False):
        return None
    system = {"win32": "windows", "darwin": "macos", "linux": "linux"}.get(sys.platform)
    cpu = platform.machine().lower()
    cpu = {"amd64": "x86_64", "aarch64": "arm64"}.get(cpu, cpu)
    if system and (cpu == "x86_64" or (system == "macos" and cpu == "arm64")):
        return f"{system}-{cpu}"
    return None


def _root(home):
    return (
        Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
        .expanduser()
        .absolute()
    )


def _directory(home, *, create=True):
    root = _root(home)
    for folder in (root, root / "updates"):
        if create:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
            raise ValueError(_FAILED)
        if os.name == "posix":
            info = folder.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ValueError(_FAILED)
    return root / "updates"


def mode(home):
    """Unknown, unreadable and missing settings all mean no network activity."""
    try:
        marker = _directory(home, create=False) / "startup"
        if marker.is_file() and not marker.is_symlink() and marker.stat().st_size <= 8:
            value = marker.read_bytes()
            if value in (b"check", b"prepare"):
                return value.decode("ascii")
    except (ValueError, OSError):
        pass
    return "off"


def set_mode(home, value):
    if value not in ("off", "check", "prepare"):
        raise ValueError("Unknown startup setting")
    folder = _directory(home)
    with tempfile.TemporaryDirectory(dir=folder) as work:
        marker = Path(work) / "startup"
        marker.write_bytes(value.encode("ascii"))
        marker.replace(folder / "startup")


def _asset(release, name, version):
    assets = release.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ValueError(_INVALID)
    hits = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(hits) != 1:
        raise ValueError(_INVALID)
    asset = hits[0]
    url = f"https://github.com/{updates._REPO}/releases/download/v{version}/{name}"
    size, digest = asset.get("size"), asset.get("digest")
    if (
        asset.get("state") != "uploaded"
        or asset.get("browser_download_url") != url
        or type(size) is not int
        or not 0 < size <= _LIMIT
        or not isinstance(digest, str)
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
    ):
        raise ValueError(_INVALID)
    return url, size, digest[7:]


async def _download(url, path, size, digest):
    headers = {"Accept-Encoding": "identity", "User-Agent": "ContextDock"}
    async with (
        asyncio.timeout(180),
        httpx.AsyncClient(
            trust_env=True, verify=True, follow_redirects=False, timeout=20
        ) as client,
    ):
        # GitHub serves release binaries via one short-lived HTTPS redirect.
        for attempt in range(2):
            async with client.stream("GET", url, headers=headers) as response:
                if attempt == 0 and response.status_code in (302, 307):
                    url = httpx.URL(response.headers.get("location", ""))
                    if (
                        url.scheme != "https"
                        or url.host != "release-assets.githubusercontent.com"
                        or url.port is not None
                        or url.userinfo
                        or url.fragment
                        or not url.path.startswith("/github-production-release-asset/")
                    ):
                        raise ValueError(_INVALID)
                    client.cookies.clear()
                    continue
                if (
                    response.status_code != 200
                    or response.headers.get("content-encoding", "identity") != "identity"
                ):
                    raise ValueError(_INVALID)
                length = response.headers.get("content-length")
                if length is not None and length != str(size):
                    raise ValueError(_INVALID)
                computed = hashlib.sha256()
                with path.open("xb") as output:
                    async for part in response.aiter_bytes(_CHUNK):
                        if output.tell() + len(part) > size:
                            raise ValueError(_INVALID)
                        computed.update(part)
                        output.write(part)
                    if output.tell() != size or computed.hexdigest() != digest:
                        raise ValueError(_INVALID)
                return


def _copy(stream, target, limit):
    with target.open("xb") as output:
        while part := stream.read(_CHUNK):
            if output.tell() + len(part) > limit:
                raise ValueError(_INVALID)
            output.write(part)


def _unpack(archive, work, binary):
    # Only fixed, flat names from packaging/release_assets.py are written.
    output = work / "app"
    output.mkdir(mode=0o700)
    checksum = binary + ".sha256"
    remaining = {binary: _LIMIT, checksum: 256, "INSTALL.md": 1 << 20, "LICENSES.txt": 8 << 20}

    def copy(name, size, source):
        limit = remaining.pop(name, 0)
        if not 0 < size <= limit:
            raise ValueError(_INVALID)
        target = output / name
        with source() as stream:
            _copy(stream, target, size)
        if target.stat().st_size != size:
            raise ValueError(_INVALID)

    if binary.endswith(".exe"):
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                if (
                    not stat.S_ISREG(item.external_attr >> 16)
                    or item.orig_filename != item.filename
                    or item.flag_bits & 1
                    or item.compress_type != zipfile.ZIP_DEFLATED
                ):
                    raise ValueError(_INVALID)
                copy(item.filename, item.file_size, lambda entry=item: z.open(entry))
    else:
        # Bound decompression including padding and headers, not just member sizes.
        plain = work / "archive.tar"
        with gzip.open(archive, "rb") as stream:
            _copy(stream, plain, sum(remaining.values()) + (1 << 20))
        with tarfile.open(plain, "r:") as tar:
            for item in tar:
                if item.type != tarfile.REGTYPE or item.issparse() or item.linkname:
                    raise ValueError(_INVALID)
                copy(item.name, item.size, lambda entry=item: tar.extractfile(entry))
    if remaining:
        raise ValueError(_INVALID)
    digest = _hash(output / binary)
    if (output / checksum).read_bytes() != f"{digest}  {binary}\n".encode("ascii"):
        raise ValueError(_INVALID)
    return output, digest


def _hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(home, release, version):
    target = platform_name()
    if not target or not updates._STABLE.fullmatch(version):
        raise ValueError(_INVALID)
    windows = target.startswith("windows")
    binary = "contextdock-" + target + (".exe" if windows else "")
    name = f"ContextDock-{version}-{target}" + (".zip" if windows else ".tar.gz")
    url, size, digest = _asset(release, name, version)
    try:
        root = _directory(home)
        cache = root / name
        destination = root / f"{version}-{target}"
        with tempfile.TemporaryDirectory(dir=root) as temp:
            work = Path(temp)
            downloaded = work / name
            cached = os.path.lexists(cache)
            if cached:
                if cache.is_symlink() or not cache.is_file() or cache.stat().st_size != size:
                    raise ValueError(_INVALID)
                with cache.open("rb") as stream:
                    _copy(stream, downloaded, size)
                if downloaded.stat().st_size != size or _hash(downloaded) != digest:
                    raise ValueError(_INVALID)
            else:
                asyncio.run(_download(url, downloaded, size, digest))
            output, checksum = _unpack(downloaded, work, binary)
            if not cached:
                os.link(downloaded, cache)
            if not os.path.lexists(destination):
                (output / binary).chmod(0o700)
                output.rename(destination)
            else:
                if destination.is_symlink() or destination.resolve() != destination:
                    raise ValueError(_INVALID)
                if {p.name for p in destination.iterdir()} != {p.name for p in output.iterdir()}:
                    raise ValueError(_INVALID)
                for original in output.iterdir():
                    existing = destination / original.name
                    if (
                        existing.is_symlink()
                        or not existing.is_file()
                        or existing.stat().st_size != original.stat().st_size
                        or _hash(existing) != _hash(original)
                    ):
                        raise ValueError(_INVALID)
        return {"version": version, "executable": str(destination / binary), "sha256": checksum}
    except (
        ValueError,
        OSError,
        httpx.HTTPError,
        httpx.InvalidURL,
        ImportError,
        EOFError,
        tarfile.TarError,
        zipfile.BadZipFile,
        zlib.error,
        RuntimeError,
    ):
        raise ValueError(_FAILED) from None


def launch_verified(home, result):
    """Run only the just-verified staging result after explicit confirmation in the desktop."""
    target = platform_name()
    version = result["version"]
    if not target or not updates._STABLE.fullmatch(version):
        raise ValueError(_INVALID)
    binary = "contextdock-" + target + (".exe" if target.startswith("windows") else "")
    expected = _directory(home, create=False) / f"{version}-{target}" / binary
    executable = Path(result["executable"])
    if (
        executable.resolve() != expected
        or executable != expected
        or _hash(executable) != result["sha256"]
    ):
        raise ValueError(_INVALID)
    subprocess.Popen(
        [str(executable), "--home", str(_root(home)), "desktop"],
        cwd=executable.parent,
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return True
