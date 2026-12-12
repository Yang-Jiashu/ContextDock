"""Simulate two agents, a phone and a desktop across a goal's full lifecycle.

Run with Playwright, for example "uv run --with playwright python examples/check_goals.py".
Screenshots are optional and use synthetic, temporary data only.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def check(browser, server, agents, shots):
    errors = []

    def device(width):
        page = browser.new_page(
            viewport={"width": width, "height": 844},
            locale="zh-CN",
            is_mobile=width < 500,
            has_touch=True,
        )
        page.set_default_timeout(9000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server.origin + "/#pair=" + server.codes[0])
        expect(page.locator("#composer")).to_be_visible()
        return page

    page = device(390)
    pc = device(1270)
    node = page.locator

    def screenshot(view, title):
        assert view.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if shots:
            shots.mkdir(parents=True, exist_ok=True)
            view.screenshot(path=shots / ("goal-" + title + "-zh.png"))

    def refresh(view):
        view.evaluate("refresh()")

    def deliver(who, answer):
        store, token = agents[who]
        task = store.claim_dispatch(token=token)
        assert task
        assert ("tools_lang" in task) == (who == "claude")
        store.change_task(task["task"]["id"], "finish", answer)
        refresh(page)

    node("#nav-goals").tap()
    node("#make-plan").tap()
    node("#objective").fill("周六去杭州看展，安排一天的行程")
    node("#draft-plan").tap()
    node("#worker").select_option("codex")
    node("#send").tap()
    expect(node("#preview-body")).to_contain_text("Markdown")
    node("#confirm").tap()
    expect(node("#task-1")).to_be_visible()
    deliver(
        "codex",
        "# 周六去杭州看展\n- [ ] 核对展馆开放时间和预约要求\n- [ ] 整理展馆到车站的路线\n- [ ] 准备雨天的备用安排",
    )
    node("#turns .reply button").last.tap()
    node("#parse-goal").tap()
    expect(node("#goal-title")).to_have_value("周六去杭州看展")
    assert not page.evaluate("state.goals.length || state.todos.length")
    node("#save-goal").tap()
    expect(node("#goal-1")).to_contain_text("0 / 3")
    node(".ask-step").first.tap()
    expect(node("#linked-step")).to_contain_text("预约要求")
    node("#worker").select_option("claude")
    node("#send").tap()
    expect(node("#preview-body")).not_to_contain_text("备用安排")
    node("#allow-tools").check()
    expect(node("#confirm")).to_be_enabled()
    expect(node("#tool-scope")).to_contain_text("3 次")
    node("#confirm").tap()
    expect(node("#task-2")).to_be_visible()
    deliver("claude", "出发前请在展馆官网核对当天的开馆时间、预约时段和入场证件。")
    node("#nav-goals").tap()
    node(".run-status").first.tap()
    expect(node("#sheet-panel")).to_contain_text("入场证件")
    node("#sheet-panel .hit button").first.tap()
    expect(node("#worker")).to_have_value("codex")
    node("#send").tap()
    expect(node("#preview-body")).to_contain_text("入场证件")
    node("#confirm").tap()
    expect(node("#task-3")).to_be_visible()
    deliver("codex", "还需确认最晚入场时间，预留安检和存包时间。")
    refresh(pc)
    pc.locator("#nav-goals").click()
    pc.locator(".goal-todo input").first.check()
    expect(pc.locator("#goal-1")).to_contain_text("1 / 3")
    refresh(page)
    node("#nav-goals").tap()
    expect(node("#goal-1")).to_contain_text("1 / 3")
    screenshot(pc, "desktop")
    screenshot(page, "phone")
    node(".run-status").first.tap()
    expect(node("#sheet-panel .hit")).to_have_count(2)
    screenshot(page, "results")
    node("#sheet-close").tap()
    node("#find").tap()
    node("#query-records").fill("最晚入场时间")
    node("#search-records").tap()
    expect(node("#matches")).to_contain_text("安检")
    node("#sheet-close").tap()
    node("#nav-today").tap()
    expect(node("#up-next")).to_contain_text("整理展馆")
    screenshot(page, "today")
    node("#up-next button").tap()
    node(".archive").first.tap()
    node("#archive-goal").tap()
    expect(node("#goal-1")).to_have_count(0)
    assert page.evaluate("state.todos.length === 3 && !state.runs.length")
    node("#import-goal").tap()
    node("#goal-file").set_input_files(
        {
            "name": "meeting.json",
            "mimeType": "application/json",
            "buffer": b'{"recommended_questions":["Check deliverables"]}',
        }
    )
    expect(node("#import-text")).to_have_value('{"recommended_questions":["Check deliverables"]}')
    node("#parse-goal").tap()
    expect(node("#goal-title")).to_have_value("WorkplaceThinker")
    node("#sheet-close").tap()
    node("#new-goal").tap()
    node("#goal-template").select_option("4")
    expect(node(".step-input")).to_have_count(7)
    node("#save-goal").tap()
    expect(node("#goal-list")).to_contain_text("0 / 7")
    assert page.evaluate("state.todos.filter(x=>x.due_at).length===7")
    node("#settings").tap()
    node("#disconnect").tap()
    expect(node("#pair-code")).to_be_visible()
    expect(node("body")).not_to_contain_text("杭州")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work, sync_playwright() as pw:
        app = assistant.workspace(None, Path(work))
        codex, claude = (
            Store(app.root, name, home=app.path.parent, isolated=True)
            for name in ("codex", "claude")
        )
        opts = {}
        if args.browser == "chromium":
            opts["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
        with (
            _lease(codex, "codex") as (_, a),
            _lease(claude, "claude") as (_, b),
            make_remote_server(
                app, local=True, edit=True, personal=True, devices=2, lang="zh"
            ) as server,
            running(server),
            getattr(pw, args.browser).launch(**opts) as browser,
        ):
            check(browser, server, {"codex": (codex, a), "claude": (claude, b)}, args.shots)
            print(
                "Passed goals, review, import, timers, search and cross-device progress on",
                args.browser,
                browser.version,
            )


if __name__ == "__main__":
    main()
