"""Read stable release metadata and opt in to side-by-side standalone updates."""

import asyncio
import json
import re

import httpx

from . import __version__

_REPO = "Yang-Jiashu/ContextDock"
_API = f"https://api.github.com/repos/{_REPO}/releases/latest"
_DEADLINE = 8
_LIMIT = 512 * 1024
_STABLE = re.compile(r"\.".join([r"(0|[1-9][0-9]{0,8})"] * 3))
_INVALID = "Could not verify the latest stable ContextDock release on GitHub."
_UNAVAILABLE = "Could not check GitHub for updates. Check your connection or try again later."


async def _metadata():
    headers = {
        "User-Agent": "ContextDock",
        "Accept": "application/vnd.github+json",
        "Accept-Encoding": "identity",
    }
    async with (
        asyncio.timeout(_DEADLINE),
        httpx.AsyncClient(trust_env=True, verify=True, follow_redirects=False, timeout=5) as client,
        client.stream("GET", _API, headers=headers) as response,
    ):
        if response.status_code != 200:
            raise ValueError(_UNAVAILABLE)
        if response.headers.get("content-encoding", "identity") != "identity":
            raise ValueError(_INVALID)
        raw = bytearray()
        async for chunk in response.aiter_bytes():
            if len(raw) + len(chunk) > _LIMIT:
                raise ValueError(_INVALID)
            raw.extend(chunk)
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None


def _latest():
    """Compare the installed version with a stable release on the upstream repository."""
    installed = _STABLE.fullmatch(__version__)
    if not installed:
        raise ValueError("Update checks require a stable installed version of ContextDock.")
    try:
        release = asyncio.run(_metadata())
    except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, ImportError):
        raise ValueError(_UNAVAILABLE) from None

    if (
        not isinstance(release, dict)
        or release.get("draft") is not False
        or release.get("prerelease") is not False
    ):
        raise ValueError(_INVALID)
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError(_INVALID)
    latest = _STABLE.fullmatch(tag[1:])
    if not latest:
        raise ValueError(_INVALID)
    url = f"https://github.com/{_REPO}/releases/tag/{tag}"
    if release.get("html_url") != url:
        raise ValueError(_INVALID)

    return release, {
        "installed": __version__,
        "latest": latest.group(),
        "update_available": tuple(map(int, latest.groups())) > tuple(map(int, installed.groups())),
        "url": url,
    }


def check() -> dict:
    """Request public metadata only, without fetching assets or changing user settings."""
    return _latest()[1]


def stage(home=None, expected_version=None) -> dict:
    """Recheck the latest stable release and verify its standalone build without running it."""
    from . import updater

    if not updater.platform_name():
        raise ValueError("Automatic staging requires a supported standalone desktop build.")
    release, info = _latest()
    if not info["update_available"]:
        raise ValueError("No newer stable release is available.")
    if expected_version is not None and info["latest"] != expected_version:
        raise ValueError("The latest release changed. Check again before updating.")
    return updater.prepare(home, release, info["latest"])
