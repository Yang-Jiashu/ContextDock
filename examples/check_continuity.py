"""Check local work continuation with synthetic data and no model calls.

Run with ``uv run --with playwright python examples/check_continuity.py``.
"""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, conversations, goals, personal, reminders
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def check(browser, server, app, agent, token):
    errors, mutations = [], []
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.set_default_timeout(6000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    # Isolate the no-POST continuity workflow from optional draft recommendations.
    page.add_init_script("localStorage.setItem('contextdock.localMemorySuggestions','off')")
    page.goto(server.origin + "/#pair=" + server.codes[0])
    find = page.locator
    draft = find("#composer")
    expect(draft).to_be_visible()
    page.on("request", lambda req: mutations.append(req.url) if req.method == "POST" else None)
    open_work = find("#continue-work")
    recipe = find(".continuity-recipes button")
    preview = find("#continuity-preview")
    append = find("#append-continuity")
    goal_picker = find("#continuity-goal")
    answer = find("#continuity-answer")

    open_work.tap()
    expect(recipe).to_have_count(3)
    expect(goal_picker).to_be_hidden()
    expect(answer).to_be_hidden()
    expect(preview).to_contain_text("步骤")
    find("#sheet-close").tap()
    draft.fill("a" * 2000)
    open_work.tap()
    expect(append).to_be_disabled()
    find("#sheet-close").tap()
    expect(draft).to_have_value("a" * 2000)
    draft.fill("")

    goal = goals.create(
        app,
        title="准备会议",
        steps=[{"title": title, "due_at": None} for title in ["确认议程", "整理资料", "发送邀请"]],
        request_id="meeting",
    )
    other = goals.create(
        app, title="出差", steps=[{"title": "订票", "due_at": None}], request_id="travel"
    )
    tone = personal.remember(app, body="使用简短句子", request_id="tone")

    def reply(text, body, step=None, memory_ids=()):
        question = {
            "text": text,
            "lang": "zh",
            "agent": "codex",
            "thread_id": None,
            "memory_ids": list(memory_ids),
            "step": step,
        }
        digest = conversations.preview(app, **question)["digest"]
        result = conversations.send(
            app, **question, digest=digest, request_id=text, device="fixture"
        )
        assert agent.claim_dispatch(token=token)
        agent.change_task(result["task_id"], "finish", body)
        return str(result["thread_id"])

    travel = reply("整理行程", "先查看车次")
    meeting = reply(
        "准备讨论提纲",
        "先确认议程" + "🌿" * 620 + "尾部",
        {"goal_id": goal["id"], "item_id": goal["items"][0]},
        memory_ids=[tone["id"]],
    )
    reminders.set_done(app, item_id=goal["items"][0], done=True)
    page.evaluate("refresh()")

    open_work.tap()
    expect(answer).to_be_hidden()
    goal_picker.select_option(str(goal["id"]))
    expect(preview).to_contain_text("1 / 3")
    expect(preview).to_contain_text("整理资料")
    expect(answer).not_to_be_checked()
    answer.check()
    expect(preview).to_contain_text("已截断")
    expect(preview).not_to_contain_text("尾部")
    assert find("#goal-sheet").evaluate("el => el.scrollWidth <= el.clientWidth")
    goal_picker.select_option(str(other["id"]))
    expect(answer).to_be_hidden()
    expect(preview).not_to_contain_text("确认议程")
    goal_picker.select_option(str(goal["id"]))
    expect(answer).not_to_be_checked()
    reminders.set_done(app, item_id=goal["items"][1], done=True)
    append.tap()
    expect(find("#sheet-error")).to_contain_text("变化")
    expect(draft).to_have_value("")
    find("#sheet-close").tap()

    thread = find("#thread-select")
    worker = find("#worker")
    memory = find("#choices input").first
    draft.fill("今天的草稿")
    find("#nav-chat").tap()
    thread.select_option(meeting)
    expect(draft).to_have_value("")
    find("#include-memory").tap()
    memory.check()
    worker.select_option("claude")
    draft.fill("保留这句话")
    open_work.tap()
    expect(answer).to_be_visible()
    recipe.nth(1).tap()
    expect(preview).to_contain_text("交接")
    recipe.nth(2).tap()
    expect(preview).to_contain_text("遗漏")
    goal_picker.select_option(str(goal["id"]))
    expect(preview).to_contain_text("发送邀请")
    answer.check()
    text = preview.text_content()
    append.tap()
    combined = "保留这句话\n\n" + text
    expect(draft).to_have_value(combined)
    expect(thread).to_have_value(meeting)
    expect(memory).to_be_checked()
    expect(worker).to_have_value("claude")
    thread.select_option(travel)
    expect(draft).to_have_value("")
    expect(memory).not_to_be_checked()
    worker.select_option("codex")
    draft.fill("出行的草稿")
    open_work.tap()
    answer.check()
    expect(preview).to_contain_text("先查看车次")
    expect(preview).not_to_contain_text("先确认议程")
    find("#sheet-close").tap()
    thread.select_option(meeting)
    expect(draft).to_have_value(combined)
    expect(worker).to_have_value("claude")
    expect(memory).to_be_checked()
    find("#nav-today").tap()
    expect(draft).to_have_value("今天的草稿")
    expect(memory).not_to_be_checked()
    find("#nav-chat").tap()
    thread.select_option(travel)
    expect(draft).to_have_value("出行的草稿")
    expect(worker).to_have_value("codex")
    find("#nav-goals").tap()
    find(f"#goal-{goal['id']} .ask-step").first.tap()
    expect(find("#linked-step")).to_contain_text("发送邀请")
    linked_text = draft.input_value()
    open_work.tap()
    expect(goal_picker).to_have_value(str(goal["id"]))
    linked_text += "\n\n" + preview.text_content()
    append.tap()
    expect(draft).to_have_value(linked_text)
    thread.select_option(meeting)
    expect(find("#linked-step")).to_be_hidden()
    expect(draft).to_have_value(combined)
    find("#new").tap()
    expect(find("#linked-step")).to_contain_text("发送邀请")
    expect(draft).to_have_value(linked_text)
    # Retiring an input while the continuity sheet is open must block quoting
    # the dependent reply, yet let the user find it for historical review.
    open_work.tap()
    answer.check()
    personal.forget(app, memory_id=tone["id"])
    append.tap()
    expect(find("#sheet-error")).to_contain_text("变化")
    expect(draft).to_have_value(linked_text)
    find("#sheet-close").tap()
    open_work.tap()
    expect(answer).to_be_hidden()
    find("#sheet-close").tap()
    assert not mutations, mutations
    find("#find").tap()
    find("#query-records").fill("准备讨论提纲")
    find("#search-records").tap()
    expect(find("#matches")).to_contain_text("仅供回看")
    expect(find("#matches")).not_to_contain_text("引用到新草稿")
    find("#sheet-close").tap()
    find("#settings").tap()
    find("#disconnect").tap()
    expect(find("#pair-code")).to_be_visible()
    expect(draft).to_have_value("")
    page.close()

    desktop = browser.new_page(viewport={"width": 1280, "height": 840})
    desktop.on("pageerror", lambda e: errors.append(str(e)))
    desktop.add_init_script("localStorage.setItem('contextdock.language','en')")
    desktop.goto(server.origin + "/#pair=" + server.codes[0])
    desktop.locator("#continue-work").click()
    expect(desktop.locator("#sheet-title")).to_have_text("Continue work")
    expect(desktop.locator("#append-continuity")).to_have_text("Append to draft")
    desktop.locator("#sheet-close").click()
    desktop.locator('#agent-dock [data-agent="codex"]').click()
    desktop.locator("#composer").fill("A new conversation")
    desktop.locator("#send").click()
    expect(desktop.locator("#confirm")).to_be_enabled()
    # Make the timer fire while the post-send refresh is still in flight.
    desktop.evaluate("""() => {
        const original = window.fetch
        window.overlapping = false
        window.fetch = async (url, options) => {
            if (url === "/api/personal" && busy) {
                window.fetch = original
                const stamp = fresh
                await poll()
                window.overlapping = fresh !== stamp
            }
            return original(url, options)
        }
    }""")
    desktop.locator("#confirm").click()
    expect(desktop.locator("#turns .me")).to_contain_text("A new conversation")
    assert not desktop.evaluate("window.overlapping")
    desktop.close()
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    args = parser.parse_args()
    with TemporaryDirectory() as work, sync_playwright() as pw:
        app = assistant.workspace(None, Path(work))
        agent = Store(app.root, "codex", home=app.path.parent, isolated=True)
        reviewer = Store(app.root, "claude", home=app.path.parent, isolated=True)
        opts = {}
        if args.browser == "chromium":
            opts["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
        with (
            _lease(agent, "codex") as (_, token),
            _lease(reviewer, "claude"),
            make_remote_server(
                app, local=True, edit=True, personal=True, devices=2, lang="zh"
            ) as server,
            running(server),
            getattr(pw, args.browser).launch(**opts) as browser,
        ):
            check(browser, server, app, agent, token)
            print("Passed continuity, stale sources and draft preservation on", args.browser)


if __name__ == "__main__":
    main()
