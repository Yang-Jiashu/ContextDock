"""Google transport contracts with a synthetic read-only mailbox and calendar."""

import json
from types import SimpleNamespace

import pytest

from contextdock import assistant, cli, collector, google_source, stream, stream_graph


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
