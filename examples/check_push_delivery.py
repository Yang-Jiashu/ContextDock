"""Run an offline browser notification check against the real app and service worker.

    uv run --with playwright python examples/check_push_delivery.py

A synthetic browser subscription and CDP replace the push provider. Chromium
delivers the JSON as it would after transport decryption. This cannot certify
FCM/APNs delivery, a physical lock screen, or cellular connectivity.
"""

import json
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from time import monotonic

from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.webpush import PushSender

# Public receiver example from RFC 8291 section 5. No device or real endpoint.
SUBSCRIPTION = {
    "endpoint": "https://fcm.googleapis.com/fcm/send/contextdock-local-check",
    "keys": {
        "auth": "BTBZMqHH6r4Tts7J_aSIgg",
        "p256dh": (
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
        ),
    },
}


class LocalProvider(PushSender):
    """Validate real subscription requests, capturing delivery instead of networking."""

    def __init__(self):
        super().__init__("https://example.invalid")
        self.pending = Queue()

    def send(self, subscription, payload, *, ttl=300):
        assert subscription == SUBSCRIPTION
        assert 0 < ttl <= 300
        self.pending.put(payload)
        return "sent"


def register(page, server):
    cdp = page.context.new_cdp_session(page)
    registrations = []
    errors = []
    cdp.on(
        "ServiceWorker.workerRegistrationUpdated",
        lambda e: registrations.extend(e["registrations"]),
    )
    cdp.on("ServiceWorker.workerErrorReported", lambda e: errors.append(e["errorMessage"]))
    cdp.send("ServiceWorker.enable")
    page.goto(server.origin)
    page.locator("#pair-code").fill(server.codes[0])
    page.locator("#pair-submit").click()
    expect(page.locator("#composer")).to_be_visible()
    assert page.evaluate("Notification.permission") == "granted"
    # wait_for_function may compile strings with eval, disallowed by the real app CSP.
    deadline = monotonic() + 15
    while page.evaluate("navigator.serviceWorker.controller?.state") != "activated":
        if monotonic() >= deadline:
            raise AssertionError(f"Service worker did not activate: {errors}")
        page.wait_for_timeout(100)
    registration = next(
        r for r in registrations if r["scopeURL"] == server.origin + "/" and not r["isDeleted"]
    )
    result = page.evaluate(
        "subscription => post('/api/push/subscribe',{subscription,lang:'zh'})",
        SUBSCRIPTION,
    )
    assert result == {"subscribed": True}

    def deliver():
        payload = server.sender.pending.get(timeout=15)
        assert "Private" not in json.dumps(payload)
        assert payload["scope"] == server.scope
        cdp.send(
            "ServiceWorker.deliverPushMessage",
            {
                "registrationId": registration["registrationId"],
                "origin": server.origin,
                "data": json.dumps(payload),
            },
        )
        return payload

    return deliver, errors


def check(page, server, writer):
    page.context.grant_permissions(["notifications"], origin=server.origin)
    deliver, errors = register(page, server)
    page.locator("#settings").click()
    page.locator("#alert-test").click()
    hint = page.locator("#alert-hint")
    expect(hint).to_contain_text("正在等待浏览器回执", timeout=15000)
    probe = deliver()
    assert probe["tag"] == "contextdock-test"
    expect(hint).to_contain_text("浏览器已确认显示请求", timeout=15000)
    task = writer.create_task("Private task")
    writer.change_task(task["id"], "claim")
    server.notifications.poll()
    assert server.sender.pending.empty()
    due = datetime.now(UTC) + timedelta(seconds=2)
    reminder = page.evaluate(
        "data => post('/api/personal/add',data)",
        {"title": "Private appointment", "due_at": due.isoformat(), "request_id": "check-1"},
    )
    # No open app page may participate in dispatch or rendering.
    page.goto("about:blank")
    writer.change_task(task["id"], "finish", "Private result")
    for _ in range(2):
        deliver()
    server.notifications.poll()
    assert server.sender.pending.empty()
    (worker,) = page.context.service_workers
    assert worker.url == server.origin + "/sw.js"
    notices = worker.evaluate("""async () => {
      const end = Date.now()+10000;
      while (Date.now() < end) {
        const shown = await self.registration.getNotifications();
        if (shown.length>=3) return shown.map(n=>({
          title:n.title, body:n.body, tag:n.tag, icon:n.icon, badge:n.badge, data:n.data
        }));
        await new Promise(resolve=>setTimeout(resolve,100));
      }
      throw new Error("Service worker did not display all three notifications");
    }""")
    assert not errors, errors
    scope = server.scope
    task_id, todo_id = task["id"], reminder["id"]
    expected = {
        "contextdock-test": ("测试通知已送达。", {"task": None, "scope": scope}),
        f"contextdock-task-{task_id}-{scope}": (
            f"任务 #{task_id} 已完成，点按查看结果。",
            {"task": task_id, "scope": scope},
        ),
        f"contextdock-todo-{todo_id}-{scope}": (
            "待办提醒，点按查看。",
            {"todo": todo_id, "scope": scope},
        ),
    }
    assert len(notices) == len(expected)
    for notice in notices:
        body, data = expected.pop(notice["tag"])
        assert notice["title"] == "ContextDock"
        assert notice["icon"] == server.origin + "/frost-192.png"
        assert notice["badge"] == server.origin + "/frost-badge.png"
        assert notice["body"] == body and notice["data"] == data


def main():
    with (
        TemporaryDirectory() as directory,
        closing(assistant.workspace(None, Path(directory))) as app,
        closing(Store(app.root, "reviewer", home=app.path.parent, isolated=True)) as writer,
        AddressHTTPServer((HOST, 0), Proxy) as proxy,
        sync_playwright() as pw,
    ):
        tls, pin = certificate(Path(directory))
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        origin = f"https://{HOST}:{proxy.server_port}"
        # Use full Chromium for its browser notification implementation.
        executable = os.getenv("CONTEXTDOCK_CHROMIUM") or None
        with (
            make_remote_server(
                app, origin=origin, edit=True, personal=True, sender=LocalProvider(), lang="zh"
            ) as server,
            pw.chromium.launch(
                executable_path=executable,
                channel=None if executable else "chromium",
                args=["--ignore-certificate-errors-spki-list=" + pin],
            ) as browser,
            browser.new_context(locale="zh-CN", viewport={"width": 393, "height": 852}) as context,
        ):
            proxy.backend_port = server.server_port
            with running(proxy), running(server):
                check(context.new_page(), server, writer)
            print(
                f"Chromium {browser.version}: HTTPS loopback, test receipt, task and reminder passed. Provider simulated. No phone tested."
            )


if __name__ == "__main__":
    main()
