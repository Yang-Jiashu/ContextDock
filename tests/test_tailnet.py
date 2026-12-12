"""Private Serve routing tests. No Tailscale account, network or system service."""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from contextdock import tailnet

HOST = "laptop.tail44.ts.net"
TARGET = "http://127.0.0.1:46221"
STATUS = {
    "BackendState": "Running",
    "Self": {"Online": True, "DNSName": HOST + "."},
    "CurrentTailnet": {"MagicDNSEnabled": True},
    "CertDomains": [HOST],
}


def route(port=8443, target=TARGET):
    return {
        "TCP": {str(port): {"HTTPS": True}},
        "Web": {f"{HOST}:{port}": {"Handlers": {"/": {"Proxy": target}}}},
    }


@pytest.fixture
def cli(monkeypatch):
    process = Mock()
    process.poll.return_value = None
    start = Mock(return_value=process)
    read = Mock()
    monkeypatch.setattr(tailnet, "_executable", lambda zh: "fake/path")
    monkeypatch.setattr(tailnet.subprocess, "Popen", start)
    monkeypatch.setattr(tailnet.subprocess, "run", read)

    def reports(*samples):
        read.side_effect = [SimpleNamespace(stdout=json.dumps(data).encode()) for data in samples]

    return SimpleNamespace(start=start, process=process, read=read, reports=reports)


@pytest.mark.parametrize("port", [443, 8443])
def test_private_route_keeps_other_ports_and_only_stops_its_child(cli, port):
    other = route(8080, "http://127.0.0.1:8081")
    cli.reports(STATUS, other, {**other, "Foreground": {"our-session": route(port)}})
    with tailnet.private_https(46221, port) as (origin, alive):
        assert origin == "https://" + HOST + ("" if port == 443 else f":{port}")
        assert alive()
        cli.start.assert_called_once_with(
            ["fake/path", "serve", f"--https={port}", TARGET],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        cli.process.terminate.assert_not_called()
    assert [c.args[0] for c in cli.read.call_args_list] == [
        ["fake/path", "status", "--json", "--peers=false"],
        ["fake/path", "serve", "status", "--json"],
        ["fake/path", "serve", "status", "--json"],
    ]
    cli.process.terminate.assert_called_once_with()
    cli.process.wait.assert_called_once_with(timeout=3)
    cli.process.kill.assert_not_called()


def test_process_death_signals_caller(cli):
    cli.reports(STATUS, None, {"Foreground": {"session": route()}})
    with tailnet.private_https(46221) as (_, alive):
        cli.process.poll.return_value = 1
        assert not alive()
    cli.process.terminate.assert_not_called()


def test_cancellation_reaps_the_foreground_process_even_if_unresponsive(cli):
    cli.reports(STATUS, {}, {"Foreground": {"session": route()}})
    cli.process.wait.side_effect = [subprocess.TimeoutExpired("serve", 3), -9]
    with pytest.raises(KeyboardInterrupt), tailnet.private_https(46221):
        raise KeyboardInterrupt
    cli.process.terminate.assert_called_once_with()
    cli.process.kill.assert_called_once_with()
    assert cli.process.wait.call_args_list == [call(timeout=3), call()]


@pytest.mark.parametrize(
    "status",
    [
        {"BackendState": "NeedsLogin"},
        {"Self": None},
        {"Self": {"DNSName": HOST, "Online": False}},
        {"CurrentTailnet": {"MagicDNSEnabled": False}},
        {"CertDomains": None},
        {"CertDomains": ["another.tail44.ts.net"]},
        {"Self": {"Online": True, "DNSName": "someone@host.tail44.ts.net"}},
        {"Self": {"Online": True, "DNSName": "host.tail44.ts.net:9999"}},
        {"Self": {"Online": True, "DNSName": "host.outside.test"}},
    ],
)
def test_invalid_status_aborts_before_modifying_routes(cli, status):
    cli.reports({**STATUS, **status})
    with (
        pytest.raises(ValueError, match=r"Tailscale") as error,
        tailnet.private_https(46221, lang="zh"),
    ):
        pytest.fail("unexpected pairing")
    assert HOST not in str(error.value)
    cli.start.assert_not_called()


@pytest.mark.parametrize(
    "config",
    [
        {"TCP": {"8443": {"TCPForward": "another-service"}}},
        {"Web": {HOST + ":8443": {}}},
        {"AllowFunnel": {HOST + ":8443": True}},
        {"Foreground": {"session": route()}},
        {"Foreground": {"session": {"AllowFunnel": {HOST + ":8443": True}}}},
        {"Web": None},
        {"Foreground": [1]},
    ],
)
def test_preexisting_or_malformed_route_blocks_launch(cli, config):
    cli.reports(STATUS, config)
    with pytest.raises(ValueError, match="8443"), tailnet.private_https(46221):
        pytest.fail("unexpected pairing")
    cli.start.assert_not_called()


@pytest.mark.parametrize(
    "active",
    [
        route(),
        {"Foreground": {"session": route(target="http://127.0.0.1:46222")}},
        {"Foreground": {"session": route(), "other": route()}},
        {"Foreground": {"session": route()}, "AllowFunnel": {HOST + ":8443": True}},
    ],
)
def test_start_race_fails_closed(cli, active):
    cli.reports(STATUS, None, active)
    with pytest.raises(ValueError, match="8443"), tailnet.private_https(46221):
        pytest.fail("unexpected pairing")
    cli.process.terminate.assert_called_once_with()


def test_child_startup_failure_and_timeout(cli, monkeypatch):
    cli.reports(STATUS, None)
    cli.process.poll.return_value = 1
    with pytest.raises(ValueError, match="MagicDNS"), tailnet.private_https(46221):
        pytest.fail("unexpected pairing")
    cli.process.poll.return_value = None
    cli.reports(STATUS, {}, {})
    ticks = iter([10, 11, 19])
    monkeypatch.setattr(
        tailnet, "time", SimpleNamespace(monotonic=lambda: next(ticks), sleep=lambda _: None)
    )
    with pytest.raises(ValueError, match="MagicDNS"), tailnet.private_https(46221):
        pytest.fail("unexpected pairing")
    cli.process.terminate.assert_called_once_with()


def test_status_outputs_are_not_exposed(cli, capsys):
    for exc in [
        subprocess.TimeoutExpired("private-output", 1),
        subprocess.CalledProcessError(1, "private-output", output=b"private-output"),
        FileNotFoundError("private-output"),
    ]:
        cli.read.side_effect = exc
        with pytest.raises(ValueError) as error, tailnet.private_https(46221):
            pytest.fail("unexpected pairing")
        assert "private-output" not in str(error.value)
    assert capsys.readouterr() == ("", "")
    cli.start.assert_not_called()


@pytest.mark.parametrize("port", [0, -1, 65536, True, "443"])
def test_invalid_ports(cli, port):
    with pytest.raises(ValueError), tailnet.private_https(46221, port):
        pytest.fail("unexpected pairing")
    cli.read.assert_not_called()


@pytest.mark.parametrize(
    "platform, name",
    [
        ("win32", "Program Files/Tailscale/tailscale.exe"),
        ("darwin", "Applications/Tailscale.app/Contents/MacOS/Tailscale"),
        ("linux", "custom/bin/tailscale"),
    ],
)
def test_cli_search(monkeypatch, tmp_path, platform, name):
    binary = tmp_path / name
    binary.parent.mkdir(parents=True)
    binary.touch(mode=0o755)
    monkeypatch.setattr(tailnet, "sys", SimpleNamespace(platform=platform))
    monkeypatch.delenv("ProgramW6432", raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "Program Files"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "custom" / "bin"))
    # Ignore an actual host macOS installation if present.
    original = tailnet.Path.is_file
    monkeypatch.setattr(tailnet.Path, "is_file", lambda path: path == binary and original(path))
    assert tailnet._executable(False) == str(binary)


