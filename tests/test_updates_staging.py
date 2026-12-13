"""Use miniature official-format archives. Never download or execute a binary in tests."""

import hashlib
import io
import sys
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from contextdock import updater, updates

_DATA = b"test only"
_BINARY = "contextdock-linux-x86_64"
_DIGEST = hashlib.sha256(_DATA).hexdigest()
_CDN = "https://release-assets.githubusercontent.com/github-production-release-asset/123/456"


def archive(binary, issue=None):
    checksum = f"{_DIGEST}  {binary}\n".encode()
    files = {
        binary: _DATA,
        binary + ".sha256": b"wrong" if issue == "checksum" else checksum,
        "INSTALL.md": b"Install",
        "LICENSES.txt": b"Licenses",
    }
    if issue == "traversal":
        files["../escape"] = b"bad"
    if issue == "missing":
        del files["INSTALL.md"]
    stream = io.BytesIO()
    if binary.endswith(".exe"):
        with zipfile.ZipFile(stream, "w") as z:
            for name, data in files.items():
                item = zipfile.ZipInfo(name)
                item.external_attr = (0o120777 if issue == "link" else 0o100755) << 16
                z.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
    else:
        with tarfile.open(fileobj=stream, mode="w:gz") as tar:
            for name, data in files.items():
                item = tarfile.TarInfo(name)
                item.size = len(data)
                if issue == "link":
                    item.type, item.linkname = tarfile.SYMTYPE, "../out"
                tar.addfile(item, io.BytesIO(data))
    return stream.getvalue()


@pytest.fixture
def native(monkeypatch):
    monkeypatch.setattr(updater, "platform_name", lambda: "linux-x86_64")
    monkeypatch.setattr(updates, "__version__", "1.0.0")
    payload = archive(_BINARY)
    tag = "v1.4.1"
    name = "ContextDock-1.4.1-linux-x86_64.tar.gz"
    url = f"https://github.com/Yang-Jiashu/ContextDock/releases/download/{tag}/{name}"
    asset = {
        "name": name,
        "browser_download_url": url,
        "size": len(payload),
        "state": "uploaded",
        "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
    }
    info = {
        "draft": False,
        "prerelease": False,
        "tag_name": tag,
        "html_url": f"https://github.com/Yang-Jiashu/ContextDock/releases/tag/{tag}",
        "assets": [asset],
    }
    monkeypatch.setattr(updates, "_metadata", AsyncMock(return_value=info))
    requests = []
    reply = {"location": _CDN, "payload": payload}

    async def handler(request):
        requests.append(str(request.url))
        assert request.method == "GET"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        if request.url == url:
            return httpx.Response(302, headers={"Location": reply["location"]})
        assert request.url == _CDN
        return httpx.Response(200, content=reply["payload"])

    client = httpx.AsyncClient

    def factory(**kwargs):
        assert kwargs["verify"] and not kwargs["follow_redirects"]
        return client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(updater.httpx, "AsyncClient", factory)
    return asset, reply, requests


def test_preparation_cached_and_reverified_before_launch(tmp_path, native, monkeypatch):
    asset, _, requests = native
    run = Mock()
    monkeypatch.setattr(updater.subprocess, "Popen", run)
    result = updates.stage(tmp_path)
    exe = Path(result["executable"])
    assert exe.read_bytes() == _DATA and result["sha256"] == _DIGEST
    assert updates.stage(tmp_path, "1.4.1") == result
    assert requests == [asset["browser_download_url"], _CDN]
    run.assert_not_called()
    updater.launch_verified(tmp_path, result)
    assert run.call_args.args[0] == [str(exe), "--home", str(tmp_path), "desktop"]
    exe.write_bytes(b"tampered")
    with pytest.raises(ValueError):
        updater.launch_verified(tmp_path, result)
    with pytest.raises(ValueError):
        updates.stage(tmp_path)
    assert exe.read_bytes() == b"tampered"
    assert run.call_count == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("browser_download_url", "https://evil.invalid/fake.zip"),
        ("digest", None),
        ("state", "new"),
        ("size", True),
        ("size", 0),
        ("size", updater._LIMIT + 1),
        ("name", "../bad"),
    ],
)
def test_refuse_unknown_or_incomplete_assets(tmp_path, native, field, value):
    asset, _, requests = native
    asset[field] = value
    with pytest.raises(ValueError):
        updates.stage(tmp_path)
    assert not requests


