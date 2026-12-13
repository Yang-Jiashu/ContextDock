"""Verify two-worker authorization, live progress and cancellation with local test workers."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, personal, relay
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def exercise(browser, width, lang, shots):
    chinese = lang == "zh"
    mobile = width < 800
    errors = []
    with TemporaryDirectory() as root:
        app = assistant.workspace(None, Path(root))
        first, second = (
            Store(app.root, worker, home=app.path.parent, isolated=True)
            for worker in ("codex", "claude")
        )
        with (
            _lease(first, "codex") as (_, token),
            _lease(second, "claude") as (_, reviewer),
            make_remote_server(app, local=True, personal=True, edit=True, lang=lang) as host,
            running(host),
            browser.new_page(
                viewport={"width": width, "height": 844 if mobile else 900},
                is_mobile=mobile,
                has_touch=mobile,
                color_scheme="dark" if mobile else "light",
                device_scale_factor=2 if mobile else 1,
            ) as page,
        ):
            page.set_default_timeout(7000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(host.origin + "/#pair=" + host.codes[0])
            f = page.locator

            def check(name):
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if f("#relay-dialog").is_visible():
                    assert f("#relay-dialog").evaluate("d=>d.scrollWidth<=d.clientWidth")
                if shots:
                    expect(f("#toast")).to_be_hidden(timeout=6000)
                    shots.mkdir(exist_ok=True, parents=True)
                    page.screenshot(
                        path=shots / f"relay-{name}-{width}-{lang}.png", animations="disabled"
                    )

            draft = "整理新版本的发布清单" if chinese else "Prepare a release checklist"
            f("#composer").fill(draft)
            f("#relay-open").click()
            f("#relay-example").click()
            check("select")
            expect(f("#relay-agent")).to_have_value("codex")
            f("#relay-swap").click()
            expect(f("#relay-agent")).to_have_value("claude")
            f("#relay-reviewer").select_option("claude")
            f("#relay-next").click()
            expect(f("#relay-error")).not_to_be_empty()
            f("#relay-reviewer").select_option("codex")
            f("#relay-swap").click()
            f("#relay-next").click()
            expect(f("#relay-review")).to_be_visible()
            expect(f("#relay-next")).to_be_disabled()
            expect(f("#relay-consent")).to_contain_text("claude")
            assert not first.claim_dispatch(token=token)
            f("#relay-allow").check()
            f("#relay-back").click()
            f("#relay-next").click()
            expect(f("#relay-review")).to_be_visible()
            expect(f("#relay-allow")).not_to_be_checked()
            f("#relay-allow").check()
            check("confirm")
            f("#relay-next").click()
            wait = "#relay-watch [data-relay=waiting]"
            expect(f(wait)).to_be_visible()
            job = first.claim_dispatch(token=token)
            assert job and not second.claim_dispatch(token=reviewer)
            first.change_task(
                job["task"]["id"],
                "finish",
                "检查空密码、连续提交、登录超时。"
                if chinese
                else "Test an empty password, repeated attempts and a timeout.",
            )
            host.planner.tick()
            page.evaluate("refresh()")
            f("#nav-today").click()
            expect(f("#composer")).to_have_value(draft)
            f("#relay-active .text").click()
            expect(f("#relay-active")).to_be_hidden()
            assert not second.claim_dispatch(token=reviewer)
            f("#latest .thread").first.click()
            expect(f("#relay-watch [data-relay=cancelled]")).to_be_visible()
            f("#nav-today").click()
            f("#relay-open").click()
            f("#relay-example").click()
            f("#relay-next").click()
            f("#relay-allow").check()
            f("#relay-next").click()
            expect(f(wait)).to_be_visible()
            job = first.claim_dispatch(token=token)
            assert job
            first.change_task(
                job["task"]["id"],
                "finish",
                "空密码应提示必填，连续点击只提交一次，超时后可以重试。"
                if chinese
                else "Require a password, submit only once, allow retry on timeout.",
            )
            with patch.object(relay, "_GRACE", 0):
                host.planner.tick()
                host.planner.tick()
            page.evaluate("refresh()")
            expect(f("#relay-watch [data-relay=reviewing]")).to_be_visible()
            review = second.claim_dispatch(token=reviewer)
            assert review
            result = (
                "还要确认页面始终可响应。超时重试时，检查上一条请求的迟到响应不会覆盖新结果。"
                if chinese
                else "Check that the page remains responsive. After a retry, verify that late responses cannot replace newer results."
            )
            second.change_task(review["task"]["id"], "finish", result)
            host.planner.tick()
            page.evaluate("refresh()")
            expect(f("#relay-watch [data-relay=done]")).to_be_visible()
            expect(f("#turns")).to_contain_text(result)
            check("done")

            # A single-worker attachment cannot authorize sharing with the reviewer.
            shared = "仅支持公制单位" if chinese else "Use metric units"
            private = "不要分享" if chinese else "Keep this private"
            for i in range(5):
                personal.remember(app, body=f"Project {i}", request_id=f"extra-{i}")
            memory = personal.remember(app, body=shared, request_id="units")
            personal.remember(app, body=private, request_id="private")
            page.evaluate("refresh()")
            f("#nav-today").click()
            f("#include-memory").click()
            f("#choices label").filter(has_text=private).locator("input").check()
            f("#relay-open").click()
            f("#relay-memories summary").click()
            expect(f("#relay-memories input:checked")).to_have_count(0)
            f("#relay-memories input[type=search]").fill(shared)
            expect(f("#relay-memories label:visible")).to_have_count(1)
            f("#relay-memories label").filter(has_text=shared).locator("input").check()
            personal.forget(app, memory_id=1)
            page.evaluate("refresh()")
            expect(f("#relay-memories input:checked")).to_have_count(1)
            check("memories")
            f("#relay-next").click()
            for field in ("#relay-body", "#relay-instruction"):
                expect(f(field)).to_contain_text(shared)
                expect(f(field)).not_to_contain_text(private)
            expect(f("#relay-next")).to_be_disabled()
            check("memory-consent")
            f("#relay-allow").check()
            personal.forget(app, memory_id=memory["id"])
            page.evaluate("refresh()")
            expect(f("#relay-setup")).to_be_visible()
            expect(f("#relay-error")).not_to_be_empty()
            expect(f("#relay-allow")).not_to_be_checked()
            expect(f("#relay-dialog")).not_to_contain_text(shared)
            assert not first.claim_dispatch(token=token)
            assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    options = {}
    if args.browser == "chromium" and os.getenv("CONTEXTDOCK_CHROMIUM"):
        options["executable_path"] = os.environ["CONTEXTDOCK_CHROMIUM"]
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**options) as browser:
        for width, lang in [(390, "zh"), (1280, "en")] + (
            [(1280, "zh"), (320, "en")] if args.shots else []
        ):
            exercise(browser, width, lang, args.shots)
    print("Relay confirmation, cancellation and live results passed on", args.browser)
