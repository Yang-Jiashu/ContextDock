"""Optional read-only collectors. Run explicitly on the trusted desktop.

One foreground command fetches one source into one private JSONL snapshot.
No model endpoint, browser or pairing session can launch this script.
"""

import argparse
import hashlib
import imaplib
import json
import os
import re
import ssl
import stat
import sys
import time
from contextlib import ExitStack
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx

from contextdock import stream_sources as sources

_TIMEOUT = 15
_DEADLINE = 120
_GITHUB = "api.github.com"


class _Failure(Exception):
    """Public explanation without provider errors, URLs, locations or credentials."""


class _ResponseTooLarge(_Failure):
    """A provider may support retrying with a smaller projection."""


def _check(ok, reason):
    if not ok:
        raise _Failure(reason)


def _env(name):
    _check(
        re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name), "Supply an environment variable name."
    )
    value = os.environ.get(name, "")
    _check(
        value and value.isascii() and value.isprintable() and len(value) <= 8192,
        "Expected a nonempty ASCII credential or feed URL in the selected environment variable.",
    )
    return value


def _host(host):
    _check(
        len(host) <= 253
        and all(
            re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
            for label in host.split(".")
        ),
        "Use a DNS hostname without a scheme or port.",
    )
    return host.lower()


def _tls():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _get(url, headers, deadline, *, public_proxy=False):
    # A single request. The proxy option is limited to anonymous GitHub reads.
    request = httpx.Request(
        "GET",
        url,
        headers={
            "Accept-Encoding": "identity",
            "User-Agent": "ContextDock-source-export",
            **headers,
        },
        extensions={"timeout": httpx.Timeout(_TIMEOUT).as_dict()},
    )
    data = bytearray()
    proxy = None
    if public_proxy:
        _check(
            url.startswith("https://api.github.com/") and "Authorization" not in headers,
            "Proxy requires an anonymous GitHub request.",
        )
        proxy = _env("HTTPS_PROXY")
    with httpx.HTTPTransport(trust_env=False, verify=_tls(), proxy=proxy) as transport:
        response = transport.handle_request(request)
        try:
            _check(
                response.status_code == 200,
                "HTTPS source rejected the request. Redirects are disabled.",
            )
            _check(
                response.headers.get("Content-Encoding", "identity") == "identity",
                "Compressed responses are unsupported.",
            )
            for part in response.iter_raw():
                _check(time.monotonic() < deadline, "Response too slow. Narrow the source.")
                if len(data) + len(part) > sources._FILE:
                    raise _ResponseTooLarge("Response too large. Narrow the source.")
                data.extend(part)
        finally:
            response.close()
    return data.decode("utf-8-sig")


def _ical(args, deadline):
    url = httpx.URL(_env(args.feed_env))
    _check(
        url.scheme == "https"
        and url.host == _host(args.host)
        and not url.userinfo
        and url.port in (None, 443)
        and not url.fragment,
        "Supply a private HTTPS feed on the exact host over port 443.",
    )
    return sources._calendar(_get(url, {"Accept": "text/calendar"}, deadline))


def _github(args, deadline):
    _check(
        re.fullmatch(r"[A-Za-z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,100}", args.repo)
        and args.repo.split("/")[1] not in (".", ".."),
        "Choose an owner/repository on github.com.",
    )
    url = f"https://{_GITHUB}/repos/{args.repo}/issues?state=all&sort=updated&direction=desc&per_page={args.limit}"
    headers = {"Accept": "application/vnd.github+json"}
    if args.token_env:
        headers["Authorization"] = "Bearer " + _env(args.token_env)
    return sources._events(
        "github", _get(url, headers, deadline, public_proxy=args.public_proxy), ".json"
    )


class _Mailbox(imaplib.IMAP4_SSL):
    # Bound bytes before imaplib reads any server-provided literal.
    remaining = sources._TOTAL

    def read(self, size):
        _check(
            0 <= size <= sources._FILE and size <= self.remaining,
            "Reduce the IMAP selection or size of each message.",
        )
        self.remaining -= size
        return super().read(size)


def _ok(reply):
    status, data = reply
    _check(status == "OK", "IMAP request failed. Check the account and folder.")
    return data


