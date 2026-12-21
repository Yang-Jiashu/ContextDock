"""Check private watches with a paired phone and desktop on loopback HTTPS.

Run with uv run --with playwright python examples/check_attention.py [--browser webkit].
The test has its own workspace, TLS certificate and worker lease. No model runs.
"""

import argparse
import os
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, attention, goals, memory_lifecycle, personal
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease

INTENT = "验证出门后能收到任务完成通知"
EXPECTED = "关掉 Wi-Fi 后在锁屏上看到通知"
STEP = "拍摄手机收到通知的过程"
MEMORY = "手机通知演示仅用测试账号 <img src=bogus>"
REVISED = "演示仅用匿名通知"


def fits(page):
    assert page.evaluate(
        """() => [document.documentElement, ...document.querySelectorAll(
          'dialog[open], dialog[open] #sheet-panel, dialog[open] #sheet-controls'
        )].every(node => node.scrollWidth <= node.clientWidth + 1)"""
    )


def observer(browser, app, watch_id, errors):
    """A read-only session with a link to this ID still cannot see the watch."""
    with make_remote_server(app, local=True, personal=True, edit=False) as server, running(server):
        page = browser.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"{server.origin}/#pair={server.codes[0]}&watch={watch_id}&scope={server.scope}")
        expect(page.locator("#access-mode")).to_be_visible()
        for name in ("watch-open", "watch-cue", "goal-watch", "goal-sheet"):
            expect(page.locator("#" + name)).to_be_hidden()
        assert not page.evaluate("Object.hasOwn(state,'watches')")
        expect(page.locator("body")).not_to_contain_text(INTENT)
        page.close()


def review_sources(page, app, step, memory_id):
    """Send only approved evidence to the local review endpoint, then cancel."""
    attention.create(
        app,
        intent=INTENT,
        expectation=EXPECTED,
        step=step,
        memory={"id": memory_id, "revision": 2},
        check_at="2001-01-15T01:30:00Z",
        request_id="review-attachments",
    )
    page.evaluate("refresh()")
    find = page.locator
    find("#watch-cue").click()
    find("#watch-evidence summary").click()
    memory = find(f"#watch-include-memory-{memory_id}")
    link = find("#watch-include-step")
    for source in memory, link:
        expect(source).to_be_visible()
        expect(source).not_to_be_checked()
        source.check()
    fits(page)
    find("#watch-draft").click()
    expect(find("#linked-step")).to_contain_text(STEP)
    with page.expect_request("**/api/personal/preview") as preview:
        find("#send").click()
    data = preview.value.post_data_json
    assert data["step"] == step and data["memory_ids"] == [memory_id]
    expect(find("#preview-body")).to_contain_text(REVISED)
    expect(find("#preview-body")).not_to_contain_text(MEMORY)
    expect(find("#review-info")).to_contain_text("linked to this step")
    find("#cancel").click()


