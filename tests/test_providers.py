"""Offline coverage of provider setup, validation and worker selection."""

import json
import os

import httpx
import pytest

from contextdock import cli, providers, worker

_CONFIG = {
    "protocol": "chat",
    "base_url": "https://gateway.example/v1",
    "model": "vendor/demo",
    "key_env": "WORK_API_KEY",
}


@pytest.fixture(autouse=True)
def private_env(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "default"))
    for key in (
        "WORK_API_KEY",
        "DEEPSEEK_API_KEY",
        "CONTEXTDOCK_API_KEY",
        "CONTEXTDOCK_API_BASE_URL",
        "CONTEXTDOCK_API_MODEL",
        "CONTEXTDOCK_API_PROTOCOL",
    ):
        monkeypatch.delenv(key, raising=False)


def test_setup_and_check_cli_use_only_local_home_and_get_models(tmp_path, monkeypatch, capsys):
    home = tmp_path / "different"
    root = tmp_path / "nonexistent"
    token = "sk-" + "z" * 36
    monkeypatch.setenv("WORK_API_KEY", token)
    calls = []

    def exchange(request):
        assert request.headers["authorization"] == "Bearer " + token
        calls.append((request.method, str(request.url), request.content))
        return httpx.Response(200, json={"data": [{"id": "vendor/demo"}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(exchange), **kw)
    )

    def run(*args, code=0):
        flags = ["--project", str(root), "--home", str(home), "--envelope", "provider"]
        assert cli.main([*flags, *args]) == code
        out, err = capsys.readouterr()
        assert token not in out + err and not err
        return json.loads(out)["error" if code else "result"]

    assert len(run("list")["profiles"]) == 2 and not home.exists()
    saved = run(
        "set",
        "work",
        "--protocol",
        "chat",
        "--base-url",
        _CONFIG["base_url"] + "/",
        "--model",
        _CONFIG["model"],
        "--key-env",
        "WORK_API_KEY",
    )
    assert saved == {**_CONFIG, "name": "work", "builtin": False, "configured": True}
    assert run("list")["profiles"][-1] == saved
    assert not calls
    (path,) = home.rglob("*.json")
    assert json.loads(path.read_text()) == _CONFIG
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == path.parent.stat().st_mode & 0o077 == 0
    assert token not in repr(providers.resolve(home, "work"))
    assert run("check", "work") == {"name": "work", "model": _CONFIG["model"], "listed": True}
    assert calls == [("GET", "https://gateway.example/v1/models", b"")]
    assert run("remove", "work") == {"removed": "work"}
    assert not path.exists() and not root.exists() and not (tmp_path / "default").exists()
    assert "Unknown" in run("check", "work", code=1)["message"]
    assert len(calls) == 1


@pytest.mark.parametrize("protocol", ["chat", "messages", "responses"])
def test_profiles_use_fresh_environment_and_builtins_are_separate(tmp_path, monkeypatch, protocol):
    saved = providers.save(None, "work", **{**_CONFIG, "protocol": protocol})
    assert not saved["configured"]
    with pytest.raises(ValueError, match="key"):
        providers.resolve(None, "work")
    monkeypatch.setenv("WORK_API_KEY", "current")
    resolved = providers.resolve(None, "work")
    assert resolved.key == "current" and resolved.protocol == protocol
    monkeypatch.setenv("WORK_API_KEY", "new-secret")
    assert providers.resolve(tmp_path / "default", "work").key == "new-secret"
    assert resolved.key == "current"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "builtin-secret")
    deepseek = providers.resolve(None, "deepseek")
    assert (deepseek.protocol, deepseek.base_url, deepseek.model, deepseek.key) == (
        "chat",
        "https://api.deepseek.com",
        "deepseek-flash",
        "builtin-secret",
    )
    with pytest.raises(ValueError, match="CONTEXTDOCK_API_BASE_URL"):
        providers.resolve(None, "api")
    monkeypatch.setenv("CONTEXTDOCK_API_BASE_URL", "https://gateway.example/v1")
    monkeypatch.setenv("CONTEXTDOCK_API_MODEL", "demo")
    monkeypatch.setenv("CONTEXTDOCK_API_KEY", "custom-secret")
    assert providers.resolve(None, "api").protocol == "chat"
    monkeypatch.setenv("CONTEXTDOCK_API_PROTOCOL", protocol)
    api = providers.resolve(None, "api")
    assert api.protocol == protocol and api.key == "custom-secret"
    assert "secret" not in str(providers.list_profiles())


