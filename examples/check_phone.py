"""Optional phone smoke checks against a temporary loopback server.

    uv run --with playwright playwright install chromium webkit
    uv run --with playwright python examples/check_phone.py
    uv run --with playwright python examples/check_phone.py --browser webkit

An installed Chromium can be used by setting CONTEXTDOCK_CHROMIUM to its path.
Browser emulation tests touch input and small screens. Physical cameras and LAN
connectivity still need separate testing on real devices.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import Browser, Page, expect, sync_playwright

from contextdock.phone import make_phone_server
from contextdock.store import Store

FROM_PC = "请核对分页功能。"
FROM_PHONE = "已核对第 2 页。请补齐测试。📱"
SUMMARY = "已在两种屏幕宽度下验证。"


def fits_screen(page: Page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.evaluate(
        "Array.from(document.querySelectorAll('dialog[open]')).every("
        "d => d.scrollWidth <= d.clientWidth && d.getBoundingClientRect().right <= innerWidth)"
    )


def submit(page: Page) -> None:
    expect(page.locator("#phone-dialog")).to_be_visible()
    fits_screen(page)
    page.locator("#phone-submit").tap()
    expect(page.locator("#phone-dialog")).to_be_hidden()


def edit_project(page: Page, desktop: Store) -> None:
    page.locator("#phone-handoff").tap()
    page.locator("#phone-body").fill(FROM_PHONE)
    page.locator("#phone-to").fill("codex")
    page.locator("#phone-task").fill("测试分页")
    page.locator("#phone-files").fill("api/search.py\ntests/test_search.py")

    # A refresh while typing must leave the unsent draft intact.
    desktop.write("补充说明")
    expect(page.locator("#notes")).to_contain_text("补充说明", timeout=12000)
    expect(page.locator("#phone-body")).to_have_value(FROM_PHONE)
    submit(page)
    result = desktop.get("task", 2)
    assert result["note"]["body"] == FROM_PHONE
    assert result["note"]["agent"] == "phone"
    assert result["task"]["to_agent"] == "codex"
    assert result["task"]["files"] == ["api/search.py", "tests/test_search.py"]

    page.locator("#tasks-tab").tap()
    expect(page.locator("#tasks")).to_contain_text("测试分页")
    for action, status in (
        ("claim", "claimed"),
        ("release", "open"),
        ("claim", "claimed"),
        ("finish", "done"),
    ):
        page.locator(f'[data-task-id="1"][data-action="{action}"]').tap()
        if action == "finish":
            page.locator("#phone-summary").fill(SUMMARY)
        submit(page)
        task = desktop.get("task", 1)["task"]
        assert task["status"] == status
        assert task["owner"] == (None if action == "release" else "phone")
    assert desktop.get("task", 1)["task"]["summary"] == SUMMARY
    expect(page.locator("#tasks .done")).to_be_visible()
    fits_screen(page)


def verify(browser: Browser, url: str, desktop: Store, edit: bool) -> None:
    errors = []
    with browser.new_context(
        viewport={"width": 390, "height": 780},
        is_mobile=True,
        has_touch=True,
        locale="zh-CN" if edit else "en-US",
    ) as context:
        page = context.new_page()
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        expect(page.locator("#phone-disconnect")).to_be_visible()
        expect(page.locator("#notes")).to_contain_text(FROM_PC)
        assert page.url == url.split("#")[0]
        fits_screen(page)

        # A new browser session cannot redeem a link already used on this phone.
        with browser.new_context() as other:
            second = other.new_page()
            with second.expect_response("**/api/pair") as response:
                second.goto(url)
            assert 400 <= response.value.status < 500
            expect(second.locator("#pair-notice")).to_be_visible()
            expect(second.locator("body")).not_to_contain_text(FROM_PC)

        page.reload()
        expect(page.locator("#phone-disconnect")).to_be_visible()
        expect(page.locator("#notes")).to_contain_text(FROM_PC)
        page.set_viewport_size({"width": 320, "height": 568})
        fits_screen(page)
        page.locator("footer").scroll_into_view_if_needed()
        assert page.evaluate("window.scrollY > 0")
        page.evaluate("window.scrollTo(0, 0)")
        if edit:
            edit_project(page, desktop)
        else:
            expect(page.locator("#phone-handoff")).to_have_count(0)
            page.locator("#tasks-tab").tap()
            expect(page.locator("#tasks")).to_contain_text("Check pagination")
            expect(page.locator("#tasks [data-action]")).to_have_count(0)
            fits_screen(page)

        page.locator("#phone-disconnect").tap()
        submit(page)
        expect(page.locator("#pair-notice")).to_be_visible()
        expect(page.locator("body")).not_to_contain_text(FROM_PC)
        page.reload()
        expect(page.locator("#pair-notice")).to_be_visible()
        expect(page.locator("body")).not_to_contain_text(FROM_PC)
        assert not errors, errors


def run(browser: Browser, edit: bool) -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        desktop, phone = (Store(root, name, home=root / "journal") for name in ("codex", "phone"))
        desktop.handoff(FROM_PC, task_title="Check pagination", to_agent="phone")
        with make_phone_server(phone, "127.0.0.1", 0, edit=edit) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                verify(browser, server.pair_url, desktop, edit)
            finally:
                server.shutdown()
                worker.join()


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    chrome = os.getenv("CONTEXTDOCK_CHROMIUM") or None
    with sync_playwright() as pw:
        browser_type = pw.chromium if engine == "chromium" else pw.webkit
        with browser_type.launch(
            executable_path=chrome if engine == "chromium" else None
        ) as browser:
            for edit in (False, True):
                run(browser, edit)
            print(f"Phone smoke check passed on {engine} {browser.version}.")


if __name__ == "__main__":
    main()