def _imap(args, deadline):
    _check(
        re.fullmatch(r"[A-Za-z0-9_.@+-]{1,254}", args.account), "Use a simple IMAP account name."
    )
    _check(re.fullmatch(r"[A-Za-z0-9_. /-]{1,128}", args.folder), "Use a simple ASCII folder name.")
    password = _env(args.password_env)
    with _Mailbox(_host(args.host), 993, ssl_context=_tls(), timeout=_TIMEOUT) as mailbox:
        mailbox.debug = 0
        _ok(mailbox.login(args.account, password))
        count = int(_ok(mailbox.select('"' + args.folder + '"', readonly=True))[0])
        _check(count >= 0, "Invalid message count.")
        if count == 0:
            return
        start = max(1, count - args.limit + 1)
        items = _ok(mailbox.fetch(f"{start}:{count}", "(UID RFC822.SIZE INTERNALDATE)"))
        _check(len(items) == count - start + 1, "Mailbox changed during export. Try again.")
        total = 0
        for meta in items:
            uid = re.search(rb"\bUID (\d+)\b", meta)[1]
            size = int(re.search(rb"\bRFC822.SIZE (\d+)\b", meta)[1])
            stamp = re.search(rb'INTERNALDATE "([^"]+)"', meta)[1].decode("ascii")
            total += size
            _check(
                0 < size <= sources._FILE
                and total <= sources._TOTAL
                and time.monotonic() < deadline,
                "Reduce the IMAP selection or size of each message.",
            )
            # EXAMINE + PEEK leave messages unread. Fetch by UID even if earlier mail moved.
            parts = _ok(mailbox.uid("fetch", uid, "(UID BODY.PEEK[])"))
            bodies = [p[1] for p in parts if isinstance(p, tuple)]
            headers = b" ".join(p[0] if isinstance(p, tuple) else p for p in parts)
            _check(
                len(bodies) == 1
                and len(bodies[0]) == size
                and re.search(rb"\bUID (\d+)\b", headers)[1] == uid,
                "Incomplete or mismatched mail retrieval. Try again.",
            )
            yield from sources._mail(bodies[0], parsedate_to_datetime(stamp))


def _existing(path, kind, identity):
    if not os.path.lexists(path):
        return None
    info = path.lstat()
    _check(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and not sources._linked(path)
        and info.st_size <= sources._FILE,
        "Choose an unlinked private JSONL file.",
    )
    with os.fdopen(
        os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)), "rb"
    ) as stream:
        _check(os.path.samestat(info, os.fstat(stream.fileno())), "Output changed. Try again.")
        raw = stream.read(sources._FILE + 1)
    try:
        header = sources._load(raw.partition(b"\n")[0])
        if header["source"] == identity:
            list(sources._collected(kind, raw))
            return raw
    except (LookupError, ValueError, TypeError, RecursionError):
        pass
    raise _Failure("Choose a new output path. Existing data is unrelated or modified.")


def _line(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False).encode() + b"\n"


def _google(args, deadline):
    from contextdock.google_source import fetch

    yield from fetch(args, deadline)


def _actions(args, deadline):
    from contextdock.operations import fetch

    yield from fetch(args, deadline)