def test_keyless_loopback_and_replacement(tmp_path, monkeypatch):
    settings = {"protocol": "responses", "base_url": "http://127.0.0.1:8000/v1", "model": "local"}
    assert providers.save(tmp_path, "local", **settings)["configured"]
    assert providers.resolve(tmp_path, "local").key == ""
    providers.save(tmp_path, "local", **_CONFIG)
    assert not providers.list_profiles(tmp_path)[-1]["configured"]
    monkeypatch.setenv("WORK_API_KEY", "fresh-token")
    assert providers.resolve(tmp_path, "local").base_url == _CONFIG["base_url"]
    monkeypatch.setenv("CONTEXTDOCK_API_BASE_URL", "https://gateway.example/?key=invalid-secret")
    monkeypatch.setenv("CONTEXTDOCK_API_MODEL", "demo")
    assert "invalid-secret" not in str(providers.list_profiles(tmp_path))


@pytest.mark.parametrize(
    "bad",
    [
        {"key_env": ""},
        {"key_env": "PATH"},
        {"key_env": "$WORK_API_KEY"},
        {"key_env": "sk-" + "a" * 30},
        {"model": "sk-" + "b" * 30},
        {"base_url": "http://gateway.example/v1"},
        {"base_url": "https://user:pass@example.com"},
        {"base_url": "https://gateway.example/v1/actual-token"},
        {"protocol": "unknown"},
    ],
)
def test_reject_unsafe_fields_before_persistence(tmp_path, monkeypatch, bad):
    monkeypatch.setenv("WORK_API_KEY", "actual-token")
    with pytest.raises(ValueError) as caught:
        providers.save(tmp_path, "work", **{**_CONFIG, **bad})
    assert next(iter(bad.values())) not in str(caught.value) or bad == {"key_env": ""}
    assert not list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize("name", ["../work", "x\\y", "Work", "api", "deepseek", "sk-" + "m" * 30])
def test_profile_names_are_private_and_builtins_immutable(tmp_path, name):
    with pytest.raises(ValueError):
        providers.save(tmp_path, name, **_CONFIG)
    with pytest.raises(ValueError):
        providers.remove(tmp_path, name)


def test_tampered_profiles_are_not_trusted(tmp_path):
    providers.save(tmp_path, "work", **_CONFIG)
    (path,) = tmp_path.rglob("*.json")
    for content in ("x" * 5000, json.dumps({**_CONFIG, "key": "raw-secret"}), "[[[", "null"):
        path.write_text(content)
        with pytest.raises(ValueError, match="Invalid API profile"):
            providers.resolve(tmp_path, "work")
        profile = providers.list_profiles(tmp_path)[-1]
        assert not profile["configured"] and "raw-secret" not in str(profile)
    providers.remove(tmp_path, "work")


@pytest.mark.parametrize("target", ["folder", "file"])
def test_profile_links_cannot_redirect_reads_writes_or_removal(tmp_path, target):
    providers.save(tmp_path, "work", **_CONFIG)
    (path,) = tmp_path.rglob("*.json")
    link = path.parent if target == "folder" else path
    real = tmp_path / "outside"
    link.rename(real)
    try:
        link.symlink_to(real, target_is_directory=target == "folder")
    except OSError:
        pytest.skip("Symlinks unavailable")
    with pytest.raises(ValueError, match="without links"):
        providers.resolve(tmp_path, "work")
    with pytest.raises(ValueError, match="without links"):
        providers.save(tmp_path, "work", **_CONFIG)
    with pytest.raises(ValueError, match="without links"):
        providers.remove(tmp_path, "work")
    assert real.exists()