@pytest.mark.parametrize(
    "target",
    [
        "https://example.invalid/asset",
        _CDN.replace("https:", "http:"),
        _CDN.replace("https://", "https://user@"),
        _CDN.replace(".com/", ".com:9000/"),
    ],
)
def test_refuse_untrusted_redirect(tmp_path, native, target):
    _, reply, requests = native
    reply["location"] = target
    with pytest.raises(ValueError):
        updates.stage(tmp_path)
    assert len(requests) == 1


@pytest.mark.parametrize("issue", ["digest", "short", "long"])
def test_corruption_never_publishes_a_partial_archive(tmp_path, native, issue):
    _, reply, _ = native
    if issue == "short":
        reply["payload"] = reply["payload"][:-1]
    elif issue == "long":
        reply["payload"] += b"x"
    else:
        reply["payload"] = b"z" * len(reply["payload"])
    with pytest.raises(ValueError):
        updates.stage(tmp_path)
    assert not list((tmp_path / "updates").iterdir())


@pytest.mark.parametrize("binary", [_BINARY, "contextdock-windows-x86_64.exe"])
@pytest.mark.parametrize("issue", [None, "traversal", "link", "missing", "checksum"])
def test_extract_only_verified_fixed_files(tmp_path, binary, issue):
    path = tmp_path / "archive"
    path.write_bytes(archive(binary, issue))
    if not issue:
        output, digest = updater._unpack(path, tmp_path, binary)
        assert (output / binary).read_bytes() == _DATA and digest == _DIGEST
    else:
        with pytest.raises(ValueError):
            updater._unpack(path, tmp_path, binary)
    assert not (tmp_path / "escape").exists()


def test_do_not_downgrade_or_launch_a_different_release(tmp_path, native, monkeypatch):
    with pytest.raises(ValueError, match="changed"):
        updates.stage(tmp_path, "1.4.0")
    monkeypatch.setattr(updates, "__version__", "1.5.0")
    with pytest.raises(ValueError, match="No newer"):
        updates.stage(tmp_path)
    assert not native[2]


def test_unsupported_installation_fails_before_network(tmp_path, monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    check = Mock()
    monkeypatch.setattr(updates, "_latest", check)
    with pytest.raises(ValueError, match="standalone"):
        updates.stage(tmp_path)
    check.assert_not_called()


def test_missing_stale_or_linked_preference_never_opts_in(tmp_path):
    assert updater.mode(tmp_path) == "off"
    assert not list(tmp_path.iterdir())
    for mode in ("check", "prepare", "off"):
        updater.set_mode(tmp_path, mode)
        assert updater.mode(tmp_path) == mode
    marker = tmp_path / "updates" / "startup"
    marker.write_bytes(b"wrong")
    assert updater.mode(tmp_path) == "off"
    marker.unlink()
    target = tmp_path / "target"
    target.write_bytes(b"prepare")
    try:
        marker.symlink_to(target)
    except OSError:
        return
    assert updater.mode(tmp_path) == "off"


def test_stage_update_cli_is_explicit_and_returns_path_without_launch(
    native, tmp_path, monkeypatch, capsys
):
    import json

    from contextdock import cli

    launch = Mock()
    monkeypatch.setattr(updater, "launch_verified", launch)
    assert cli.main(["--home", str(tmp_path), "stage-update"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["sha256"] == _DIGEST and Path(result["executable"]).read_bytes() == _DATA
    launch.assert_not_called()
