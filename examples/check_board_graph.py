"""Exercise the inline project graph on a disposable journal and loopback servers.

    uv run --with playwright playwright install chromium
    uv run --with playwright python examples/check_board_graph.py
    uv run --with playwright python examples/check_board_graph.py --screenshot docs/showcase/project-graph-zh.png

Set CONTEXTDOCK_CHROMIUM for a local executable, or install Playwright's WebKit
and pass --browser webkit. The optional screenshot uses the seeded sample only.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import Browser, Page, expect, sync_playwright

from contextdock.board import make_server
from contextdock.phone import make_phone_server
from contextdock.store import Store

BODY = "已合并搜索分页逻辑。请用中文关键词测试第二页，确认没有重复条目，再补充空结果测试。"
PATH = "api/search.py"
TEST_PATH = "tests/test_search.py"


def seed(author: Store, reviewer: Store, tester: Store) -> None:
    author.handoff(
        BODY,
        to_agent="claude",
        task_title="核对搜索分页和空结果",
        files=[PATH, TEST_PATH],
    )
    reviewer.create_task("同步搜索接口的游标说明", files=[PATH, "docs/search.md"])
    tester.create_task("验证移动端的中文搜索", files=[TEST_PATH])
    reviewer.change_task(1, "claim")


def check_layout(page: Page) -> None:
    assert page.evaluate("""() => {
        const dialog = document.querySelector('#graph-dialog');
        const nodes = [...dialog.querySelectorAll('.graph-node')].map(n=>n.getBoundingClientRect());
        const edges = dialog.querySelectorAll('#graph-lines path');
        return document.documentElement.scrollWidth <= innerWidth &&
            dialog.scrollWidth <= dialog.clientWidth && nodes.length <= 7 &&
            edges.length === nodes.length-1 &&
            nodes.every((a,i)=>a.left>=0 && a.right<=innerWidth &&
                nodes.slice(i+1).every(b=>a.right<=b.left || b.right<=a.left ||
                    a.bottom<=b.top || b.bottom<=a.top));
    }""")


def verify(page: Page, url: str, author: Store, reviewer: Store, screenshot: Path | None) -> None:
    graph = page.locator("#graph-dialog")
    detail = page.locator("#graph-detail")
    select = page.locator("#graph-task")
    open_graph = page.locator("#graph-open")
    close_graph = page.locator("#graph-close")
    peers = graph.locator("[data-node=peers]")
    page.goto(url)
    open_graph.click()
    expect(select).to_have_value("1")
    expect(detail).to_contain_text(BODY)
    expect(graph.locator("[data-node=creator]")).to_contain_text("codex")
    expect(graph.locator("[data-node=recipient]")).to_contain_text("负责人")
    expect(graph.locator("#graph-lines [stroke-dasharray]")).to_have_count(1)
    check_layout(page)
    if screenshot:
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=screenshot)
    peers.press("Enter")
    rows = graph.locator(".graph-peer")
    expect(rows).to_have_count(2)
    row = rows.filter(has_text="#2")
    expect(row).to_contain_text(PATH)
    expect(row).not_to_contain_text(TEST_PATH)
    row.click()
    expect(select).to_have_value("2")
    expect(graph.locator("[data-node=handoff]")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(graph).to_be_hidden()
    expect(select.locator("option")).to_have_count(0)
    expect(detail).to_be_empty()
    expect(open_graph).to_be_focused()

    # Even an exact ID or a shared path cannot bypass the current filters.
    page.locator("#en").click()
    page.select_option("#kind", "decision")
    page.locator("#query").fill("#1")
    open_graph.click()
    expect(graph).not_to_contain_text(BODY)
    expect(detail).to_contain_text("outside this view")
    expect(peers).to_have_count(0)
    close_graph.click()
    page.locator("#query").fill("no matching task")
    open_graph.click()
    expect(graph).to_contain_text("No tasks in this view")
    expect(graph.locator(".graph-node")).to_have_count(0)
    detail.get_by_role("button", name="Reset filters").click()
    expect(detail).to_contain_text(BODY)

    # Real updates replace the visible graph. Text and path lookalikes create no edges.
    author.create_task(f"Task #1 {PATH}", files=["other/search.py"])
    for i in range(5):
        author.create_task(f"Shared path {i}", files=[r"api\search.py"])
    author.handoff(
        "<b>literal</b>",
        task_title="A" * 230,
        files=[PATH, "dir/" + "x" * 250],
        to_agent="cursor",
    )
    reviewer.change_task(10, "claim", allow_overlap=True)
    expect(select.locator("option")).to_have_count(10, timeout=12000)
    expect(select).to_have_value("1")
    select.select_option("4")
    expect(peers).to_have_count(0)
    select.select_option("10")
    expect(detail).to_contain_text("<b>literal</b>")
    expect(detail.locator("b")).to_have_count(0)
    expect(graph.locator("[data-node=owner]")).to_contain_text("claude")
    expect(graph.locator("[data-node=recipient]")).to_contain_text("cursor")
    page.emulate_media(color_scheme="dark")
    for width in (960, 681, 680, 390, 320):
        page.set_viewport_size({"width": width, "height": 568})
        check_layout(page)
    graph.locator("[data-node=files]").click()
    expect(detail).to_contain_text("dir/" + "x" * 250)
    peers.click()
    expect(rows).to_have_count(4)
    detail.locator("select").select_option("4")
    expect(rows).to_have_count(3)
    check_layout(page)
    close_graph.click()
    expect(detail).to_be_empty()


def verify_revocation(browser: Browser, phone: Store) -> None:
    with make_phone_server(phone) as server, running(server):
        page = browser.new_page(viewport={"width": 320, "height": 568}, locale="zh-CN")
        page.goto(server.pair_url)
        page.locator("#graph-open").click()
        page.locator("#graph-task").select_option("1")
        expect(page.locator("#graph-dialog")).to_contain_text(BODY)
        check_layout(page)
        server.revoked = True
        expect(page.locator("#pair-notice")).to_be_visible(timeout=12000)
        expect(page.locator("#graph-dialog")).to_be_hidden()
        expect(page.locator("#graph-task option")).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text(BODY)
        page.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    chrome = os.getenv("CONTEXTDOCK_CHROMIUM") if args.browser == "chromium" else None
    with TemporaryDirectory() as work, sync_playwright() as pw:
        project = Path(work) / "Atlas · 示例项目"
        project.mkdir()
        author, reviewer, tester, phone = (
            Store(project, agent, home=Path(work) / "journal")
            for agent in ("codex", "claude", "cursor", "phone")
        )
        with getattr(pw, args.browser).launch(executable_path=chrome or None) as browser:
            with make_server(author, 0) as server, running(server):
                url = f"http://127.0.0.1:{server.server_port}/"
                page = browser.new_page(locale="zh-CN", viewport={"width": 1360, "height": 902})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                allowed = {
                    url + path
                    for path in ("", "api/board", "frost-192.png", "frost-touch.png", "favicon.ico")
                }
                page.on("request", lambda r: errors.append(r.url) if r.url not in allowed else None)
                page.goto(url)
                expect(page.locator('link[rel="icon"]')).to_have_attribute("href", "/frost-192.png")
                expect(page.locator('link[rel="apple-touch-icon"]')).to_have_attribute(
                    "href", "/frost-touch.png"
                )
                page.locator("#graph-open").click()
                expect(page.locator("#graph-detail")).to_contain_text("创建任务")
                expect(page.locator(".graph-node")).to_have_count(0)
                page.locator("#graph-close").click()
                seed(author, reviewer, tester)
                verify(page, url, author, reviewer, args.screenshot)
                assert not errors, errors
                page.close()
            verify_revocation(browser, phone)
            print(f"Project graph passed on {args.browser} {browser.version}.")


if __name__ == "__main__":
    main()
