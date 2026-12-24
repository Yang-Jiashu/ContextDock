"""Google transport contracts with a synthetic read-only mailbox and calendar."""

import base64
import hashlib
import json
import re
from types import SimpleNamespace

import pytest

from contextdock import (
    assistant,
    cli,
    collector,
    google_source,
    stream,
    stream_graph,
    stream_sources,
)


def test_google_topic_links_and_cancellation(tmp_path, monkeypatch, capsys):
    store = assistant.workspace(None, tmp_path / "home")
    oauth = SimpleNamespace(valid=True, token="test-only")
    monkeypatch.setattr(google_source, "_authorize", lambda args: oauth)
    mail = {
        "id": "one",
        "internalDate": "1782344100000",
        "snippet": "Look at the attached price.",
        "payload": {"headers": [{"name": "Subject", "value": "Re: North Pier opening"}]},
    }
    event = {
        "id": "two",
        "start": {"dateTime": "2026-06-26T09:00:00+08:00"},
        "end": {"dateTime": "2026-06-26T10:00:00+08:00"},
        "summary": "North Pier opening",
    }
    calendar = {"timeZone": "UTC", "items": [event]}
    profile = {"emailAddress": "owner@example.test"}

    def get(url, headers, deadline):
        assert headers == {"Authorization": "Bearer test-only"}
        assert url.startswith(
            ("https://gmail.googleapis.com/", "https://www.googleapis.com/calendar/")
        )
        if "profile?" in url:
            return json.dumps(profile)
        if "/messages?" in url:
            assert "labelIds=INBOX" in url
            return json.dumps({"messages": [{"id": "one"}]})
        if "/messages/one?" in url:
            assert "format=metadata" in url
            return json.dumps(mail)
        if "/primary?" in url:
            return '{"id":"cal"}'
        assert "/events?" in url and "singleEvents=true" in url
        return json.dumps(calendar)

    monkeypatch.setattr(collector, "_get", get)

    def fetch(source):
        return cli.main(
            ["collect", source, "--client", "unused", "--out", str(tmp_path / (source + ".jsonl"))]
        )

    for source, kind in (("gmail", "mail"), ("google-calendar", "calendar")):
        assert fetch(source) == 0
        path = tmp_path / (source + ".jsonl")
        assert "test-only" not in path.read_text() and "owner@example" not in path.read_text()
        preview = stream.connect(store, kind, path)
        assert preview["records"] == 1
        stream.connect(store, kind, path, preview["digest"])
    assert len(stream_graph.snapshot(store)["edges"]) == 1
    profile["emailAddress"] = "different@example.test"
    assert fetch("gmail") == 1
    calendar["nextPageToken"] = "truncated"
    assert fetch("google-calendar") == 1
    stream.sync(store)
    assert len(stream_graph.snapshot(store)["edges"]) == 1
    calendar.pop("nextPageToken")
    event["status"] = "cancelled"
    assert fetch("google-calendar") == 0
    stream.sync(store)
    assert not stream_graph.snapshot(store)["edges"]
    capture = capsys.readouterr()
    assert "North Pier" not in str(capture) and "test-only" not in str(capture)
    store.close()


def test_browser_flow_uses_fixed_google_hosts_and_read_only_scopes(monkeypatch, tmp_path):
    from google_auth_oauthlib.flow import InstalledAppFlow

    client = tmp_path / "oauth.json"
    data = {
        "installed": {
            "client_id": "desktop.apps.googleusercontent.com",
            "client_secret": "fixture",
            "auth_uri": google_source._AUTH,
            "token_uri": google_source._TOKEN,
        }
    }
    client.write_text(json.dumps(data))
    args = SimpleNamespace(source="gmail", client=client)

    def run(self, **kw):
        assert kw["host"] == "127.0.0.1" and kw["port"] == 0 and kw["timeout_seconds"] > 0
        assert all(s.endswith(".readonly") for s in self.oauth2session.scope)
        url, _ = self.authorization_url()
        assert url.startswith(google_source._AUTH) and "code_challenge=" in url
        return "approved"

    monkeypatch.setattr(InstalledAppFlow, "run_local_server", run)
    assert google_source._authorize(args) == "approved"
    args.source = "google-calendar"
    assert google_source._authorize(args) == "approved"
    data["installed"]["token_uri"] = "https://untrusted.example.test"
    client.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        google_source._authorize(args)


def test_all_day_in_calendar_timezone():
    item = {"start": {"date": "2028-02-29"}, "end": {"date": "2028-03-01"}, "id": "two"}
    assert google_source.calendar_record(item, "Asia/Shanghai")["at"] == "2028-02-28T16:00:00Z"


