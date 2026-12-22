"""Remote dashboard smoke check using a temporary HTTPS origin on loopback.

    uv run --with playwright playwright install chromium webkit
    uv run --with playwright python examples/check_remote.py
    uv run --with playwright python examples/check_remote.py --browser webkit

Set CONTEXTDOCK_CHROMIUM to use a locally installed Chromium executable.
The browser loads the real service worker. Notification permission, PushManager
and external delivery are simulated, so nothing is sent to a phone or provider.
"""

import argparse
import json
import os
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory

from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import Browser, Page, expect, sync_playwright

from contextdock.api_provider import Connection
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.webpush import PushSender
from contextdock.worker import _lease

NOTE = "分页回归测试，请用测试环境。"


class Recorder:
    """Replace network delivery while retaining real key and subscription validation."""

    validate = staticmethod(PushSender.validate)

    def __init__(self):
        self.public_key = PushSender("https://example.invalid").public_key
        self.messages = Queue()
        self.outcome = "sent"

    def send(self, subscription, payload, *, ttl=300):
        assert subscription["endpoint"] in {
            "https://fcm.googleapis.com/fcm/send/synthetic",
            "https://fcm.googleapis.com/fcm/send/replacement",
        }
        self.messages.put(payload)
        return self.outcome


# Install the two browser API stubs before any page script can request permission.
MOCK = """
() => {
  if (location.protocol !== "https:") return;
  Object.defineProperty(navigator, "standalone", {value:true});
  class Permission {
    static permission = "default";
    static async requestPermission() {
      Permission.permission = "granted";
      return Permission.permission;
    }
  }
  class LocalPush {
    async getSubscription() { return this.current || null; }
    async subscribe(options) {
      if (!options.userVisibleOnly || options.applicationServerKey?.byteLength!==65)
        throw Error("Invalid Web Push options");
      const endpoint="https://fcm.googleapis.com/fcm/send/"+(this.nextEndpoint || "synthetic");
      this.current={
        options, endpoint, expirationTime:null,
        unsubscribe: async () => {this.current=null; return true;},
        toJSON: () => ({endpoint,
          keys:{p256dh:"PUBLIC_KEY",auth:"AAAAAAAAAAAAAAAAAAAAAA"}})
      };
      return this.current;
    }
  }
  Object.defineProperty(window,"Notification",{value:Permission});
  Object.defineProperty(window,"PushManager",{value:LocalPush});
  Object.defineProperty(ServiceWorkerRegistration.prototype,"pushManager",{value:new LocalPush()});
}
"""


