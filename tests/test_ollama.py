"""Loopback HTTP contract via an in-process transport, with real worker leases."""

import asyncio
import json
import os
import time
from threading import Event
from types import SimpleNamespace

import httpx
import pytest

from contextdock import conversations, ollama, worker
from contextdock.store import Store

MODEL = "qwen3:8b"
LOCAL = MODEL + ":local"
ENV = "CONTEXTDOCK_OLLAMA_MODEL"
FIELDS = {"agent": "writer", "text": "怎么做？", "memory_ids": [], "thread_id": None, "lang": "zh"}


@pytest.fixture
def api(monkeypatch):
    state = SimpleNamespace(
        requests=[],
        models=[{"model": MODEL, "name": MODEL, "digest": "a" * 64, "size": 5000}],
        show={"capabilities": ["completion", "tools"]},
        chat={
            "model": LOCAL,
            "done": True,
            "message": {"role": "assistant", "content": "先做计划。", "thinking": "private"},
        },
        override=None,
    )

    async def handler(request):
        assert request.url.scheme == "http" and request.url.host == "127.0.0.1"
        assert request.url.port == 11434 and "authorization" not in request.headers
        state.requests.append(request)
        if state.override:
            return await state.override(request)
        if request.url.path == "/api/tags":
            assert request.method == "GET" and not request.content
            return httpx.Response(200, json={"models": state.models})
        assert request.method == "POST"
        body = json.loads(request.content)
        assert body["model"] == LOCAL
        if request.url.path == "/api/show":
            assert body == {"model": LOCAL}
            return httpx.Response(200, json=state.show)
        assert request.url.path == "/api/chat"
        assert body["stream"] is False and "tools" not in body
        assert len(body["messages"]) == 1 and body["messages"][0]["role"] == "user"
        return httpx.Response(200, json=state.chat)

    client = httpx.AsyncClient

    def new_client(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setenv(ENV, MODEL)
    monkeypatch.setenv("OLLAMA_HOST", "https://example.invalid")
    monkeypatch.setenv("HTTP_PROXY", "https://example.invalid")
    monkeypatch.setattr(ollama.httpx, "AsyncClient", new_client)
    return state


@pytest.fixture
def project(tmp_path):
    return [Store(tmp_path, name, home=tmp_path / "journals") for name in ("writer", "phone")]


@pytest.mark.parametrize(
    "name",
    ["", "qwen:cloud", "q:8b-CLOUD", "q:8b:local", "https://host/name", "a/b/c", "../model", "a b"],
)
def test_invalid_or_cloud_name_never_contacts_service(api, monkeypatch, name):
    monkeypatch.setenv(ENV, name)
    with pytest.raises(ValueError, match=ENV):
        ollama.connect()
    assert not api.requests


@pytest.mark.parametrize("issue", ["missing", "alias", "cloud_show", "empty", "embed", "digest"])
def test_requires_installed_local_chat_model(api, project, issue):
    if issue == "missing":
        api.models.clear()
    elif issue == "alias":
        api.models[0]["remote_host"] = "https://example.invalid"
    elif issue == "cloud_show":
        api.show["remote_model"] = "remote"
    elif issue == "empty":
        api.models[0]["size"] = 0
    elif issue == "embed":
        api.show["capabilities"] = ["embedding"]
    else:
        api.models[0]["digest"] = None
    with pytest.raises(ValueError), worker.worker_group(project[1], ["ollama=writer"]):
        pytest.fail("worker advertised without local model")
    with project[1]._transaction() as db:
        assert not worker.active_workers(db)
    assert all(r.url.path != "/api/chat" for r in api.requests)


@pytest.mark.parametrize("issue", ["redirect", "offline", "error", "malformed", "oversize"])
def test_failed_preflight_no_redirect_or_body_leak(api, issue):
    async def override(request):
        if issue == "redirect":
            return httpx.Response(307, headers={"location": "https://example.invalid"})
        if issue == "offline":
            raise httpx.ConnectError("private")
        if issue == "error":
            return httpx.Response(404, json={"error": "private"})
        if issue == "oversize":
            return httpx.Response(200, content=b"x" * 5_000_000)
        return httpx.Response(200, content=b"private")

    api.override = override
    with pytest.raises(ValueError, match="Ollama") as error:
        ollama.connect()
    assert "private" not in str(error.value)
    assert len(api.requests) == 1


def test_personal_group_explicit_once_with_model_name_and_matching_prompt(
    api, project, monkeypatch
):
    _, phone = project
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.02)
    with worker.worker_group(phone, ["ollama=writer"]) as running:
        preview = conversations.preview(phone, **FIELDS)
        assert preview["model"] == MODEL and preview["engine"] == "ollama"
        assert len(preview["model_id"]) == 64
        assert [r.url.path for r in api.requests] == ["/api/tags", "/api/show"]
        args = dict(**FIELDS, digest=preview["digest"], device="phone", request_id="once")
        result = conversations.send(phone, **args)
        assert conversations.send(phone, **args) == result
        deadline = time.monotonic() + 5
        while phone.get("task", result["task_id"])["task"]["status"] != "done":
            assert running() and time.monotonic() < deadline
            time.sleep(0.02)
        assert conversations.history(phone)[0]["turns"][0]["answer"] == "先做计划。"
        assert not phone.search("private")["notes"]
    with phone._transaction() as db:
        assert not worker.active_workers(db)
        assert db.execute("SELECT COUNT(*) FROM worker_ollama").fetchone()[0] == 0
    assert [r.url.path for r in api.requests] == ["/api/tags", "/api/show"] * 2 + ["/api/chat"]
    prompt = json.loads(api.requests[-1].content)["messages"][0]["content"]
    assert json.loads(prompt.split("\n", 1)[1]) == {
        "title": preview["title"],
        "handoff": preview["body"],
        "files": [],
    }