def test_calendar_local_datetime_uses_event_timezone_and_preserves_id():
    item = {
        "start": {"dateTime": "2026-06-26T09:00:00", "timeZone": "Asia/Shanghai"},
        "end": {"dateTime": "2026-06-26T10:00:00", "timeZone": "Asia/Shanghai"},
        "id": "morning",
    }
    row = google_source.calendar_record(item, "UTC")
    assert row["at"] == "2026-06-26T01:00:00Z"
    assert row["text"].endswith("10:00:00+08:00")
    item["start"] = {"dateTime": "2026-06-26T09:00:00+08:00"}
    assert google_source.calendar_record(item, "UTC") == row
    item["start"] = {"dateTime": "2026-06-26T09:00:00"}
    with pytest.raises(ValueError):
        google_source.calendar_record(item, "UTC")
    item["start"] = {"dateTime": "2026-11-01T01:30:00", "timeZone": "America/New_York"}
    with pytest.raises(ValueError):
        google_source.calendar_record(item, "UTC")


def test_mail_without_subject_handles_absent_metadata_payload():
    msg = {"id": "blank", "internalDate": "1782344100000", "snippet": "hello"}
    row = google_source.mail_record(msg)
    assert row["title"] == "(No subject)" and row["text"] == "hello"
    assert row == google_source.mail_record({**msg, "payload": {"headers": []}})
    assert stream_graph._topic(row["topic"]) is None


def test_gmail_subject_clipped_at_spaces_round_trips(tmp_path, monkeypatch):
    subject = "Dock " * 32 + "launch"  # Spaces at both 100 and 160.
    row = google_source.mail_record(
        {
            "id": "long",
            "internalDate": "1782344100000",
            "snippet": "Review the launch plan.",
            "payload": {"headers": [{"name": "Subject", "value": subject}]},
        }
    )
    monkeypatch.setattr(google_source, "identify", lambda args, deadline: "owner@example.test")
    monkeypatch.setattr(google_source, "fetch", lambda args, deadline: [row])
    path = tmp_path / "mail.jsonl"
    assert collector.main(["gmail", "--client", "unused", "--out", str(path)]) == 0
    assert stream_sources.scan("mail", path) == [row]
    assert row["title"] == subject[:159] + "…"
    assert row["topic"] == subject[:99] + "…"
    assert stream_graph._topic(row["topic"]) is None


def _plain(text, **changes):
    data = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
    return {"mimeType": "text/plain", "body": {"data": data}, **changes}


def _message(*parts, title="Re: Pier repairs"):
    return {
        "id": "message0",
        "internalDate": "1782344100000",
        "threadId": "thread0",
        "labelIds": ["INBOX"],
        "snippet": "Review &amp; confirm.",
        "payload": {
            "mimeType": "multipart/mixed",
            "headers": [
                {"name": "Subject", "value": title},
                {"name": "From", "value": "sender@example.test"},
            ],
            "parts": list(parts),
        },
    }


def test_context_opt_in_chooses_one_plain_body_and_account_scoped_thread():
    msg = _message(
        _plain("document", filename="file.txt"),
        _plain("named", mimeType="text/plain; name=notes.txt"),
        _plain("attached", headers=[{"name": "Content-Disposition", "value": "attachment"}]),
        _plain("remote", body={"attachmentId": "remote", "data": "YWJj"}),
        {"mimeType": "message/rfc822", "parts": [_plain("forwarded")]},
        {
            "mimeType": "multipart/alternative",
            "parts": [
                _plain("markup", mimeType="text/html"),
                _plain("sent · Please confirm.\r\nOn Thu, 4 May, Guest wrote:\r\n> older"),
            ],
        },
        _plain("second"),
    )
    account = "owner@example.test"
    default = google_source.mail_record(msg, account=account)
    assert "meta" not in default and default["text"] == msg["snippet"]
    row = google_source.mail_record(msg, account=account, context=True)
    assert row["key"] == default["key"] and row["topic"] == "Pier repairs"
    assert row["text"] == "sent · Please confirm."
    assert all(value not in str(row) for value in ("example.test", "thread0", "message0"))
    assert row["meta"]["body"] == "text" and row["meta"]["direction"] == "received"
    msg.update(id="message1", labelIds=["SENT", "INBOX"])
    sent = google_source.mail_record(msg, account=account, context=True)
    other = google_source.mail_record(msg, account="other@example.test", context=True)
    assert sent["meta"]["direction"] == "sent" and sent["key"] != row["key"]
    for key in ("thread", "account"):
        assert re.fullmatch("[a-f0-9]{64}", row["meta"][key])
        assert sent["meta"][key] == row["meta"][key] != other["meta"][key]
    msg["labelIds"] = ["DRAFT"]
    assert google_source.mail_record(msg, context=True)["meta"] == {"body": "text"}


