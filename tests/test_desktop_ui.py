"""Real Tk controls, local HTTP and an isolated stand-in for the private proxy."""

import gc
import threading
import time
from contextlib import nullcontext
from queue import SimpleQueue
from unittest.mock import Mock
from urllib.parse import urlsplit

import httpx
import pytest

from contextdock import desktop


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_harness_picker_and_session_only_api_settings(tmp_path, monkeypatch, lang):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Needs a display, e.g. xvfb-run -a")
    for name in ("DEEPSEEK_API_KEY", "CONTEXTDOCK_API_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    serve = Mock()
    monkeypatch.setattr(desktop.remote, "serve_remote", serve)
    checked = []

    def check(connection):
        checked.append((connection.model, threading.current_thread()))
        if connection.model == "missing":
            raise ValueError("Private response " + connection.key)

    monkeypatch.setattr(desktop.api_provider, "check", check)
    window = desktop._Window(root, lang, tmp_path)
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)

    def wait_for(condition):
        deadline = time.monotonic() + 10
        while not condition():
            root.update()
            assert not errors, errors
            assert time.monotonic() < deadline
            time.sleep(0.02)
        root.update()

    editor = None
    try:
        for artwork in (window.logo, window.mark):
            mid = artwork.width() // 2
            assert artwork.get(mid, mid) == (13, 20, 27)
            assert artwork.get(mid, mid // 2) == pytest.approx((249, 245, 235), abs=10)
        window.choose.invoke()
        root.update()
        assert not any(value.get() for value in window.models.values())
        assert all(check.winfo_ismapped() for check in window.checks.values())
        window.checks["dsh"].invoke()
        editor = window.editor
        assert editor.url.get() == "https://api.deepseek.com"
        assert editor.model.get() == desktop.providers.DEEPSEEK_MODEL
        assert editor.protocol.instate(["disabled"])
        editor.close()
        assert not window.models["dsh"].get()

        # Local CLI login is the default. Overriding one CLI cannot alter another.
        for name in ("codex", "claude"):
            window.checks[name].invoke()
            assert not window.editor
            window.configure_api[name].invoke()
            editor = window.editor
            editor.model.insert(0, "demo")
            editor.key.insert(0, "private-" + name)
            editor.save.invoke()
        assert window.connections["codex"].protocol == "responses"
        assert window.connections["claude"].protocol == "messages"
        window.checks["claude"].invoke()
        assert "claude" not in window.connections

        # Existing environment credentials are never reused for edited destinations.
        monkeypatch.setenv("DEEPSEEK_API_KEY", "private-env")
        window.checks["deepseek"].invoke()
        assert not window.editor and "deepseek" not in window.connections
        window.configure_api["deepseek"].invoke()
        editor = window.editor
        assert not editor.key.get()
        editor.url.insert("end", "/v1")
        editor.test.invoke()
        assert not checked and editor.status.cget("fg") == desktop.ALERT
        editor.close()

        window.checks["api"].invoke()
        editor = window.editor
        assert str(editor.key.cget("show")) == "*"
        assert not editor.key.get()
        editor.protocol.set("Responses")
        editor.url.insert(0, "https://gateway.example/v1")
        editor.model.insert(0, "missing")
        editor.key.insert(0, "fake-private-test")
        editor.test.invoke()
        assert editor.save.instate(["disabled"])
        wait_for(lambda: not editor.pending)
        assert editor.status.cget("fg") == desktop.ALERT
        assert "fake-private-test" not in editor.status.cget("text")
        editor.model.delete(0, "end")
        editor.model.insert(0, "demo")
        editor.test.invoke()
        wait_for(lambda: not editor.pending)
        assert editor.status.cget("fg") == desktop.INK
        assert [name for name, _ in checked] == ["missing", "demo"]
        assert all(thread is not threading.current_thread() for _, thread in checked)
        editor.save.invoke()
        window.configure_api["api"].invoke()
        editor = window.editor
        assert not editor.key.get()
        editor.url.delete(0, "end")
        editor.url.insert(0, "https://another.example/v1")
        editor.test.invoke()
        assert editor.status.cget("fg") == desktop.ALERT and len(checked) == 2
        editor.close()

        window.start.invoke()
        wait_for(lambda: window.session is None)
        options = serve.call_args.kwargs
        assert options["workers"] == ["codex", "deepseek", "api"]
        overrides = options["provider_connections"]
        assert set(overrides) == {"codex", "api"}
        assert overrides["api"].base_url == "https://gateway.example/v1"
        assert overrides["api"].protocol == "responses"
        assert overrides["api"].key == "fake-private-test"
        assert not window.connections
        assert not window.models["codex"].get() and not window.models["api"].get()
        assert not errors
    finally:
        if window.session:
            window.session.stop.set()
            window.session.thread.join(10)
        root.destroy()
        editor = window = root = None
        gc.collect()


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_phone_viewer_starts_after_owner_and_can_reconnect(tmp_path, monkeypatch, lang):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Needs a display, e.g. xvfb-run -a")
    from tkinter import messagebox, simpledialog

    from test_remote import ORIGIN, Browser

    from contextdock import phone_setup, vault

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: True)
    monkeypatch.setattr(simpledialog, "askstring", lambda *a, **kw: "vault test string")
    monkeypatch.setattr(
        phone_setup,
        "inspect",
        lambda lang: {"https_port": 8444, "ready": True, "guide": None, "message": "8444"},
    )

    links = SimpleQueue()
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: links.put(url) or True)
    monkeypatch.setattr(
        desktop.tailnet, "private_https", lambda *a, **kw: nullcontext((ORIGIN, lambda: True))
    )
    monkeypatch.setattr(desktop.remote, "_check_route", lambda *a: None)
    window = desktop._Window(root, lang, tmp_path)
    errors = []
    root.report_callback_exception = lambda *exc: errors.append(exc)

    def wait_for(condition):
        deadline = time.monotonic() + 10
        while not condition():
            root.update()
            assert not errors, errors
            assert time.monotonic() < deadline, window.status.cget("text")
            time.sleep(0.02)
        root.update()

    try:
        window.mode.set("view")
        window._mode()
        window.check_phone.invoke()
        wait_for(lambda: window.diagnostic is None)
        assert window.https_port == 8444
        if lang == "zh":
            window.vault_switch.invoke()
        window.devices.set("2")
        window.start.invoke()
        wait_for(lambda: not links.empty())
        assert window.server.local and window.server.edit and window.viewer is None
        origin = window.server.origin
        code = urlsplit(links.get()).fragment.split("=")[1]
        with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False) as owner:
            result = owner.post("/api/pair", json={"code": code}).json()
            owner.headers["Authorization"] = "Bearer " + result["session"]
            wait_for(lambda: window.viewer_server)
            first = window.viewer_server
            assert window.viewer.https_port == 8444
            if lang == "zh":
                assert vault.exists(tmp_path) and window.server.store.vault
                assert first.store is window.server.store
                assert not (tmp_path / "personal" / "assistant.sqlite3").exists()
            assert not first.edit and not first.local and len(first.codes) == 2
            assert window.url.cget("text") == ORIGIN + "/"
            assert not window.revealed and code not in window.codes.cget("text")
            assert window.viewer_button.winfo_ismapped()
            assert window.viewer_button.winfo_width() >= window.viewer_button.winfo_reqwidth()
            client = Browser(first).pair(first.codes[0])
            assert client.api("personal")["phone"]["read_only"]
            window.manage.invoke()
            panel = window.device_panel
            wait_for(lambda: panel.items)
            label = panel.items[0][0]
            assert label == client.api("personal")["phone"]["device_label"]
            previous = first.codes[:]
            panel.new.invoke()
            wait_for(lambda: window.revealed)
            assert len(first.codes) == 1 and first.codes[0] not in previous
            window.manage.invoke()
            panel = window.device_panel
            panel.change(label)
            wait_for(lambda: panel.items == [] and not panel.pending)
            assert not first.sessions
            panel.close()
            window.viewer_button.invoke()
            wait_for(lambda: window.viewer is None)
            assert not first.sessions and not window.viewer_server
            assert not owner.get("/api/personal").json()["phone"]["read_only"]
            window.viewer_button.invoke()
            wait_for(lambda: window.viewer_server)
            assert window.viewer_server is not first
            second = window.viewer_server
            Browser(second).pair(second.codes[0])
            window.stop.invoke()
            wait_for(lambda: window.session is None)
            assert not second.sessions and not window.viewer and not window.server
            assert not window.url.cget("text") and not window.codes.cget("text")
    finally:
        for session in (window.session, window.viewer):
            if session:
                session.stop.set()
                session.thread.join(10)
        root.destroy()
        # Collect Tk callbacks and images on the main thread, before another
        # test starts an HTTP listener that could trigger cyclic GC.
        panel = window = root = None
        gc.collect()
