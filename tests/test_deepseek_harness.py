"""Exercise the isolated DeepSeek Harness profile without user credentials."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest

from contextdock import deepseek_harness as dsh
from contextdock import worker
from contextdock.api_provider import Connection

_KEY = "synthetic-test-key"
_START = {"type": "session", "sessionId": "abc"}
_END = {"type": "final", "sessionId": "abc", "reason": {"kind": "completed"}, "text": "答复"}


def _events(*events):
    return b"\r\n".join(json.dumps(event).encode() for event in events)


def test_dsh_minimal_profile_is_private_and_uses_frozen_key(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", _KEY)
    monkeypatch.setattr(worker, "executable", lambda engine, root: "/opt/bin/dsh")
    harness = worker._command("dsh", tmp_path)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "changed")
    assert harness.name == "api.deepseek.com · deepseek-flash"
    assert harness.digest == worker._command("dsh", tmp_path).digest
    assert harness.key == _KEY
    env = {
        "PATH": "/opt/bin",
        "DSH_HOME": "inherited",
        "HOME": "inherited",
        "NODE_OPTIONS": "inherited",
        "DEEPSEEK_BASE_URL": "inherited",
        "OPENAI_API_KEY": "inherited",
        "HTTPS_PROXY": "inherited",
    }
    argv = harness.prepare(tmp_path, env)
    assert argv == ("/opt/bin/dsh", "--profile", "contextdock", "--json", "-")
    assert env["PATH"] == "/opt/bin"
    assert env["DEEPSEEK_API_KEY"] == _KEY
    assert env["DSH_TELEMETRY_DISABLED"] == "1"
    assert "inherited" not in env.values()
    assert env["DSH_HOME"] == env["HOME"] == str(tmp_path / "dsh-home")
    profile = Path(env["DSH_HOME"]) / "profiles" / "contextdock"
    manifest = json.loads((profile / "package.json").read_text(encoding="utf-8"))
    assert manifest["dsh"]["profile"]["bundles"] == []
    patch = (profile / "cordis.patch.yml").read_text(encoding="utf-8")
    assert _KEY not in repr((harness, argv, manifest, patch))
    assert "dsh-headless/startup" in patch
    assert "https://api.deepseek.com" in patch
    assert "DEEPSEEK_API_KEY" in patch
    assert "includeRuntimeContext: false" in patch
    for forbidden in ("dsh-base", "mcp", "tool-fs", "bash", "subprocess", "dsh-session-log"):
        assert forbidden not in patch


def test_dsh_profile_uses_explicit_destination_and_key(tmp_path, monkeypatch):
    url = "https://Example.invalid/private/v1/"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "unrelated")
    monkeypatch.setattr(worker, "executable", lambda engine, root: "/opt/bin/dsh")
    connection = Connection("chat", url, "custom/model:1", _KEY)
    harness = worker._command("dsh", tmp_path, connection=connection)
    assert harness.name == "example.invalid · custom/model:1"
    assert harness.key == _KEY
    assert harness.digest == connection.digest
    assert harness.digest != Connection("chat", url, "custom/model:2", _KEY).digest
    assert harness.digest != Connection("chat", url + "v2", "custom/model:1", _KEY).digest
    profile = tmp_path / "dsh-home" / "profiles" / "contextdock"
    harness.prepare(tmp_path, {})
    patch = (profile / "cordis.patch.yml").read_text(encoding="utf-8")
    assert connection.base_url in patch and connection.model in patch
    assert "api.deepseek.com" not in patch and _KEY not in patch


def test_dsh_needs_a_key_even_on_loopback(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "executable", lambda engine, root: "/opt/bin/dsh")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        worker._command("dsh", tmp_path)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "unrelated")
    connection = Connection("chat", "http://127.0.0.1:8080", "model", "")
    with pytest.raises(ValueError, match="key"):
        worker._command("dsh", tmp_path, connection=connection)


def test_dsh_only_returns_final_text():
    assert (
        dsh.summary(
            _events(
                _START,
                {"type": "status", "phase": "turn_start"},
                {"type": "thinking", "text": "private"},
                {"type": "text", "text": "intermediate"},
                _END,
            )
        )
        == "答复"
    )


@pytest.mark.parametrize(
    "output",
    [
        b"",
        b"\xff",
        b"invalid JSON",
        _events(_END),
        _events(_START, []),
        _events(_START, {"type": "error"}, _END),
        _events(_START, {"type": "tool_call"}, _END),
        _events(_START, {"type": "tool_result"}, _END),
        _events(_START, _END, _END),
        _events(_START, dict(_END, sessionId="another")),
        _events(_START, dict(_END, reason={"kind": "error"})),
        _events(_START, dict(_END, reason=None)),
        _events(_START, dict(_END, truncated=True)),
        _events(_START, dict(_END, text="  ")),
    ],
)
def test_dsh_requires_successful_tool_free_session(output):
    with pytest.raises(ValueError, match="completed text answer"):
        dsh.summary(output)


@pytest.mark.skipif(not os.getenv("CONTEXTDOCK_TEST_DSH"), reason="needs a trusted dsh executable")
def test_dsh_real_cli_with_loopback_chat_stream(tmp_path, monkeypatch):
    """Opt in with a trusted absolute path. Only the loopback fixture receives test text."""
    program = Path(os.environ["CONTEXTDOCK_TEST_DSH"])
    assert program.is_absolute() and program.is_file()
    requests = []

    class Chat(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), body))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, reason in [({"role": "assistant", "content": "你好"}, None), ({}, "stop")]:
                chunk = {
                    "id": "fixture",
                    "object": "chat.completion.chunk",
                    "model": body["model"],
                    "created": 1234567,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
                }
                self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Chat) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/v1"
            monkeypatch.setattr(worker.shutil, "which", lambda engine, *, path: str(program))
            connection = Connection("chat", url, "local/model", _KEY)
            command = worker._command("dsh", tmp_path, connection=connection)
            job = {
                "task": {"title": "--test", "files": ["sample.py"]},
                "note": {"body": "请核对交接"},
            }
            answer = worker._answer(command, "dsh", job, 30, Event(), tmp_path)
        finally:
            server.shutdown()
            thread.join()
    assert answer == "你好"
    [(path, auth, body)] = requests
    assert path == "/v1/chat/completions" and auth == "Bearer " + _KEY
    assert body["model"] == "local/model" and body["stream"] is True
    assert not body.get("tools")
    system, user = body["messages"]
    assert system["role"] == "system" and str(tmp_path) not in system["content"]
    assert user["role"] == "user"
    for fragment in ("--test", "sample.py", "请核对交接"):
        assert fragment in str(user["content"])