def pair(page: Page, url: str, code: str) -> None:
    page.goto(url)
    expect(page.locator("#pair-code")).to_be_visible()
    expect(page.locator("body")).not_to_contain_text(NOTE)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#pair-code").fill(code)
    page.locator("#pair-submit").tap()
    expect(page.locator("#phone-disconnect")).to_be_visible()
    expect(page.locator("#notes")).to_contain_text(NOTE)
    assert page.evaluate("document.cookie === '' && window.isSecureContext")
    cookies = page.context.cookies(url)
    assert len(cookies) == 1
    assert cookies[0]["secure"] and cookies[0]["httpOnly"] and cookies[0]["sameSite"] == "Strict"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def manage(page: Page, desktop: Store, reviewer: Store, lease: str):
    page.locator('[data-filter-agent="codex"]').tap()
    expect(page.locator("#agent")).to_have_value("codex")
    expect(page.locator("#notes")).not_to_contain_text("Ready for review")
    page.locator('[data-filter-agent="codex"]').tap()
    expect(page.locator("#notes")).to_contain_text("Ready for review")
    page.locator('[data-send-agent="claude"]').tap()
    expect(page.locator("#phone-to")).to_have_value("claude")
    page.locator("#phone-cancel").tap()
    page.locator("#tasks-tab").tap()
    page.locator('[data-action="assign"][data-task-id="1"]').tap()
    page.locator("#assign-to").fill("claude")
    page.locator("#assign-submit").tap()
    expect(page.locator("#assign-dialog")).to_be_hidden()
    assert desktop.get("task", 1)["task"]["to_agent"] == "claude"
    assert reviewer.claim_dispatch(token=lease) is None
    page.locator('[data-action="dispatch"][data-task-id="1"]').tap()
    expect(page.locator("#dispatch-submit")).to_be_enabled()
    expect(page.locator("#dispatch-engine")).to_contain_text("Claude Code")
    expect(page.locator("#dispatch-engine")).to_contain_text("api.example.org · test-model")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.locator("#dispatch-dialog")).to_contain_text("Check pagination")
    # Only the original linked agent handoff is reviewed and forwarded.
    expect(page.locator("#dispatch-dialog")).to_contain_text(NOTE)
    expect(page.locator("#dispatch-dialog")).not_to_contain_text("Ready for review")
    page.locator("#dispatch-submit").tap()
    expect(page.locator("#dispatch-dialog")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def check_reduced_motion(page: Page) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.locator("#tasks-tab").tap()
    expect(page.locator("#task-panel")).to_be_visible()
    expect(page.locator("#note-panel")).to_be_hidden()
    assert page.evaluate("""() => {
        const rail=document.querySelector(".mobile");
        return getComputedStyle(rail,"::before").transitionDuration === "0s" &&
            !document.querySelector("#task-panel").getAnimations().length;
    }""")
    page.locator("#notes-tab").tap()
    expect(page.locator("#note-panel")).to_be_visible()
    page.emulate_media(reduced_motion="no-preference")


def check_task_navigation(page: Page) -> None:
    """Status shortcuts should keep the active agent and work across breakpoints."""
    page.locator('[data-filter-agent="codex"]').tap()
    active = page.locator('#task-shortcuts [data-status="open"]')
    expect(active.locator("b")).to_have_text("1")
    active.tap()
    expect(page.locator("#tasks-tab")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#compact-filter #status")).to_have_value("open")
    expect(page.locator("#agent")).to_have_value("codex")
    expect(page.locator("#tasks")).to_contain_text("Check pagination")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1080, "height": 780})
    expect(page.locator("#task-panel #status")).to_have_value("open")
    page.set_viewport_size({"width": 320, "height": 780})
    expect(page.locator("#compact-filter #status")).to_have_value("open")
    active.tap()
    expect(page.locator("#status")).to_have_value("")
    page.locator("#clear").tap()
    page.locator("#notes-tab").tap()
    expect(page.locator("#compact-filter #kind")).to_be_visible()