def test_preview_invalidated_by_worker_restart_for_both_modes(api, project):
    writer, phone = project
    task = phone.create_task("test", to_agent="writer")
    key = task["id"], task["revision"]
    with worker._lease(writer, "ollama"):
        personal = conversations.preview(phone, **FIELDS)
        task_preview = phone.preview_dispatch(*key)
        assert task_preview["model"] == MODEL
        assert task_preview["model_id"] == personal["model_id"]
    with worker._lease(writer, "ollama"):
        new = phone.preview_dispatch(*key)
        assert new["model_id"] != task_preview["model_id"]
        with pytest.raises(ValueError):
            conversations.send(
                phone, **FIELDS, digest=personal["digest"], device="phone", request_id="x"
            )
        for model_id in (None, task_preview["model_id"]):
            with pytest.raises(ValueError):
                phone.route_task(*key, device="phone", engine="ollama", model_id=model_id)
        phone.route_task(*key, device="phone", engine="ollama", model_id=new["model_id"])
        assert writer.claim_dispatch()["task"]["title"] == "test"


@pytest.mark.parametrize(
    "issue", ["changed", "secret", "tools", "partial", "truncated", "role", "ok"]
)
def test_standalone_worker_checks_model_before_prompt_and_filters_answer(
    api, project, monkeypatch, issue
):
    writer, phone = project
    task = phone.create_task("test", to_agent="writer")
    key = task["id"], task["revision"]
    original = writer.claim_dispatch

    def dispatch(**kwargs):
        assert original(**kwargs) is None
        shown = phone.preview_dispatch(*key)
        phone.route_task(*key, device="phone", engine=shown["engine"], model_id=shown["model_id"])
        if issue == "changed":
            api.models[0]["digest"] = "b" * 64
        if issue == "secret":
            api.chat["message"]["content"] = "x" * 1200 + " sk-" + "z" * 35
        if issue == "tools":
            api.chat["message"]["tool_calls"] = [{"name": "tool"}]
        if issue == "partial":
            api.chat["done"] = False
        if issue == "truncated":
            api.chat["done_reason"] = "length"
        if issue == "role":
            api.chat["message"]["role"] = "system"
        return original(**kwargs)

    monkeypatch.setattr(writer, "claim_dispatch", dispatch)
    worker.run_worker(writer, "ollama", once=True)
    updated = phone.get("task", task["id"])["task"]
    if issue == "ok":
        assert updated["status"] == "done" and updated["summary"] == "先做计划。"
    else:
        assert updated["status"] == "open" and not updated["summary"]
        if issue == "secret":
            assert phone.search("possible credential", kind="blocker")["notes"]
            assert not phone.search("Check local Ollama")["notes"]
        else:
            assert phone.search("Check local Ollama")["notes"]
        assert not phone.search("zzzzzzzz")["notes"]
    assert any(r.url.path == "/api/chat" for r in api.requests) == (issue != "changed")


@pytest.mark.parametrize("stop", [False, True])
def test_stalled_request_cancelled_on_timeout_or_lease_loss(api, stop):
    model = ollama.connect()
    lost, cancelled = Event(), Event()

    async def stall(request):
        if stop:
            lost.set()
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.set()

    api.override = stall
    with pytest.raises(ollama.Cancelled if stop else TimeoutError):
        ollama.answer(model, "prompt", 1 if stop else 0.1, lost)
    assert cancelled.is_set()


