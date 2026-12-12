"""An isolated Chat Completions server stands in for a local model."""

import importlib.util
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest

from contextdock import stdio, worker

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "local_chat_agent.py"
REQUEST = {
    "protocol": "contextdock.worker.v1",
    "title": "复核摘要",
    "handoff": "查看会议记录。",
    "files": ["minutes.txt"],
    "instructions": "Use only this material.",
}


class LocalChat(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.server.seen.append((self.command, self.path, dict(self.headers), body))
        status, data = self.server.replies[self.path]
        raw = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        if status in (301, 302, 307, 308):
            self.send_header("Location", "/unexpected")
        self.end_headers()
        self.wfile.write(raw)

    do_POST = do_GET


@pytest.fixture
def local():
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalChat) as server:
        server.seen = []
        server.replies = {
            "/v1/models": (200, {"data": [{"id": "local-model"}]}),
            "/v1/chat/completions": (
                200,
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": "已复核。",
                                "reasoning_content": "private reasoning",
                            },
                        }
                    ]
                },
            ),
        }
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=2)


@pytest.fixture
def adapter(local, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    spec = importlib.util.spec_from_file_location("local_chat_agent", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert not local.seen
    module.PORT = local.server_port
    return module


def test_real_worker_to_local_model(local, tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    copy = tmp_path / "model.py"
    copy.write_text(
        EXAMPLE.read_text(encoding="utf-8").replace("PORT = 1234", f"PORT = {local.server_port}"),
        encoding="utf-8",
    )
    command = stdio.Adapter.load(copy, project, worker._system_path(project))
    job = {"task": {"title": "Review", "files": []}, "note": {"body": "Review notes."}}
    assert worker._answer(command, "stdio", job, 10, Event(), project) == "已复核。"
    assert [(m, p) for m, p, _, _ in local.seen] == [
        ("GET", "/v1/models"),
        ("POST", "/v1/chat/completions"),
    ]
    _, _, headers, raw = local.seen[-1]
    assert headers["Content-Type"] == "application/json"
    assert "Authorization" not in headers
    sent = json.loads(raw)
    assert sent["model"] == "local-model"
    assert sent["stream"] is False
    assert sent["messages"][0]["role"] == "system"
    assert json.loads(sent["messages"][1]["content"]) == {
        "title": "Review",
        "files": [],
        "handoff": "Review notes.",
    }


def test_model_selection_is_local_only_and_no_redirects(adapter, local):
    adapter.MODEL = "pinned"
    answer = adapter.answer({**REQUEST, "model": "override", "port": 1})
    assert answer == {"protocol": stdio.PROTOCOL, "answer": "已复核。"}
    assert len(local.seen) == 1
    assert json.loads(local.seen[0][-1])["model"] == "pinned"
    local.replies["/v1/chat/completions"] = (307, {})
    with pytest.raises(ValueError):
        adapter.answer(REQUEST)
    assert len(local.seen) == 2


@pytest.mark.parametrize("models", [[], [{"id": "a"}, {"id": "b"}], [{"id": ""}]])
def test_ambiguous_discovery_never_sends_prompt(adapter, local, models):
    local.replies["/v1/models"] = (200, {"data": models})
    with pytest.raises(ValueError):
        adapter.answer(REQUEST)
    assert len(local.seen) == 1 and not local.seen[0][-1]


@pytest.mark.parametrize("invalid", ["truncated", "tool", "wrong_role", "large", "malformed"])
def test_invalid_replies(adapter, local, invalid):
    choice = local.replies["/v1/chat/completions"][1]["choices"][0]
    if invalid == "truncated":
        choice["finish_reason"] = "length"
    elif invalid == "tool":
        choice["message"]["tool_calls"] = [{"name": "foo"}]
    elif invalid == "wrong_role":
        choice["message"]["role"] = "user"
    elif invalid == "large":
        adapter.MAX_REPLY_BYTES = 1024
        local.replies["/v1/chat/completions"] = (200, b"x" * 2048)
    else:
        local.replies["/v1/chat/completions"] = (200, b"bad")
    with pytest.raises(ValueError):
        adapter.answer(REQUEST)


def test_wrong_input_does_not_connect(adapter, local):
    with pytest.raises(ValueError):
        adapter.answer({**REQUEST, "protocol": "wrong"})
    assert not local.seen