def check_push_recovery(page: Page, sender: Recorder) -> None:
    """Test a lost endpoint immediately after subscribing, before the next poll."""
    toggle = page.locator("#push-toggle")
    test = page.locator("#push-test")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    page.locator("#refresh").tap()
    expect(page.locator("#refresh")).to_be_enabled()
    page.evaluate(
        """async () => {
          const manager=(await navigator.serviceWorker.ready).pushManager;
          const raw=phone.pushKey.replace(/-/g,"+").replace(/_/g,"/");
          const key=Uint8Array.from(atob(raw),c=>c.charCodeAt(0));
          window.expired=await manager.subscribe({userVisibleOnly:true,applicationServerKey:key});
          window.expired.expirationTime=Date.now()-1000;
        }"""
    )
    toggle.tap()
    expect(test).to_be_visible()
    assert page.evaluate(
        """async () => {
          window.oldPush=await (await navigator.serviceWorker.ready).pushManager.getSubscription();
          return window.expired!==window.oldPush;
        }"""
    )
    # An unchanged server snapshot does not guarantee OS permission.
    page.evaluate("async () => {Notification.permission='default'; await refresh();}")
    expect(test).to_be_disabled()
    expect(toggle).to_be_enabled()
    expect(page.locator("#push-status")).to_contain_text("Allow notifications")
    page.evaluate("async () => {Notification.permission='granted'; await refresh();}")
    expect(test).to_be_enabled()
    sender.outcome = "gone"
    with page.expect_response("**/api/push/test") as response:
        test.tap()
    assert response.value.status == 502
    expect(toggle).to_have_attribute("aria-pressed", "false")
    expect(test).to_be_hidden()
    expect(page.locator("#push-status")).to_contain_text("Enable them again")
    # Retire the expired endpoint only on the user's next explicit enable.
    toggle.tap()
    expect(test).to_be_visible()
    assert page.evaluate(
        "async () => window.oldPush !== await (await navigator.serviceWorker.ready)"
        ".pushManager.getSubscription()"
    )
    sender.outcome = "retry"
    with page.expect_response("**/api/board"):
        test.tap()
    expect(page.locator("#push-status")).to_contain_text("Could not send the test")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    sender.outcome = "sent"
    test.tap()
    expect(page.locator("#push-status")).to_contain_text("Test sent")

    # A different tab may renew the subscription before this tab sees the 410.
    page.evaluate(
        """async () => {
          const manager=(await navigator.serviceWorker.ready).pushManager;
          manager.nextEndpoint="replacement";
          window.live=await manager.subscribe((await manager.getSubscription()).options);
        }"""
    )
    sender.outcome = "gone"
    test.tap()
    expect(toggle).to_have_attribute("aria-pressed", "false")
    sender.outcome = "sent"
    toggle.tap()
    expect(test).to_be_visible()
    assert page.evaluate(
        "async () => window.live === await (await navigator.serviceWorker.ready)"
        ".pushManager.getSubscription()"
    )
    # An explicit disable must not revoke an unrelated browser subscription.
    page.evaluate(
        """async () => {
          const manager=(await navigator.serviceWorker.ready).pushManager;
          manager.nextEndpoint="synthetic";
          window.other=await manager.subscribe({
            userVisibleOnly:true,applicationServerKey:new Uint8Array(65)
          });
        }"""
    )
    toggle.tap()
    expect(toggle).to_have_attribute("aria-pressed", "false")
    assert page.evaluate(
        "async () => window.other === await (await navigator.serviceWorker.ready)"
        ".pushManager.getSubscription()"
    )
    # The new server is current, so explicitly enabling must handle its rotated key.
    toggle.tap()
    expect(test).to_be_visible()
    assert page.evaluate(
        "async () => window.other !== await (await navigator.serviceWorker.ready)"
        ".pushManager.getSubscription()"
    )


def loopback_device(browser, locale, width, height=780):
    # The disposable loopback proxy uses a fresh self-signed certificate.
    # Chromium trusts just its pinned key. WebKit needs a per-context exception.
    context = browser.new_context(
        is_mobile=True,
        has_touch=True,
        locale=locale,
        ignore_https_errors=browser.browser_type.name == "webkit",
        viewport={"width": width, "height": height},
    )
    context.set_default_timeout(10000)
    return context


