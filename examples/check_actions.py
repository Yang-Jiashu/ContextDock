"""Test the mobile web assistant with two simulated leases and a real local API.

Run "uv run --with playwright python examples/check_actions.py [--browser webkit]"
after installing the Playwright browsers. No external email or AI calls are made.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import Page, expect, sync_playwright

from contextdock import assistant
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def check(page: Page, url: str):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(10000)
    page.goto(url)
    node = page.locator
    expect(node("#composer")).to_be_visible()
    expect(node("#send svg")).to_be_visible()
    node("#capture").tap()
    message = "把这段话翻译成中文: read more books"
    node("#capture-file").set_input_files(
        {"name": "note.md", "mimeType": "text/plain", "buffer": message.encode()}
    )
    expect(node("#capture-text")).to_have_value(message)
    expect(node("#composer")).to_have_value("")
    node("#capture-insert").tap()
    expect(node("#composer")).to_have_value("文件摘录（仅作参考）\n" + message)
    node('#agent-dock [data-agent=":auto"]').tap()
    node("#send").tap()
    expect(node("#review-title")).to_contain_text("claude")
    expect(node("#preview-body")).to_contain_text(message)
    node("#schedule-run").check()
    expect(node("#run-at")).to_be_visible()
    node("#run-at").fill("2000-12-01T10:00")
    node("#confirm").tap()
    expect(node("#review-error")).to_contain_text("未来时间")
    at = page.evaluate("localTime(new Date(Date.now()+300000))")
    node("#run-at").fill(at)
    node("#confirm").tap()
    expect(node("#plans")).to_contain_text("待发送")
    node("#plans button").tap()
    expect(node("#plans")).to_contain_text("已取消")
    node("#nav-today").tap()
    expect(node("#plan-summary")).to_be_hidden()
    node("#composer").fill("调试一下代码")
    node("#send").tap()
    expect(node("#review-title")).to_contain_text("codex")
    expect(node("#schedule-run")).not_to_be_checked()
    node("#cancel").tap()
    node("#composer").fill("明天下午3点提醒我取快递")
    node("#send").tap()
    expect(node("#draft-text")).to_be_visible()
    node("#confirm").tap()
    expect(node("#todos-list")).to_contain_text("取快递")
    node("#todos-list button[aria-label=分享]").tap()
    expect(node("#share-text")).to_have_value("取快递")
    expect(node("#share-mail")).to_be_visible()
    edited = "带上身份证，" * 10 + "A;B,C\\D\nBEGIN:VALARM"
    node("#share-text").fill(edited)
    with page.expect_download() as downloaded:
        node("#share-calendar").tap()
    body = downloaded.value.path().read_bytes()
    assert body.endswith(b"END:VCALENDAR\r\n")
    assert max(map(len, body.split(b"\r\n"))) <= 75
    assert b"DTSTART:" in body and b"DTEND:" in body
    unfolded = body.replace(b"\r\n ", b"").decode()
    assert r"A\;B\,C\\D\nBEGIN:VALARM" in unfolded and "\r\nBEGIN:VALARM" not in unfolded
    node("#share-close").tap()
    expect(node("#todos-list")).not_to_contain_text("身份证")
    node("#add-todo").tap()
    node("#draft-text").fill("去公园")
    node("#confirm").tap()
    expect(node("#todos-list")).to_contain_text("去公园")
    node("#nav-today").tap()
    node("#shortcuts button").last.tap()
    node("#brief-actions .light").tap()
    assert (
        "去公园" in node("#composer").input_value()
        and "取快递" not in node("#composer").input_value()
    )
    assert not page.evaluate("state.threads.length")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    node("#settings").tap()
    node("#disconnect").tap()
    expect(node("#pair-code")).to_be_visible()
    expect(node("#share-text")).to_have_value("")
    expect(node("#composer")).to_have_value("")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    with TemporaryDirectory() as work, sync_playwright() as pw:
        app = assistant.workspace(None, Path(work))
        codex, claude = (
            Store(app.root, name, home=app.path.parent, isolated=True)
            for name in ("codex", "claude")
        )
        options = {}
        if engine == "chromium":
            options["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
        with (
            _lease(codex, "codex"),
            _lease(claude, "claude"),
            make_remote_server(app, local=True, edit=True, personal=True, lang="zh") as server,
            running(server),
            getattr(pw, engine).launch(**options) as browser,
        ):
            page = browser.new_page(
                viewport={"width": 320, "height": 740},
                locale="zh-CN",
                is_mobile=True,
                has_touch=True,
            )
            check(page, server.origin + "/#pair=" + server.codes[0])
            print(
                f"Capture, routing, scheduling, local day plan and iCalendar passed on {engine} {browser.version}."
            )


if __name__ == "__main__":
    main()
