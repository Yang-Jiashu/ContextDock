"""Real loopback resource including races between review, GET and PUT."""

import base64
import hashlib
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from types import SimpleNamespace

import pytest

from contextdock import assistant, case_sync, stream
from contextdock.case_flow import _SCHEMA

BEFORE = (
    b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:weekly\r\n"
    b"SEQUENCE:1\r\nDTSTART:20260518T100000Z\r\nDTEND:20260518T103000Z\r\n"
    b"END:VEVENT\r\nEND:VCALENDAR\r\n"
)
AFTER = BEFORE.replace(b"SEQUENCE:1", b"SEQUENCE:2\r\nSTATUS:CANCELLED")


@pytest.fixture
def destination(monkeypatch, tmp_path):
    server = SimpleNamespace(
        data=BEFORE, version='"v1"', redirect=False, conflict=False, discard=False, calls=[]
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def handle_one_request_type(self, method):
            payload = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            server.calls.append((method, self.path, self.headers.get("If-Match"), payload))
            if (
                self.headers.get("Authorization")
                != "Basic " + base64.b64encode(b"demo:test").decode()
            ):
                self.send_error(401)
                return
            if server.redirect:
                self.send_response(302)
                self.send_header("Location", "/elsewhere.ics")
                self.end_headers()
                return
            if method == "GET":
                self.send_response(200)
                if server.version:
                    self.send_header("ETag", server.version)
                if getattr(server, "truncated", False):
                    self.send_header("Content-Length", str(len(server.data) + 20))
                self.end_headers()
                self.wfile.write(server.data)
                return
            if server.conflict:
                server.version = '"newer"'
            if self.headers.get("If-Match") != server.version:
                self.send_error(412)
                return
            if not server.discard:
                server.data, server.version = payload, '"v2"'
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            self.handle_one_request_type("GET")

        def do_PUT(self):
            self.handle_one_request_type("PUT")

    private = assistant.workspace(None, tmp_path)
    change = {
        "before": hashlib.sha256(BEFORE).hexdigest(),
        "after": hashlib.sha256(AFTER).hexdigest(),
    }
    with stream.transaction(private, write=True) as db:
        db.execute(_SCHEMA)
        db.execute(
            "INSERT INTO case_state VALUES(?,?,?)", ("test", "local_change", json.dumps(change))
        )
    (tmp_path / "calendar.ics").write_bytes(AFTER)
    with HTTPServer(("127.0.0.1", 0), Handler) as http:
        server.url = f"http://127.0.0.1:{http.server_port}/files/calendar.ics"
        monkeypatch.setenv("CONTEXTDOCK_CALENDAR_URL", server.url)
        monkeypatch.setenv("CONTEXTDOCK_CALENDAR_USER", "demo")
        monkeypatch.setenv("CONTEXTDOCK_CALENDAR_PASSWORD", "test")
        server.args = (private, "test", tmp_path)
        thread = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            http.shutdown()
            thread.join()


def test_exact_conditional_put_readback_and_idempotent_retry(destination):
    d = destination
    review = case_sync.sync(*d.args)
    assert review["status"] == "preview" and d.data == BEFORE and d.url not in str(review)
    result = case_sync.sync(*d.args, confirm=review["digest"])
    assert result["status"] == "synced" and d.data == AFTER
    assert [call[0] for call in d.calls] == ["GET", "GET", "PUT", "GET"]
    assert d.calls[2] == ("PUT", "/files/calendar.ics", '"v1"', AFTER)
    assert case_sync.sync(*d.args, confirm=review["digest"])["status"] == "already_synced"
    assert d.calls[4:] == [("GET", "/files/calendar.ics", None, b"")]


@pytest.mark.parametrize(
    "case", ["remote", "local", "etag", "version", "token", "url", "account", "expired", "redirect"]
)
def test_review_bound_to_snapshots_and_destination(destination, case, monkeypatch):
    d = destination
    token = case_sync.sync(*d.args)["digest"]
    if case == "remote":
        d.data = BEFORE + b"unrelated private appointments"
    elif case == "local":
        (d.args[-1] / "calendar.ics").write_bytes(AFTER + b"unrelated private appointments")
    elif case == "etag":
        d.version = 'W/"v1"'
    elif case == "version":
        d.version = '"v3"'
    elif case == "token":
        token = "invalid"
    elif case == "url":
        monkeypatch.setenv("CONTEXTDOCK_CALENDAR_URL", d.url.replace("calendar.ics", "another.ics"))
    elif case == "account":
        monkeypatch.setenv("CONTEXTDOCK_CALENDAR_USER", "someoneelse")
    elif case == "expired":
        later = case_sync.time.time() + 601
        monkeypatch.setattr(case_sync.time, "time", lambda: later)
    else:
        d.redirect = True
    with pytest.raises(ValueError):
        case_sync.sync(*d.args, confirm=token)
    assert all(c[0] == "GET" and c[1] != "/elsewhere.ics" for c in d.calls)


@pytest.mark.parametrize("race", [True, False])
def test_server_race_and_silent_drop_are_not_success(destination, race):
    d = destination
    token = case_sync.sync(*d.args)["digest"]
    d.conflict = race
    d.discard = not race
    with pytest.raises(ValueError, match="changed" if race else "read-back"):
        case_sync.sync(*d.args, confirm=token)
    assert d.data == BEFORE
    d.version = '"v1"'
    with pytest.raises(ValueError, match="Preview"):
        case_sync.sync(*d.args, confirm=token)
    assert sum(c[0] == "PUT" for c in d.calls) == 1


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://localhost/calendar.ics",
        "http://example.com/c.ics",
        "https://user:pass@example.com/calendar.ics",
        "https://example.com/dav/",
        "https://example.com/calendar.ics?key=example",
        "https://example.com/calendar.ics#fragment",
    ],
)
def test_invalid_destination_refused_before_network(monkeypatch, url):
    monkeypatch.setenv("CONTEXTDOCK_CALENDAR_URL", url)
    monkeypatch.setenv("CONTEXTDOCK_CALENDAR_USER", "demo")
    monkeypatch.setenv("CONTEXTDOCK_CALENDAR_PASSWORD", "test")
    with pytest.raises(ValueError):
        case_sync._endpoint()


def test_truncated_response_can_match_original_bytes_but_is_not_proof(destination):
    d = destination
    token = case_sync.sync(*d.args)["digest"]
    d.truncated = True
    with pytest.raises(ValueError, match="Incomplete"):
        case_sync.sync(*d.args, confirm=token)
    assert [call[0] for call in d.calls] == ["GET", "GET"]