def verify(browser: Browser, url: str, codes, desktop: Store, reviewer: Store, sender: Recorder):
    errors = []

    def device(locale, width):
        context = loopback_device(browser, locale, width)
        context.add_init_script("(" + MOCK.replace("PUBLIC_KEY", sender.public_key) + ")()")
        context.on("page", lambda page: page.on("pageerror", lambda e: errors.append(str(e))))
        return context

    # A bound CLI must show the host and model, then confirm its exact model ID.
    gateway = Connection("messages", "https://api.example.org/v1", "test-model", "temporary")
    with (
        _lease(reviewer, "claude", model=gateway) as (_, lease),
        device("zh-CN", 390) as first,
        device("en-US", 320) as second,
    ):
        primary = first.new_page()
        pair(primary, url, codes[0])
        alternate = second.new_page()
        alternate.goto(url)
        alternate.locator("#pair-code").fill(codes[0])
        with alternate.expect_response("**/api/pair") as replay:
            alternate.locator("#pair-submit").tap()
        assert 400 <= replay.value.status < 500
        expect(alternate.locator("#pair-error")).to_be_visible()
        expect(alternate.locator("body")).not_to_contain_text(NOTE)
        pair(alternate, url, codes[1])
        check_reduced_motion(alternate)
        check_task_navigation(alternate)
        manage(alternate, desktop, reviewer, lease)
        expect(primary.locator("#push-toggle")).to_be_enabled()
        assert primary.evaluate(
            "Notification.name === 'Permission' && PushManager.name === 'LocalPush'"
        )
        assert primary.evaluate("Notification.permission") == "default"
        primary.locator("#push-toggle").tap()
        expect(primary.locator("#push-test")).to_be_visible(timeout=12000)
        assert primary.evaluate("navigator.serviceWorker.ready.then(r => !!r.active)")
        with primary.expect_response("**/api/push/test") as test_response:
            primary.locator("#push-test").tap()
        assert test_response.value.ok
        assert not sender.messages.get(timeout=10).get("task_id")
        primary.close()

        # The computer should enqueue a generic notification with the subscribed tab closed.
        job = reviewer.claim_dispatch(token=lease)
        assert job["task"]["id"] == 1 and job["note"]["body"] == NOTE
        reviewer.change_task(1, "finish", "Sensitive finish details")
        payload = sender.messages.get(timeout=12)
        assert payload["task_id"] == 1 and "Sensitive finish details" not in json.dumps(payload)

        # Open the same deep link that notificationclick uses for a closed app.
        primary = first.new_page()
        primary.goto(url + f"#task={payload['task_id']}&scope={payload['scope']}")
        expect(primary.locator("#result-dialog")).to_contain_text("Sensitive finish details")
        primary.locator("#result-handoff").tap()
        expect(primary.locator("#phone-body")).to_have_value(
            "任务 #1 · claude\nCheck pagination\n\nSensitive finish details"
        )
        expect(primary.locator("#phone-to")).to_have_value("")
        expect(primary.locator("#phone-files")).to_have_value("")
        expect(primary.locator("#phone-task")).to_have_value("复核任务 #1 的结果")
        primary.locator("#phone-to").fill("codex")
        primary.locator("#phone-body").fill("Review only this text")
        primary.locator("#phone-submit").tap()
        expect(primary.locator("#phone-dialog")).to_be_hidden()
        followup = desktop.get("task", 2)
        assert followup["task"]["to_agent"] == "codex"
        assert followup["note"]["body"] == "Review only this text"
        assert desktop.claim_dispatch() is None
        expect(primary.locator("#notes")).to_contain_text(NOTE)
        expect(primary.locator("#push-test")).to_be_visible()
        primary.locator("#push-toggle").tap()
        expect(primary.locator("#push-test")).to_be_hidden()
        primary.locator("#phone-disconnect").tap()
        primary.locator("#phone-submit").tap()
        expect(primary.locator("#pair-code")).to_be_visible()
        primary.reload()
        expect(primary.locator("#pair-code")).to_be_visible()
        expect(primary.locator("body")).not_to_contain_text(NOTE)
        alternate.reload()
        expect(alternate.locator("#notes")).to_contain_text("Sensitive finish details")
        expect(alternate.locator("#push-test")).to_be_hidden()
        check_push_recovery(alternate, sender)
        assert not errors, errors


