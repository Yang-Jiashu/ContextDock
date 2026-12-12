"""Text-only requests to a trusted Ollama server on this computer."""

import asyncio
import json
import os
import re
from dataclasses import dataclass
from threading import Event

import httpx

from .store import clean

_HOST = "http://127.0.0.1:11434"
_MODEL = "CONTEXTDOCK_OLLAMA_MODEL"
_UNAVAILABLE = f"Cannot contact Ollama at {_HOST}. Start Ollama on this computer."
_MISSING = f"Choose an installed local chat model from 'ollama list' with {_MODEL}."
_UNSUPPORTED = "Use an up-to-date Ollama with :local support and a local chat model."


class Failure(ValueError):
    """Only fixed, non-sensitive strings are safe to share with paired devices."""


class Cancelled(Exception):
    """The worker stopped or lost its lease."""


@dataclass(frozen=True)
class Model:
    name: str
    digest: str


def _client():
    # Ignore OLLAMA_HOST, system proxies and redirects. A wall clock deadline
    # covers the entire request sequence, including slow response bodies.
    return httpx.AsyncClient(base_url=_HOST, trust_env=False, follow_redirects=False, timeout=None)


async def _request(client, path, payload=None):
    limit = 128 * 1024 if path == "/api/chat" else 4 * 1024 * 1024
    try:
        async with client.stream(
            "GET" if payload is None else "POST",
            path,
            json=payload,
            headers={"Accept-Encoding": "identity"},
        ) as response:
            if (
                response.status_code != 200
                or response.headers.get("content-encoding", "identity") != "identity"
            ):
                raise Failure(_UNSUPPORTED)
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > limit:
                    raise Failure("Ollama response too large.")
                raw.extend(chunk)
        value = json.loads(raw)
    except Failure:
        raise
    except (httpx.HTTPError, httpx.InvalidURL):
        raise Failure(_UNAVAILABLE) from None
    except (ValueError, RecursionError):
        raise Failure(_UNSUPPORTED) from None
    if not isinstance(value, dict) or "error" in value or _remote(value):
        raise Failure(_UNSUPPORTED)
    return value


def _remote(info):
    return bool(info.get("remote_host") or info.get("remote_model"))


async def _inspect(client, name):
    models = (await _request(client, "/api/tags")).get("models")
    if not isinstance(models, list):
        raise Failure(_UNSUPPORTED)
    matches = [
        row for row in models if isinstance(row, dict) and row.get("model", row.get("name")) == name
    ]
    if len(matches) != 1:
        raise Failure(_MISSING)
    row = matches[0]
    digest = row.get("digest")
    if (
        _remote(row)
        or row.get("name", name) != name
        or type(row.get("size")) is not int
        or row["size"] <= 0
        or not isinstance(digest, str)
        or not re.fullmatch("[a-f0-9]{64}", digest)
    ):
        raise Failure(_MISSING)
    # Force Ollama's local source even for an installed alias. Older daemons
    # that cannot resolve a tagged model followed by :local fail closed.
    show = await _request(client, "/api/show", {"model": name + ":local"})
    caps = show.get("capabilities")
    if not isinstance(caps, list) or "completion" not in caps:
        raise Failure(_UNSUPPORTED)
    return Model(name, digest)


def connect() -> Model:
    """Validate before advertising a worker. No CLI, pull or fallback."""
    name = os.environ.get(_MODEL, "")
    if (
        len(name) > 160
        or "cloud" in name.lower()
        or name.lower().endswith(":local")
        or not re.fullmatch(
            r"(?:[a-zA-Z0-9][\w-]*/)?[a-zA-Z0-9][\w.-]*(?::[a-zA-Z0-9][\w.-]*)?", name, re.ASCII
        )
    ):
        raise Failure(_MISSING)
    clean(name, "model", 160)
    if ":" not in name:
        name += ":latest"

    async def preflight():
        async with asyncio.timeout(10), _client() as client:
            return await _inspect(client, name)

    try:
        return asyncio.run(preflight())
    except TimeoutError:
        raise Failure(_UNAVAILABLE) from None


async def _chat(model, prompt, lost):
    async with _client() as client:
        if await _inspect(client, model.name) != model:
            raise Failure("Installed Ollama model changed. Restart the worker.")
        if lost.is_set():
            raise Cancelled
        local = model.name + ":local"
        result = await _request(
            client,
            "/api/chat",
            {
                "model": local,
                "stream": False,
                "messages": [{"role": "user", "content": prompt}],
                "options": {"num_predict": 2048},
                "truncate": False,
            },
        )
    message = result.get("message")
    if (
        result.get("model") not in (local, model.name)
        or result.get("done") is not True
        or result.get("done_reason") not in (None, "stop")
        or not isinstance(message, dict)
        or message.get("role") != "assistant"
        or not isinstance(message.get("content"), str)
        or message.get("tool_calls")
        or message.get("images")
    ):
        raise Failure("Ollama returned an incomplete or unsupported answer. Try a shorter request.")
    return message["content"]


def answer(model: Model, prompt: str, timeout: int, lost: Event) -> str:
    """Cancel the HTTP request on lease loss, shutdown or a wall-clock timeout."""

    async def run():
        async with asyncio.timeout(timeout):
            task = asyncio.create_task(_chat(model, prompt, lost))
            try:
                while not task.done():
                    if lost.is_set():
                        raise Cancelled
                    await asyncio.wait({task}, timeout=0.1)
                return task.result()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    return asyncio.run(run())