def test_foreground_child_lifetime(tmp_path, monkeypatch, capfd):
    """Use a real child process with a fake CLI. No ports are bound."""
    binary = tmp_path / "fake tailscale.py"
    active = json.dumps({"Foreground": {"test": route()}})
    binary.write_text(
        f"""import sys
import time
from pathlib import Path

marker = Path(__file__).with_name("mock-active")
args = sys.argv[1:]
if args == ["status", "--json", "--peers=false"]:
    print({json.dumps(STATUS)!r})
elif args == ["serve", "status", "--json"]:
    print({active!r} if marker.exists() else "null")
elif args == ["serve", "--https=8443", {TARGET!r}]:
    marker.touch()
    print("suppressed", flush=True)
    print("suppressed", file=sys.stderr, flush=True)
    time.sleep(20)
else:
    raise SystemExit(2)
""",
        encoding="utf-8",
    )
    # Both subprocess.run and the foreground Popen use the current interpreter.
    # This exercises native process startup and shutdown without a Unix shebang.
    popen = subprocess.Popen

    def launch(argv, *args, **kwargs):
        assert argv[0] == str(binary)
        return popen([sys.executable, "-I", *argv], *args, **kwargs)

    monkeypatch.setattr(tailnet, "_executable", lambda zh: str(binary))
    monkeypatch.setattr(tailnet.subprocess, "Popen", launch)
    with tailnet.private_https(46221) as (_, alive):
        assert alive()
    assert not alive()
    assert capfd.readouterr() == ("", "")