@pytest.mark.parametrize(
    "part",
    [
        _plain("markup", mimeType="text/html"),
        _plain("large", body={"data": "A" * 160_001}),
        _plain("bad encoding", body={"data": "***"}),
        _plain("bad utf8", body={"data": "_w"}),
        _plain("truncated", body={"data": "YWJj", "size": 20}),
        _plain("attachment", filename="example.txt"),
        {"mimeType": "multipart/alternative", "parts": None},
    ],
)
def test_context_uses_filtered_excerpt_for_missing_plain_text(part):
    row = google_source.mail_record(_message(part), context=True)
    assert row["text"] == "Review & confirm." and row["meta"]["body"] == "excerpt"


@pytest.mark.parametrize(
    "history",
    [
        "\n  > quoted reply",
        "\n-----Original Message-----\nplease forward",
        "\n在 2026 年 8 月 2 日，客户写道：\n旧内容",
        "\n客户 于 2026 年 8 月 2 日写道：\n旧内容",
        "\n-- \nSignature",
        "\nOn Tuesday, 1 September,\nCustomer wrote:\nPlease cancel.",
    ],
)
def test_context_stops_at_history_or_signature(history):
    current = "We'll finish on Friday."
    row = google_source.mail_record(_message(_plain(current + history)), context=True)
    assert row["text"] == current


def test_context_does_not_restore_history_from_flattened_snippet():
    msg = _message(_plain("> old mail"))
    msg["snippet"] = "Old mail"
    assert google_source.mail_record(msg, context=True)["text"] == "Re: Pier repairs"
    msg["payload"]["parts"] = []
    msg["snippet"] = "Confirmed. On Fri, 9 Apr Guest wrote: &gt; Old mail"
    assert google_source.mail_record(msg, context=True)["text"] == "Confirmed."


def test_context_long_plain_text_is_one_contiguous_window():
    action = "If the permit arrives, please respond by Friday. Otherwise no action is required."
    body = "Early timeline. " * 200 + action + "\nLater schedule. " * 200
    row = google_source.mail_record(_message(_plain(body)), context=True)
    assert row["meta"]["body"] == "excerpt"
    assert action in row["text"] and len(row["text"]) <= 1800
    assert row["text"].strip("…") in body


@pytest.mark.parametrize(
    "secret",
    ["Your code is 123456", "验证码 987654", "Bearer " + "x" * 24, "password=example"],
)
def test_context_checks_sensitive_content_even_outside_window_and_never_uses_unsafe_fallback(
    secret,
):
    msg = _message(_plain("Private text. " * 200 + secret))
    msg["snippet"] = "Unsafe fallback."
    row = google_source.mail_record(msg, context=True)
    assert row["text"] == row["title"] and row["meta"]["body"] == "excerpt"
    msg["payload"]["parts"] = []
    msg["snippet"] = secret
    assert google_source.mail_record(msg, context=True)["text"] == row["title"]
    msg = _message(_plain("Sensitive matter."), title=secret)
    row = google_source.mail_record(msg, context=True)
    assert secret not in str(row) and "Sensitive matter." not in str(row)


def test_context_omits_contact_details_and_links():
    msg = _message(
        _plain("Please review https://example.test/secret?token=abcd or call +12345678901"),
        title="Notice for recipient@example.test",
    )
    row = google_source.mail_record(msg, context=True)
    assert "Please review" in row["text"]
    assert all(value not in str(row) for value in ("example.test", "token", "12345678901"))


def test_context_keeps_date_and_time_without_exposing_adjacent_phone_numbers():
    deadline = "Please register by 2026-12-24 10:44"
    msg = _message(
        _plain(f"{deadline} 212-555-0101. Call +1 212 555 0102."),
        title=deadline + " UTC",
    )
    row = google_source.mail_record(msg, context=True)
    assert row["title"] == deadline + " UTC"
    assert row["text"] == f"{deadline} […]. Call […]."
    for candidate in ("2026-12-24 10", "2026-12-24 10:441", "2026-40-72 10:44"):
        assert "2026" not in google_source._filtered(candidate)