@pytest.mark.parametrize("engine", ["codex", "dsh", "claude", "api"])
def test_worker_forwards_profile_only_when_selected(tmp_path, monkeypatch, engine):
    prefix = ["--project", str(tmp_path), "--home", str(tmp_path / "state"), "worker"]
    calls = []

    def launch(store, selection, **kwargs):
        assert store.path.parent == tmp_path / "state"
        calls.append((selection, store.agent, kwargs.get("profile", "absent")))

    monkeypatch.setattr(worker, "run_worker", launch)
    assert cli.main([*prefix, engine, "--profile", "work", "--name", "analyst"]) == 0
    assert cli.main([*prefix, engine, "--profile", "work"]) == 0
    assert cli.main([*prefix, engine]) == 0
    assert cli.main([*prefix, "deepseek"]) == 0
    assert cli.main([*prefix, "ollama", "--profile", "work"]) == 1
    assert calls == [
        (engine, "analyst", "work"),
        (engine, "work", "work"),
        (engine, engine, "absent"),
        ("deepseek", "deepseek", "absent"),
    ]


@pytest.mark.parametrize("key_env", ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY"])
def test_vendor_keys_require_dedicated_origins(tmp_path, key_env):
    with pytest.raises(ValueError, match="dedicated"):
        providers.save(tmp_path, "vendor", **{**_CONFIG, "key_env": key_env})
    assert not list(tmp_path.iterdir())


def test_named_worker_once_consumes_approved_handoff(tmp_path, monkeypatch, capsys):
    home = tmp_path / "chosen"
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("WORK_API_KEY", "worker-secret")
    providers.save(home, "work", **_CONFIG)
    phone = cli.Store(project, "phone", home=home)
    job = phone.handoff("Review the cart totals.", to_agent="analyst", task_title="Checkout")[
        "task"
    ]
    claim = cli.Store.claim_dispatch

    def approve(store, **kwargs):
        preview = phone.preview_dispatch(job["id"], job["revision"])
        phone.route_task(
            job["id"],
            job["revision"],
            device="test-device",
            engine=preview["engine"],
            model_id=preview["model_id"],
        )
        result = claim(store, **kwargs)
        assert result
        return result

    def answer(connection, prompt, timeout, lost):
        assert connection.key == "worker-secret" and connection.model == _CONFIG["model"]
        assert "Review the cart totals." in prompt and "worker-secret" not in prompt
        return "Totals verified."

    monkeypatch.setattr(cli.Store, "claim_dispatch", approve)
    monkeypatch.setattr(worker.api_provider, "answer", answer)
    flags = ["--home", str(home), "--project", str(project), "worker", "api"]
    assert cli.main([*flags, "--profile", "work", "--name", "analyst", "--once"]) == 0
    assert phone.get("task", job["id"])["task"]["summary"] == "Totals verified."
    assert "worker-secret" not in str(capsys.readouterr())
    assert not phone.search("worker-secret")["notes"]


def test_personal_worker_group_resolves_profiles_from_global_home(tmp_path, monkeypatch):
    import sys

    home = tmp_path / "chosen"
    providers.save(home, "work", **_CONFIG)
    monkeypatch.setenv("WORK_API_KEY", "worker-secret")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-secret")
    monkeypatch.setattr(worker, "executable", lambda engine, root: sys.executable)
    observed = []

    def inspect(store, *, workers, **kwargs):
        assert store.isolated and store.path.parent == home / "personal"
        with worker.worker_group(store, workers) as alive, store._transaction() as db:
            assert alive()
            observed.append(worker.active_workers(db))

    monkeypatch.setattr("contextdock.remote.serve_remote", inspect)
    argv = [
        "--home",
        str(home),
        "personal",
        "--worker",
        "api:work",
        "--worker",
        "dsh:deepseek=reviewer",
    ]
    assert cli.main(argv) == 0
    assert observed == [{"work", "reviewer"}]