def exercise(browser, server, app, shots):
    errors, sends = [], []

    def pair(mobile):
        page = browser.new_page(
            viewport={"width": 320 if mobile else 1280, "height": 740},
            is_mobile=mobile,
            has_touch=mobile,
            ignore_https_errors=True,
            locale="zh-CN" if mobile else "en-US",
            timezone_id="Asia/Shanghai" if mobile else "UTC",
            color_scheme="dark" if mobile else "light",
        )
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda r: (
                sends.append(r.url) if r.url.endswith(("/send", "/schedule", "/relay")) else None
            ),
        )
        page.goto(server.origin)
        page.locator("#pair-code").fill(server.codes[0])
        page.locator("#pair-submit").click()
        expect(page.locator("#watch-open")).to_be_visible()
        expect(page.locator("#watch-cue")).to_be_hidden()
        fits(page)
        return page

    def capture(page, name):
        fits(page)
        if shots:
            shots.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=shots / f"watch-{name}.png", animations="disabled")

    goal = goals.create(
        app, title="拍摄手机通知演示", steps=[{"title": STEP, "due_at": None}], request_id="g"
    )
    memory = personal.remember(app, body=MEMORY, request_id="m")
    phone, pc = pair(True), pair(False)
    tap, desktop = phone.locator, pc.locator
    tap("#watch-open").tap()
    tap("#watch-suggest").tap()
    tap(".watch-adopt").tap()
    expect(tap("#watch-expectation")).to_have_value(STEP)
    expect(tap("#watch-memory")).to_have_value(str(memory["id"]))
    tap("#watch-back").tap()
    assert not attention.list_watches(app)
    tap("#watch-new").tap()
    tap("#watch-intent").fill(INTENT)
    tap("#watch-expectation").fill(EXPECTED)
    tap("#watch-check").fill("2099-01-15T09:30")
    tap("#watch-step").select_option(str(goal["items"][0]))
    tap("#watch-memory").select_option(str(memory["id"]))
    capture(phone, "form")
    tap("#watch-save").tap()
    expect(tap("#watch-edit")).to_be_visible()
    (watch,) = attention.list_watches(app)
    assert watch["status"] == "waiting" and not watch["alert"]
    assert datetime.fromisoformat(watch["check_at"]) == datetime.fromisoformat(
        "2099-01-15T09:30+08:00"
    )
    assert watch["memory"] == {"id": memory["id"], "revision": 1}
    assert watch["step"] == {"goal_id": goal["id"], "item_id": goal["items"][0]}
    row = f'.watch-row[data-id="{watch["id"]}"]'
    tap("#watch-evidence summary").tap()
    expect(tap("#watch-evidence")).to_contain_text(MEMORY)
    expect(tap("#watch-evidence")).to_contain_text(STEP)
    expect(tap("#watch-evidence img")).to_have_count(0)
    capture(phone, "evidence")
    tap("#sheet-close").tap()
    expect(tap("#watch-cue")).to_be_hidden()

    # Check the same instant in a second time zone and bring it forward without sleeping.
    pc.evaluate("refresh()")
    desktop("#watch-open").press("Enter")
    desktop(row).press("Enter")
    desktop("#watch-edit").press("Enter")
    expect(desktop("#watch-check")).to_have_value("2099-01-15T01:30")
    desktop("#watch-check").fill("2001-01-15T01:30")
    desktop("#watch-save").press("Enter")
    expect(desktop("#watch-pause")).to_be_visible()
    capture(pc, "review")
    desktop("#watch-pause").press("Enter")
    desktop(row).click()
    expect(desktop("#watch-resume")).to_be_visible()
    phone.evaluate("refresh()")
    expect(tap("#watch-cue")).to_be_hidden()
    desktop("#watch-resume").click()
    expect(desktop(row)).to_be_visible()
    desktop("#sheet-close").click()
    phone.evaluate("refresh()")
    expect(tap("#watch-cue")).to_be_visible()
    capture(phone, "today")
    observer(browser, app, watch["id"], errors)

    # A completed step suppresses the cue on the other device. Reopening revives it.
    desktop("#nav-goals").click()
    checkbox = desktop(".goal-todo input")
    checkbox.check()
    expect(desktop("#goal-list")).to_contain_text("1 / 1")
    phone.evaluate("refresh()")
    expect(tap("#watch-cue")).to_be_hidden()
    checkbox.uncheck()
    expect(desktop("#goal-list")).to_contain_text("0 / 1")
    desktop("#nav-today").click()
    expect(desktop("#watch-cue")).to_be_visible()
    memory_lifecycle.revise(
        app,
        memory_id=memory["id"],
        expected_revision=1,
        body=REVISED,
        kind="decision",
        valid_until=None,
    )
    phone.evaluate("refresh()")
    assert attention.list_watches(app)[0]["status"] == "changed"
    tap("#composer").fill("保留今天的草稿")
    tap("#watch-cue").tap()
    tap("#watch-evidence summary").tap()
    expect(tap("#watch-evidence")).to_contain_text(REVISED)
    expect(tap("#watch-evidence")).not_to_contain_text(MEMORY)
    fits(phone)

    # A private evidence link is not permission to send its content to an agent.
    tap("#watch-draft").tap()
    expect(tap("#chat")).to_be_visible()
    text = tap("#composer").input_value()
    assert INTENT in text and EXPECTED in text and REVISED not in text
    expect(tap("#linked-step")).to_be_hidden()
    with phone.expect_request("**/api/personal/preview") as preview:
        tap("#send").tap()
    data = preview.value.post_data_json
    assert not data["memory_ids"] and "step" not in data
    expect(tap("#preview-body")).to_contain_text(INTENT)
    expect(tap("#preview-body")).not_to_contain_text(REVISED)
    tap("#cancel").tap()
    tap("#nav-today").tap()
    expect(tap("#composer")).to_have_value("保留今天的草稿")

    # A notification for another server instance must not open this watch.
    for scope in ("old", server.scope):
        pc.goto("about:blank")
        pc.goto(f"{server.origin}/#watch={watch['id']}&scope={scope}")
        if scope == "old":
            expect(desktop("#toast")).to_contain_text("earlier connection")
            expect(desktop("#goal-sheet")).to_be_hidden()
    expect(desktop(".watch-focus")).to_contain_text(INTENT)
    desktop("#watch-edit").click()
    desktop("#watch-intent").fill("A change on another device")
    tap("#watch-cue").tap()
    tap("#watch-snooze").tap()
    expect(tap(row)).to_be_visible()
    assert not attention.list_watches(app)[0]["alert"]
    pc.evaluate("refresh()")
    expect(desktop("#watch-save")).to_be_disabled()
    expect(desktop("#sheet-error")).not_to_be_empty()
    desktop("#sheet-close").click()
    tap(row).tap()
    tap("#watch-resolve").tap()
    tap("#watch-history summary").tap()
    expect(tap(row)).to_be_visible()
    assert attention.list_watches(app)[0]["status"] == "resolved"
    pc.evaluate("refresh()")
    expect(desktop("#watch-cue")).to_be_hidden()
    tap(row).tap()
    phone.once("dialog", lambda dialog: dialog.accept())
    tap("#watch-delete").tap()
    expect(tap("#watch-new")).to_be_visible()
    assert not attention.list_watches(app)
    review_sources(pc, app, watch["step"], memory["id"])
    assert not sends and not app.read()["notes"]
    phone.close()
    pc.close()
    assert not errors, errors


