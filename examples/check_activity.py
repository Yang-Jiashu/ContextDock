"""Check the Today workspace with real, temporary requests and no model credentials."""

import argparse
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from check_graph import seed
from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, conversations, reminders
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


def populate(app, agents, language):
    def text(cn, en):
        return cn if language == "zh" else en

    seed(app, agents, language)
    reminders.add(
        app, title=text("把照片发给同行的朋友", "Share the photos with friends"), request_id="share"
    )
    prompts = [
        (
            "atlas",
            text("把取景点标在骑行路线旁", "Match photo spots to the bike route"),
            text(
                "湖东路有两处观景台，第二处能拍到对岸的山。",
                "Two overlooks face the lake. The second has a view of the hills.",
            ),
        ),
        (
            "claude",
            text("给周末摄影小组写一条集合通知", "Draft a note for the weekend photo group"),
            None,
        ),
        ("codex", text("整理照片，按拍摄日期归档", "Organize the photos by capture date"), None),
    ]
    result = []
    for name, title, reply in prompts:
        fields = {
            "text": title,
            "agent": name,
            "lang": language,
            "thread_id": None,
            "memory_ids": [],
        }
        preview = conversations.preview(app, **fields)
        task = conversations.send(
            app, **fields, digest=preview["digest"], request_id="demo-" + name, device="demo"
        )
        owner, token = agents[name]
        assert owner.claim_dispatch(token=token)["task"]["id"] == task["task_id"]
        if reply:
            owner.change_task(task["task_id"], "finish", reply)
        result.append(task["task_id"])
    return result


def exercise(page, server, agents, ids, language, mobile, shots, theme):
    page.set_default_timeout(12000)
    errors = []
    sends = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request", lambda r: sends.append(r.url) if r.url.endswith(("/send", "/schedule")) else None
    )
    page.goto(server.origin + "/#pair=" + server.codes[0])
    find = page.locator
    expect(find("#latest .thread")).to_have_count(4)
    expect(find("#latest .thread").first).to_have_attribute("data-phase", "working")
    expect(find("#worker")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
        find("#composer").fill(
            "把明早的拍摄计划整理成清单，按时间排序。"
            if language == "zh"
            else "Turn our sunrise plan into a checklist in time order."
        )
        find("#composer").blur()
        page.wait_for_timeout(480)
        page.screenshot(
            path=shots
            / (
                ("moonrise-" if theme == "dark" else "dock-")
                + ("mobile-" if mobile else "")
                + language
                + ".png"
            ),
            animations="disabled",
        )
    find("#composer").fill("Keep this draft")
    find('[data-filter="working"]').click()
    expect(find("#latest .thread")).to_have_count(2)
    agents["codex"][0].change_task(ids[-1], "release")
    agents["claude"][0].change_task(ids[-2], "finish", "OK")
    page.evaluate("refresh()")
    expect(find("#latest .thread")).to_have_count(0)
    find("#latest .empty").click()
    expect(find("#latest .thread").first).to_have_attribute("data-phase", "attention")
    find("#summary").click()
    expect(find("#latest .thread")).to_have_count(1)
    find("#latest .thread").click()
    expect(find("#worker")).to_be_visible()
    find("#composer").fill("Original draft")
    retry = find("#turns .reply button").last
    retry.click()
    expect(find("#composer")).to_have_value("Original draft")
    find("#composer").fill("")
    retry.click()
    expect(find("#composer")).to_have_value(find("#turns .me p").last.inner_text())
    find("#nav-today").click()
    expect(find("#composer")).to_have_value("Keep this draft")
    find('[data-filter="answered"]').click()
    expect(find("#latest .thread")).to_have_count(3)
    page.keyboard.press("Control+k")
    expect(find("#search-records")).to_be_visible()
    page.keyboard.press("Escape")
    assert not errors and not sends, (errors, sends)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--theme", choices=("light", "dark"), default="light")
    args = parser.parse_args()
    options = {}
    if args.browser == "chromium" and os.getenv("CONTEXTDOCK_CHROMIUM"):
        options["executable_path"] = os.environ["CONTEXTDOCK_CHROMIUM"]
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**options) as browser:
        for lang, mobile in [("zh", True), ("en", False)] + (
            [("en", True), ("zh", False)] if args.shots else []
        ):
            with TemporaryDirectory() as directory, ExitStack() as stack:
                app = assistant.workspace(None, Path(directory))
                agents = {}
                for name in ("codex", "claude", "atlas"):
                    store = Store(app.root, name, home=app.path.parent, isolated=True)
                    _, token = stack.enter_context(
                        _lease(store, "stdio" if name == "atlas" else name)
                    )
                    agents[name] = store, token
                ids = populate(app, agents, lang)
                server = stack.enter_context(
                    make_remote_server(
                        app, local=True, personal=True, edit=True, devices=1, lang=lang
                    )
                )
                stack.enter_context(running(server))
                page = browser.new_page(
                    viewport={"width": 390, "height": 844}
                    if mobile
                    else {"width": 1360, "height": 905},
                    color_scheme=args.theme,
                    is_mobile=mobile,
                    has_touch=mobile,
                    device_scale_factor=2 if mobile else 1,
                    locale="zh-CN" if lang == "zh" else "en-US",
                )
                exercise(page, server, agents, ids, lang, mobile, args.shots, args.theme)
                page.close()
    print("Activity filters, draft recovery and search passed on", args.browser)


if __name__ == "__main__":
    main()
