"""The controller's session lifetime and privacy boundaries work without a display."""

import sys
import threading
import time
import traceback
from queue import Empty
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import httpx
import pytest

from contextdock import cli, desktop


def _wait_for_start(session):
    try:
        return session.events.get(timeout=10)
    except Empty:
        frame = sys._current_frames().get(session.thread.ident)
        detail = "".join(traceback.format_stack(frame)) if frame else "service thread exited"
        pytest.fail(f"Desktop session did not start in 10 seconds.\n{detail}")


def test_local_session_uses_a_private_workspace_and_retires_access(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path))
    session = desktop._Session(local=True, engines=[], lang="zh")
    session.thread.start()
    try:
        event, server = _wait_for_start(session)
        assert event == "ready"
        assert server.personal and server.edit and server.store.isolated
        with server.lock:
            view = desktop._access(server)
        link = urlsplit(view.link())
        assert link.hostname == "127.0.0.1"
        assert len(view.codes) == 1
        assert link.fragment == "pair=" + view.codes[0]
        assert view.codes[0] not in repr(view)
        with pytest.raises(ValueError):
            desktop._qr(view)
        with httpx.Client(
            base_url=view.origin, headers={"Origin": view.origin}, trust_env=False
        ) as client:
            response = client.post("/api/pair", json={"code": view.codes[0]})
            assert response.status_code == 200
            assert (
                client.get(
                    "/api/personal",
                    headers={"Authorization": "Bearer " + response.json()["session"]},
                ).status_code
                == 200
            )
        with server.lock:
            after = desktop._access(server)
        assert after.sessions == 1 and not after.codes and after.link() is None
    finally:
        session.stop.set()
        session.thread.join(10)
    assert not session.thread.is_alive()
    assert session.events.get(timeout=2) == ("ended", None)
    assert not server.sessions and not server.codes
    assert capsys.readouterr() == ("", "")


def test_phone_qr_and_link_omit_access_codes(monkeypatch):
    server = SimpleNamespace(
        origin="https://computer.example.ts.net:8443",
        local=False,
        lock=threading.Lock(),
        sessions={},
        codes=["0000000012"],
        deadline=time.monotonic() + 86400,
        expiry="2026-07-14T05:30:01+00:00",
        pair_until=time.monotonic() + 600,
    )
    with server.lock:
        assert desktop._access(server) is None
    view = desktop._access(server)
    assert view.link() == server.origin + "/"
    encode = Mock(wraps=desktop.segno.make_qr)
    monkeypatch.setattr(desktop.segno, "make_qr", encode)
    assert desktop._qr(view).startswith(b"\x89PNG")
    encode.assert_called_once_with(view.link(), error="m")
    server.pair_until = time.monotonic() - 1
    assert not desktop._access(server).codes


def test_phone_uses_the_same_session_and_selected_workers(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path))
    session = desktop._Session(
        local=False,
        engines=["codex", "claude", "ollama"],
        lang="en",
        home=tmp_path / "custom",
        devices=5,
        hours=168,
    )
    serve = Mock(side_effect=ValueError("Tailscale private details"))
    monkeypatch.setattr(desktop.remote, "serve_remote", serve)
    session.thread.start()
    session.thread.join(5)
    assert serve.call_args.args[0].root == (tmp_path / "custom" / "personal").resolve()
    options = serve.call_args.kwargs
    assert not options["local"] and options["devices"] == 5 and options["hours"] == 168
    assert options["workers"] == ["codex", "claude", "ollama"]
    assert "provider_connections" not in options
    assert options["stop_event"] is session.stop
    event, error = session.events.get(timeout=1)
    assert event == "ended" and "Tailscale" in error and "private details" not in error


def test_browser_errors_cannot_echo_private_url(monkeypatch):
    session = desktop._Session(local=True, engines=[], lang="en")
    browser = Mock(side_effect=OSError("sensitive URL"))
    monkeypatch.setattr(desktop.webbrowser, "open", browser)
    session._open("private URL")
    assert session.events.get(timeout=1) == ("browser", None)
    session.stop.set()
    session._open("another URL")
    browser.assert_called_once_with("private URL")