def demo(browser, home):
    from attention_demo import REPLY, REVISED, prepare

    prepare(home)
    app = assistant.workspace(None, home)
    with (
        make_remote_server(app, local=True, personal=True, edit=True, lang="zh") as server,
        running(server),
    ):
        page = browser.new_page(locale="zh-CN", viewport={"width": 393, "height": 852})
        page.goto(f"{server.origin}/#pair={server.codes[0]}")
        find = page.locator
        expect(find("#watch-cue")).to_contain_text("依据有变")
        expect(find("#latest")).to_contain_text("仅供回看")
        expect(find("#latest")).not_to_contain_text(REPLY)
        find("#watch-cue").click()
        find("#watch-evidence summary").click()
        expect(find("#watch-evidence")).to_contain_text(REVISED)
        expect(find("#watch-evidence")).not_to_contain_text(REPLY)
        fits(page)
        page.close()
    app.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work, sync_playwright() as pw:
        root = Path(work)
        app = assistant.workspace(None, root)
        agent = Store(app.root, "reviewer", home=app.root, isolated=True)
        tls, pin = certificate(root)
        options = {}
        if args.browser == "chromium":
            options["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
            options["args"] = ["--ignore-certificate-errors-spki-list=" + pin]
        with AddressHTTPServer((HOST, 0), Proxy) as proxy:
            proxy.socket = tls.wrap_socket(
                proxy.socket, server_side=True, do_handshake_on_connect=False
            )
            origin = f"https://{HOST}:{proxy.server_port}"
            with (
                _lease(agent, "codex"),
                make_remote_server(app, origin=origin, edit=True, personal=True) as server,
                getattr(pw, args.browser).launch(**options) as browser,
            ):
                proxy.backend_port = server.server_port
                with running(server), running(proxy):
                    exercise(browser, server, app, args.shots)
                demo(browser, root / "watch-demo")
    print("Passed cross-device attention, evidence, private draft and resolution on", args.browser)


if __name__ == "__main__":
    main()
