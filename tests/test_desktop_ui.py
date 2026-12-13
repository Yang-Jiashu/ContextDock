"""Real Tk controls, local HTTP and an isolated stand-in for the private proxy."""

import gc
import time
from contextlib import nullcontext
from queue import SimpleQueue
from urllib.parse import urlsplit

import httpx
import pytest

from contextdock import desktop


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
