"""Exercise pairing with synthetic links, mocked socket routes and captured output."""

from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import MagicMock

import pytest
import segno

from contextdock import pairing

URL = "http://192.168.12.111:54321/#pair=" + "a" * 43


@pytest.fixture
def network(monkeypatch):
    net = MagicMock()
    monkeypatch.setattr(pairing, "socket", net)
    return net


@pytest.mark.parametrize("host", ["10.1.0.1", "172.16.1.1", "172.31.0.10", "192.168.20.21"])
def test_explicit_private_address(network, host):
    assert pairing.choose_host(host) == host
    assert not network.mock_calls


@pytest.mark.parametrize(
    "host",
    [
        "",
        "0.0.0.0",
        "127.0.0.1",
        "localhost",
        "::",
        "::ffff:192.168.1.1",
        "100.64.1.1",
        "169.254.1.2",
        "172.15.1.1",
        "172.32.0.1",
        "192.0.2.1",
        "192.168.1.07",
        "192.168.1.1:8080",
        "8.8.8.8",
        "255.255.255.255",
    ],
)
def test_invalid_host_never_uses_another_interface(network, host):
    with pytest.raises(ValueError, match="--host"):
        pairing.choose_host(host)
    assert not network.mock_calls


def test_route_selection_sends_no_data(network):
    probe = network.socket.return_value.__enter__.return_value
    probe.getsockname.return_value = ("10.0.1.2", 1123)
    assert pairing.choose_host(None) == "10.0.1.2"
    probe.connect.assert_called_once_with(("192.0.2.1", 9))
    probe.send.assert_not_called()
    probe.sendto.assert_not_called()
    network.getaddrinfo.assert_not_called()


def test_hostname_fallback_and_no_interface(network):
    probe = network.socket.return_value.__enter__.return_value
    probe.connect.side_effect = OSError("no default route")
    network.getaddrinfo.return_value = [
        (2, 2, 17, "", ("127.0.1.1", 0)),
        (2, 2, 17, "", ("203.0.113.1", 0)),
        (2, 2, 17, "", ("192.168.1.2", 0)),
    ]
    assert pairing.choose_host(None) == "192.168.1.2"
    probe.connect.side_effect = None
    probe.getsockname.return_value = ("169.254.1.1", 1111)
    network.getaddrinfo.side_effect = OSError("no address")
    with pytest.raises(ValueError, match="--host"):
        pairing.choose_host(None)


class Terminal(StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True

    def capture(self, *args, **kwargs):
        with redirect_stdout(self):
            pairing.print_pairing(*args, **kwargs)
        return self.getvalue()


@pytest.fixture
def terminal(monkeypatch):
    out = Terminal()
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setenv("LINES", "36")
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    return out


def test_qr_restores_light_modules_and_quiet_zone(terminal):
    output = terminal.capture(URL, edit=True, minutes=30, lang="zh")
    assert "可读写" in output and "30 分钟" in output and "5 分钟" in output
    assert "明文" in output and "Ctrl+C" in output
    assert output.splitlines().count(URL) == 1
    # Reconstruct each pair of rows as seen on screen, then compare every
    # module including the required four-module white border on each side.
    pixels = {"█": (0, 0), "▀": (0, 1), "▄": (1, 0), " ": (1, 1)}
    rows = []
    for line in output.splitlines():
        if line.startswith("\x1b[97;40m"):
            assert line.endswith("\x1b[0m")
            symbols = line.removeprefix("\x1b[97;40m").removesuffix("\x1b[0m")
            rows.extend(zip(*(pixels[char] for char in symbols)))
    expected = list(segno.make_qr(URL, error="m").matrix_iter())
    assert rows[: len(expected)] == expected


@pytest.mark.parametrize("setting", ["narrow", "dumb", "no_color", "ascii", "redirected"])
def test_plain_link_on_incompatible_streams(terminal, monkeypatch, setting):
    if setting == "narrow":
        monkeypatch.setenv("COLUMNS", "40")
    elif setting == "dumb":
        monkeypatch.setenv("TERM", "dumb")
    elif setting == "no_color":
        monkeypatch.setenv("NO_COLOR", "1")
    elif setting == "ascii":
        terminal.encoding = "ascii"
    else:
        terminal.isatty = lambda: False
    text = terminal.capture(URL, edit=False, minutes=15, lang="en")
    assert "read-only" in text and "15 minutes" in text
    assert "unencrypted" in text and "5 minutes" in text
    assert text.splitlines()[-1] == URL
    assert "QR" not in text and "\x1b" not in text


def test_https_output_marks_edit_access(terminal):
    secure = URL.replace("http://", "https://")
    text = terminal.capture(secure, edit=True, minutes=45, lang="en")
    assert "read and write" in text and "unencrypted" not in text
    assert secure in text.splitlines()
