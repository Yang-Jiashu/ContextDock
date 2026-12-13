"""The optional update check must not fetch assets or follow release-provided URLs."""

import asyncio

import httpx
import pytest

from contextdock import updates

_URL = "https://github.com/Yang-Jiashu/ContextDock/releases/tag/"


def release(tag="v1.4.1"):
    return {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "html_url": _URL + tag,
        "assets": [{"browser_download_url": "https://example.invalid/bin"}],
    }


@pytest.fixture
def github(monkeypatch):
    client = httpx.AsyncClient
    requests = []

    def install(reply):
        async def handler(request):
            requests.append(request)
            assert request.method == "GET" and not request.content
            assert (
                request.url
                == "https://api.github.com/repos/Yang-Jiashu/ContextDock/releases/latest"
            )
            assert request.headers["accept-encoding"] == "identity"
            assert "authorization" not in request.headers
            if isinstance(reply, Exception):
                raise reply
            if callable(reply):
                return await reply()
            return reply

        def make_client(**kwargs):
            assert kwargs["trust_env"] is True and kwargs["verify"] is True
            assert kwargs["follow_redirects"] is False
            return client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(updates.httpx, "AsyncClient", make_client)

    monkeypatch.setenv("GITHUB_TOKEN", "private")
    monkeypatch.setattr(updates, "__version__", "1.4.1")
    yield install
    assert len(requests) == 1


@pytest.mark.parametrize(
    "version, available", [("1.4.1", False), ("1.3.99", False), ("1.10.0", True), ("2.0.0", True)]
)
def test_check_stable_release(github, version, available):
    github(httpx.Response(200, json=release("v" + version)))
    assert updates.check() == {
        "installed": "1.4.1",
        "latest": version,
        "update_available": available,
        "url": _URL + "v" + version,
    }


@pytest.mark.parametrize(
    "data",
    [
        [],
        {"tag_name": "v1.4.1"},
        {**release(), "draft": True},
        {**release(), "prerelease": True},
        {**release(), "draft": 0},
        {**release(), "prerelease": "false"},
        {**release(), "tag_name": 123},
        {**release(), "html_url": "https://example.invalid/private"},
        release("1.4.2"),
        release("v1.4.2-rc1"),
        release("v2.0.01"),
        release("v2.0.１"),
        release("v2.0.1/../../private"),
    ],
)
def test_refuse_untrusted_release(github, data):
    github(httpx.Response(200, json=data))
    with pytest.raises(ValueError, match="GitHub") as error:
        updates.check()
    assert "private" not in str(error.value)


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(302, headers={"Location": "https://example.invalid/private"}),
        httpx.Response(403, text="private"),
        httpx.Response(200, text="private"),
        httpx.Response(200, json=release(), headers={"content-encoding": "unknown"}),
        httpx.Response(
            200, content=b" " * updates._LIMIT + httpx.Response(200, json=release()).content
        ),
        httpx.ConnectError("private"),
    ],
)
def test_failures_do_not_echo_responses_or_network_details(github, reply):
    github(reply)
    with pytest.raises(ValueError, match="GitHub") as error:
        updates.check()
    assert "private" not in str(error.value)


def test_total_deadline(github, monkeypatch):
    async def slow():
        await asyncio.sleep(2)
        pytest.fail("Request ran past the deadline")

    monkeypatch.setattr(updates, "_DEADLINE", 0.01)
    github(slow)
    with pytest.raises(ValueError, match="GitHub"):
        updates.check()


def test_invalid_proxy_configuration_is_redacted(monkeypatch):
    def invalid(**kwargs):
        raise ValueError("Unknown proxy scheme for URL unsupported://private:pass@example.invalid")

    monkeypatch.setattr(updates.httpx, "AsyncClient", invalid)
    with pytest.raises(ValueError, match="GitHub") as error:
        updates.check()
    assert "private" not in str(error.value)


def test_cli_only_contacts_github_on_request(github, tmp_path, capsys):
    from contextdock import cli

    github(httpx.Response(200, json=release()))
    assert cli.main(["--home", str(tmp_path), "check-update"]) == 0
    assert '"latest": "1.4.1"' in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
