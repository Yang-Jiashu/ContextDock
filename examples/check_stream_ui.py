"""Run the local personal UI with temporary, synthetic evidence."""

import argparse
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import expect, sync_playwright
from stream_demo import seed

from contextdock import assistant, stream, stream_actions
from contextdock.remote import make_remote_server


def check(browser, root, width, shots):
    with closing(assistant.workspace(None, root / "home")) as app:
        seed(root, app)
        with (
            make_remote_server(app, local=True, personal=True, edit=True, lang="zh") as server,
            running(server),
        ):
            errors = []
            page = browser.new_page(locale="zh-CN", viewport={"width": width, "height": 852})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_default_timeout(8000)
            find = page.locator
            page.goto(f"{server.origin}/#pair={server.codes[0]}")

            def snapshot(name):
                assert page.evaluate(
                    """() => [document.documentElement, ...document.querySelectorAll('dialog[open],dialog[open] #sheet-panel,dialog[open] #sheet-controls')].every(n=>n.scrollWidth<=n.clientWidth+1)"""
                )
                if shots and width == 393:
                    shots.mkdir(exist_ok=True, parents=True)
                    page.wait_for_timeout(350)
                    page.screenshot(path=shots / f"stream-{name}.png")

            cue = find("#stream-cue")
            expect(cue).to_be_visible()
            snapshot("home")
            cue.click()
            expect(find("#stream-detail")).to_contain_text("真机")
            find("#stream-detail summary").click()
            expect(find("#stream-detail")).to_contain_text("允许模拟")
            snapshot("evidence")
            find("#stream-act").click()
            find("#stream-preview").click()
            expect(find("#stream-approve")).to_be_visible()
            snapshot("plan")
            assert stream_actions.plans(app) == []
            find("#stream-approve").click()
            expect(find("#stream-list")).to_be_visible()
            stream.cycle(app)
            assert stream_actions.plans(app)[0]["status"] == "done"
            find("#sheet-close").click()
            find("#stream-open").click()
            expect(find("#stream-list")).to_contain_text("已核验")
            find("#stream-list .stream-card").first.click()
            find('[data-vote="reject"]').click()
            expect(find("#stream-list")).to_be_visible()
            assert not any(i["kind"] == "conflict" for i in stream.insights(app))
            assert not errors, errors
            page.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--browser", choices=["chromium", "webkit"], default="chromium")
    p.add_argument("--shots", type=Path)
    args = p.parse_args()
    options = (
        {"executable_path": os.getenv("CONTEXTDOCK_CHROMIUM") or None}
        if args.browser == "chromium"
        else {}
    )
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**options) as browser:
        for width in (320, 393, 1280):
            with TemporaryDirectory() as directory:
                check(browser, Path(directory), width, args.shots)
        print(
            f"{args.browser} {browser.version}: insights, evidence, approval, feedback passed at 320, 393 and 1280."
        )


if __name__ == "__main__":
    main()
