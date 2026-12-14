"""Opt-in Codex Responses provider, isolated from operator and checkout settings."""

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .store import clean

_BASE = "CONTEXTDOCK_CODEX_BASE_URL"
_MODEL = "CONTEXTDOCK_CODEX_MODEL"
_KEY = "CONTEXTDOCK_CODEX_API_KEY"


@dataclass(frozen=True, repr=False)
class Gateway:
    argv: tuple[str, ...]
    base_url: str
    model: str
    key: str = field(repr=False)

    @property
    def name(self):
        # The approval needs the destination and model. Never expose path or key.
        return f"{urlsplit(self.base_url).netloc} · {self.model}"

    @property
    def digest(self):
        return hashlib.sha256(f"{self.base_url}\n{self.model}".encode()).hexdigest()

    def prepare(self, directory, env):
        # Use a clean CODEX_HOME for each call. Never edit the operator's config,
        # enable their hooks, or send unrelated login credentials to a gateway.
        home = Path(directory) / "codex-home"
        home.mkdir(mode=0o700)
        config = (
            f"model = {json.dumps(self.model)}\n"
            'model_provider = "contextdock"\n'
            "[model_providers.contextdock]\n"
            'name = "ContextDock"\n'
            f"base_url = {json.dumps(self.base_url)}\n"
            'wire_api = "responses"\n'
            f'env_key = "{_KEY}"\n'
        )
        (home / "config.toml").write_text(config, encoding="utf-8")
        env.update(CODEX_HOME=str(home), CONTEXTDOCK_CODEX_API_KEY=self.key)
        return self.argv


def configured(argv: list[str]) -> Gateway | list[str]:
    """Freeze the operator's explicit choice before advertising the worker."""
    if not any(k in os.environ for k in (_BASE, _MODEL, _KEY)):
        return argv
    url, model, key = (os.environ.get(k, "") for k in (_BASE, _MODEL, _KEY))
    if not all((url, model, key)):
        raise ValueError(f"Configure {_BASE}, {_MODEL} and {_KEY} together for a Codex gateway.")
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/:-]{0,159}", model)
        or key in url
        or key in model
        or not key.isascii()
        or not key.isprintable()
        or any(c.isspace() for c in key)
    ):
        raise ValueError("Invalid Codex gateway model or API key.")
    clean(model, "model", 160)
    clean(url, "gateway URL", 512)
    try:
        target = urlsplit(url)
        valid = (
            re.fullmatch(
                r"https?://(?:[a-zA-Z0-9.-]+|\[::1\])(?::[0-9]+)?(?:/[a-zA-Z0-9._~-]+)*/?", url
            )
            and target.hostname
            and target.port != 0
            and not any(p in (".", "..") for p in target.path.split("/"))
            and (target.scheme == "https" or target.hostname in ("localhost", "127.0.0.1", "::1"))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(
            "Use an HTTPS Codex gateway base URL without embedded credentials, query or fragment. "
            "HTTP is permitted only on loopback."
        )
    return Gateway(
        tuple(v for v in argv if v != "--ignore-user-config"), url.rstrip("/"), model, key
    )
