"""The preflight inspects only this computer's status and returns no node inventory."""

import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_tailnet import HOST, STATUS, route

from contextdock import phone_setup, tailnet
from contextdock.cli import main


@pytest.fixture
def commands(monkeypatch, capsys):
    monkeypatch.setattr(tailnet, "_executable", lambda zh: "local-cli")
    launch = Mock(side_effect=AssertionError("the check must never start a route"))
    run = Mock()
    monkeypatch.setattr(tailnet.subprocess, "Popen", launch)
    monkeypatch.setattr(tailnet.subprocess, "run", run)

    def supply(*data):
        run.side_effect = [
            item
            if isinstance(item, Exception)
            else SimpleNamespace(stdout=json.dumps(item).encode())
            for item in data
        ]

    yield supply
    launch.assert_not_called()
    expected = [
        ["local-cli", "status", "--json", "--peers=false"],
        ["local-cli", "serve", "status", "--json"],
    ]
    assert [c.args[0] for c in run.call_args_list] == expected[: run.call_count]
    for c in run.call_args_list:
        assert c.kwargs["stderr"] == subprocess.DEVNULL
        assert c.kwargs["stdout"] == subprocess.PIPE
        assert c.kwargs["timeout"] <= 6
    assert capsys.readouterr() == ("", "")


def test_no_installation_offers_only_install_guide(commands, monkeypatch):
    monkeypatch.setattr(tailnet, "_executable", Mock(side_effect=ValueError("sensitive-path")))
    result = phone_setup.inspect("en")
    assert not result["ready"] and result["step"] == "install" and result["guide"] == "tailscale"
    assert result["https_port"] is None and "sensitive-path" not in str(result)


@pytest.mark.parametrize(
    "status,step,guide",
    [
        ({"BackendState": "NeedsLogin"}, "login", None),
        ({"Self": {"Online": False}}, "login", None),
        ({"CurrentTailnet": {"MagicDNSEnabled": False}}, "dns", "dns"),
        ({"Self": {"Online": True, "DNSName": "internal.example"}}, "dns", "dns"),
        ({"CertDomains": []}, "https", "dns"),
        ({"CertDomains": ["another-node.ts.net"]}, "https", "dns"),
    ],
)
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_prerequisite_is_actionable_without_disclosing_private_details(
    commands, status, step, guide, lang
):
    commands({**STATUS, **status, "AuthURL": "private-link"})
    result = phone_setup.inspect(lang)
    assert not result["ready"] and result["step"] == step and result["guide"] == guide
    assert result["https_port"] is None
    assert result["message"].isascii() == (lang == "en")
    assert HOST not in str(result) and "private-link" not in str(result)
    if step == "https":
        assert ("公开" if lang == "zh" else "public") in result["message"]


@pytest.mark.parametrize(
    "config,port",
    [
        (None, 8443),
        (route(443), 8443),
        (route(), 8444),
        ({"Foreground": {"private-id": route()}}, 8444),
        ({"AllowFunnel": {HOST + ":8443": True}}, 8444),
        ({**route(), "Foreground": {"private-id": route(8444)}}, 8843),
    ],
)
def test_cli_suggests_route_without_mutating_configuration(commands, config, port, capsys):
    commands(STATUS, config)
    assert main(["--lang", "zh", "phone-check"]) == 0
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert set(data) == {"ready", "step", "guide", "message", "https_port"}
    assert data["ready"] and data["step"] == "ready" and data["guide"] is None
    assert data["https_port"] == port and str(port) in data["message"]
    assert not err and HOST not in out and "private-id" not in out and "127.0.0.1" not in out


@pytest.mark.parametrize(
    "samples,step",
    [
        ([subprocess.TimeoutExpired("private-output", timeout=6)], "login"),
        ([STATUS, subprocess.CalledProcessError(1, "private-output")], "serve"),
        ([STATUS, {"TCP": {"8443": {}, "8444": {}, "8843": {}}}], "ports"),
        ([STATUS, {"Foreground": None}], "ports"),
    ],
)
def test_no_suggestion_for_failed_or_ambiguous_checks(commands, samples, step):
    commands(*samples)
    result = phone_setup.inspect("en")
    assert result["step"] == step and result["guide"] is None
    assert not result["ready"] and result["https_port"] is None
    assert "private-output" not in str(result)