def test_context_keeps_only_canonical_actions_reference():
    run = "https://github.com/org/sample/actions/runs/12345678901"
    msg = _message(
        _plain(
            f"See <{run}?tracking=omitted#fragment>.\n"
            "https://github.com.example.test/org/sample/actions/runs/12345678902"
        )
    )
    row = google_source.mail_record(msg, context=True)
    assert row["text"] == f"See <{run}>.\n[…]"


def test_context_requires_own_gmail_snapshot_and_retries_only_oversize(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(google_source, "identify", lambda *_: "owner@example.test")
    calls = []

    def read(args, url, deadline):
        calls.append(url)
        if "/messages?" in url:
            return {"messages": [{"id": "message0"}]}
        if "format=full" in url:
            assert args.context and "threadId,labelIds" in url and "parts" in url
            raise collector._ResponseTooLarge("Limit exceeded")
        assert "format=metadata" in url and "metadataHeaders=Subject" in url
        assert ("threadId,labelIds" in url) == args.context
        return _message()

    monkeypatch.setattr(google_source, "_read", read)
    defaults = tmp_path / "default.jsonl"
    context = tmp_path / "context.jsonl"
    base = ["gmail", "--client", "unused", "--out"]
    assert collector.main([*base, str(defaults)]) == 0
    assert collector.main([*base, str(defaults), "--context"]) == 1
    assert len(calls) == 2 and "meta" not in stream_sources.scan("mail", defaults)[0]
    assert collector.main([*base, str(context), "--context"]) == 0
    assert collector.main([*base, str(context)]) == 1
    assert len(calls) == 5
    row = stream_sources.scan("mail", context)[0]
    assert row["meta"]["body"] == "excerpt" and "account" in row["meta"]
    with pytest.raises(SystemExit):
        collector.parser().parse_args(["google-calendar", *base[1:], str(context), "--context"])
    assert "example.test" not in str(capsys.readouterr())


def test_context_live_projection_matches_replay_and_rechecks_label(tmp_path, monkeypatch):
    profile = "owner@example.test"
    msg = _message(_plain("Please send the checklist by noon."))
    monkeypatch.setattr(google_source, "identify", lambda *_: profile)

    def read(args, url, deadline):
        if "/messages?" in url:
            assert "labelIds=INBOX" in url
            return {"messages": [{"id": msg["id"]}]}
        assert "/messages/message0?format=full" in url
        return msg

    monkeypatch.setattr(google_source, "_read", read)
    path = tmp_path / "inbox.jsonl"
    options = ["gmail", "--client", "unused", "--context", "--out", str(path)]
    assert collector.main(options) == 0
    assert stream_sources.scan("mail", path) == [
        google_source.mail_record(msg, account=profile, context=True)
    ]
    initial = path.read_bytes()
    msg["labelIds"] = ["TRASH"]
    assert collector.main(options) == 1
    assert path.read_bytes() == initial


@pytest.mark.parametrize(
    "kind,meta",
    [
        ("mail", {"account": "owner@example.test"}),
        ("mail", {"thread": "a" * 63}),
        ("mail", {"body": "full"}),
        ("mail", {"direction": "outbound"}),
        ("mail", {"direction": "sent", "sender": "owner@example.test"}),
        ("mail", []),
        ("mail", {}),
        ("mail", None),
        ("calendar", {"direction": "sent"}),
        ("github", {"direction": "sent"}),
    ],
)
def test_collected_mail_rejects_bad_metadata_even_with_valid_checksum(tmp_path, kind, meta):
    row = google_source.mail_record(_message())
    body = collector._line({**row, "meta": meta})
    header = collector._line(
        {
            "format": "contextdock.collector.v1",
            "source": "a" * 64,
            "kind": kind,
            "records": 1,
            "checksum": hashlib.sha256(body).hexdigest(),
        }
    )
    path = tmp_path / "untrusted.jsonl"
    path.write_bytes(header + body)
    with pytest.raises(ValueError):
        stream_sources.scan(kind, path)


@pytest.mark.parametrize("separator", ["wrote: > ", "写道：＞ ", "replied: > > ", " > > "])
def test_flattened_plain_reply_keeps_current_evidence_before_a_long_quote(separator):
    current = "Thank you for sharing the brochure."
    history = "Please submit by January 12 at 08:00 UTC. " * 120
    msg = _message(_plain(current + " Previous correspondent " + separator + history))
    row = google_source.mail_record(msg, context=True)
    assert row["text"].startswith(current) and "Please submit" not in row["text"]
