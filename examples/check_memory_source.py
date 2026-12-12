"""Verify memory provenance with the same Playwright setup as check_personal.py.

Run with ``uv run --with playwright python examples/check_memory_source.py``.
The worker is synthetic and all records live in a temporary directory.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, conversations, personal
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def check(browser, server, app, agent, token):
    question = {
        "text": "Which format should I use?",
        "agent": "reviewer",
        "lang": "en",
        "thread_id": None,
        "memory_ids": [],
    }
    preview = conversations.preview(app, **question)
    turn = conversations.send(
        app, **question, digest=preview["digest"], request_id="q", device="test"
    )
    assert agent.claim_dispatch(token=token)
    answer = "Use bullet lists. <img src=bogus>"
    agent.change_task(turn["task_id"], "finish", answer)
    errors = []
    page = browser.new_page(viewport={"width": 320, "height": 750}, is_mobile=True, has_touch=True)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(6000)
    page.goto(server.origin + "/#pair=" + server.codes[0])
    find = page.locator
    find("#latest .thread").first.tap()
    remember = page.get_by_role("button", name="记住偏好", exact=True)
    remember.tap()
    expect(find(".memory-link input")).to_be_checked()
    expect(find("#draft-text")).to_have_value(answer)
    assert personal.memories(app) == []
    find("#draft-text").fill("Prefer bullet lists")
    find("#confirm").tap()
    expect(find("#review")).not_to_be_visible()
    find("#nav-memory").tap()
    find(".memory-source").tap()
    expect(find("#sheet-panel")).to_contain_text(question["text"])
    expect(find("#sheet-panel")).to_contain_text("reviewer")
    expect(find(".hit .answer")).to_have_text(answer)
    expect(find("img[src=bogus]")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    find("#sheet-close").tap()
    find("#nav-chat").tap()
    remember.tap()
    find(".memory-link input").uncheck()
    find("#confirm").tap()
    expect(find("#review")).not_to_be_visible()
    find("#nav-memory").tap()
    expect(find(".memory-manual")).to_have_text("手动保存")
    expect(find(".memory-source")).to_have_count(1)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    with TemporaryDirectory() as work, sync_playwright() as pw:
        app = assistant.workspace(None, Path(work))
        agent = Store(app.root, "reviewer", home=app.root, isolated=True)
        options = {}
        if engine == "chromium":
            options["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
        with (
            _lease(agent, "codex") as (_, token),
            make_remote_server(app, local=True, edit=True, personal=True, lang="zh") as server,
            running(server),
            getattr(pw, engine).launch(**options) as browser,
        ):
            check(browser, server, app, agent, token)
            print("Passed linked and manual memory checks on", engine)


if __name__ == "__main__":
    main()
