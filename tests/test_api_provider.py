"""Exercise each wire protocol in process. No live provider, secret or paid request."""

import asyncio
import json
import socket
from dataclasses import replace
from threading import Event
from types import SimpleNamespace

import httpx
import pytest

from contextdock import api_provider as api

MODEL = "deepseek-flash"
KEY = "synthetic-test-credential"
DEEPSEEK = api.Connection("chat", "https://api.deepseek.com/", MODEL, KEY)
GATEWAY = api.Connection("responses", "https://EXAMPLE.invalid:8443/private/v1/", "acme/llm:1", KEY)
CLAUDE = api.Connection("messages", "https://example.invalid/v1", "claude-test", KEY)
PROMPT = "请总结一下今天的安排。"


@pytest.fixture
def server(monkeypatch):
    state = SimpleNamespace(requests=[], response=None, handler=None)

    async def handler(request):
        state.requests.append(request)
        if state.handler:
            return await state.handler(request)
        return state.response

    client = httpx.AsyncClient

    def new_client(**kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(api.httpx, "AsyncClient", new_client)
    monkeypatch.setenv("HTTPS_PROXY", "https://proxy.invalid")
    monkeypatch.setenv("OPENAI_API_KEY", "never-read")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "never-read")
    return state


def chat(text="你好", finish="stop", **fields):
    message = {"role": "assistant", "content": text, **fields}
    return {"choices": [{"finish_reason": finish, "message": message}]}


def responses(status="completed"):
    return {
        "status": status,
        "output": [
            {"type": "reasoning", "summary": [{"text": "private"}]},
            {
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "你好"}],
            },
        ],
    }


def messages(reason="end_turn"):
    return {
        "type": "message",
        "role": "assistant",
        "stop_reason": reason,
        "content": [
            {"type": "thinking", "thinking": "private"},
            {"type": "redacted_thinking", "data": "private"},
            {"type": "text", "text": "你好"},
        ],
    }


def test_public_destination_and_binding():
    assert GATEWAY.base_url == "https://example.invalid:8443/private/v1"
    assert GATEWAY.name == "example.invalid:8443 · acme/llm:1"
    assert KEY not in repr(GATEWAY) and "private" not in repr(GATEWAY)
    assert api.validate("chat", "https://api.deepseek.com/", MODEL) == DEEPSEEK.base_url
    assert api.validate("chat", "https://API.DeepSeek.com:443/", MODEL) == DEEPSEEK.base_url
    assert len(GATEWAY.digest) == 64
    assert replace(GATEWAY, key="changed").digest == GATEWAY.digest
    assert replace(GATEWAY, protocol="chat").digest != GATEWAY.digest
    assert replace(GATEWAY, model="chat").digest != GATEWAY.digest
    assert replace(GATEWAY, base_url="https://example.invalid:8443/v1").digest != GATEWAY.digest


@pytest.mark.parametrize(
    "url",
    [
        None,
        "http://example.invalid",
        "http://127.0.0.1.invalid",
        "http://localhost@external.invalid",
        "http://0.0.0.0",
        "https://example.invalid?auth=private",
        "https://example.invalid/#key",
        "https://user:private@example.invalid",
        "https://example.invalid:0",
        "https://example.invalid:65536",
        "https://example.invalid\\private",
        "https://example.invalid//v1",
        "https://example.invalid/../v1",
        "https://example.invalid/%2e%2e/v1",
        "https://example.invalid/sk-" + "x" * 32,
        "https://example.invalid/" + KEY,
        "https://.invalid",
        "https://999.2.3.4",
        "https://[::1",
        "https://example.invalid/\n",
    ],
)
def test_no_unsafe_destinations(url):
    with pytest.raises(api.Failure) as error:
        replace(DEEPSEEK, base_url=url)
    assert KEY not in str(error.value) and "private" not in str(error.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"protocol": "custom"},
        {"protocol": []},
        {"model": ""},
        {"model": None},
        {"model": "my model"},
        {"model": "sk-" + "x" * 32},
        {"model": KEY},
        {"key": None},
        {"key": ""},
        {"key": "not valid"},
        {"key": "a\r\nHeader: value"},
    ],
)
def test_invalid_settings_rejected_without_network(server, changes):
    with pytest.raises(api.Failure):
        replace(DEEPSEEK, **changes)
    assert not server.requests


