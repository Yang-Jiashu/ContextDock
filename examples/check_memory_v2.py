"""Browser checks for private memory, optional recall and explicit project copies.

Run with uv run --with playwright python examples/check_memory_v2.py.
All data and workers are synthetic. No external model is called.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, conversations, memory_lifecycle, personal, project_memory
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def fits(page):
    assert page.evaluate(
        """() => [document.documentElement,...document.querySelectorAll('dialog[open]')]
        .every(node => node.scrollWidth <= node.clientWidth + 1)"""
    )


def mobile(page, app, agent, token):
    question = {
        "text": "京都有哪些适合散步的路线？",
        "agent": "reviewer",
        "lang": "zh",
        "thread_id": None,
        "memory_ids": [],
    }
    preview = conversations.preview(app, **question)
    turn = conversations.send(
        app, **question, digest=preview["digest"], request_id="q", device="test"
    )
    assert agent.claim_dispatch(token=token)
    answer = "京都哲学之道适合早上去。<img src=bogus>"
    agent.change_task(turn["task_id"], "finish", answer)
    page.evaluate("refresh()")
    find = page.locator
    find("#nav-memory").tap()
    expect(find("#memory-automatic")).to_be_checked()
    find("#add-memory").tap()
    memo = "京都旅行每天最多安排两个景点。"
    find("#draft-text").fill(memo)
    find("#memory-kind").select_option("preference")
    find("#memory-until").fill("2000-01-01T10:00")
    find("#confirm").tap()
    expect(find("#review-error")).not_to_be_empty()
    find("#memory-until").fill("2099-12-01T10:00")
    fits(page)
    find("#confirm").tap()
    expect(find(".memo")).to_contain_text(memo)
    expect(find(".memo")).to_contain_text("2099")
    fits(page)
    find("#nav-today").tap()
    draft = find("#composer")
    draft.fill("京都行程怎么安排？")
    find(".memory-matches").tap()
    expect(find(".memory-attach")).to_have_attribute("aria-pressed", "false")
    find(".memory-episode summary").tap()
    expect(find(".memory-episode")).to_contain_text(answer)
    expect(find("#sheet-panel img")).to_have_count(0)
    fits(page)
    find(".memory-consolidate").tap()
    expect(find("#draft-text")).to_have_value(answer)
    expect(find(".memory-link input")).to_be_checked()
    find("#draft-text").fill("早餐后出发去京都哲学之道。")
    find("#memory-kind").select_option("finding")
    find("#confirm").tap()
    expect(find("#review")).not_to_be_visible()
    expect(find(".memory-matches")).to_be_visible()
    expect(draft).to_have_value("京都行程怎么安排？")
    find("#send").tap()
    expect(find("#review")).to_be_visible()
    expect(find("#preview-body")).not_to_contain_text(memo)
    find("#cancel").tap()
    find(".memory-matches").tap()
    find(".memory-match").filter(has_text=memo).locator(".memory-attach").tap()
    find("#memory-done").tap()
    find("#send").tap()
    expect(find("#preview-body")).to_contain_text(memo)
    expect(find("#preview-body")).not_to_contain_text("早餐后")
    find("#cancel").tap()
    assert not agent.claim_dispatch(token=token)
    find("#nav-memory").tap()
    expect(find(".memory-source")).to_contain_text(f"#{turn['task_id']}")
    find("#memory-search").fill("偏好")
    find(".memory-edit").tap()
    find("#memory-correction").fill("京都每天走路不超过五公里。")
    find("#correction-kind").select_option("decision")
    find("#correction-until").fill("")
    find("#memory-update").tap()
    expect(find("#goal-sheet")).not_to_be_visible()
    find("#memory-search").fill("决策")
    expect(find(".memo")).to_contain_text("五公里")
    find("#nav-today").tap()
    expect(find("#choices input:checked")).to_have_count(0)
    find("#nav-memory").tap()
    find(".memory-history").tap()
    expect(find(".memory-revision")).to_have_count(2)
    find(".memory-restore").tap()
    find("#memory-restore").tap()
    expect(find("#goal-sheet")).not_to_be_visible()
    find("#memory-search").fill("偏好")
    expect(find(".memo")).to_contain_text("v3")
    find(".memory-archive").tap()
    find("#memory-toggle-archive").tap()
    expect(find(".memo")).to_have_count(0)
    find("#memory-inactive").tap()
    expect(find(".memo")).to_contain_text("已归档")
    find(".memory-archive").tap()
    find("#memory-toggle-archive").tap()
    expect(find(".memo")).to_have_count(0)
    find("#memory-active").tap()
    expect(find(".memo")).to_contain_text("v5")
    find(".memo [aria-label=删除]").tap()
    find("#cancel").tap()
    expect(find(".memo")).to_contain_text(memo)
    find(".memo [aria-label=删除]").tap()
    find("#confirm").tap()
    expect(find(".memo")).to_have_count(0)
    rows = memory_lifecycle.library(app)
    assert len(rows) == 1 and rows[0]["source_task_id"] == turn["task_id"]
    find("#memory-automatic").tap()
    find("#nav-today").tap()
    draft.fill("京都")
    page.wait_for_timeout(650)
    expect(find(".memory-matches")).to_have_count(0)


def desktop(page, app):
    entry = "Use UTC for all release timestamps."
    project_memory.publish(app, entry, kind="decision")
    find = page.locator
    draft = find("#composer")
    draft.fill("Check release timestamps")
    find(".memory-matches").click()
    expect(find("#sheet-panel")).to_contain_text("Project copy")
    expect(draft).to_have_value("Check release timestamps")
    fits(page)
    find(".memory-insert").click()
    expect(draft).to_have_value("Check release timestamps\n\n" + entry)
    assert not personal.memories(app)

    old, new = "支付失败最多重试三次。", "支付失败最多重试一次。"
    query = "支付失败"
    ident = project_memory.publish(app, old, kind="decision")["memory"]["id"]
    draft.fill(query)
    matches = find(".memory-matches")
    expect(matches).to_contain_text(old)
    project_memory.change(app, "correct", ident, 1, body=new)
    matches.click()
    find(".memory-insert").click()
    expect(matches).to_contain_text(new)
    expect(draft).to_have_value(query)

    # Closing a review while verification is pending cancels the insertion.
    matches.click()
    endpoint = "**/api/personal/memory_suggest"
    pending = []
    page.route(endpoint, pending.append)
    with page.expect_request(endpoint):
        find(".memory-insert").click()
    find("#memory-done").click()
    with page.expect_response(endpoint):
        pending[0].continue_()
    page.unroute(endpoint)
    matches.click()
    expect(draft).to_have_value(query)
    project_memory.change(app, "forget", ident, 2)
    find(".memory-insert").click()
    expect(matches).to_have_count(0)
    expect(draft).to_have_value(query)


def paired(browser, home, errors, tls):
    """Drafts stay on the paired phone until opt-in. Late results do not replace newer ones."""
    app = assistant.workspace(None, home)
    personal.remember(app, body="Return tickets to Boston", request_id="first")
    personal.remember(app, body="September in Seattle", request_id="second")
    with AddressHTTPServer((HOST, 0), Proxy) as proxy:
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        origin = f"https://{HOST}:{proxy.server_port}"
        with make_remote_server(app, origin=origin, edit=True, personal=True, lang="en") as server:
            proxy.backend_port = server.server_port
            with running(server), running(proxy):
                page = browser.new_page(
                    viewport={"width": 390, "height": 844},
                    is_mobile=True,
                    has_touch=True,
                    ignore_https_errors=True,
                    service_workers="block",
                )
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_default_timeout(10000)
                page.goto(origin + "/")
                find = page.locator
                find("#pair-code").fill(server.codes[0])
                find("#pair-submit").tap()
                draft = find("#composer")
                pending = []
                endpoint = "**/api/personal/memory_suggest"

                def intercept(route):
                    if route.request.post_data_json["query"] == "Seattle":
                        route.continue_()
                    else:
                        pending.append(route)

                page.route(endpoint, intercept)
                draft.fill("A private draft")
                page.wait_for_timeout(700)
                assert not pending
                draft.fill("")
                find("#nav-memory").tap()
                expect(find("#memory-automatic")).not_to_be_checked()
                find("#memory-automatic").tap()
                find("#nav-today").tap()
                with page.expect_request(endpoint):
                    draft.fill("Boston")
                draft.fill("Seattle")
                expect(find(".memory-matches")).to_contain_text("September")
                assert len(pending) == 1
                with page.expect_response(endpoint):
                    pending[0].continue_()
                page.wait_for_timeout(100)
                expect(find(".memory-matches")).to_contain_text("September")
                fits(page)
                page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    with TemporaryDirectory() as work, sync_playwright() as pw:
        home = Path(work)
        project = home / "project"
        project.mkdir()
        errors = []
        tls, pin = certificate(home)
        options = {}
        if engine == "chromium":
            options["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
            options["args"] = ["--ignore-certificate-errors-spki-list=" + pin]
        with getattr(pw, engine).launch(**options) as browser:
            for phone in (True, False):
                app = assistant.workspace(None if phone else project, home)
                lang = "zh" if phone else "en"
                with (
                    make_remote_server(
                        app, local=True, edit=True, personal=True, lang=lang
                    ) as server,
                    running(server),
                ):
                    page = browser.new_page(
                        viewport={"width": 320 if phone else 1280, "height": 800},
                        is_mobile=phone,
                        has_touch=phone,
                        color_scheme="dark" if phone else "light",
                    )
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.set_default_timeout(7000)
                    page.goto(server.origin + "/#pair=" + server.codes[0])
                    expect(page.locator("#composer")).to_be_visible()
                    if phone:
                        agent = Store(app.root, "reviewer", home=app.root, isolated=True)
                        with _lease(agent, "codex") as (_, token):
                            mobile(page, app, agent, token)
                    else:
                        desktop(page, app)
                    page.close()
            paired(browser, home, errors, tls)
        assert not errors, errors
    print("Passed private memory and project copy checks on", engine)


if __name__ == "__main__":
    main()
