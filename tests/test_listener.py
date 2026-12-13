"""No DNS lookup is needed to start a local service or to issue a pairing link."""

import socket

import pytest

from contextdock import assistant, board, phone, remote


@pytest.mark.parametrize("kind", ["desktop", "private-https", "lan", "board"])
def test_listener_uses_bound_address_without_dns(tmp_path, monkeypatch, kind):
    store = assistant.workspace(None, tmp_path)

    def unexpected(*args):
        pytest.fail("A numeric listener must not wait for reverse DNS")

    monkeypatch.setattr(socket, "getfqdn", unexpected)
    monkeypatch.setattr(socket, "gethostbyaddr", unexpected)
    if kind == "board":
        listener = board.make_server(store, 0)
    elif kind == "lan":
        listener = phone.make_phone_server(store, "127.0.0.1", 0)
    elif kind == "private-https":
        listener = remote.make_remote_server(store, "https://desk.example.com", 0)
    else:
        listener = remote.make_remote_server(store, personal=True, local=True)
    with listener:
        assert listener.server_name == "127.0.0.1"
        assert listener.server_port > 0
        assert listener.socket.getsockname() == (listener.server_name, listener.server_port)


def test_refused_post_drain_is_bounded_and_skips_consumed_requests(monkeypatch):
    from email.message import Message
    from io import BytesIO
    from unittest.mock import Mock

    request = object.__new__(phone.PhoneRequest)
    request.command = "POST"
    request.connection = Mock()
    request.headers = Message()
    request.headers["Content-Length"] = "1000000"
    request.rfile = BytesIO(b"z" * 100000)
    request._discard_rejected_post()
    assert request.rfile.tell() == 64 * 1024
    request.rfile.seek(0)
    request._body_read = True
    request._discard_rejected_post()
    assert request.rfile.tell() == 0
    request._body_read = False
    times = iter((0, 0.05, 0.26))
    with monkeypatch.context() as clock:
        clock.setattr(phone, "time", Mock(monotonic=lambda: next(times)))
        request._discard_rejected_post()
    assert request.rfile.tell() == 8192


def test_early_rejection_sends_status_before_draining_body(tmp_path, monkeypatch):
    from threading import Event, Thread

    store = assistant.workspace(None, tmp_path)
    started, body_sent, drained = Event(), Event(), Event()
    discard = phone.PhoneRequest._discard_rejected_post

    def observe(self):
        started.set()
        if body_sent.wait(5):
            discard(self)
        drained.set()

    monkeypatch.setattr(phone.PhoneRequest, "_discard_rejected_post", observe)
    with remote.make_remote_server(store, personal=True, local=True) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            with socket.create_connection(server.server_address, timeout=3) as client:
                client.sendall(
                    (
                        f"POST /api/personal/add HTTP/1.0\r\nHost: {server.authority}\r\n"
                        f"Origin: {server.origin}\r\nContent-Length: 2\r\n"
                        "Content-Type: application/json\r\n\r\n"
                    ).encode()
                )
                assert started.wait(2)
                with client.makefile("rb") as response:
                    assert b"401" in response.readline()

                client.sendall(b"{}")
                body_sent.set()
                assert drained.wait(2)
        finally:
            server.shutdown()
            thread.join(3)
