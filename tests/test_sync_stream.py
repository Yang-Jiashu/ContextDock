"""Exercise the optional desktop-only collectors without live accounts or network access."""

import importlib.util
import json
import os
import secrets
import ssl
from contextlib import closing
from email.message import EmailMessage
from pathlib import Path

import httpx
import pytest

from contextdock import assistant, stream
from contextdock.stream_sources import scan

EXAMPLE = Path(__file__).resolve().parents[1] / "src" / "contextdock" / "collector.py"
GITHUB = ["github", "--repo", "org/sample"]
ICAL = ["ical", "--host", "calendar.example.org", "--feed-env", "CD_TEST_FEED"]
MAIL = [
    "imap",
    "--host",
    "imap.example.org",
    "--account",
    "reader@example.org",
    "--password-env",
    "CD_TEST_PASS",
]


@pytest.fixture
def read(monkeypatch):
    spec = importlib.util.spec_from_file_location("sync_stream", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected network request")

    monkeypatch.setattr(module, "_Mailbox", unexpected)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", unexpected)
    return module


@pytest.fixture
def source(read, monkeypatch):
    fixture = {
        "headers": {},
        "status": 200,
        "calls": [],
        "body": json.dumps(
            [
                {
                    "number": 75,
                    "id": 1,
                    "state": "open",
                    "title": "Check lock screen",
                    "body": "Review the acceptance run",
                    "updated_at": "2026-11-06T01:30:00Z",
                }
            ]
        ).encode(),
    }

    def get(self, request):
        assert request.method == "GET" and request.url.scheme == "https"
        fixture["calls"].append(request)
        return httpx.Response(
            fixture["status"],
            request=request,
            headers=fixture["headers"],
            stream=httpx.ByteStream(fixture["body"]),
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", get)
    return fixture


def run(read, cmd, path):
    return read.main([*cmd, "--out", str(path)])


def test_github_explicit_token_and_refresh_boundaries(read, source, tmp_path, monkeypatch, capsys):
    token = secrets.token_hex(32)
    monkeypatch.setenv("GITHUB_TOKEN", token)
    path = tmp_path / "checks.jsonl"
    assert run(read, GITHUB, path) == 0
    first = path.stat().st_mtime_ns
    call = source["calls"][0]
    assert "Authorization" not in call.headers
    assert call.url.host == "api.github.com" and call.url.path == "/repos/org/sample/issues"
    assert call.url.params["per_page"] == "25"
    assert scan("github", path)[0]["text"].startswith("open ·")
    with pytest.raises(ValueError):
        scan("calendar", path)
    if os.name != "nt":
        assert path.stat().st_mode & 0o077 == 0
    auth = [*GITHUB, "--token-env", "GITHUB_TOKEN"]
    assert run(read, auth, path) == 0
    assert source["calls"][-1].headers["Authorization"] == "Bearer " + token
    assert path.stat().st_mtime_ns == first
    source["body"] = source["body"].replace(b'"open"', b'"closed"')
    assert run(read, auth, path) == 0
    assert scan("github", path)[0]["text"].startswith("closed ·")
    assert token not in path.read_text(encoding="utf-8")
    assert token not in str(capsys.readouterr())
    source["body"] = b"[]"
    assert run(read, auth, path) == 0
    assert scan("github", path) == []


def test_actions_cannot_reuse_an_issues_snapshot(read, source, tmp_path):
    path = tmp_path / "issues.jsonl"
    assert run(read, GITHUB, path) == 0
    before = path.read_bytes()
    options = ["github-actions", "--repo", "org/sample", "--limit", "3", "--public-proxy"]
    args = read.parser().parse_args([*options, "--out", str(path)])
    assert args.host == "github-actions" and args.public_proxy and args.limit == 3
    assert run(read, options, path) == 1
    assert path.read_bytes() == before and len(source["calls"]) == 1


def test_collected_calendar_connect_updates_and_withdraws(
    read, source, tmp_path, monkeypatch, capsys
):
    secret = secrets.token_urlsafe(18)
    monkeypatch.setenv("CD_TEST_FEED", f"https://calendar.example.org/private/{secret}.ics")
    path = tmp_path / "events.jsonl"
    source["body"] = (
        b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:test\nDTSTART:20261209T070000Z\nSUMMARY:Team meeting\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    assert run(read, ICAL, path) == 0
    assert secret not in path.read_text(encoding="utf-8") and secret not in str(capsys.readouterr())
    with closing(assistant.workspace(None, tmp_path / "state")) as store:
        preview = stream.connect(store, "calendar", path)
        assert preview["sample"][0]["title"] == "Team meeting"
        stream.connect(store, "calendar", path, confirm=preview["digest"])
        source["body"] = source["body"].replace(b"Team meeting", b"Review")
        assert run(read, ICAL, path) == 0
        assert stream.sync(store)[0]["changed"] == 1
        source["body"] = b"BEGIN:VCALENDAR\nEND:VCALENDAR\n"
        assert run(read, ICAL, path) == 0
        assert stream.sync(store)[0]["removed"] == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://calendar.example.org",
        "https://other.example.org",
        "https://account:sensitive@calendar.example.org/",
        "https://calendar.example.org:1234/",
        "https://calendar.example.org@other.example.org/",
    ],
)
def test_feed_host_scheme_and_credentials_read_from_env_only(
    read, tmp_path, monkeypatch, capsys, url
):
    monkeypatch.setenv("CD_TEST_FEED", url)
    assert run(read, ICAL, tmp_path / "feed.jsonl") == 1
    assert url not in str(capsys.readouterr())


@pytest.mark.parametrize(
    "failure",
    [
        "redirect",
        "partial",
        "compressed",
        "over-limit",
        "malformed",
        "credential",
        "duplicate",
        "link-to-other-file",
    ],
)
def test_failed_collection_keeps_previous_snapshot(read, tmp_path, source, failure, capsys):
    path = tmp_path / "unchanged.jsonl"
    assert run(read, GITHUB, path) == 0
    original = path.read_bytes()
    if failure == "redirect":
        source.update(status=307, headers={"Location": "https://other.example.org/private"})
    elif failure == "partial":
        source["status"] = 206
    elif failure == "compressed":
        source["headers"] = {"Content-Encoding": "gzip"}
    elif failure == "over-limit":
        source["body"] = b"a" * (2 * 1024 * 1024 + 1)
    elif failure == "malformed":
        source["body"] = b"broken"
    elif failure == "credential":
        source["body"] = source["body"].replace(b"Check lock screen", b"password=private")
    elif failure == "duplicate":
        source["body"] = json.dumps(json.loads(source["body"]) * 2).encode()
    else:
        (tmp_path / "other").hardlink_to(path)
    assert run(read, GITHUB, path) == 1
    assert len(source["calls"]) <= 2
    assert path.read_bytes() == original and not list(tmp_path.glob(".stream-*"))
    assert "private" not in str(capsys.readouterr().out)


def test_reject_foreign_files_modified_snapshots_and_truncated_cache(read, tmp_path, source):
    path = tmp_path / "existing.jsonl"
    path.write_bytes(b"my records")
    assert run(read, GITHUB, path) == 1 and not source["calls"]
    assert path.read_bytes() == b"my records"
    path.unlink()
    assert run(read, GITHUB, path) == 0
    assert run(read, ["github", "--repo", "other/repository"], path) == 1
    path.write_bytes(path.read_bytes().splitlines()[0] + b"\n")
    assert run(read, GITHUB, path) == 1
    with pytest.raises(ValueError):
        scan("github", path)


@pytest.mark.skipif(os.name == "nt", reason="Symlinks require privileges on Windows")
def test_refuse_symlink_output_before_login(tmp_path, read):
    path = tmp_path / "unsafe.jsonl"
    path.symlink_to(tmp_path / "missing")
    assert run(read, GITHUB, path) == 1
    assert not (tmp_path / "missing").exists()


def test_environment_and_argument_errors_never_echo_credentials(
    read, tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("CD_TEST_PASS", raising=False)
    assert run(read, MAIL, tmp_path / "unconfigured.jsonl") == 1
    secret = secrets.token_urlsafe(24)
    with pytest.raises(SystemExit):
        run(read, [*GITHUB, "--token", secret], tmp_path / "bad.jsonl")
    assert secret not in str(capsys.readouterr())


def test_imap_tls_readonly_uid_peek_and_no_body_logs(read, tmp_path, monkeypatch, capsys):
    message = EmailMessage()
    message["Subject"] = "Private subject"
    message["Message-ID"] = "<one@example.org>"
    message.set_content("Test mobile delivery.")
    raw = message.as_bytes()
    secret = secrets.token_urlsafe(18)
    monkeypatch.setenv("CD_TEST_PASS", secret)
    path = tmp_path / "mail.jsonl"

    class Account:
        failure = False

        def __init__(self, host, port, ssl_context, timeout):
            assert host == "imap.example.org" and port == 993
            assert ssl_context.check_hostname and ssl_context.verify_mode == ssl.CERT_REQUIRED
            assert 0 < timeout <= 30

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def login(self, name, password):
            assert name == "reader@example.org" and password == secret
            if self.failure:
                raise RuntimeError(secret)
            return "OK", []

        def select(self, folder, readonly):
            assert readonly and folder == '"INBOX"'
            return "OK", [b"52"]

        def fetch(self, ids, metadata):
            assert ids == "52:52" and metadata == "(UID RFC822.SIZE INTERNALDATE)"
            return "OK", [
                f'52 (UID 101 RFC822.SIZE {len(raw)} INTERNALDATE " 6-Nov-2026 09:30:00 +0800")'.encode()
            ]

        def uid(self, op, ident, what):
            assert op == "fetch" and ident == b"101" and what == "(UID BODY.PEEK[])"
            return "OK", [(b"52 (UID 101 BODY[]", raw), b")"]

    monkeypatch.setattr(read, "_Mailbox", Account)
    args = [*MAIL, "--limit", "1"]
    assert run(read, args, path) == 0
    original = path.read_bytes()
    row = scan("mail", path)[0]
    assert row["text"] == "Test mobile delivery." and row["at"] == "2026-11-06T01:30:00Z"
    assert not any(
        t.encode() in original for t in (secret, "reader@example.org", "one@example.org")
    )
    Account.failure = True
    assert run(read, args, path) == 1
    assert path.read_bytes() == original
    output = str(capsys.readouterr())
    assert not any(t in output for t in (secret, "Private subject", "reader@example.org"))


def test_anonymous_proxy_requires_explicit_opt_in_and_rejects_tokens(
    read, source, tmp_path, monkeypatch
):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
    monkeypatch.setenv("DEMO_READ_TOKEN", "fixture")
    assert run(read, [*GITHUB, "--public-proxy"], tmp_path / "anonymous.jsonl") == 0
    assert "Authorization" not in source["calls"][0].headers
    assert (
        run(
            read,
            [*GITHUB, "--public-proxy", "--token-env", "DEMO_READ_TOKEN"],
            tmp_path / "private.jsonl",
        )
        != 0
    )
    assert len(source["calls"]) == 1