@pytest.mark.parametrize(
    "connection, path, result",
    [
        (DEEPSEEK, "/chat/completions", chat(reasoning_content="private")),
        (GATEWAY, "/private/v1/responses", responses()),
        (CLAUDE, "/v1/messages", messages()),
    ],
)
def test_only_explicit_destination_and_final_answer(server, connection, path, result):
    server.response = httpx.Response(200, json=result)
    assert api.answer(connection, PROMPT, 5, Event()) == "你好"
    (request,) = server.requests
    assert request.method == "POST"
    assert request.url.netloc.decode() == connection.name.split(" · ")[0]
    assert request.url.path == path and not request.url.query
    assert request.headers["accept-encoding"] == "identity"
    if connection is CLAUDE:
        assert request.headers["x-api-key"] == KEY
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert "authorization" not in request.headers
    else:
        assert request.headers["authorization"] == f"Bearer {KEY}"
        assert "x-api-key" not in request.headers
    body = {"model": connection.model, "stream": False}
    if connection is GATEWAY:
        body.update(input=PROMPT, store=False)
    else:
        body["messages"] = [{"role": "user", "content": PROMPT}]
        if connection is CLAUDE:
            body["max_tokens"] = 4096
    assert json.loads(request.content) == body


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_local_keyless_request_never_uses_ambient_auth(host, server):
    connection = api.Connection("chat", f"http://{host}:8080/v1", "local", "")
    server.response = httpx.Response(200, json=chat())
    assert api.answer(connection, PROMPT, 5, Event()) == "你好"
    (request,) = server.requests
    assert str(request.url) == f"http://{host}:8080/v1/chat/completions"
    assert not {"authorization", "x-api-key", "cookie"} & request.headers.keys()


def test_only_final_answer_from_responses(server):
    result = responses()
    message = result["output"][-1]
    message["phase"] = "final_answer"
    result["output"].insert(
        1,
        {
            **message,
            "phase": "commentary",
            "content": [{"type": "output_text", "text": "private"}],
        },
    )
    server.response = httpx.Response(200, json=result)
    assert api.answer(GATEWAY, PROMPT, 5, Event()) == "你好"


@pytest.mark.parametrize("connection", [DEEPSEEK, GATEWAY, CLAUDE])
def test_check_uses_only_model_listing(connection, server):
    server.response = httpx.Response(200, json={"data": [{"id": connection.model}]})
    assert api.check(connection) is None
    (request,) = server.requests
    assert request.method == "GET" and not request.content
    assert str(request.url) == connection.base_url + "/models"
    if connection is CLAUDE:
        assert request.headers["x-api-key"] == KEY
    else:
        assert request.headers["authorization"] == f"Bearer {KEY}"


@pytest.mark.parametrize(
    "status, body, match",
    [
        (200, {"data": [{"id": "private"}]}, "not listed"),
        (200, {"other": "private"}, "GET /models"),
        (405, {"error": "private"}, "GET /models"),
        (404, {"error": "private"}, "GET /models"),
        (401, {"error": "private"}, "denied"),
        (429, {"error": "private"}, "quota"),
    ],
)
def test_no_test_prompt_fallback(server, status, body, match):
    server.response = httpx.Response(status, json=body)
    with pytest.raises(api.Failure, match=match) as error:
        api.check(DEEPSEEK)
    assert "private" not in str(error.value)
    (request,) = server.requests
    assert request.method == "GET"


