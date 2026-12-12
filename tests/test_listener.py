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