def verify_workspace_switch(browser, origin, proxy, root):
    """Re-pair on one URL while the old project's action dialog is still open."""
    for folder in ("Alpha", "Beta"):
        (root / folder).mkdir()
    alpha, beta = (Store(root / name, "phone", home=root / "data") for name in ("Alpha", "Beta"))
    for project, label in ((alpha, "Alpha"), (beta, "Beta")):
        project.handoff(NOTE, task_title=label + " task")
    with loopback_device(browser, "en-US", 390, 844) as context:
        sender = Recorder()
        with (
            make_remote_server(alpha, origin=origin, edit=True, sender=sender) as old,
            running(old),
        ):
            proxy.backend_port = old.server_port
            first = context.new_page()
            pair(first, origin + "/", old.codes[0])
            first.locator("#tasks-tab").tap()
            first.locator('[data-action="claim"]').first.tap()
            expect(first.locator(".phone-target")).to_have_text("Alpha task")
            # Simulate background tabs offline between stopping and re-pairing.
            first.route("**/api/board", lambda route: route.abort("internetdisconnected"))
            sleeping = context.new_page()
            sleeping.goto(origin + "/")
            expect(sleeping.locator("#project")).to_have_text("Alpha")
            sleeping.route("**/api/board", lambda route: route.abort("internetdisconnected"))
            stale = context.new_page()
            stale.add_init_script("(" + MOCK.replace("PUBLIC_KEY", sender.public_key) + ")()")
            stale.goto(origin + "/")
            expect(stale.locator("#project")).to_have_text("Alpha")
            assert stale.evaluate("navigator.serviceWorker.ready.then(r => !!r.active)")
            stale.route("**/api/board", lambda route: route.abort("internetdisconnected"))
        with (
            make_remote_server(beta, origin=origin, edit=True, sender=Recorder()) as fresh,
            running(fresh),
        ):
            proxy.backend_port = fresh.server_port
            second = context.new_page()
            pair(second, origin + "/", fresh.codes[0])
            expect(second.locator("#project")).to_have_text("Beta")
            # Alpha must never unsubscribe Beta's valid browser endpoint.
            stale.bring_to_front()
            stale.evaluate(
                """async key => {
                  const manager=(await navigator.serviceWorker.ready).pushManager;
                  const raw=key.replace(/-/g,"+").replace(/_/g,"/");
                  window.betaPush=await manager.subscribe({
                    applicationServerKey:Uint8Array.from(atob(raw),c=>c.charCodeAt(0)),
                    userVisibleOnly:true
                  });
                }""",
                second.evaluate("phone.pushKey"),
            )
            stale.unroute("**/api/board")
            stale.evaluate("changePush(false)")
            expect(stale.locator("#pair-notice")).to_contain_text("service changed")
            assert stale.evaluate(
                "async () => window.betaPush === await (await navigator.serviceWorker.ready)"
                ".pushManager.getSubscription()"
            )
            stale.close()
            # An already-open modal must fail even before the next poll.
            first.bring_to_front()
            with first.expect_response("**/api/task") as response:
                first.locator("#phone-submit").tap()
            assert response.value.status == 412
            expect(first.locator("#phone-dialog")).to_have_count(0)
            expect(first.locator("#pair-notice")).to_contain_text("service changed")
            assert alpha.get("task", 1)["task"]["status"] == "open"
            assert beta.get("task", 1)["task"]["status"] == "open"
            sleeping.bring_to_front()
            sleeping.unroute("**/api/board")
            sleeping.evaluate("refresh()")
            expect(sleeping.locator("#pair-notice")).to_contain_text("service changed")
            expect(sleeping.locator("#phone-handoff")).to_have_count(0)
            # An old alert or an unbound legacy link must not open a reused ID.
            beta.change_task(1, "claim")
            beta.change_task(1, "finish", "Beta result")
            for suffix in ("&scope=" + old.scope, ""):
                with context.new_page() as page:
                    page.goto(origin + "/#task=1" + suffix)
                    expect(page.locator("#toast")).to_contain_text("earlier connection")
                    expect(page.locator("#result-dialog")).to_have_count(0)
            second.goto("about:blank")
            second.goto(origin + "/#task=1&scope=" + fresh.scope)
            expect(second.locator("#result-dialog")).to_contain_text("Beta result")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    with TemporaryDirectory() as work, AddressHTTPServer((HOST, 0), Proxy) as proxy:
        root = Path(work)
        desktop, reviewer, phone = (
            Store(root, name, home=root / "journal") for name in ("codex", "claude", "phone")
        )
        desktop.handoff(NOTE, task_title="Check pagination", to_agent="codex")
        reviewer.write("Ready for review")
        tls, pin = certificate(root)
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        origin = f"https://{HOST}:{proxy.server_port}"
        sender = Recorder()
        with make_remote_server(
            phone, origin=origin, port=0, edit=True, hours=24, devices=2, sender=sender
        ) as server:
            proxy.backend_port = server.server_port
            with running(server), running(proxy), sync_playwright() as pw:
                options = {}
                if engine == "chromium":
                    options.update(
                        executable_path=os.getenv("CONTEXTDOCK_CHROMIUM") or None,
                        args=["--ignore-certificate-errors-spki-list=" + pin],
                    )
                with getattr(pw, engine).launch(**options) as browser:
                    verify(browser, origin + "/", list(server.codes), desktop, reviewer, sender)
                    verify_workspace_switch(browser, origin, proxy, root)
                    print(
                        f"Remote dashboard passed on {engine} {browser.version} with simulated push delivery."
                    )


if __name__ == "__main__":
    main()