def test_cli_honors_home_and_rejects_project_override(tmp_path, monkeypatch):
    run = Mock()
    monkeypatch.setattr(desktop, "run_desktop", run)
    assert cli.main(["--lang", "zh", "--home", str(tmp_path), "desktop"]) == 0
    assert cli.main(["--project", str(tmp_path), "desktop"]) != 0
    run.assert_called_once_with(lang="zh", home=tmp_path)


def test_missing_tk_offers_command_line(monkeypatch):
    monkeypatch.setitem(sys.modules, "tkinter", None)
    with pytest.raises(ValueError, match="contextdock personal"):
        desktop.run_desktop()


def test_custom_phone_limits_ignore_hidden_controls_in_local_mode():
    assert desktop._limits(False, "1", "1") == (1, 1)
    assert desktop._limits(False, "5", "168") == (5, 168)
    assert desktop._limits(True, "5", "168") == (1, 24)
    assert desktop._limits(True, "", "0") == (1, 24)
    for count, hours in [
        ("0", "1"),
        ("6", "24"),
        ("3", ""),
        ("3", "0"),
        ("1", "169"),
        ("1", "2.5"),
    ]:
        with pytest.raises(ValueError):
            desktop._limits(False, count, hours)


def test_diagnostics_only_report_local_availability(tmp_path, monkeypatch):
    command = Mock(side_effect=["/private/codex", ValueError("private path"), "/private/dsh"])
    monkeypatch.setattr(desktop.worker, "executable", command)
    monkeypatch.setattr(desktop.tailnet, "_executable", Mock(return_value="/private/tailscale"))
    monkeypatch.setattr(desktop.extract, "_tesseract", Mock(side_effect=OSError("private path")))
    monkeypatch.setattr(desktop.ollama, "available_models", Mock(return_value=["example:8b"]))
    results = desktop.SimpleQueue()
    desktop._diagnose(tmp_path, results)
    assert results.get_nowait() == ({"codex", "dsh", "tailscale"}, ["example:8b"])
    assert [call.args[0] for call in command.call_args_list] == ["codex", "claude", "dsh"]
    assert not list(tmp_path.iterdir())


