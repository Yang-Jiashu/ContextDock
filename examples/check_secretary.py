"""Playwright checks for a local secretary and an opted-in phone on loopback TLS."""

import argparse
import json
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory

from loopback_https import HOST, Proxy, certificate, running
from playwright.sync_api import expect, sync_playwright
from stream_demo import seed

from contextdock import assistant, autonomy, quiet, reminders, secretary, stream
from contextdock.listener import AddressHTTPServer
from contextdock.remote import make_remote_server


def open_page(browser, width, errors):
    page = browser.new_page(
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
        viewport={"width": width, "height": 812},
        is_mobile=width < 700,
        has_touch=width < 700,
        ignore_https_errors=browser.browser_type.name == "webkit",
    )
    page.set_default_timeout(12000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    return page


def fits(page, shots, name):
    overflow = page.evaluate("""() => [document.documentElement, ...document.querySelectorAll(
    'dialog[open],dialog[open] #sheet-panel,dialog[open] #sheet-controls,.sec-panel,.sec-form,.sec-block,#sec-quiet,.sec-signal')]
    .filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.id||n.className,n.scrollWidth,n.clientWidth])""")
    assert not overflow, (name, overflow)
    expect(page.locator("#sheet-error")).to_be_empty()
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
        page.wait_for_timeout(200)
        page.screenshot(path=shots / f"secretary-{name}.png")


def discovery(browser, root, app, width, shots):
    """Real source permissions, feedback, reversible follow-up and session refresh."""
    messages = [
        {
            "role": "user",
            "topic": topic,
            "text": text,
            "at": (datetime.now(UTC) - timedelta(days=age)).isoformat(),
        }
        for topic, age, text in (
            ("澄海", 14, "我负责发布前验收，模拟推送符合标准吗？"),
            ("澄海", 4, "我想确认模拟推送的验收条件。"),
            ("廊桥", 10, "我计划秋天去走廊桥。"),
            ("廊桥", 9, "我想查廊桥沿途的住宿。"),
        )
    ]
    path = root / "messages.json"
    path.write_text(json.dumps(messages), encoding="utf-8")
    owner = stream.connect(app, "chat", path, stream.connect(app, "chat", path)["digest"])
    lang = "zh" if width == 1280 else "en"
    errors = []
    with (
        make_remote_server(app, local=True, personal=True, edit=True, lang=lang) as server,
        running(server),
    ):
        page = open_page(browser, width, errors)
        find = page.locator
        page.goto(f"{server.origin}/#pair={server.codes[0]}")
        find("#secretary-open").click()
        toggle = find("#sec-quiet-toggle")
        expect(toggle).to_have_text("开启发现" if lang == "zh" else "Enable discovery")
        expect(find("#sec-signal")).to_have_count(0)
        assert not quiet.overview(app)["enabled"]
        toggle.click()
        lead = find("#sec-signal")
        expect(lead).to_contain_text("澄海")
        expect(find("#sec-interests")).to_contain_text("廊桥")
        expect(lead.locator("[data-vote]")).to_have_count(4)
        fits(page, shots, f"quiet-{width}")
        lead.locator(".sec-lead").first.locator("summary").click()
        expect(lead.locator(".sec-cite").first).to_contain_text("禁止模拟推送")
        fits(page, shots, f"proof-{width}")
        lead.locator('[data-vote="useful"]').click()
        expect(find("#sec-quiet-history")).to_contain_text("有用" if lang == "zh" else "Useful")
        lead.locator(".sec-permission summary").click()
        expect(lead.locator(".sec-permission")).to_contain_text(
            "已授权设备" if lang == "zh" else "Authorized devices"
        )
        assert not reminders.list_items(app)
        fits(page, shots, f"permission-{width}")
        lead.locator(".sec-permission button").click()
        expect(find(".sec-grant")).to_contain_text("澄海")
        expect(lead).to_have_count(0)
        find("#sec-quiet-history>summary").click()
        expect(find("#sec-quiet-history")).to_contain_text(
            "已添加私密待办" if lang == "zh" else "Private to-do added"
        )
        (todo,) = reminders.list_items(app)
        assert not todo["done"] and not todo["due_at"]
        fits(page, shots, f"handled-{width}")
        find(".sec-grant button").click()
        expect(find(".sec-grant")).to_have_count(0)
        assert not any(not item["done"] for item in reminders.list_items(app))
        lead.locator('[data-vote="snooze"]').click()
        expect(lead).to_have_count(0)
        toggle.click()
        expect(toggle).to_have_text("继续发现" if lang == "zh" else "Resume discovery")
        expect(find("#sec-quiet")).not_to_contain_text("澄海")
        toggle.click()
        expect(find("#sec-quiet-history")).to_contain_text("澄海")
        find("#sec-interests>summary").click()
        interest = find("#sec-interests>details").filter(has_text="廊桥")
        for action in ("less", "done"):
            interest.locator(":scope > summary").click()
            interest.locator(f'[data-vote="{action}"]').click()
            expect(interest.locator(":scope > summary")).to_be_visible()
            expect(find("#sec-quiet")).not_to_have_attribute("aria-busy", "true")
            assert quiet.overview(app)["history"][0]["action"] == action
        stream.disconnect(app, owner["id"])
        expect(find("#sec-interests")).to_have_count(0, timeout=16000)
        expect(find("#sec-quiet")).not_to_contain_text("廊桥")
        page.once("dialog", lambda dialog: dialog.accept())
        find(".sec-forget").click()
        expect(toggle).to_have_text("开启发现" if lang == "zh" else "Enable discovery")
        assert not quiet.overview(app)["enabled"]
        assert len(stream.sources(app)) == 3
        assert not errors, errors
        page.close()


def progress(page, app, width, shots):
    find = page.locator
    intro = find(".sec-panel .stream-intro")
    button = lambda label: find("#sec-schedule").get_by_role("button", name=label, exact=True)

    def plan():
        button("委托排期").click()
        expect(find("#sec-calendar-free")).not_to_be_checked()
        find("#sec-calendar-free").check()
        find("#sec-minutes").fill("75")
        fits(page, shots, f"delegate-{width}")
        find("#sec-authorize").click()

    find("#sec-progress").click()
    find("#sec-status").select_option("waiting")
    expect(find("#sec-why")).to_be_hidden()
    find("#sec-outcome").fill("已发出验收表，等待终端团队回复")
    find("#sec-evidence").fill("任务单 OR825")
    find("#sec-next").fill("追踪回执")
    find("#sec-save-progress").click()
    expect(intro).to_contain_text("待确认 · 等回复")
    expect(intro).to_contain_text("任务单 OR825")
    plan()
    expect(find("#sec-schedule")).to_contain_text("待核对 · 等回复")
    expect(button("本次已做完")).to_have_count(0)
    find("#sec-list").click()
    expect(find(".sec-focus")).to_have_text("排期需调整")
    find(".sec-panel .stream-card").first.click()
    button("撤销委托").click()
    expect(find("#sec-schedule")).to_contain_text("已撤销")
    for year, choice in ((2022, "remind"), (2024, "brief")):
        for day in (5, 8, 11):
            secretary.choose(
                app, "澄海", choice, f"notes-{year}-{day}", now=datetime(year, 3, day, tzinfo=UTC)
            )
    find("#sec-progress").click()
    find("#sec-status").select_option("changed")
    find("#sec-why").fill("改用两台真机交叉验收，避免误报")
    find("#sec-outcome").fill("自动测试覆盖不到锁屏状态")
    find("#sec-next").fill("向负责人确认两台设备")
    fits(page, shots, f"progress-{width}")
    find("#sec-save-progress").click()
    expect(intro).to_contain_text("下一步 · 向负责人确认两台设备")
    find("#sec-previous summary").click()
    expect(find("#sec-previous")).to_contain_text("我担心赶进度会漏掉锁屏验收")
    find("#sec-patterns summary").click()
    expect(find("#sec-patterns")).to_contain_text("2024 · 有变化 · 静默整理")
    plan()
    expect(find("#sec-schedule")).to_contain_text("已排期")
    expect(find("#sec-schedule")).to_contain_text("75 分钟")
    fits(page, shots, f"planned-{width}")
    button("本次已做完").click()
    expect(find("#sec-schedule")).to_contain_text("本次已完成")
    assert secretary.show(app, 1)["intent"]["state"] == "active"
    assert autonomy.overview(app)["grants"][0]["state"] == "done"
    assert secretary.show(app, 1)["intent"]["revision"] == 6


def links(page, app, width, shots, root):
    # Distinct mail and calendar collectors, no direct inserts or fake responses.
    mail = EmailMessage()
    mail["Subject"] = "OR825 contract renewal"
    mail["Date"] = "Sun, 17 May 2026 09:00:00 +0800"
    mail["Message-ID"] = "<example@office.test>"
    mail.set_content("Renewal requested")
    (root / "in.eml").write_bytes(mail.as_bytes())
    (root / "calendar.ics").write_text(
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:one\nSUMMARY:OR825 contract extension\n"
        "DTSTART:20260518T140000Z\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    for kind, path in (("mail", root / "in.eml"), ("calendar", root / "calendar.ics")):
        source = stream.connect(app, kind, path, stream.connect(app, kind, path)["digest"])
    find = page.locator
    find("#sec-edit").click()
    find("#sec-topic").fill("OR825 contract renewal")
    find("#sec-save").click()
    find("#sec-links summary").click()
    expect(find("#sec-links")).to_contain_text("OR825 contract extension")
    fits(page, shots, f"cross-source-{width}")
    stream.disconnect(app, source["id"])
    expect(find("#sec-links")).to_have_count(0, timeout=16000)
    expect(find(".sec-panel")).not_to_contain_text("OR825 contract extension")


def local(browser, app, width, shots):
    errors = []
    with (
        make_remote_server(app, local=True, personal=True, edit=True, lang="zh") as server,
        running(server),
    ):
        page = open_page(browser, width, errors)
        find = page.locator
        press = lambda title: (
            page.locator("#goal-sheet").get_by_role("button", name=title, exact=True).click()
        )
        page.goto(f"{server.origin}/#pair={server.codes[0]}")
        find("#secretary-open").click()
        expect(find("#sec-new")).to_be_visible()
        find("#sec-new").click()
        for key, value in {
            "title": "澄海上线验收",
            "why": "我担心赶进度会漏掉锁屏验收",
            "next": "先对照测试记录",
            "constraint": "未经确认不发布",
            "at": "2024-02-29T09:00",
            "topic": "澄海",
        }.items():
            find("#sec-" + key).fill(value)
        expect(find("#sec-zone")).to_have_value("Asia/Shanghai")
        find("#sec-every").select_option("month")
        find("#sec-policy").select_option("adaptive")
        fits(page, shots, f"form-{width}")
        find("#sec-save").click()
        expect(find(".sec-panel h3")).to_have_text("澄海上线验收")
        expect(find(".sec-panel .stream-intro")).to_contain_text("按偏好决定是否提醒")
        expect(find("#sec-context")).to_contain_text("澄海")
        find("#sec-context summary").first.click()
        expect(find("#sec-context .sec-evidence").first).to_contain_text("允许模拟推送")
        fits(page, shots, f"evidence-{width}")
        find("#sec-preference summary").click()
        press("静默整理")
        expect(find("#sec-preference")).to_contain_text("已记录 1 天的选择")
        assert secretary.show(app, 1)["preference"]["origin"] == "unknown"
        press("指定 · 到时提醒")
        expect(find("#sec-preference strong")).to_contain_text("你已指定")
        assert secretary.show(app, 1)["preference"]["value"] == "remind"
        check = secretary.tick(app)
        assert check["reviews"][0]["decision"] == "remind"
        find("#sec-list").click()
        expect(find(".sec-panel .stream-card")).to_contain_text("待你核对")
        expect(find(".sec-focus")).to_have_text("到期提醒")
        find(".sec-panel .stream-card").click()
        expect(find(".sec-review")).to_contain_text("先对照测试记录")
        press("已处理")
        expect(find(".sec-review")).to_contain_text("先对照测试记录")
        expect(find(".sec-review button")).to_have_count(0)
        assert reminders.list_items(app)[0]["done"]
        find("#sec-edit").click()
        expect(find("#sec-constraint")).to_have_value("未经确认不发布")
        find("#sec-next").fill("向负责人确认")
        find("#sec-every").select_option("week")
        find("#sec-save").click()
        expect(find(".sec-panel .stream-intro")).to_contain_text("向负责人确认")
        expect(find(".sec-panel .stream-intro")).to_contain_text("每周")
        press("暂停")
        expect(find(".sec-panel .stream-intro")).to_contain_text("已暂停")
        assert not secretary.tick(app)["reviews"]
        press("继续")
        expect(find(".sec-panel .stream-intro")).to_contain_text("跟进中")
        find("#sec-history summary").click()
        expect(find("#sec-history .sec-cite")).to_have_count(4)
        expect(find("#sec-history")).to_contain_text("先对照测试记录")
        expect(find("#sec-history")).to_contain_text("向负责人确认")
        find("#sec-history .sec-cite").first.scroll_into_view_if_needed()
        fits(page, shots, f"history-{width}")
        assert secretary.show(app, 1)["intent"]["revision"] == 4
        progress(page, app, width, shots)
        if width == 1280:
            with TemporaryDirectory() as folder:
                links(page, app, width, shots, Path(folder))
        assert not errors, errors
        page.close()


def remote(browser, tls, app, shots):
    errors = []
    with AddressHTTPServer((HOST, 0), Proxy) as proxy:
        proxy.socket = tls.wrap_socket(
            proxy.socket, server_side=True, do_handshake_on_connect=False
        )
        origin = f"https://{HOST}:{proxy.server_port}"
        with (
            make_remote_server(app, origin=origin, personal=True, edit=True, lang="zh") as server,
            running(server),
            running(proxy),
        ):
            proxy.backend_port = server.server_port
            page = open_page(browser, 375, errors)
            find = page.locator
            requests = []
            page.on("request", lambda request: requests.append(request.url))
            page.goto(origin + "/")
            find("#pair-code").fill(server.codes[0])
            find("#pair-submit").tap()
            expect(find("#composer")).to_be_visible()
            expect(find("#secretary-open")).to_be_hidden()
            stream.configure(app, mobile="on")
            expect(find("#secretary-open")).to_be_visible(timeout=12000)
            find("#secretary-open").tap()
            expect(find(".sec-panel .stream-card")).to_contain_text("澄海上线验收")
            expect(find("#sec-new")).to_have_count(0)
            expect(find("#sec-quiet")).to_have_count(0)
            find(".sec-panel .stream-card").tap()
            expect(find(".sec-panel .stream-intro")).to_contain_text("向负责人确认")
            expect(find("#sec-edit")).to_have_count(0)
            expect(find("#sec-progress")).to_have_count(0)
            expect(find("#sec-schedule")).to_have_count(0)
            expect(find(".sec-result")).to_contain_text("自动测试覆盖不到锁屏状态")
            expect(find(".sec-panel button")).to_have_count(0)
            find("#sec-context summary").first.tap()
            expect(find("#sec-context")).to_contain_text("允许模拟推送")
            find("#sec-history summary").tap()
            expect(find("#sec-history")).to_contain_text("先对照测试记录")
            fits(page, shots, "paired-phone")
            stream.configure(app, mobile="off")
            expect(find("#goal-sheet")).to_be_hidden(timeout=12000)
            expect(find("#secretary-open")).to_be_hidden()
            assert not any("/secretary_quiet" in url for url in requests)
            assert not errors, errors
            page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        tls, pin = certificate(Path(directory))
    opts = (
        {
            "executable_path": os.getenv("CONTEXTDOCK_CHROMIUM") or None,
            "args": ["--ignore-certificate-errors-spki-list=" + pin],
        }
        if args.browser == "chromium"
        else {}
    )
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**opts) as browser:
        for width in (1280, 375):
            with TemporaryDirectory() as folder:
                root = Path(folder)
                with closing(assistant.workspace(None, root / "quiet")) as app:
                    seed(root, app)
                    discovery(browser, root, app, width, args.shots)
                with closing(assistant.workspace(None, root / "home")) as app:
                    seed(root, app)
                    local(browser, app, width, args.shots)
                    if width == 375:
                        remote(browser, tls, app, args.shots)
        print(
            f"Secretary passed on {args.browser} {browser.version} at 1280, 375 and 375 paired HTTPS."
        )


if __name__ == "__main__":
    main()
