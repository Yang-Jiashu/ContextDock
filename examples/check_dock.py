"""Exercise the real dock, interrupted previews and first-load recovery and loopback-only API onboarding.

uv run --with playwright python examples/check_dock.py [--browser webkit]
"""

import argparse
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from loopback_https import running
from playwright.sync_api import Page, expect, sync_playwright

from contextdock import assistant, personal
from contextdock.remote import make_remote_server
from contextdock.store import Store
from contextdock.worker import _lease


class Models(BaseHTTPRequestHandler):
    """A local mock. A connection test must not submit a prompt."""

    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get("x-api-key")))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"data":[{"id":"desk-model"}]}')

    def do_POST(self):
        self.server.requests.append(("unexpected POST", ""))
        self.send_error(400)

    def log_message(self, *_):
        pass


def connections(page: Page):
    f = page.locator
    events, output = [], []
    secret = "temporary-connection-value"
    page.on("request", lambda request: events.append(request.url))
    page.on("console", lambda message: output.append(message.text))
    before = f("#composer").input_value()
    f("#connect-agent").click()
    expect(f("#connect-guide")).to_be_visible()
    expect(f("#connect-engines button")).to_have_count(6)
    for engine, protocol in [
        ("codex", "responses"),
        ("claude", "messages"),
        ("deepseek", "chat"),
        ("dsh", "chat"),
    ]:
        f(f'#connect-engines [data-engine="{engine}"]').click()
        if engine in ("codex", "claude"):
            expect(f("#connect-key")).to_be_hidden()
            f("#connect-custom").check()
        expect(f("#connect-protocol")).to_have_value(protocol)
        expect(f("#connect-key")).to_have_attribute("type", "password")
        expect(f("#connect-key")).to_have_value("")
        f("#connect-key").fill(secret)
    page.keyboard.press("Escape")
    expect(f("#connect-key")).to_have_count(0)
    f("#connect-agent").click()
    f('#connect-engines [data-engine="api"]').click()
    expect(f("#connect-key")).to_have_value("")
    f("#connect-protocol").select_option("messages")
    f("#connect-name").fill("writer")
    f("#connect-model").fill("desk-model")
    f("#connect-key").fill(secret)
    with HTTPServer(("127.0.0.1", 0), Models) as service, running(service):
        service.requests = []
        host = f"127.0.0.1:{service.server_port}"
        f("#connect-url").fill(f"http://{host}/v1")
        expect(f("#connect-key")).to_have_value("")
        f("#connect-key").fill(secret)
        assert f("#connect-guide").evaluate("d => d.scrollWidth <= d.clientWidth")
        f("#connect-test").click()
        expect(f("#connect-result")).to_contain_text("Connected")
        expect(f("#worker")).to_have_value("codex")
        f("#connect-start").click()
        expect(f("#connect-guide")).to_have_count(0)
        expect(f("#worker")).to_have_value("writer")
        expect(f("#composer")).to_have_value(before)
        expect(f('[data-agent="writer"]')).to_have_attribute("aria-pressed", "true")
        f("#send").click()
        expect(f("#review-title")).to_contain_text(host + " · desk-model")
        f("#cancel").click()
        assert service.requests == [("/v1/models", secret)]
    f("#nav-chat").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    f("#connect-agent").click()
    f("#connect-running summary").click()
    expect(f("#connect-running")).to_contain_text("writer")
    page.once("dialog", lambda popup: popup.accept())
    f("#connect-running button").click()
    expect(f("#worker option[value=writer]")).to_have_count(0)
    f("#connect-guide-close").click()
    assert secret not in page.evaluate(
        "() => JSON.stringify([localStorage, sessionStorage, document.body.innerHTML])"
    )
    assert all(secret not in text for text in events + output)
    assert not any(url.endswith("/send") for url in events)


