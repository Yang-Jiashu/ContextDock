"""Optional dashboard smoke check. Run from the checkout with Python 3.11+.

    uv run --with playwright playwright install chromium
    uv run --with playwright python examples/check_dashboard.py

To use an existing Chromium instead, skip the install and set the environment
variable CONTEXTDOCK_CHROMIUM to the browser executable. The check runs headless
against a loopback server and a disposable journal. No agent accounts required.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import Page, expect, sync_playwright

from contextdock.board import make_server
from contextdock.store import Store

PATH = "api/search.py"
# Place emoji across the compact preview and clipboard truncation boundaries.
BODY = "x" * 559 + "🧠" * 150 + "<b>literal text</b>"


def seed(author: Store, reviewer: Store, tester: Store) -> None:
    author.handoff(BODY, files=[PATH], to_agent="codex", task_title="Review search")
    reviewer.change_task(1, "claim")
    author.create_task("Check pagination", files=[PATH], to_agent="cursor")
    tester.change_task(2, "claim", allow_overlap=True)
    author.create_task("Check sorting", files=[PATH], to_agent="qa")
    for number in range(4, 12):
        author.create_task(f"Other work {number}")


def verify(page: Page, url: str, tester: Store) -> None:
    page.goto(url)
    expect(page.locator("#sync.live")).to_be_visible()
    search = page.locator("#query")
    notes = page.locator("#notes article")
    tasks = page.locator("#tasks article")
    warnings = page.locator("#tasks .overlap")

    # Exact IDs must distinguish #1 from #10, #11 and incidental body references.
    search.fill("#1")
    expect(notes).to_have_count(1)
    expect(tasks).to_have_count(1)
    expect(tasks).to_contain_text("Review search")
    expect(warnings).to_contain_text("#2")
    expect(notes.locator(".body")).not_to_contain_text("\ufffd")
    notes.locator(".link").click()
    expect(notes.locator(".body")).to_have_text(BODY)
    expect(notes.locator("b")).to_have_count(0)
    notes.locator(".copy").click()
    page.wait_for_function("async text => await navigator.clipboard.readText() === text", arg=BODY)
    page.locator("#copy").click()
    page.wait_for_function(
        "async () => (await navigator.clipboard.readText()).includes('Handoff #1')"
    )
    summary = page.evaluate("navigator.clipboard.readText()")
    assert PATH in summary and "#2" in summary and "Other work" not in summary
    assert "\ufffd" not in summary

    search.fill(r"API\SEARCH.py")
    expect(tasks).to_have_count(3)
    expect(warnings).to_have_count(3)
    page.select_option("#agent", "qa")
    expect(tasks).to_have_count(1)
    expect(warnings).to_contain_text("cursor")
    page.select_option("#agent", "")
    page.select_option("#status", "claimed")
    expect(tasks).to_have_count(2)
    page.select_option("#status", "")

    # Wait for the next polling cycle, without reloading or pressing refresh.
    tester.change_task(2, "finish", "Pagination verified")
    expect(page.locator("#tasks .done")).to_be_visible(timeout=12000)
    expect(warnings).to_have_count(1)
    expect(warnings).to_contain_text("codex")
    expect(warnings).not_to_contain_text("cursor")

    page.set_viewport_size({"width": 360, "height": 780})
    page.locator("#zh").click()
    page.locator("#tasks-tab").click()
    expect(warnings).to_be_visible()
    expect(warnings).to_contain_text("重叠")
    expect(search).to_have_value(r"API\SEARCH.py")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # Lose the connection. The stale snapshot and active filters should survive.
    page.context.set_offline(True)
    page.locator("#refresh").click()
    expect(page.locator("#alert")).to_be_visible()
    expect(tasks).to_have_count(3)
    tester.create_task("Review tests", files=[PATH])
    page.context.set_offline(False)
    expect(page.locator("#alert")).to_be_hidden(timeout=12000)
    expect(tasks).to_have_count(4)
    expect(search).to_have_value(r"API\SEARCH.py")
    page.reload()
    expect(page.locator("h1")).to_have_text("共享上下文")


def main() -> None:
    with TemporaryDirectory() as directory, sync_playwright() as pw:
        root = Path(directory)
        author, reviewer, tester = (
            Store(root, name, home=root / "journal") for name in ("claude", "codex", "cursor")
        )
        seed(author, reviewer, tester)
        with make_server(author, 0) as server:
            url = f"http://127.0.0.1:{server.server_port}/"
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with pw.chromium.launch(
                    executable_path=os.getenv("CONTEXTDOCK_CHROMIUM") or None
                ) as browser:
                    page = browser.new_page(
                        locale="en-US", permissions=["clipboard-read", "clipboard-write"]
                    )
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    verify(page, url, tester)
                    assert not errors, errors
            finally:
                server.shutdown()
                worker.join()
    print("Dashboard smoke check passed.")


if __name__ == "__main__":
    main()
