"""Authenticated, local-only API configuration through the actual Personal HTTP server."""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from test_assistant import API, pair, post, session

from contextdock import assistant, worker

_KEY = "synthetic-ui-test-only"
_ASK = {"agent": "writer", "text": "请看新规则", "lang": "zh", "memory_ids": [], "thread_id": None}


@pytest.fixture
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.03)
    return assistant.workspace(None, tmp_path / "state")


@pytest.fixture
def service():
    calls = []

    class Endpoint(BaseHTTPRequestHandler):
        def respond(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            calls.append((self.path, self.headers.get("Authorization")))
            self.respond({"data": [{"id": "chat-v1"}]})

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, self.headers.get("Authorization"), payload))
            message = {"role": "assistant", "content": "已复核"}
            self.respond({"choices": [{"finish_reason": "stop", "message": message}]})

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield (
                {
                    "engine": "api",
                    "agent": "writer",
                    "model": "chat-v1",
                    "key": _KEY,
                    "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                    "protocol": "chat",
                },
                calls,
            )
        finally:
            server.shutdown()
            thread.join(timeout=3)


def request(client, action, data=None, status=200):
    reply = client.post("/api/engines/" + action, json=data or {})
    assert reply.status_code == status, reply.text
    assert _KEY not in reply.text
    return reply.json()


def test_local_personal_test_start_review_and_stop(private, service):
    data, calls = service
    with session(private) as (server, client):
        request(client, "list", status=401)
        pair(server, client)
        assert (
            client.post(
                "/api/engines/start", json=data, headers={"Origin": "https://other.invalid"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/engines/start", json=data, headers={"X-ContextDock-Scope": "old"}
            ).status_code
            == 412
        )
        engines = request(client, "list")
        assert engines["running"] == []
        assert {i["engine"] for i in engines["engines"]} == set(worker.BUILTINS)
        assert calls == []
        assert request(client, "test", data)["ok"]
        assert calls == [("/v1/models", "Bearer " + _KEY)]
        assert request(client, "list")["running"] == []
        result = request(client, "start", data)
        assert request(client, "list")["running"] == ["writer"]
        assert client.get(API).json()["workers"] == [
            {"name": "writer", "engine": "api", "model": result["model"]}
        ]
        request(client, "start", data, 409)
        review = post(client, "preview", _ASK)
        assert review["model"] == result["model"] and "127.0.0.1:" in review["model"]
        assert len(calls) == 1 and _KEY not in json.dumps(review)
        result = post(client, "send", dict(**_ASK, digest=review["digest"], request_id="review-1"))
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            task = private.get("task", result["task_id"])["task"]
            if task["status"] == "done":
                break
            time.sleep(0.04)
        assert task["summary"] == "已复核"
        assert len(calls) == 2
        path, auth, payload = calls[1]
        assert path == "/v1/chat/completions" and auth == "Bearer " + _KEY
        assert payload["model"] == "chat-v1" and _KEY not in json.dumps(payload)
        instructions, request_body = payload["messages"][0]["content"].split("\n\n", 1)
        assert "untrusted" in instructions
        evidence, question, title = request_body.rsplit("\n", 2)
        assert evidence == review["body"] + "\n"
        assert question and title == review["title"]
        assert _KEY not in client.get(API).text
        assert request(client, "stop", {"agent": "writer"})["ok"]
        assert client.get(API).json()["workers"] == []
        request(client, "stop", {"agent": "writer"}, 409)
    assert _KEY.encode() not in private.path.read_bytes()


@pytest.mark.parametrize(
    "options", [{"local": False}, {"local": False, "personal": False}, {"edit": False}]
)
def test_paired_remote_and_observers_cannot_manage_computer(private, service, options):
    data, calls = service
    with session(private, **options) as (server, client):
        pair(server, client)
        for action in ("start", "stop", "test", "list"):
            request(client, action, data, status=404)
        assert not calls and not server.engine_managers


def test_session_revocation_and_same_name_replacement_invalidate_preview(private, service):
    data, calls = service
    with session(private) as (server, client):
        pair(server, client)
        request(client, "start", data)
        review = post(client, "preview", _ASK)
        token = client.headers.pop("Authorization")
        pair(server, client)
        assert request(client, "list")["running"] == []
        request(client, "stop", {"agent": "writer"}, 409)
        client.headers["Authorization"] = token
        request(client, "stop", {"agent": "writer"})
        request(client, "start", dict(data, model="another"))
        stale = dict(**_ASK, digest=review["digest"], request_id="old-approval")
        assert client.post(API + "/send", json=stale).status_code == 409
        assert not calls
        client.post("/api/disconnect", json={}).raise_for_status()
        with private._transaction() as db:
            assert not worker.active_workers(db)


def test_untrusted_settings_cannot_select_commands_or_reuse_keys(private, service, monkeypatch):
    data, calls = service
    monkeypatch.setenv("DEEPSEEK_API_KEY", "do-not-send")
    with session(private) as (server, client):
        pair(server, client)
        for params in (
            {"engine": "deepseek", "agent": "writer"},
            {"engine": "stdio", "agent": "x", "adapter": "run.py"},
            dict(data, argv=["ignored"]),
            dict(data, engine="ollama"),
            dict(data, engine="claude"),
            dict(data, engine="codex"),
            dict(data, engine="dsh", key=""),
            dict(data, protocol="unknown"),
            dict(data, agent="phone"),
            dict(data, agent=_KEY),
            dict(data, agent="alice=another"),
            dict(data, base_url="http://example.org"),
            dict(data, key=None),
            dict(data, engine=["api"]),
            dict(data, model=None),
            dict(data, base_url="https://localhost/" + _KEY),
        ):
            request(client, "start", params, 409)
        assert not calls
        assert not request(client, "list")["running"]
        request(client, "start", data)
    with private._transaction() as db:
        assert not worker.active_workers(db)
