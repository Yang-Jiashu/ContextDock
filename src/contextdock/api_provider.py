"""Explicit, text-only API workers. No discovery, fallback or provider SDK defaults."""

import asyncio
import hashlib
import json
import re
from contextlib import closing
from dataclasses import dataclass, field
from threading import Event
from urllib.parse import urlsplit

import httpx

from .store import clean

_PATH = {"chat": "/chat/completions", "responses": "/responses", "messages": "/messages"}
_LOOPBACK = ("localhost", "127.0.0.1", "::1")
_INVALID_URL = (
    "Use an HTTPS API base URL without credentials, query or fragment. "
    "HTTP is permitted only on loopback."
)
_INCOMPLETE = "The API did not return a complete text answer. Check the protocol and model."
_NO_MODELS = "This API does not support GET /models. Check the base URL and model manually."
_CHECK_TIMEOUT = 10


class Failure(ValueError):
    """Only fixed diagnostics can be shown to the user or a paired device."""


class Cancelled(Exception):
    """The worker stopped or lost its lease."""


def validate(protocol: str, base_url: str, model: str) -> str:
    """Validate public settings without loading a key or contacting the endpoint."""
    if not isinstance(protocol, str) or protocol not in _PATH:
        raise Failure("Choose the chat, responses or messages API protocol.")
    if not isinstance(model, str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._/@:-]{0,159}", model
    ):
        raise Failure("Use a valid API model ID of up to 160 characters.")
    try:
        clean(model, "model", 160)
        clean(base_url, "API base URL", 512)
    except ValueError:
        raise Failure("Check the API model and base URL. Keep credentials out of both.") from None
    if not re.fullmatch(
        r"https?://(?:[a-zA-Z0-9.-]+|\[::1\])(?::[0-9]+)?(?:/[a-zA-Z0-9._~-]+)*/?", base_url
    ):
        raise Failure(_INVALID_URL)
    try:
        target = urlsplit(base_url)
        port = target.port
        # Canonicalize with the same URL parser that will send the request.
        normalized = str(httpx.URL(base_url)).rstrip("/")
    except (ValueError, httpx.InvalidURL):
        raise Failure(_INVALID_URL) from None
    host = target.hostname or ""
    if host != "::1" and any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in host.split(".")
    ):
        raise Failure(_INVALID_URL)
    if (
        port == 0
        or len(host) > 253
        or any(part in (".", "..") for part in target.path.split("/"))
        or (target.scheme != "https" and host not in _LOOPBACK)
    ):
        raise Failure(_INVALID_URL)
    return normalized


@dataclass(frozen=True, repr=False)
class Connection:
    protocol: str
    base_url: str
    model: str
    key: str = field(repr=False)

    def __post_init__(self):
        base = validate(self.protocol, self.base_url, self.model)
        if not isinstance(self.key, str) or (
            self.key
            and (
                not re.fullmatch(r"[!-~]{1,4096}", self.key)
                or self.key in base
                or self.key in self.model
            )
        ):
            raise Failure("Use a valid API key separate from the model and URL.")
        if not self.key and urlsplit(base).hostname not in _LOOPBACK:
            raise Failure("Set an API key for this provider on the computer.")
        object.__setattr__(self, "base_url", base)

    @property
    def name(self) -> str:
        return f"{urlsplit(self.base_url).netloc} · {self.model}"

    @property
    def digest(self) -> str:
        # Bind approval to the full destination and protocol without persisting key material.
        return hashlib.sha256(
            f"{self.protocol}\n{self.base_url}\n{self.model}".encode()
        ).hexdigest()


def _headers(connection):
    headers = {"Accept-Encoding": "identity", "Accept": "application/json"}
    if connection.protocol == "messages":
        headers["anthropic-version"] = "2023-06-01"
        if connection.key:
            headers["x-api-key"] = connection.key
    elif connection.key:
        headers["Authorization"] = "Bearer " + connection.key
    return headers


