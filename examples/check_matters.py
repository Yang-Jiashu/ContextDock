"""Check Secretary evidence on a real local server using disposable gallery notices."""

import argparse
import base64
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_secretary import fits, open_page
from loopback_https import running
from playwright.sync_api import expect, sync_playwright

from contextdock import assistant, collector, google_source, quiet, reminders, stream
from contextdock.remote import make_remote_server


def notice(at, text):
    return {
        "id": "m1",
        "threadId": "gallery",
        "labelIds": ["INBOX"],
        "internalDate": str(int(at.timestamp() * 1000)),
        "payload": {
            "headers": [{"name": "Subject", "value": "Gallery registration"}],
            "mimeType": "text/plain",
            "body": {"data": base64.urlsafe_b64encode(text.encode()).decode()},
        },
    }


def export(path, message):
    # Only the upstream account and its responses are simulated. Exercise the
    # actual projection, private snapshot, explicit consent and cache refresh.
    replies = [{"messages": [{"id": message["id"]}]}, message]
    with (
        patch.object(google_source, "identify", return_value="visitor@example.test"),
        patch.object(google_source, "_read", side_effect=replies),
    ):
        result = collector.main(
            [
                "gmail",
                "--client",
                "unused.json",
                "--context",
                "--out",
                str(path),
            ]
        )
        assert result == 0


def check(browser, root, app, lang, width, shots):
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    due = now + timedelta(hours=5)
    later = due + timedelta(hours=6)
    path = root / "notices.jsonl"
    content = (
        f"Please choose only one <em>print</em> by {due:%Y-%m-%d %H:%M} UTC. "
        f"You may return the frame by {later:%Y-%m-%d %H:%M} UTC."
    )
    export(path, notice(now - timedelta(hours=2), content))
    preview = stream.connect(app, "mail", path)
    source = stream.connect(app, "mail", path, preview["digest"])
    errors = []
    with (
        make_remote_server(app, local=True, personal=True, edit=True, lang=lang) as server,
        running(server),
    ):
        page = open_page(browser, width, errors)
        zh = lang == "zh"
        page.goto(f"{server.origin}/#pair={server.codes[0]}")
        page.locator("#secretary-open").click()
        expect(page.locator("#sec-signal")).to_have_count(0)
        page.locator("#sec-quiet-toggle").click()
        card = page.locator("#sec-signal")
        expect(card).to_contain_text("Gallery registration")
        expect(card.locator(".sec-kind")).to_contain_text("截止时间" if zh else "Deadline")
        expect(card.locator(".sec-role")).to_contain_text("决策人" if zh else "Decision maker")
        expect(card.locator(".sec-zone")).to_contain_text("UTC")
        local = page.evaluate(
            """([iso,lang])=>new Date(iso).toLocaleString(lang,{dateStyle:"medium",timeStyle:"short"})""",
            [due.isoformat(), "zh-CN" if zh else "en"],
        )
        expect(card.locator(".sec-due time")).to_have_text(local)
        expect(card.locator(".sec-note")).to_contain_text("<em>print</em>")
        expect(card.locator(".sec-condition")).to_contain_text("choose only one")
        expect(card.locator(".sec-excerpt em")).to_have_count(0)
        expect(card.locator("[data-vote]")).to_have_count(4)
        expect(card.locator(".sec-permission")).to_have_count(1)
        fits(page, shots, f"matters-{lang}-{width}")
        card.locator(".sec-options summary").click()
        expect(card.locator(".sec-options summary")).to_contain_text(
            "待核实" if zh else "Unconfirmed"
        )
        expect(card.locator(".sec-options time")).to_have_text([due.isoformat(), later.isoformat()])
        expect(card.locator(".sec-options li").last).to_contain_text("return the frame")
        expect(card.locator(".sec-options em")).to_have_count(0)
        card.locator(".sec-proof summary").click()
        expect(card.locator(".sec-proof")).to_contain_text(
            "启发式评分" if zh else "Heuristic score"
        )
        expect(card.locator(".sec-observed time")).to_be_visible()
        expect(card.locator(".sec-timeline li").last).to_contain_text(
            "原文已注明" if zh else "Time identified"
        )
        expect(card.locator(".sec-timeline time").first).to_be_visible()
        assert not reminders.list_items(app)
        fits(page, shots, f"matters-evidence-{lang}-{width}")
        # A revision must replace the old time and withdraw the old condition.
        export(path, notice(now, f"Please register by {later:%Y-%m-%d %H:%M} UTC."))
        stream.sync(app)
        quiet.tick(app, lang=lang)
        expect(card.locator(".sec-due time")).to_have_attribute(
            "datetime", later.isoformat(), timeout=16000
        )
        expect(card.locator(".sec-options")).to_have_count(0)
        expect(card.locator(".sec-condition")).to_have_count(0)
        card.locator('[data-vote="done"]').click()
        expect(card).to_have_count(0)
        page.locator("#sec-interests>summary").click()
        page.locator("#sec-interests>details>summary").first.click()
        expect(page.locator("#sec-interests .sec-signal")).to_be_visible()
        expect(page.locator("#sec-interests .sec-permission")).to_have_count(0)
        stream.disconnect(app, source["id"])
        expect(page.locator("#sec-quiet")).not_to_contain_text(
            "Gallery registration", timeout=16000
        )
        assert not errors, errors
        page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    args = parser.parse_args()
    opts = (
        {"executable_path": os.environ.get("CONTEXTDOCK_CHROMIUM")}
        if args.browser == "chromium"
        else {}
    )
    with sync_playwright() as pw, getattr(pw, args.browser).launch(**opts) as browser:
        for lang, width in (("en", 1280), ("zh", 375)):
            with TemporaryDirectory() as folder:
                root = Path(folder)
                with closing(assistant.workspace(None, root / "home")) as app:
                    check(browser, root, app, lang, width, args.shots)
        print(f"Secretary matters passed on {args.browser} {browser.version} at 1280 and 375.")


if __name__ == "__main__":
    main()