def test_ollama_picker_handles_unavailable_and_invalid_models(tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_OLLAMA_MODEL", "https://example.invalid")
    assert desktop._default_model() == ""
    monkeypatch.setenv("CONTEXTDOCK_OLLAMA_MODEL", "example")
    assert desktop._default_model() == "example:latest"
    monkeypatch.setattr(desktop.ollama, "available_models", Mock(side_effect=ValueError("private")))
    monkeypatch.setattr(desktop.worker, "executable", Mock(side_effect=ValueError("private")))
    monkeypatch.setattr(desktop.tailnet, "_executable", Mock(side_effect=ValueError("private")))
    monkeypatch.setattr(desktop.extract, "_tesseract", Mock(side_effect=OSError("private")))
    results = desktop.SimpleQueue()
    desktop._diagnose(tmp_path, results)
    assert results.get_nowait() == (set(), None)


def test_desktop_passes_explicit_ollama_model_to_worker_without_environment_changes(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("CONTEXTDOCK_OLLAMA_MODEL", "different:7b")
    connect = Mock(return_value=desktop.ollama.Model("example:8b", "a" * 64))
    monkeypatch.setattr(desktop.ollama, "connect", connect)
    session = desktop._Session(
        local=True, engines=["ollama"], lang="en", home=tmp_path, ollama_model="example:8b"
    )
    session.thread.start()
    try:
        event, server = _wait_for_start(session)
        assert event == "ready"
        connect.assert_called_once_with("example:8b")
        assert desktop._default_model() == "different:7b"
        with server.store._transaction() as db:
            assert desktop.worker.active_workers(db) == {"ollama"}
    finally:
        session.stop.set()
        session.thread.join(10)
    assert not session.thread.is_alive()
    with server.store._transaction() as db:
        assert not desktop.worker.active_workers(db)


def test_desktop_server_binds_each_session_api_without_probing_or_storing_keys(
    tmp_path, monkeypatch
):
    check = Mock()
    answer = Mock()
    monkeypatch.setattr(desktop.api_provider, "check", check)
    monkeypatch.setattr(desktop.api_provider, "answer", answer)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    connections = {
        engine: desktop.api_provider.Connection(
            protocol, f"https://{engine}.example/v1", "demo", f"fake-{engine}-secret"
        )
        for engine, protocol in [("api", "messages"), ("deepseek", "chat")]
    }
    session = desktop._Session(
        local=True,
        engines=list(connections),
        lang="en",
        home=tmp_path,
        provider_connections=connections,
    )
    session.thread.start()
    try:
        event, server = _wait_for_start(session)
        assert event == "ready"
        with server.store._transaction() as db:
            assert desktop.worker.active_workers(db) == set(connections)
            for name, connection in connections.items():
                details = desktop.worker.worker_details(db, name, name)
                assert details["model"] == connection.name
                assert connection.key not in str(details)
    finally:
        session.stop.set()
        session.thread.join(10)
    assert not session.thread.is_alive()
    check.assert_not_called()
    answer.assert_not_called()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert all(c.key.encode() not in path.read_bytes() for c in connections.values())


@pytest.mark.parametrize("lang, warning", [("zh", "收费"), ("en", "fees")])
def test_collapsed_model_summary_keeps_selection_and_fee_notice(lang, warning):
    # Exercise progressive disclosure without needing a display on CI.
    window = object.__new__(desktop._Window)
    window.lang = lang
    window.engines, window.summary, window.choose = Mock(), Mock(), Mock()
    window.engines.winfo_manager.return_value = ""
    window.models = {key: Mock() for key in desktop.ENGINES}
    for model in window.models.values():
        model.get.return_value = False
    window.models["ollama"].get.return_value = True
    window._summary()
    assert window.summary.configure.call_args.kwargs["text"] == "Ollama"
    window.models["codex"].get.return_value = True
    window._toggle_models()
    window.engines.pack.assert_called_once()
    window.engines.winfo_manager.return_value = "pack"
    window._toggle_models()
    window.engines.pack_forget.assert_called_once()
    window.engines.winfo_manager.return_value = ""
    window._summary()
    details = window.summary.configure.call_args.kwargs["text"]
    assert "Ollama" in details and "Codex" in details and warning in details


def test_cli_observer_requires_private_personal_service(tmp_path, monkeypatch):
    serve = Mock()
    monkeypatch.setattr(desktop.remote, "serve_remote", serve)
    prefix = ["--home", str(tmp_path)]
    for args in [
        ["personal", "--read-only"],
        ["--project", str(tmp_path), "personal", "--remote", "--read-only"],
        ["personal", "--remote", "--read-only", "--open"],
        ["personal", "--remote", "--read-only", "--worker", "codex"],
        ["personal", "--remote", "--read-only", "--adapter", "a=/tmp/foo"],
    ]:
        assert cli.main(prefix + args) == 1
    serve.assert_not_called()
    assert not list(tmp_path.iterdir())
    assert cli.main(prefix + ["personal", "--remote", "--read-only"]) == 0
    assert serve.call_args.args[0].isolated
    options = serve.call_args.kwargs
    assert options["personal"] and not options["local"] and not options["edit"]
    assert not options["workers"] and not options["adapters"]
    assert cli.main(prefix + ["personal", "--remote"]) == 0
    assert serve.call_args.kwargs["edit"]


@pytest.mark.parametrize(
    "other",
    [
        {"local": True},
        {"engines": ["codex"]},
        {"ollama_model": "test"},
        {"provider_connections": {"api": object()}},
    ],
)
def test_desktop_viewer_rejects_worker_or_local_mode(other):
    options = {"local": False, "engines": [], "lang": "zh", **other}
    with pytest.raises(ValueError, match="separately"):
        desktop._Session(read_only=True, **options)
