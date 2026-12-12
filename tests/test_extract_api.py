"""Paired editors may request previews without mutating personal or shared state."""

import base64

import pytest
from test_remote import Browser, remote

from contextdock import extract
from contextdock.store import Store

PATH = "personal/extract"
TEXT = "Private preview <script>user text</script>"
FILE = {"name": "notes.txt", "content": base64.b64encode(TEXT.encode()).decode()}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path, "phone", home=tmp_path / "state")


def test_preview_is_private_and_ephemeral(store, capsys):
    with remote(store, personal=True, edit=True) as server:
        browser = Browser(server)
        browser.api(PATH, FILE, expect=401)
        browser.pair(server.codes[0])
        browser.api(PATH, FILE, headers={"Origin": "https://other.invalid"}, expect=403)
        status, body, headers = browser.request("/api/" + PATH, FILE)
        assert status == 200 and TEXT.encode() in body
        assert "no-store" in headers["Cache-Control"]
        assert headers.get_content_type() == "application/json"
        assert browser.api(PATH, FILE) == {"kind": "text", "text": TEXT, "truncated": False}
        assert store.revision() == 0
        with store._transaction() as db:
            snapshot = "\n".join(db.iterdump())
        out, err = capsys.readouterr()
        for value in (TEXT, FILE["content"], FILE["name"]):
            assert value not in snapshot + out + err


@pytest.mark.parametrize(("personal", "edit", "code"), [(False, True, 404), (True, False, 403)])
def test_preview_requires_personal_editing(store, personal, edit, code):
    with remote(store, personal=personal, edit=edit) as server:
        browser = Browser(server).pair(server.codes[0])
        browser.api(PATH, FILE, expect=code)


def test_preview_enforces_separate_file_and_transport_limits(store):
    with remote(store, personal=True, edit=True) as server:
        browser = Browser(server).pair(server.codes[0])
        browser.api(PATH, {}, headers={"Content-Length": str(6 * 1024**2 + 1)}, expect=413)
        browser.api(PATH, {}, headers={"Content-Type": "text/plain"}, expect=415)
        browser.api(PATH, b'{"name":"a.txt","name":"b.txt"}', expect=400)
        browser.api(PATH, {**FILE, "extra": True}, expect=422)
        encoded = base64.b64encode(b"a" * (4 * 1024**2 + 1)).decode()
        browser.api(PATH, {**FILE, "content": encoded}, expect=422)
        assert browser.api(PATH, {**FILE, "content": encoded[:-4]})["truncated"]


def test_preview_fails_closed_on_worker_errors(store, monkeypatch):
    def fail(**_kwargs):
        raise OSError(TEXT)

    with remote(store, personal=True, edit=True) as server:
        browser = Browser(server).pair(server.codes[0])
        with server.capture_limit, server.capture_limit:
            browser.api(PATH, FILE, expect=429)
        with monkeypatch.context() as patch:
            patch.setattr(extract, "extract", fail)
            assert TEXT not in browser.api(PATH, FILE, expect=503)["error"]
        assert browser.api(PATH, FILE)["text"] == TEXT
