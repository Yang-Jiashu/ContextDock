"""Exercise the personal context map over loopback using synthetic, temporary data.

Run with Playwright, for example "uv run --with playwright python examples/check_graph.py".
Pass --shots docs/showcase to capture English and Chinese desktop and mobile views.
No model processes, API keys or existing conversations are used.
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


def seed(app, workers, lang):
    """Populate real goal, turn, memory and dispatch records, including use of a saved memory."""

    def local(cn, en):
        return cn if lang == "zh" else en

    title = local("去湖边拍日出", "Sunrise at the lake")
    steps = [
        local("列出相机包里的必需品", "Pack the camera bag"),
        local("看天气，确认骑行路线", "Check the cycling route"),
        local("设好明早的出发提醒", "Set a morning reminder"),
    ]
    goal = goals.create(
        app, title=title, steps=[{"title": t, "due_at": None} for t in steps], request_id="sunrise"
    )
    step = {"goal_id": goal["id"], "item_id": goal["items"][0]}

    def reply(who, text, answer, thread=None, memory=None):
        opts = {
            "text": text,
            "agent": who,
            "lang": lang,
            "thread_id": thread,
            "step": step,
            "memory_ids": [memory] if memory else [],
        }
        preview = conversations.preview(app, **opts)
        turn = conversations.send(
            app, **opts, digest=preview["digest"], request_id=who, device="fixture"
        )
        worker, token = workers[who]
        claimed = worker.claim_dispatch(token=token)
        assert claimed and claimed["task"]["id"] == turn["task_id"]
        worker.change_task(turn["task_id"], "finish", answer)
        return turn

    first = reply(
        "codex",
        local("骑车去拍日出，带什么？", "What should I pack for the ride?"),
        local(
            "带一机一镜、备用电池和轻便三脚架，把重物贴背放。",
            "Pack one camera, one lens, a spare battery and a travel tripod.",
        ),
    )
    preference = local("骑行拍照时只带一机一镜。", "One camera and one lens on bike rides.")
    memory = personal.remember(
        app, body=preference, request_id="gear", source_task_id=first["task_id"]
    )
    answer = local(
        "再带张备用存储卡。湖边清晨容易结露，记得带镜头布。",
        "Add a spare memory card and a lens cloth for the morning dew.",
    )
    last = reply(
        "claude",
        local("轻装出发，还缺什么？", "Anything else for a light kit?"),
        answer,
        thread=first["thread_id"],
        memory=memory["id"],
    )
    reminders.set_done(app, item_id=goal["items"][0], done=True)
    assert goals.list_goals(app)[0]["done"] == 1
    assert personal.memories(app)[0]["source_task_id"] == first["task_id"]
    assert last["thread_id"] == first["thread_id"]
    runs = conversations.step_runs(app, **step)["runs"]
    assert [(r["agent"], r["status"]) for r in runs] == [("claude", "done"), ("codex", "done")]
    return title, steps, preference, answer


def node(page, key):
    return page.locator(f'#map-viewport [data-node="{key}"]')


def check_width(page):
    assert page.evaluate("""() => {
        const panel = document.querySelector("#context-map")
        const graph = document.querySelector("#map-canvas")
        return document.documentElement.scrollWidth <= innerWidth &&
            panel.scrollWidth <= panel.clientWidth + 1 &&
            panel.getBoundingClientRect().right <= innerWidth + 1 &&
            graph.clientWidth === graph.parentElement.clientWidth &&
            graph.clientHeight === graph.parentElement.clientHeight &&
            getComputedStyle(graph).stroke === 'none'
    }""")


def wait_for_scale(page, expected):
    page.wait_for_function(
        """expected => Math.abs(document.querySelector('#map-canvas>g').getCTM().a - expected)
            < .00001""",
        arg=expected,
    )


def check_pinch(page):
    """Playwright's single-touch API cannot produce a pinch, so use Chromium's input events."""
    if page.context.browser.browser_type.name != "chromium":
        return
    box = page.locator("#map-viewport").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    session = page.context.new_cdp_session(page)

    def touch(action, radius=0):
        points = [
            {"x": x + sign * radius, "y": y, "id": i}
            for i, sign in enumerate((-1, 1), start=1)
            if radius
        ]
        session.send("Input.dispatchTouchEvent", {"type": action, "touchPoints": points})

    try:
        touch("touchStart", 60)
        for radius in range(65, 91, 5):
            touch("touchMove", radius)
        touch("touchEnd")
    finally:
        session.detach()
    wait_for_scale(page, 1.5)
    expect(node(page, "turn:2")).to_have_attribute("aria-pressed", "true")
    page.locator("#map-fit").tap()
    wait_for_scale(page, 1)


def check_camera(page):
    """Exercise keyboard, physical dragging and the reduced motion path."""
    find = page.locator
    turn = node(page, "turn:2")
    goal = node(page, "goal:1")
    center = "n => {const m=n.getScreenCTM();return [m.e,m.f]}"
    x, y = goal.evaluate(center)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 30, y - 12, steps=4)
    page.mouse.up()
    expect(turn).to_have_attribute("aria-pressed", "true")
    assert abs(goal.evaluate(center)[0] - x - 30) < 1
    find("#map-fit").click()
    page.wait_for_function(
        """x => Math.abs(document.querySelector('[data-node="goal:1"]').getScreenCTM().e-x)<.01""",
        arg=x,
    )
    turn.press("=")
    wait_for_scale(page, 1.24)
    turn.press("0")
    wait_for_scale(page, 1)
    # A continuous wheel gesture must make progress before it finishes.
    # Pin the zoom to the pointer, independent of display refresh rate.
    assert page.evaluate("""async () => {
        const box=document.querySelector('#map-viewport');
        const group=document.querySelector('#map-canvas>g');
        const rect=box.getBoundingClientRect();
        for(let i=0;i<6;i++){
            box.dispatchEvent(new WheelEvent("wheel", {
                deltaY:-8,clientX:rect.left+100,clientY:rect.top+100
            }));
            await new Promise(requestAnimationFrame);
        }
        const m=group.getCTM();
        return m.a>1&&Math.abs(m.e+m.a*100-100)<1&&Math.abs(m.f+m.a*100-100)<1;
    }""")
    find("#map-fit").click()
    wait_for_scale(page, 1)
    # Recenter an identical, freshly fetched neighborhood. Preserve node
    # identity and visibly put the selected record in the middle.
    handle = turn.element_handle()
    find("#map-center").click()
    expect(find("#map-body")).not_to_have_attribute("aria-busy", "true")
    page.wait_for_function(
        """n => {
          const m=n.getCTM(),box=document.querySelector('#map-viewport');
          return Math.hypot(m.e-box.clientWidth/2,m.f-box.clientHeight/2)<.01
        }""",
        arg=handle,
    )
    assert handle.evaluate("n => n.isConnected")
    handle.dispose()
    page.emulate_media(reduced_motion="reduce")
    page.wait_for_function("matchMedia('(prefers-reduced-motion: reduce)').matches")
    assert page.evaluate("""() => {
        document.querySelector('#map-fit').click();
        document.querySelector('#map-zoom-in').click();
        const m=document.querySelector('#map-canvas>g').getCTM();
        return Math.abs(m.a-1.24)<.00001;
    }""")
    find("#map-fit").click()
    page.emulate_media(reduced_motion="no-preference")
    page.wait_for_function("!matchMedia('(prefers-reduced-motion: reduce)').matches")


def inspect(page, lang, mobile, data, shots):
    title, _, preference, answer = data
    find = page.locator
    draft = find("#composer")
    original = "行程草稿" if lang == "zh" else "Ride notes"
    draft.fill(original)
    find("#graph-open").click()
    expect(find("#context-map")).to_be_visible()
    expect(find("#map-detail")).to_contain_text(title)
    for key in ("goal:1", "todo:1", "todo:2", "todo:3", "thread:1", "turn:1", "turn:2", "memory:1"):
        expect(node(page, key)).to_be_visible()
    node(page, "turn:2").click()
    page.mouse.move(0, 0)
    expect(find("#map-detail")).to_contain_text(answer)
    check_width(page)
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        page.evaluate("document.fonts.ready")
        name = f"graph-{lang}{'-mobile' if mobile else ''}.png"
        page.screenshot(path=shots / name, animations="disabled", caret="hide")

    turn = node(page, "turn:2")
    expect(turn).to_have_attribute("aria-pressed", "true")

    initial = turn.evaluate("n => n.getCTM().a")
    find("#map-zoom-in").click()
    wait_for_scale(page, initial * 1.24)
    find("#map-zoom-out").click()
    wait_for_scale(page, initial)
    find("#map-fit").click()
    wait_for_scale(page, initial)
    if mobile:
        check_pinch(page)
    else:
        check_camera(page)
    find("#map-path").click()
    goal = node(page, "goal:1")
    if mobile:
        goal.tap()
    else:
        goal.click()
    trail = find("#map-trail")
    expect(trail.locator("div")).to_have_count(2)
    expect(trail).to_contain_text("待办 #1" if lang == "zh" else "To-do #1")
    expect(find("#map-review")).to_be_disabled()
    trail.locator("button").click()
    chips = find("#map-picks button")
    expect(chips).to_have_count(3)
    for _ in range(3):
        chips.first.click()
    find("#map-path").click()
    node(page, "memory:1").press("Enter")
    expect(find("#map-detail")).to_contain_text(preference)
    find("#map-pick").click()
    find("#map-pick").click()
    expect(find("#map-review")).to_be_disabled()
    find("#map-pick").click()
    find("#map-review").click()
    preview = find("#map-preview")
    expect(preview).to_be_visible()
    text = preview.input_value()
    assert preference in text and answer not in text
    expect(draft).to_have_value(original)
    check_width(page)
    find("#map-append").click()
    expect(find("#context-map")).to_be_hidden()
    expect(draft).to_have_value(original + "\n\n" + text)


def search(page, query):
    page.locator("#map-query").fill(query)
    page.locator("#map-search").click()


def check_shortcuts(page, lang, data):
    viewport = page.viewport_size
    page.set_viewport_size({"width": 320, "height": 568})
    title, _, preference, _ = data
    find = page.locator
    original = find("#composer").input_value()
    find("#nav-goals").click()
    find("#goal-1 .map-jump").click()
    expect(find("#map-detail")).to_contain_text(title)
    check_width(page)
    expect(find("#map-viewport [data-node]")).to_have_count(4)

    def choose(label):
        find("#map-list").click()
        rows = find("#map-results button")
        expect(rows).to_have_count(8)
        rows.filter(has_text=label).click()

    # This path and the suggestions together would select seven distinct records.
    choose("对话 #1" if lang == "zh" else "Chat #1")
    find("#map-path").click()
    choose("目标 #1" if lang == "zh" else "Goal #1")
    expect(find("#map-trail div")).to_have_count(3)
    expect(node(page, "thread:1")).to_be_visible()
    expect(find("#map-trail button")).to_be_enabled()
    find("#map-suggest").click()
    expect(find("#map-picks button")).to_have_count(5)
    expect(find("#map-trail button:enabled")).to_be_hidden()
    page.keyboard.press("Escape")
    expect(find("#context-map")).to_be_hidden()
    find("#nav-memory").click()
    find("#memory-list .map-jump").click()
    expect(find("#map-detail")).to_contain_text(preference)
    find("#map-pick").click()
    find("#map-review").click()
    preview = find("#map-preview")
    expect(preview).to_be_visible()
    preview.fill("")
    expect(find("#map-append")).to_be_disabled()
    preview.fill(preference)
    find("#map-append").click()
    expect(find("#nav-today")).to_have_attribute("aria-current", "page")
    expect(find("#composer")).to_have_value(original + "\n\n" + preference)
    page.set_viewport_size(viewport)


def check_sources(page, app, lang, data, original, batches):
    title, steps, _, answer = data
    find = page.locator
    draft = find("#composer")
    find("#graph-open").click()
    expect(find("#map-detail")).to_contain_text("Other goal")
    expect(node(page, "goal:1")).to_have_count(0)
    search(page, title)
    node(page, "turn:2").click()
    find("#map-center").click()
    expect(find("#map-detail")).to_contain_text(answer)
    find("#map-reset").click()
    expect(node(page, "goal:2")).to_be_visible()
    find("#map-path").click()
    find("#map-list").click()
    find("#map-results button").filter(has_text=title).click()
    expect(find("#map-trail p")).to_contain_text("未找到路径" if lang == "zh" else "No path")
    find("#map-path").click()
    expect(node(page, "goal:1")).to_be_visible()
    find("#map-suggest").click()
    expect(draft).to_have_value(original)
    find("#map-review").click()
    preview = find("#map-preview")
    expect(preview).to_be_visible()
    text = preview.input_value()
    assert title in text and answer in text and "Other" not in text
    ids = batches[-1]
    assert len(set(ids)) == len(ids) == 5
    assert "goal:2" not in ids and "todo:4" not in ids
    target = next(i for i in (2, 3) if f"todo:{i}" in ids)
    assert steps[target - 1] in text
    reminders.set_done(app, item_id=target, done=True)
    find("#map-append").click()
    expect(find("#map-error")).to_contain_text("已变更" if lang == "zh" else "changed")
    assert batches[-2:] == [ids, ids]
    expect(draft).to_have_value(original)
    find("#map-close").click()
    expect(draft).to_have_value(original)
    draft.fill("x" * 2000)
    find("#graph-open").click()
    node(page, "goal:2").click()
    find("#map-pick").click()
    find("#map-review").click()
    expect(find("#map-preview")).to_be_visible()
    expect(find("#map-append")).to_be_disabled()
    expect(find("#map-error")).to_contain_text("空间不足" if lang == "zh" else "Not enough space")
    find("#map-close").click()
    expect(draft).to_have_value("x" * 2000)
    draft.fill(original)


def check_lock(page, server, data, expire):
    # Hold a valid response until *after* teardown, then allow its handlers to finish.
    title, _, preference, answer = data
    find = page.locator
    find("#graph-open").click()
    expect(node(page, "goal:2")).to_be_visible()
    search(page, title)
    node(page, "turn:2").click()
    find("#map-pick").click()
    find("#map-review").click()
    expect(find("#map-preview")).to_be_visible()
    assert answer in find("#map-preview").input_value()
    page.evaluate("""() => {
        const original = Response.prototype.json
        Response.prototype.json = async function () {
            const data = await original.call(this)
            if (this.ok && this.url.endsWith("/api/personal/graph_sources")) {
                Response.prototype.json = original
                await new Promise(resolve => {
                    window.resumeReview = resolve
                    document.documentElement.dataset.reviewHeld = "yes"
                })
            }
            return data
        }
    }""")
    find("#map-append").click()
    expect(find("html")).to_have_attribute("data-review-held", "yes")
    if expire:
        with server.lock:
            server.deadline = 0
        page.evaluate("refresh()")
    else:
        page.evaluate("disconnect()")
    expect(find("#pair-code")).to_be_visible()
    page.evaluate("""async () => {
        window.resumeReview()
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    }""")
    expect(find("#context-map")).to_be_hidden()
    expect(find("#map-viewport [data-node]")).to_have_count(0)
    for selector in ("#composer", "#map-query", "#map-preview"):
        expect(find(selector)).to_have_value("")
    for secret in (title, preference, answer):
        expect(find("#context-map")).not_to_contain_text(secret)


def check(browser, server, app, lang, data, shots):
    errors, writes, batches = [], [], []

    def observe(request):
        if request.method != "POST":
            return
        if request.url.endswith("/api/personal/graph_sources"):
            batches.append(request.post_data_json["ids"])
        # On loopback, editing a draft may trigger a local read-only memory lookup.
        elif not request.url.endswith(
            ("/api/personal/graph", "/api/personal/memory_suggest", "/api/disconnect")
        ):
            writes.append(request.url)

    pages = []
    for mobile in (False, True):
        page = browser.new_page(
            viewport={"width": 390, "height": 844} if mobile else {"width": 1400, "height": 920},
            is_mobile=mobile,
            has_touch=mobile,
            device_scale_factor=2 if mobile else 1,
            locale="zh-CN" if lang == "zh" else "en-US",
        )
        page.set_default_timeout(6000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(server.origin + "/#pair=" + server.codes[0])
        expect(page.locator("#composer")).to_be_visible()
        page.on("request", observe)
        inspect(page, lang, mobile, data, shots)
        pages.append(page)
    assert batches == [["memory:1"]] * 4
    desktop, phone = pages
    check_shortcuts(phone, lang, data)
    original = desktop.locator("#composer").input_value()
    goals.create(
        app, title="Other goal", steps=[{"title": "Other item", "due_at": None}], request_id="other"
    )
    check_sources(desktop, app, lang, data, original, batches)
    check_lock(phone, server, data, expire=False)
    check_lock(desktop, server, data, expire=True)
    for page in pages:
        page.close()
    assert not errors, errors
    assert not writes, writes


def check_language(browser, lang, shots):
    with TemporaryDirectory() as work:
        app = assistant.workspace(None, Path(work))
        codex, claude = (
            Store(app.root, name, home=app.path.parent, isolated=True)
            for name in ("codex", "claude")
        )
        with (
            _lease(codex, "codex") as (_, a),
            _lease(claude, "claude") as (_, b),
        ):
            data = seed(app, {"codex": (codex, a), "claude": (claude, b)}, lang)
            with (
                make_remote_server(
                    app, local=True, edit=True, personal=True, devices=2, lang=lang
                ) as server,
                running(server),
            ):
                check(browser, server, app, lang, data, shots)


def check_memory_links(browser, lang):
    """Edit a typed link in a fresh journal and check the direction in a preview."""
    mobile = lang == "zh"
    with TemporaryDirectory() as work:
        app = assistant.workspace(None, Path(work))
        samples = ["Bicycle", "Skating 「安全」 " + "甲" * 440, *(f"item {i}" for i in range(7))]
        for i, body in enumerate(samples):
            personal.remember(app, body=body, request_id=str(i))
        with (
            make_remote_server(app, local=True, personal=True, edit=True, lang=lang) as server,
            running(server),
            browser.new_page(
                viewport={"width": 375 if mobile else 1280, "height": 812},
                has_touch=mobile,
                is_mobile=mobile,
                locale="zh-CN" if mobile else "en-US",
            ) as page,
        ):
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(server.origin + "/#pair=" + server.codes[0])
            find = page.locator
            find("#graph-open").click()
            expect(find("#map-detail")).to_be_visible()
            search(page, "Bicycle")
            expect(find("#map-detail")).to_contain_text("Bicycle")
            edit = find(".map-memory-edit")
            edit.locator("summary").click()
            edit.locator("select").first.select_option("supports")
            edit.locator("input").fill("skating")
            edit.locator("select").last.select_option("2")
            expect(edit.locator("p")).to_contain_text("「安全」")
            check_width(page)
            assert find("#map-inspector").evaluate("e => e.scrollWidth <= e.clientWidth+1")
            edit.locator("button").click()
            expect(node(page, "memory:2")).to_be_visible()
            expect(find("#map-links .map-linked")).to_contain_text("→")
            find("#map-links .map-link").click()
            expect(find("#map-detail")).to_contain_text("Skating")
            expect(find("#map-links .map-linked")).to_contain_text("←")
            find("#map-suggest").click()
            find("#map-review").click()
            expect(find("#map-preview")).to_be_visible()
            assert "→" in find("#map-preview").input_value()
            find("#map-back").click()
            find("#map-links .map-linked .round").click()
            expect(find("#map-links .map-linked")).to_have_count(0)
            expect(find("#map-error")).to_be_empty()
            assert not errors, errors


def check_live_case(browser):
    """An idle mobile graph sees new links while it remains open."""
    from types import SimpleNamespace

    from first_song import append, at, setup

    from contextdock import case_flow

    with TemporaryDirectory() as work:
        root = Path(work)
        setup(root, {"mode": "loopback", "host": "127.0.0.1"})
        args = SimpleNamespace(
            home=root / "home",
            directory=root,
            project=root / "project",
            operation="check",
            at=at("05-11 14:00"),
        )
        app = assistant.workspace(None, args.home)
        with (
            make_remote_server(app, local=True, personal=True, edit=True, lang="zh") as server,
            running(server),
            browser.new_page(
                viewport={"width": 375, "height": 812},
                has_touch=True,
                is_mobile=True,
                locale="zh-CN",
            ) as page,
        ):
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(server.origin + "/#pair=" + server.codes[0])
            find = page.locator
            find("#graph-open").click()
            expect(find("#map-empty")).to_be_visible()
            append(root, "05-09 14:00", "Friend", topic="music", kind="invite", text="今晚来吗？")
            append(root, "05-09 14:05", "lin", topic="music", kind="decline", text="下次一定。")
            assert not case_flow.step(args)["alerts"]
            expect(node(page, "case:2")).to_be_visible(timeout=22000)
            expect(find("#map-detail")).to_contain_text("首次观察")
            expect(find("#map-links")).to_contain_text("自动关联")
            find("#map-links .map-link").first.click()
            expect(find("#map-detail")).to_contain_text("收到邀请")
            find("#map-suggest").click()
            find("#map-review").click()
            expect(find("#map-preview")).to_be_visible()
            preview = find("#map-preview").input_value()
            assert "婉拒邀请" in preview and "Friend" not in preview
            check_width(page)
            assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    opts = {}
    if args.browser == "chromium":
        opts["executable_path"] = os.getenv("CONTEXTDOCK_CHROMIUM") or None
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**opts) as browser:
        for lang in ("zh", "en"):
            check_language(browser, lang, args.shots)
            check_memory_links(browser, lang)
        check_live_case(browser)
        print("Passed context map checks on", args.browser, browser.version)


if __name__ == "__main__":
    main()
