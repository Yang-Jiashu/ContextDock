"""Provider bindings across independent profiles, CLI harnesses and phone dispatch."""

import json
import sys
import time
from io import BytesIO
from pathlib import Path

import pytest

from contextdock import api_provider, assistant, providers, worker
from contextdock.store import CredentialError

KEY = "fixture-only-119"


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path / "private")


@pytest.mark.parametrize(
    "engine,protocol", [("codex", "responses"), ("claude", "messages"), ("dsh", "chat")]
)
def test_cli_gateway_uses_isolated_auth_and_matching_protocol(
    phone, monkeypatch, tmp_path, engine, protocol
):
    monkeypatch.setattr(worker.shutil, "which", lambda *a, **kw: sys.executable)
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "unrelated")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "unrelated")
    monkeypatch.setenv("CONTEXTDOCK_CODEX_BASE_URL", "https://ignored.invalid")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://ignored.invalid")
    connection = api_provider.Connection(
        protocol, "https://model.example/group/v1", "my-model", KEY
    )
    command = worker._command(engine, phone.root, connection=connection)
    assert command.name == "model.example · my-model" and KEY not in repr(command)
    environment = worker._environment("gateway", phone.root)
    args = command.prepare(str(tmp_path), environment)
    assert not any(KEY in arg for arg in args)
    assert command.key == KEY and KEY in environment.values()
    assert (
        "unrelated" not in environment.values()
        and "https://ignored.invalid" not in environment.values()
    )
    if engine == "claude":
        assert "--bare" in args and "--restricted" in args
        assert environment["ANTHROPIC_BASE_URL"] == "https://model.example/group"
        assert environment["ANTHROPIC_API_KEY"] == KEY
        assert args[args.index("--model") + 1] == "my-model"
    if engine == "codex":
        assert "--ignore-user-config" not in args
        config = Path(environment["CODEX_HOME"]) / "config.toml"
        assert connection.base_url in config.read_text() and KEY not in config.read_text()
    other = "responses" if protocol != "responses" else "chat"
    with pytest.raises(ValueError, match="protocol"):
        worker._command(
            engine,
            phone.root,
            connection=api_provider.Connection(other, connection.base_url, "my-model", KEY),
        )


@pytest.mark.parametrize("engine", ["dsh", "claude"])
def test_cli_escaped_echoed_key_never_becomes_result(engine):
    escaped = '"\\u0066' + KEY[1:] + '"'
    if engine == "claude":
        output = '{"is_error":false,"subtype":"success","result":' + escaped + "}"
    else:
        output = (
            '{"type":"session","sessionId":"x"}\n{"type":"final","reason":{"kind":"completed"},"sessionId":"x","text":'
            + escaped
            + "}"
        )
    assert KEY not in output
    with pytest.raises(CredentialError):
        worker._summary(engine, BytesIO(output.encode()), secret=KEY)


@pytest.mark.parametrize("isolated", [True, False])
def test_two_profiles_same_protocol_never_share_a_client(tmp_path, monkeypatch, isolated):
    home = tmp_path / "private"
    root = tmp_path / "project"
    root.mkdir()
    phone = assistant.workspace(None if isolated else root, home)
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.02)
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "other"))
    calls = []

    def fake(conn, prompt, timeout, lost):
        calls.append(
            (conn.model, conn.base_url, conn.key, json.loads(prompt.split("\n", 1)[1])["title"])
        )
        return conn.model + " replied"

    monkeypatch.setattr(api_provider, "answer", fake)
    for profile in ("one", "two"):
        env = profile.upper() + "_API_KEY"
        monkeypatch.setenv(env, KEY + profile)
        providers.save(
            home,
            profile,
            protocol="chat",
            base_url=f"https://{profile}.example/v1",
            model=profile,
            key_env=env,
        )
    with worker.worker_group(phone, ["api:one", "api:two=second"]) as alive:
        assert alive()
        for label, profile in [("one", "one"), ("second", "two")]:
            task = phone.create_task("ask " + label, to_agent=label)
            ref = task["id"], task["revision"]
            preview = phone.preview_dispatch(*ref)
            assert preview["model"] == f"{profile}.example · {profile}"
            with pytest.raises(ValueError, match="model changed"):
                phone.route_task(*ref, engine="api", device="approval")
            phone.route_task(*ref, engine="api", device="approval", model_id=preview["model_id"])
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and len(phone.list_tasks(status="done")["tasks"]) < 2:
            time.sleep(0.05)
        assert sorted(calls) == [
            ("one", "https://one.example/v1", KEY + "one", "ask one"),
            ("two", "https://two.example/v1", KEY + "two", "ask second"),
        ]
        assert KEY not in json.dumps(phone.read())
    with phone._transaction() as db:
        assert not worker.active_workers(db)
        assert not db.execute("SELECT * FROM worker_ollama").fetchall()


@pytest.mark.parametrize("engine", ["codex", "claude", "dsh", "api", "deepseek"])
def test_fresh_preview_required_for_new_session_even_same_url(phone, monkeypatch, engine):
    monkeypatch.setattr(worker.shutil, "which", lambda *a, **kw: sys.executable)
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 10)
    protocol = {"claude": "messages", "codex": "responses"}.get(engine, "chat")
    config = api_provider.Connection(protocol, "https://example.org/v1", "face", KEY)

    def launch():
        return worker.worker_group(phone, [engine + "=same"], provider_connections={engine: config})

    task = phone.create_task("test", to_agent="same")
    ref = task["id"], task["revision"]
    with launch():
        old = phone.preview_dispatch(*ref)
        assert old["model"] == config.name
        assert (
            "model"
            not in json.loads(assistant.snapshot(phone, {}, tasks_only=True)[0])["workers"][0]
        )
    with launch():
        assert old["model_id"] != phone.preview_dispatch(*ref)["model_id"]
        with pytest.raises(ValueError, match="model changed"):
            phone.route_task(*ref, device="test", engine=engine, model_id=old["model_id"])