def collect(args):
    _check(1 <= args.limit <= 100, "Limit must be between 1 and 100.")
    path = args.out.expanduser().absolute()
    _check(
        path.suffix.lower() == ".jsonl"
        and path.parent.is_dir()
        and not sources._linked(path.parent),
        "Use a .jsonl file in a private directory.",
    )
    # Bind the output to one public selection. Exclude passwords, tokens and feed URLs.
    kind, fetch = {
        "imap": ("mail", _imap),
        "ical": ("calendar", _ical),
        "github": ("github", _github),
        "github-actions": ("github", _actions),
        "gmail": ("mail", _google),
        "google-calendar": ("calendar", _google),
    }[args.source]
    if fetch is _google:
        from contextdock.google_source import identify

        _check(not path.is_symlink(), "Select a private snapshot file.")
        args.account = identify(args, time.monotonic() + _DEADLINE)
        args.host = args.source
    identity = sources._id(
        kind, *(getattr(args, k, None) for k in ("host", "account", "folder", "repo", "feed_env"))
    )
    if args.source == "gmail" and getattr(args, "context", False):
        # Never change what a connected snippet-only file can expose by polling it.
        identity = sources._id("gmail-context", identity)
    previous = _existing(path, kind, identity)
    deadline = time.monotonic() + _DEADLINE
    body = bytearray()
    count = 0
    for row in fetch(args, deadline):
        count += 1
        body.extend(_line(row))
        _check(
            count <= sources._LIMIT and len(body) <= sources._FILE and time.monotonic() < deadline,
            "Selection too large or too slow. Narrow the source.",
        )
    header = _line(
        {
            "format": "contextdock.collector.v1",
            "source": identity,
            "kind": kind,
            "records": count,
            "checksum": hashlib.sha256(body).hexdigest(),
        }
    )
    data = header + body
    _check(len(data) <= sources._FILE, "Reduce snapshot size.")
    if data != previous:
        # A private file beside the destination permits one atomic publication.
        with ExitStack() as cleanup:
            with NamedTemporaryFile(
                dir=path.parent, prefix=".stream-", suffix=".jsonl", delete=False
            ) as output:
                candidate = Path(output.name)
                cleanup.callback(candidate.unlink, missing_ok=True)
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            _check(len(sources.scan(kind, candidate)) == count, "Snapshot validation failed.")
            if previous is None:
                os.link(candidate, path)
            else:
                _check(_existing(path, kind, identity) == previous, "Output changed. Try again.")
                os.replace(candidate, path)
    print(f"{kind} · {count} records · {'unchanged' if previous == data else 'saved'}", flush=True)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Even accidental credentials on the command line must not be echoed.
        self.print_usage(sys.stderr)
        self.exit(
            2, "Check arguments with --help. Use only environment variable names for credentials.\n"
        )


def parser():
    p = _Parser(prog="contextdock collect", description=__doc__, allow_abbrev=False)
    sub = p.add_subparsers(dest="source", required=True)
    for name in ("imap", "ical", "github", "github-actions", "gmail", "google-calendar"):
        op = sub.add_parser(name, allow_abbrev=False)
        op.add_argument("--out", required=True, type=Path, help="Private local .jsonl snapshot")
        op.add_argument(
            "--interval", type=int, help="Poll every 60–86400 seconds. Defaults to once."
        )
        if name in ("gmail", "google-calendar"):
            op.add_argument(
                "--client", type=Path, required=True, help="Google Desktop OAuth client JSON"
            )
            if name == "gmail":
                op.add_argument(
                    "--label", dest="folder", default="INBOX", help="One Gmail label ID"
                )
                op.add_argument("--limit", type=int, default=20, help="Recent messages (1–100)")
                op.add_argument(
                    "--context",
                    action="store_true",
                    help="Read full Gmail messages for filtered plain text and thread context. "
                    "Use a separate private snapshot.",
                )
            else:
                op.set_defaults(limit=1)
            continue
        if name != "ical":
            op.add_argument(
                "--limit", type=int, default=25, help="Recent messages, issues or runs (1–100)"
            )
        else:
            op.set_defaults(limit=1)
        if name in ("imap", "ical"):
            op.add_argument("--host", required=True)
        if name == "imap":
            op.add_argument("--account", required=True)
            op.add_argument("--folder", default="INBOX")
            op.add_argument(
                "--password-env", required=True, help="Name of the IMAP app password variable"
            )
        elif name == "ical":
            op.add_argument(
                "--feed-env", required=True, help="Name of the HTTPS calendar URL variable"
            )
        else:
            if name == "github-actions":
                op.set_defaults(host="github-actions")
            op.add_argument("--repo", required=True)
            op.add_argument(
                "--public-proxy",
                action="store_true",
                help="Use HTTPS_PROXY for anonymous public repositories only",
            )
            op.add_argument("--token-env", help="Name of a read-only GitHub token variable")
    return p


def main(argv=None):
    options = parser()
    args = options.parse_args(argv)
    if args.interval is not None and not 60 <= args.interval <= 86400:
        options.error("Choose an interval between 60 and 86400 seconds.")
    while True:
        try:
            collect(args)
        except Exception as error:  # noqa: BLE001 - raw protocol errors may contain private data
            message = (
                str(error)
                if isinstance(error, _Failure)
                else "Collection failed. Check access, TLS, selection and input format."
            )
            print(message, file=sys.stderr, flush=True)
            if args.interval is None or (
                args.source in ("gmail", "google-calendar")
                and not getattr(args, "credentials", None)
            ):
                return 1
        if args.interval is None:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
