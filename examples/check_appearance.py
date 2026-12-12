"""Verify palette changes on a temporary workspace, with and without saved preferences."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant
from contextdock.remote import make_remote_server


def exercise(page, server):
    page.set_default_timeout(12000)
    errors = []
    sends = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request", lambda r: sends.append(r.url) if r.url.endswith(("/send", "/schedule")) else None
    )
    page.goto(server.origin + "/#pair=" + server.codes[0])
    find = page.locator
    root = find("html")
    toggle = find("#scene-toggle")
    expect(toggle).to_be_visible()
    expect(root).to_have_attribute("data-theme", "dark")
    expect(find("#scene-toggle .moon")).to_be_visible()
    for width in (320, 390, 768, 820, 1440):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth"), width
    find("#composer").fill("Draft to keep")
    toggle.click()
    expect(root).to_have_attribute("data-theme", "light")
    expect(find("#scene-toggle .sun")).to_be_visible()
    expect(find("#composer")).to_have_value("Draft to keep")
    find("#settings").click()
    expect(find('#appearance input[value="light"]')).to_be_checked()
    page.set_viewport_size({"width": 320, "height": 720})
    assert find("#preferences").evaluate("e => e.scrollWidth === e.clientWidth")
    find('#appearance input[value="dark"]').check()
    expect(root).to_have_attribute("data-theme", "dark")
    page.emulate_media(color_scheme="light")
    page.reload()
    expect(toggle).to_be_visible()
    expect(root).to_have_attribute("data-theme", "dark")
    find("#settings").click()
    expect(find('#appearance input[value="dark"]')).to_be_checked()
    find('#appearance input[value="system"]').check()
    expect(root).to_have_attribute("data-theme", "light")
    page.emulate_media(color_scheme="dark")
    expect(root).to_have_attribute("data-theme", "dark")
    find("#settings-close").click()
    assert not errors and not sends, (errors, sends)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    args = parser.parse_args()
    options = {}
    if args.browser == "chromium" and os.getenv("CONTEXTDOCK_CHROMIUM"):
        options["executable_path"] = os.environ["CONTEXTDOCK_CHROMIUM"]
    with (
        TemporaryDirectory() as directory,
        sync_playwright() as pw,
        getattr(pw, args.browser).launch(**options) as browser,
    ):
        app = assistant.workspace(None, Path(directory))
        with (
            make_remote_server(app, local=True, personal=True, edit=True, devices=1) as server,
            running(server),
        ):
            page = browser.new_page(color_scheme="dark", locale="zh-CN", reduced_motion="reduce")
            exercise(page, server)
    print("Appearance, draft preservation and system preference passed on", args.browser)


if __name__ == "__main__":
    main()