def check(page: Page, server, *, touch):
    events, errors = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(8000)
    first = True

    def intercept(route):
        nonlocal first
        if first:
            first = False
            route.fulfill(status=503, content_type="application/json", body="{}")
        else:
            route.continue_()

    page.route("**/api/personal", intercept)
    page.on("request", lambda r: events.append(r.url) if r.method == "POST" else None)
    page.goto(server.origin)
    f = page.locator
    f("#pair-code").fill(server.codes[0])
    f("#pair-submit").click()
    expect(f("#retry-load")).to_be_visible()
    expect(f("#pair-form")).to_be_hidden()
    if touch:
        f("#retry-load").tap()
    expect(f("#composer")).to_be_visible(timeout=11000)
    assert len([url for url in events if url.endswith("/pair")]) == 1
    first_tile, last_tile = '[data-agent="atlas"]', '[data-agent="codex"]'
    expect(f(last_tile)).to_have_attribute("aria-pressed", "true")
    if touch:
        f(first_tile).tap()
    else:
        f(first_tile).hover()
        expect(f("#worker")).to_have_value("codex")
        f(last_tile).hover()
        page.mouse.down()
        f(first_tile).hover()
        page.mouse.up()
    expect(f("#worker")).to_have_value("atlas")
    message = "Please check next week's schedule"
    f("#composer").fill(message)
    f("#send").click()
    expect(f("#review-title")).to_contain_text("atlas")
    expect(f("#review-info")).to_contain_text("desktop user")
    f("#cancel").click()
    f(last_tile).click()
    f("#include-memory").click()
    f("#choices input").check()
    # Hold the real server response rather than relying on a particular
    # browser's handling of interception for repeated requests.
    started, resume = Event(), Event()
    mutate = assistant.mutate

    def delayed(store, path, *args, **kwargs):
        result = mutate(store, path, *args, **kwargs)
        if path.endswith("/preview"):
            started.set()
            resume.wait(12)
        return result

    with patch.object(assistant, "mutate", delayed):
        try:
            f("#send").click()
            assert started.wait(6), "Preview did not reach the test server"
            f(first_tile).click()
            f("#choices input").uncheck()
        finally:
            resume.set()
    expect(f("#send")).to_be_enabled()
    expect(f("#review")).to_be_hidden()
    expect(f("#composer")).to_have_value(message)
    expect(f("#worker")).to_have_value("atlas")
    assert not any(url.endswith(("/send", "/schedule")) for url in events)

    page.emulate_media(reduced_motion="reduce")
    for name in ["todos", "memory", "goals", "today"]:
        f("#nav-" + name).click()
        expect(f("#nav-" + name)).to_have_attribute("aria-current", "page")
    f(last_tile).focus()
    page.keyboard.press("Enter")
    expect(f("#worker")).to_have_value("codex")
    assert page.evaluate(
        """() => {
            const tile = document.querySelector('[data-agent="codex"]').getBoundingClientRect();
            const bird = document.getElementById("perch");
            const box = bird.getBoundingClientRect();
            return Math.abs(box.left + box.width/2 - tile.left - tile.width/2) < 2
                && !bird.getAnimations({subtree:true}).length
                && document.documentElement.scrollWidth <= innerWidth;
        }"""
    )
    connections(page)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    engine = parser.parse_args().browser
    options = {}
    if engine == "chromium" and os.getenv("CONTEXTDOCK_CHROMIUM"):
        options["executable_path"] = os.environ["CONTEXTDOCK_CHROMIUM"]
    with TemporaryDirectory() as work, sync_playwright() as pw:
        app = assistant.workspace(None, Path(work))
        personal.remember(app, body="Synthetic preference", request_id="memo")
        codex, atlas = [
            Store(app.root, agent, home=app.path.parent, isolated=True)
            for agent in ("codex", "atlas")
        ]
        with (
            _lease(codex, "codex"),
            _lease(atlas, "stdio"),
            getattr(pw, engine).launch(**options) as browser,
        ):
            for touch in (True, False):
                with (
                    make_remote_server(
                        app, local=True, personal=True, edit=True, devices=1, lang="en"
                    ) as server,
                    running(server),
                    browser.new_page(
                        viewport={"width": 320 if touch else 1280, "height": 820},
                        is_mobile=touch,
                        has_touch=touch,
                        locale="en-US",
                    ) as page,
                ):
                    check(page, server, touch=touch)
        print(f"Dock and draft recovery passed on {engine}")


if __name__ == "__main__":
    main()
