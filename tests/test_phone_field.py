"""Exercise the field kit on loopback with real subprocesses and simulated providers."""

import json
import runpy
import time
from contextlib import closing
from pathlib import Path
from threading import Thread

import httpx
from test_remote import ORIGIN, Browser, ref

from contextdock.remote import make_remote_server
from contextdock.worker import worker_group

field = runpy.run_path(str(Path(__file__).resolve().parents[1] / "examples/phone_field.py"))


def test_two_sessions_dispatch_and_receive_completions(tmp_path, monkeypatch):
    endpoints = (
        "https://web.push.apple.com/private-fixture",
        "https://fcm.googleapis.com/fcm/send/private-fixture",
    )

    def accept(self, request):
        assert str(request.url) in endpoints
        assert request.headers["Content-Encoding"] == "aes128gcm"
        return httpx.Response(201, request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", accept)
    sender = field["FieldSender"]()
    with (
        closing(field["FieldStore"](tmp_path)) as store,
        make_remote_server(store, origin=ORIGIN, edit=True, devices=2, sender=sender) as server,
        worker_group(store, [], adapters=field["adapters"]()),
    ):
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            clients = [Browser(server).pair(code) for code in server.codes.copy()]
            for browser, endpoint in zip(clients, endpoints, strict=True):
                keys = {
                    "auth": "AAAAAAAAAAAAAAAAAAAAAA",
                    "p256dh": field["FieldSender"]().public_key,
                }
                browser.api(
                    "push/subscribe",
                    {"subscription": {"endpoint": endpoint, "keys": keys}, "lang": "zh"},
                )
                browser.api("push/test", {})
            before = store.report(sender)
            assert not before["two_dispatch_sessions"]
            assert all(not task["accepted_by"] for task in before["tasks"])
            for i, browser in enumerate(clients, 1):
                data = ref(store.get("task", i)["task"])
                preview = browser.api("preview", data)
                browser.api(
                    "dispatch", {**data, "engine": "stdio", "model_id": preview["model_id"]}
                )
            deadline = time.monotonic() + 70
            while time.monotonic() < deadline:
                server.notifications.poll()
                report = store.report(sender)
                if all(len(t["accepted_by"]) == 2 for t in report["tasks"]):
                    break
                time.sleep(0.25)
            assert report["two_dispatch_sessions"]
            assert all(t["completed"] and len(t["accepted_by"]) == 2 for t in report["tasks"]), (
                report
            )
            assert report["lock_screen_delivery"] == "requires_device_observation"
            assert "private-fixture" not in json.dumps(report)
            for client in clients:
                for i, (_, title, answer) in enumerate(field["TASKS"], 1):
                    assert client.api("result", {"task_id": i})["summary"] == f"{title} = {answer}"
        finally:
            server.shutdown()
            thread.join(timeout=3)