def test_remote_devices_can_only_confirm_the_advertised_model(api, project):
    from contextdock.remote import RemoteRequest

    writer, phone = project
    task = phone.create_task("test", to_agent="writer")
    request = SimpleNamespace(
        server=SimpleNamespace(store=phone, personal=False),
        path="/api/preview",
    )
    ref = {"task_id": task["id"], "revision": task["revision"]}
    with worker._lease(writer, "ollama"):
        shown = RemoteRequest._edit(request, ref, "phone")
        assert shown["engine"] == "ollama" and shown["model"] == MODEL
        request.path = "/api/dispatch"
        base = {**ref, "engine": "ollama"}
        approved = {**base, "model_id": shown["model_id"]}
        for invalid in (
            base,
            {**approved, "model": MODEL},
            {**approved, "host": "https://example.invalid"},
            {**approved, "model_id": MODEL},
        ):
            with pytest.raises(ValueError):
                RemoteRequest._edit(request, invalid, "phone")
        assert writer.claim_dispatch() is None
        RemoteRequest._edit(request, approved, "phone")
        assert writer.claim_dispatch()["task"]["id"] == task["id"]
        assert writer.claim_dispatch() is None


def test_desktop_discovery_only_reads_installed_local_candidates(api, monkeypatch):
    def row(name, **changes):
        return {"model": name, "digest": "b" * 64, "size": 1, **changes}

    monkeypatch.delenv(ENV)
    api.models.extend(
        [
            row("alpha:4b", capabilities=["completion"]),
            row("zeta"),
            row("demo:cloud"),
            row("beta:7b-CLOUD"),
            row("secret", remote_host="https://example.invalid"),
            row("alias", remote_model="remote"),
            row("embed", capabilities=["embedding"]),
            row("invalid", digest="broken"),
            row("model", size=0),
            row("duplicate"),
            row("duplicate:latest", remote_host="https://example.invalid"),
            row("https://example.invalid"),
            row("sk-" + "x" * 35),
            row(123),
            {"name": None},
            None,
        ]
    )
    assert ollama.available_models() == ["alpha:4b", MODEL, "zeta:latest"]
    api.models.clear()
    assert ollama.available_models() == []
    assert [(r.method, r.url.path) for r in api.requests] == [("GET", "/api/tags")] * 2
    assert ENV not in os.environ


@pytest.mark.parametrize("issue", ["timeout", "redirect", "offline", "malformed"])
def test_desktop_discovery_errors_are_bounded_and_do_not_leak(api, monkeypatch, issue):
    async def override(request):
        if issue == "timeout":
            await asyncio.sleep(10)
        if issue == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid"})
        if issue == "offline":
            raise httpx.ConnectError("private")
        return httpx.Response(200, json={"models": "private"})

    monkeypatch.setattr(ollama, "_DISCOVERY_TIMEOUT", 0.1)
    api.override = override
    with pytest.raises(ollama.Failure, match="Ollama") as error:
        ollama.available_models()
    assert "private" not in str(error.value)
    assert [r.url.path for r in api.requests] == ["/api/tags"]


@pytest.mark.parametrize("configured", [None, "other:installed"])
def test_desktop_selection_overrides_environment_for_only_this_group(
    api, project, monkeypatch, configured
):
    if configured is None:
        monkeypatch.delenv(ENV)
    else:
        monkeypatch.setenv(ENV, configured)
    phone = project[1]
    with worker.worker_group(phone, ["ollama=writer"], ollama_model=MODEL):
        assert conversations.preview(phone, **FIELDS)["model"] == MODEL
        assert os.getenv(ENV) == configured
    assert os.getenv(ENV) == configured
    with pytest.raises(ValueError):
        ollama.connect()


@pytest.mark.parametrize("selected", ["", "model:cloud", "../other", "example:local", 123])
def test_bad_desktop_selection_never_falls_back_to_configured_model(api, selected):
    with pytest.raises(ValueError):
        ollama.connect(selected)
    assert not api.requests


def test_desktop_selection_gets_rechecked_before_starting_a_worker(api, project):
    assert ollama.available_models() == [MODEL]
    api.models[0]["remote_model"] = "remote"
    with (
        pytest.raises(ValueError),
        worker.worker_group(project[1], ["ollama=writer"], ollama_model=MODEL),
    ):
        pytest.fail("worker advertised after model changed")
    assert [r.url.path for r in api.requests] == ["/api/tags", "/api/tags"]