async def _request(connection, prompt=None):
    path, body, limit = "/models", None, 4 * 1024 * 1024
    if prompt is not None:
        path, limit = _PATH[connection.protocol], 128 * 1024
        body = {"model": connection.model, "stream": False}
        if connection.protocol == "responses":
            body.update(input=prompt, store=False)
        else:
            body["messages"] = [{"role": "user", "content": prompt}]
            if connection.protocol == "messages":
                body["max_tokens"] = 4096
    try:
        async with (
            httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=None) as client,
            client.stream(
                "GET" if body is None else "POST",
                connection.base_url + path,
                headers=_headers(connection),
                json=body,
            ) as response,
        ):
            if response.status_code in (401, 403):
                raise Failure("API access denied. Check the key and model permissions.")
            if response.status_code == 429:
                raise Failure(
                    "API rate limit or quota reached. Check the provider and retry later."
                )
            if body is None and response.status_code in (404, 405, 501):
                raise Failure(_NO_MODELS)
            if response.status_code != 200:
                raise Failure("API request failed. Check the base URL, protocol and model.")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise Failure("Unsupported API response encoding.")
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                if len(raw) + len(chunk) > limit:
                    raise Failure("API response too large.")
                raw.extend(chunk)
        value = json.loads(raw)
    except Failure:
        raise
    except (httpx.HTTPError, httpx.InvalidURL, OSError):
        raise Failure("Cannot connect to the API. Check the provider URL and network.") from None
    except (ValueError, RecursionError):
        raise Failure("Invalid API response. Check the base URL and protocol.") from None
    if not isinstance(value, dict) or value.get("error") is not None:
        raise Failure("API returned an error. Check the protocol, model and key.")
    return value


def _run(coro):
    # asyncio.run waits for the default executor on exit. A blocked OS DNS lookup
    # would keep the worker busy after the request was cancelled. Closing our
    # private loop lets the resolver finish in the background without sending.
    with closing(asyncio.new_event_loop()) as loop:
        task = loop.create_task(coro)
        try:
            return loop.run_until_complete(task)
        finally:
            if not task.done():
                task.cancel()
                loop.run_until_complete(asyncio.gather(task, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())


def check(connection: Connection) -> None:
    """Only query the model list. Never issue a test generation or send project data."""

    async def discover():
        async with asyncio.timeout(_CHECK_TIMEOUT):
            return await _request(connection)

    try:
        models = _run(discover()).get("data")
    except TimeoutError:
        raise Failure("API model check timed out.") from None
    if not isinstance(models, list):
        raise Failure(_NO_MODELS)
    if not any(isinstance(m, dict) and m.get("id") == connection.model for m in models):
        raise Failure(
            "The selected model was not listed by GET /models. Check the model ID and key."
        )


def _text(message):
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("tool_calls") not in (None, [])
        or message.get("function_call") is not None
        or message.get("refusal")
    ):
        raise Failure(_INCOMPLETE)
    return message.get("content")


def _blocks(blocks, kind, ignored=()):
    if not isinstance(blocks, list):
        raise Failure(_INCOMPLETE)
    for part in blocks:
        if not isinstance(part, dict):
            raise Failure(_INCOMPLETE)
        if part.get("type") in ignored:
            continue
        if part.get("type") != kind or not isinstance(part.get("text"), str):
            raise Failure(_INCOMPLETE)
        yield part["text"]


def _extract(protocol, result):
    if protocol == "chat":
        choices = result.get("choices")
        if (
            not isinstance(choices, list)
            or len(choices) != 1
            or not isinstance(choices[0], dict)
            or choices[0].get("finish_reason") != "stop"
        ):
            raise Failure(_INCOMPLETE)
        return _text(choices[0].get("message"))
    if protocol == "messages":
        if result.get("type") != "message" or result.get("stop_reason") not in (
            "end_turn",
            "stop_sequence",
        ):
            raise Failure(_INCOMPLETE)
        return "\n".join(_blocks(_text(result), "text", ("thinking", "redacted_thinking")))

    if (
        result.get("status") != "completed"
        or result.get("incomplete_details") is not None
        or not isinstance(result.get("output"), list)
    ):
        raise Failure(_INCOMPLETE)
    parts = []
    for item in result["output"]:
        if not isinstance(item, dict) or item.get("status") not in (None, "completed"):
            raise Failure(_INCOMPLETE)
        if item.get("type") == "reasoning":
            continue
        if item.get("type") != "message" or item.get("status") != "completed":
            raise Failure(_INCOMPLETE)
        # Responses can include completed progress updates before the final message.
        if item.get("phase") == "commentary":
            continue
        if item.get("phase") not in (None, "final_answer"):
            raise Failure(_INCOMPLETE)
        parts.extend(_blocks(_text(item), "output_text"))
    return "\n".join(parts)


def answer(connection: Connection, prompt: str, timeout: float, lost: Event) -> str:
    """Apply a total deadline, including the response body, and stop on lease loss."""
    if timeout <= 0:
        raise TimeoutError

    async def run():
        async with asyncio.timeout(timeout):
            task = asyncio.create_task(_request(connection, prompt))
            try:
                while not task.done():
                    if lost.is_set():
                        raise Cancelled
                    await asyncio.wait({task}, timeout=0.1)
                if lost.is_set():
                    raise Cancelled
                return task.result()
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    text = _extract(connection.protocol, _run(run()))
    if not isinstance(text, str) or not text.strip() or (connection.key and connection.key in text):
        raise Failure(_INCOMPLETE)
    return text