@pytest.mark.parametrize(
    "connection,result",
    [
        (DEEPSEEK, chat(finish="length")),
        (DEEPSEEK, chat(finish="tool_calls")),
        (DEEPSEEK, chat(tool_calls=[{"name": "unsafe"}])),
        (DEEPSEEK, chat(function_call={"name": "unsafe"})),
        (DEEPSEEK, chat(refusal="private")),
        (DEEPSEEK, chat(text=" ")),
        (DEEPSEEK, chat(text=None)),
        (DEEPSEEK, chat(text=KEY)),
        (DEEPSEEK, {"choices": [None]}),
        (DEEPSEEK, {"choices": chat()["choices"] * 2}),
        (GATEWAY, responses(status="incomplete")),
        (GATEWAY, {**responses(), "incomplete_details": {"reason": "max_output_tokens"}}),
        (GATEWAY, {**responses(), "output": [{"type": "reasoning"}]}),
        (GATEWAY, {**responses(), "output": [{"type": "function_call"}, *responses()["output"]]}),
        (
            GATEWAY,
            {**responses(), "output": [{**responses()["output"][1], "status": "in_progress"}]},
        ),
        (CLAUDE, messages(reason="max_tokens")),
        (CLAUDE, messages(reason="tool_use")),
        (CLAUDE, {**messages(), "content": [*messages()["content"], {"type": "tool_use"}]}),
        (CLAUDE, {**messages(), "content": [{"type": "thinking"}]}),
        (CLAUDE, {**messages(), "role": "user"}),
    ],
)
def test_rejects_nonfinal_unsafe_and_tool_outputs(server, connection, result):
    server.response = httpx.Response(200, json=result)
    with pytest.raises(api.Failure) as error:
        api.answer(connection, PROMPT, 5, Event())
    assert KEY not in str(error.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(307, headers={"location": "https://private.invalid"}),
        httpx.Response(500, text="private"),
        httpx.Response(200, json={"error": "private"}),
        httpx.Response(200, text="private"),
        httpx.Response(200, content=b"[" * 3000),
        httpx.Response(200, content=b"x" * 150_000),
        httpx.Response(200, headers={"content-encoding": "other"}, json=chat()),
        None,
    ],
)
def test_redacts_provider_and_network_errors(server, response):
    async def handler(request):
        if response is None:
            raise httpx.ConnectError(f"private {KEY}")
        return response

    server.handler = handler
    with pytest.raises(api.Failure) as error:
        api.answer(DEEPSEEK, PROMPT, 5, Event())
    assert len(server.requests) == 1
    assert "private" not in str(error.value) and KEY not in str(error.value)


def test_lease_already_lost_never_sends(server):
    lost = Event()
    lost.set()
    with pytest.raises(api.Cancelled):
        api.answer(DEEPSEEK, PROMPT, 5, lost)
    with pytest.raises(TimeoutError):
        api.answer(DEEPSEEK, PROMPT, 0, Event())
    assert not server.requests


@pytest.mark.parametrize("stop", ["timeout", "lease", "check"])
def test_wall_clock_deadline_and_cancellation_close_stream(server, stop, monkeypatch):
    lost, closed = Event(), Event()

    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self):
            if stop == "lease":
                lost.set()
            while True:
                yield b" "
                await asyncio.sleep(0.01)

        async def aclose(self):
            closed.set()

    server.response = httpx.Response(200, stream=SlowBody())
    if stop == "check":
        monkeypatch.setattr(api, "_CHECK_TIMEOUT", 0.1)
        with pytest.raises(api.Failure, match="timed out"):
            api.check(DEEPSEEK)
    else:
        with pytest.raises(api.Cancelled if stop == "lease" else TimeoutError):
            api.answer(DEEPSEEK, PROMPT, 2 if stop == "lease" else 0.1, lost)
    assert closed.is_set()


def test_stop_during_dns_does_not_wait_for_the_resolver(monkeypatch):
    lost, release, waited = Event(), Event(), Event()

    def resolver(*args, **kwargs):
        lost.set()
        if not release.wait(timeout=3):
            waited.set()
        raise socket.gaierror("test lookup")

    monkeypatch.setattr(socket, "getaddrinfo", resolver)
    try:
        with pytest.raises(api.Cancelled):
            api.answer(GATEWAY, PROMPT, 5, lost)
        assert not waited.is_set()
    finally:
        release.set()
