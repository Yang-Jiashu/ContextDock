"""Computer-local API settings. Only resolve secrets from the worker's environment."""

import json
import os
import re
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .api_provider import Connection, validate
from .store import clean

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-flash"
_BUILTINS = ("deepseek", "api")
_MAX_FILE = 4096
# Prevent a copied gateway example from forwarding a vendor's standard credential.
_VENDOR_ORIGINS = {
    "DEEPSEEK_API_KEY": DEEPSEEK_BASE_URL,
    "OPENAI_API_KEY": "https://api.openai.com",
    "ANTHROPIC_API_KEY": "https://api.anthropic.com",
}


def profile_name(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", value):
        raise ValueError(
            "Use a lowercase profile name starting with a letter (a-z, 0-9, _, -, max 48)."
        )
    return clean(value, "profile name", 48)


def _inspect(path: Path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or (directory and not stat.S_ISDIR(info.st_mode))
        or (not directory and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1))
        or (os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o022))
    ):
        raise ValueError("Use a private, user-owned provider directory and files without links.")
    return info


def _directory(home: Path | None, *, create=False) -> Path:
    root = Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock").expanduser()
    folder = root / "providers"
    for path in (root, folder):
        if create:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        _inspect(path, directory=True)
    return folder


def _path(home, name, *, create=False):
    if profile_name(name) in _BUILTINS:
        raise ValueError(
            "Built-in providers use environment settings. Choose another profile name."
        )
    # Prefix for Windows device filenames such as CON and NUL.
    return _directory(home, create=create) / f"profile-{name}.json"


def _settings(name, protocol, base_url, model, key_env):
    base_url = validate(protocol, base_url, model)
    if not isinstance(key_env, str) or (
        key_env and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}_(?:KEY|TOKEN)", key_env)
    ):
        raise ValueError("Use an uppercase environment variable name ending in _KEY or _TOKEN.")
    if not key_env and urlsplit(base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Use --key-env NAME for this provider. Never pass the API key itself.")
    vendor = _VENDOR_ORIGINS.get(key_env)
    if vendor and urlsplit(base_url)._replace(path="").geturl() != vendor:
        raise ValueError("Use a dedicated key and environment variable for this gateway.")
    key = os.getenv(key_env) if key_env else None
    if key and any(key in text for text in (model, base_url, name)):
        raise ValueError("Keep the key out of the profile name, model and URL.")
    return {"protocol": protocol, "base_url": base_url, "model": model, "key_env": key_env}


def _load(home, name):
    if profile_name(name) == "deepseek":
        return _settings(name, "chat", DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, "DEEPSEEK_API_KEY")
    if name == "api":
        base = os.getenv("CONTEXTDOCK_API_BASE_URL")
        model = os.getenv("CONTEXTDOCK_API_MODEL")
        if not base or not model:
            raise ValueError(
                "Set CONTEXTDOCK_API_BASE_URL and CONTEXTDOCK_API_MODEL or choose --profile."
            )
        return _settings(
            name, os.getenv("CONTEXTDOCK_API_PROTOCOL", "chat"), base, model, "CONTEXTDOCK_API_KEY"
        )
    path = _path(home, name)
    info = _inspect(path)
    if info is None:
        raise ValueError("Unknown API profile. Run 'contextdock provider list' on this computer.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("API profile changed while opening it. Retry.")
        raw = stream.read(_MAX_FILE + 1)
    try:
        data = json.loads(raw.decode("utf-8")) if len(raw) <= _MAX_FILE else None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or set(data) != {"protocol", "base_url", "model", "key_env"}:
        raise ValueError("Invalid API profile. Recreate it with 'contextdock provider set'.")
    return _settings(name, **data)


def _connection(settings):
    env = settings["key_env"]
    key = os.getenv(env, "") if env else ""
    if (
        env
        and not key
        and urlsplit(settings["base_url"]).hostname not in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError(f"Set the API key in {env} on this computer and restart the worker.")
    return Connection(
        settings["protocol"],
        settings["base_url"],
        settings["model"],
        key,
    )


def resolve(home: Path | None, profile: str) -> Connection:
    """Resolve a trusted local profile once, when starting a worker or a model check."""
    return _connection(_load(home, profile))


def _summary(name, settings):
    try:
        _connection(settings)
        ready = True
    except ValueError:
        ready = False
    return dict(name=name, builtin=name in _BUILTINS, configured=ready, **settings)


def list_profiles(home: Path | None = None) -> list[dict]:
    """No network or project access. Never echo malformed configuration or secret values."""
    folder = _directory(home)
    names = sorted(
        p.stem.removeprefix("profile-")
        for p in folder.glob("profile-*.json")
        if p.stem.removeprefix("profile-") not in _BUILTINS
    )
    summaries = []
    for name in (*_BUILTINS, *names):
        profile_name(name)
        try:
            settings = _load(home, name)
        except ValueError:
            settings = {"protocol": "", "base_url": "", "model": "", "key_env": ""}
        summaries.append(_summary(name, settings))
    return summaries


def save(
    home: Path | None, name: str, *, protocol: str, base_url: str, model: str, key_env=""
) -> dict:
    """Atomically replace one profile. API keys are not an input to this operation."""
    profile_name(name)
    settings = _settings(name, protocol, base_url, model, key_env)
    path = _path(home, name, create=True)
    _inspect(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
            temporary = Path(temp.name)
            json.dump(settings, temp, indent=2)
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return _summary(name, settings)


def remove(home: Path | None, name: str) -> None:
    path = _path(home, name)
    if not _inspect(path):
        raise ValueError("Unknown API profile. Run 'contextdock provider list' on this computer.")
    path.unlink()
