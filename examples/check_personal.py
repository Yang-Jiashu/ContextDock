"""Exercise the personal assistant with two touch browsers over local HTTPS.

    uv run --with playwright playwright install chromium webkit
    uv run --with playwright python examples/check_personal.py
    uv run --with playwright python examples/check_personal.py --browser webkit

The project, TLS certificate, phone cookies and journal are temporary. A local
worker lease and scripted replies replace the model. The real service worker
loads, while browser push permission and delivery are simulated by check_remote.
Set CONTEXTDOCK_CHROMIUM to use an installed Chromium executable.
"""

import argparse
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_remote import MOCK, Recorder
from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import Browser, Page, expect, sync_playwright

from contextdock import api_provider, conversations, reminders
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease

TODO = "周末去图书馆还书"
REMINDER = "出发前带上借书证"
MEMORY = "我喜欢周六上午去图书馆"
PRIVATE = "我家门口有一棵银杏树"
QUESTION = "帮我规划一次还书行程"
ANSWER = "先去图书馆还书，再沿河散步。"
FOLLOW_UP = "如果下雨怎么办？"
FOLLOW_ANSWER = "改去图书馆一楼的阅读区。"


def fits(page: Page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def device(browser: Browser, sender: Recorder, width: int, errors: list, zone="Asia/Shanghai"):
    context = browser.new_context(
        is_mobile=True,
        has_touch=True,
        locale="zh-CN",
        timezone_id=zone,
        ignore_https_errors=True,
        viewport={"width": width, "height": 780},
    )
    context.set_default_timeout(10000)
    context.add_init_script("(" + MOCK.replace("PUBLIC_KEY", sender.public_key) + ")()")
    context.on("page", lambda page: page.on("pageerror", lambda e: errors.append(str(e))))
    return context


def pair(page: Page, url: str, code: str):
    page.goto(url)
    assert page.evaluate(
        "document.querySelector('link[rel=stylesheet]').sheet?.cssRules.length > 0"
    )
    expect(page.locator("#pair-code")).to_be_visible()
    fits(page)
    page.locator("#pair-code").fill(code)
    page.locator("#pair-submit").tap()
    expect(page.locator("#composer")).to_be_visible()
    assert page.evaluate("document.cookie === '' && window.isSecureContext")
    fits(page)


def enable_alerts(page: Page, sender: Recorder):
    page.locator("#settings").tap()
    expect(page.locator("#device-label")).to_contain_text("D-")
    assert page.evaluate("Notification.name === 'Permission' && PushManager.name === 'LocalPush'")
    assert page.evaluate("Notification.permission") == "default"
    toggle = page.locator("#alerts")
    expect(toggle).to_be_enabled()
    toggle.tap()
    expect(toggle).to_have_attribute("aria-pressed", "true", timeout=12000)
    assert page.evaluate("navigator.serviceWorker.ready.then(r => !!r.active)")
    with page.expect_response("**/api/push/test") as response:
        page.locator("#alert-test").tap()
    assert response.value.ok
    assert not sender.messages.get(timeout=10).get("task_id")
    page.locator("#settings-close").tap()
    expect(page.locator("#preferences")).to_be_hidden()


def preview(page: Page, text: str):
    page.locator("#composer").fill(text)
    page.locator("#send").tap()
    expect(page.locator("#review")).to_be_visible()
    expect(page.locator("#confirm")).to_be_enabled()
    fits(page)


def confirm(page: Page):
    page.locator("#confirm").tap()
    expect(page.locator("#review")).to_be_hidden()


def organize(page: Page, other: Page, desktop: Store, sender: Recorder):
    prompt = "试试「明天下午 3 点提醒我取快递」"
    preview(page, prompt)
    expect(page.locator("#draft-text")).to_have_value("取快递")
    assert page.locator("#draft-due").input_value().endswith("T15:00")
    page.locator("#cancel").tap()
    preview(page, "添加待办 " + TODO)
    expect(page.locator("#draft-text")).to_have_value(TODO)
    assert not reminders.list_items(desktop)
    confirm(page)
    expect(page.locator("#todos-list")).to_be_visible()
    # Manual to-do entry also reviews a reminder before saving. The draft
    # stays on the paired device until the user explicitly requests a preview.
    page.locator("#add-todo").tap()
    previews = []
    page.on(
        "request", lambda r: previews.append(r.url) if r.url.endswith("/personal/parse") else None
    )
    page.locator("#draft-text").fill(prompt)
    expect(page.locator("#confirm")).to_have_text("识别提醒时间")
    assert not previews
    page.locator("#confirm").tap()
    expect(page.locator("#draft-text")).to_have_value("取快递")
    expect(page.locator("#confirm")).to_have_text("保存")
    expect(page.locator("#due-hint")).to_contain_text("Asia/Shanghai")
    assert len(previews) == 1 and len(reminders.list_items(desktop)) == 1
    page.locator("#draft-text").fill(REMINDER)
    tomorrow = page.evaluate("""
        () => {
          const d = new Date();
          d.setDate(d.getDate()+1);
          d.setHours(15,0,0,0);
          return d.toISOString();
        }
    """)
    assert page.locator("#draft-due").input_value().endswith("T15:00")
    confirm(page)
    expect(page.locator("#todos-list")).to_contain_text(REMINDER)
    expect(page.locator("#todos-list")).to_contain_text("15:00")
    page.locator("#add-todo").tap()
    page.locator("#draft-text").fill("每天早上提醒我喝水")
    page.locator("#confirm").tap()
    expect(page.locator("#confirm")).to_have_text("仅保存文字")
    expect(page.locator("#draft-due")).to_have_value("")
    page.locator("#cancel").tap()
    items = {item["title"]: item for item in reminders.list_items(desktop)}
    assert items[TODO]["due_at"] is None
    due = datetime.fromisoformat(items[REMINDER]["due_at"])
    assert due == datetime.fromisoformat(tomorrow)
    # Advance only the temporary reminder clock, leaving the phone session alone.
    with patch.object(reminders, "_now", return_value=due + timedelta(seconds=1)):
        message = sender.messages.get(timeout=12)
    assert message["todo_id"] == items[REMINDER]["id"]
    assert REMINDER not in json.dumps(message, ensure_ascii=False)

    for text in (PRIVATE, MEMORY):
        page.locator("#nav-today").tap()
        preview(page, "记住" + text)
        expect(page.locator("#draft-text")).to_have_value(text)
        confirm(page)
        expect(page.locator("#memory-list")).to_be_visible()
        expect(page.locator("#memory-list")).to_contain_text(text)
    other.locator("#nav-todos").tap()
    expect(other.locator("#todos-list")).to_contain_text(TODO, timeout=12000)
    expect(other.locator("#todos-list")).to_contain_text(REMINDER, timeout=12000)
    # The same instant falls at 02:00 or 03:00 in New York.
    ny = other.evaluate("iso => String(new Date(iso).getHours()).padStart(2,'0')+':00'", tomorrow)
    assert ny in ("02:00", "03:00")
    expect(other.locator("#todo-" + str(items[REMINDER]["id"]))).to_contain_text(ny)
    other.locator("#todos-list").get_by_role("checkbox", name=TODO).tap()
    page.locator("#nav-todos").tap()
    expect(page.locator("#todos-list").get_by_role("checkbox", name=TODO)).to_be_checked(
        timeout=12000
    )
    other.locator("#nav-memory").tap()
    expect(other.locator("#memory-list")).to_contain_text(MEMORY, timeout=12000)
    assert not desktop.read()["notes"]
    return message["todo_id"]


def reply(page: Page, desktop: Store, lease: str, sender: Recorder, text: str):
    title = page.locator("#preview-title").text_content()
    reviewed = page.locator("#preview-body").text_content()
    assert desktop.claim_dispatch(token=lease) is None
    confirm(page)
    job = desktop.claim_dispatch(token=lease)
    assert job and job["task"]["title"] == title and job["note"]["body"] == reviewed
    assert PRIVATE not in json.dumps(job, ensure_ascii=False)
    task_id = job["task"]["id"]
    desktop.change_task(task_id, "finish", text)
    payload = sender.messages.get(timeout=12)
    assert payload["task_id"] == task_id and text not in json.dumps(payload, ensure_ascii=False)
    expect(page.locator("#turns")).to_contain_text(text, timeout=12000)
    return task_id


def converse(page: Page, other: Page, desktop: Store, lease: str, sender: Recorder):
    page.locator("#nav-today").tap()
    expect(page.locator("#worker")).to_have_value("codex")
    preview(page, QUESTION)
    expect(page.locator("#preview-body")).to_contain_text(QUESTION)
    expect(page.locator("#preview-body")).not_to_contain_text(MEMORY)
    expect(page.locator("#preview-body")).not_to_contain_text(PRIVATE)
    page.locator("#cancel").tap()
    assert desktop.claim_dispatch(token=lease) is None
    assert not desktop.read()["notes"]

    page.locator("#include-memory").tap()
    expect(page.locator("#choices input[type=checkbox]")).to_have_count(2)
    page.locator("#choices label").filter(has_text=MEMORY).tap()
    preview(page, QUESTION)
    expect(page.locator("#preview-body")).to_contain_text(MEMORY)
    expect(page.locator("#preview-body")).not_to_contain_text(REMINDER)
    expect(page.locator("#preview-body")).not_to_contain_text(PRIVATE)
    reply(page, desktop, lease, sender, ANSWER)
    preview(page, FOLLOW_UP)
    expect(page.locator("#preview-body")).not_to_contain_text(MEMORY)
    for text in (QUESTION, ANSWER, FOLLOW_UP):
        expect(page.locator("#preview-body")).to_contain_text(text)
    task_id = reply(page, desktop, lease, sender, FOLLOW_ANSWER)
    other.locator("#nav-chat").tap()
    expect(other.locator("#turns")).to_contain_text(FOLLOW_ANSWER, timeout=12000)
    assert len(desktop.list_tasks(status="done")["tasks"]) == 2
    return task_id


def notification_links(page: Page, url: str, todo: int, task: int) -> Page:
    # Reopen the URLs used by notificationclick when the app has been closed.
    context = page.context
    scope = page.locator("html").get_attribute("data-service-scope")
    page.close()
    with context.new_page() as reminder:
        reminder.goto(f"{url}#todo={todo}&scope={scope}")
        row = reminder.locator(f"#todo-{todo}")
        expect(row).to_be_visible()
        expect(row).to_contain_text(REMINDER)
    result = context.new_page()
    result.goto(f"{url}#task={task}&scope={scope}")
    expect(result.locator("#turns")).to_be_visible()
    expect(result.locator("#turns")).to_contain_text(FOLLOW_ANSWER)
    return result


def board_round_trip(page: Page, url: str):
    page.locator("#settings").tap()
    page.locator("#board-link").tap()
    page.wait_for_url(url + "board")
    expect(page.locator("#notes")).to_contain_text(FOLLOW_ANSWER)
    expect(page.locator("#notes")).to_contain_text(MEMORY)
    expect(page.locator("#notes")).not_to_contain_text(PRIVATE)
    expect(page.locator("#notes")).not_to_contain_text(REMINDER)
    page.locator("#personal-link").tap()
    page.wait_for_url(url)
    expect(page.locator("#composer")).to_be_visible()
    page.locator("#settings").tap()
    expect(page.locator("#alerts")).to_have_attribute("aria-pressed", "true")


def verify(browser: Browser, url: str, codes, desktop: Store, sender: Recorder):
    errors = []
    with (
        _lease(desktop, "codex") as (_, lease),
        device(browser, sender, 390, errors) as first,
        device(browser, sender, 320, errors, "America/New_York") as second,
    ):
        primary = first.new_page()
        pair(primary, url, codes[0])
        alternate = second.new_page()
        pair(alternate, url, codes[1])
        # March 14, 2027 skips from 01:59 to 03:00 in New York. Check the
        # date's own offset and ensure invalid civil times cannot silently shift.
        assert alternate.evaluate(
            """() => {
              const due=reminderDue({local_due:"2027-03-14T15:00",due_at:"2027-03-14T20:00:00Z"});
              if(due!=="2027-03-14T19:00:00.000Z")return false;
              try{localDue("2027-03-14T02:30");}catch{return true;}
              return false;
            }"""
        )
        # Operators can use a provider started by the computer, but may never
        # view or submit API credentials. Local setup routes are never probed.
        controls = []
        alternate.on(
            "request", lambda r: controls.append(r.url) if "/api/engines/" in r.url else None
        )
        provider = Store(desktop.root, "writer", home=desktop.path.parent)
        model = api_provider.Connection("chat", "https://example.org/v1", "desk", "temporary")
        with _lease(provider, "api", model=model):
            alternate.evaluate("refresh()")
            alternate.locator('[data-agent="writer"]').tap()
            preview(alternate, QUESTION)
            expect(alternate.locator("#review-title")).to_contain_text("example.org · desk")
            alternate.locator("#cancel").tap()
            alternate.locator("#composer").fill("")
            alternate.locator("#connect-agent").tap()
            alternate.locator('#connect-engines [data-engine="api"]').tap()
            expect(alternate.locator("#connect-command")).to_contain_text("provider set")
            expect(alternate.locator("#connect-key, #connect-start")).to_have_count(0)
            alternate.locator("#connect-guide-close").tap()
            assert not controls
        alternate.evaluate("refresh()")
        enable_alerts(primary, sender)
        todo = organize(primary, alternate, desktop, sender)
        task = converse(primary, alternate, desktop, lease, sender)
        fits(alternate)
        primary = notification_links(primary, url, todo, task)
        board_round_trip(primary, url)
        primary.locator("#alerts").tap()
        expect(primary.locator("#alerts")).to_have_attribute("aria-pressed", "false")
        fits(primary)
        primary.locator("#disconnect").tap()
        expect(primary.locator("#pair-code")).to_be_visible()
        expect(primary.locator("body")).not_to_contain_text(PRIVATE)
        alternate.reload()
        expect(alternate.locator("#composer")).to_be_visible()
        assert not errors, errors


def verify_reader(browser: Browser, reader, desktop: Store):
    """A task-only phone can read replies and subscribe, including at 320px."""
    errors, writes = [], []
    url = reader.origin + "/"
    with (
        device(browser, reader.sender, 320, errors) as context,
        _lease(desktop, "codex") as (_, lease),
    ):
        page = context.new_page()
        page.on("request", lambda r: writes.append(r.url) if r.method == "POST" else None)
        find = page.locator
        page.goto(url)
        expect(find("#pair-help")).to_contain_text("不能修改")
        find("#pair-code").fill(reader.codes[0])
        find("#pair-submit").tap()
        expect(find("#access-mode")).to_have_text("只读")
        for name in ("compose", "nav", "graph-open", "find", "agenda", "shortcuts", "relay-open"):
            expect(find("#" + name)).to_be_hidden()
        for value in (MEMORY, PRIVATE, REMINDER):
            expect(find("body")).not_to_contain_text(value)
        fits(page)
        page.keyboard.press("Control+k")
        expect(find("dialog[open]")).to_have_count(0)
        find("#latest .thread").first.tap()
        expect(find("#turns")).to_contain_text(FOLLOW_ANSWER)
        expect(find("#turns button")).to_have_count(0)
        expect(find("#new")).to_be_hidden()
        fits(page)
        find("#activity-back").tap()
        enable_alerts(page, reader.sender)
        fields = {
            "text": "检查行程",
            "agent": "codex",
            "lang": "zh",
            "thread_id": None,
            "memory_ids": [],
        }
        preview = conversations.preview(reader.store, **fields)
        task = conversations.send(
            reader.store,
            **fields,
            digest=preview["digest"],
            request_id="test-view",
            device="desktop",
        )["task_id"]
        assert desktop.claim_dispatch(token=lease)["task"]["id"] == task
        page.evaluate("refresh()")
        find('[data-filter="working"]').tap()
        find("#latest .thread").tap()
        expect(find("#turns")).to_contain_text("检查行程")
        desktop.change_task(task, "finish", "行程已核对")
        assert reader.sender.messages.get(timeout=12)["task_id"] == task
        expect(find("#turns")).to_contain_text("行程已核对", timeout=10000)
        page.goto("about:blank")
        page.goto(url + f"#task=999999&scope={reader.scope}")
        expect(find("#toast")).to_contain_text("不在最近对话中")
        page.goto("about:blank")
        page.goto(url + f"#task={task}&scope={reader.scope}")
        expect(find("#turns")).to_contain_text("行程已核对")
        find("#settings").tap()
        expect(find("#board-link")).to_be_hidden()
        find("#preferences .language").tap()
        expect(find("#access-mode")).to_have_text("Read only")
        expect(find("#session-desc")).to_contain_text("Only recent")
        find("#disconnect").tap()
        expect(find("#pair-code")).to_be_visible()
        expect(find("body")).not_to_contain_text("行程已核对")
        assert not errors, errors
        assert all(
            path.endswith(("/pair", "/subscribe", "/test", "/disconnect")) for path in writes
        )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    with TemporaryDirectory() as work, AddressHTTPServer((HOST, 0), Proxy) as proxy:
        root = Path(work)
        desktop, phone = (Store(root, name, home=root / "journal") for name in ("codex", "phone"))
        tls, pin = certificate(root)
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        origin = f"https://{HOST}:{proxy.server_port}"
        sender = Recorder()
        with make_remote_server(
            phone, origin=origin, edit=True, devices=3, sender=sender, personal=True
        ) as server:
            proxy.backend_port = server.server_port
            with running(server), running(proxy), sync_playwright() as pw:
                options = {}
                if engine == "chromium":
                    options.update(
                        executable_path=os.getenv("CONTEXTDOCK_CHROMIUM") or None,
                        args=["--ignore-certificate-errors-spki-list=" + pin],
                    )
                with getattr(pw, engine).launch(**options) as browser:
                    verify(browser, origin + "/", list(server.codes), desktop, sender)
                    with (
                        make_remote_server(
                            phone, origin=origin, edit=False, sender=Recorder(), personal=True
                        ) as reader,
                        running(reader),
                    ):
                        proxy.backend_port = reader.server_port
                        verify_reader(browser, reader, desktop)
                    print(
                        f"Personal assistant passed on {engine} {browser.version} with simulated delivery."
                    )


if __name__ == "__main__":
    main()
