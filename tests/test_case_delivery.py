"""SMTP acceptance is observable here separately from what the receiver got."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from email import policy
from email.parser import BytesParser

import pytest

from contextdock import assistant, case_delivery, reminders
from examples.first_song_smtp import smtp_sink


@pytest.fixture
def store(tmp_path):
    return assistant.workspace(None, tmp_path)


@pytest.fixture
def mail():
    return {
        "action_id": "offer-44:meeting",
        "evidence": "a" * 64,
        "sender": "lin@example.test",
        "to": ["mei@example.test", "wu@example.test"],
        "subject": "明天会议已改期",
        "body": "已附上新方案。\n.\n请核对。",
        "attachments": {
            "plan.md": "# 调整\n",
            "quote.csv": "item,value\r\nA,15\r\n",
            "cancel.ics": "BEGIN:VCALENDAR\r\nMETHOD:CANCEL\r\nEND:VCALENDAR\r\n",
        },
    }


def test_approved_envelope_and_bytes_survive_restart(tmp_path, store, mail):
    with smtp_sink() as (transport, deliveries):
        assert case_delivery.status(store, mail["action_id"]) is None
        review = case_delivery.preview(store, mail, transport=transport)
        assert mail.items() <= review.items()
        assert review["transport"] == transport
        assert not deliveries
        reopened = assistant.workspace(None, tmp_path)
        result = case_delivery.send(reopened, mail, transport=transport, digest=review["digest"])
        assert result["status"] == "smtp_accepted"
        assert result["accepted_at"]
        assert result["recipient_count"] == 2
        assert "digest" not in case_delivery.status(store, mail["action_id"])
        ((sender, recipients, raw),) = deliveries
        assert sender == mail["sender"] and recipients == tuple(mail["to"])
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        assert msg["Message-ID"] == result["message_id"]
        assert str(msg["From"]) == sender
        assert str(msg["To"]) == ", ".join(recipients)
        assert str(msg["Subject"]) == mail["subject"]
        assert msg.get_body().get_content() == mail["body"]
        files = {part.get_filename(): part for part in msg.iter_attachments()}
        assert files["cancel.ics"].get_param("method") == "CANCEL"
        assert {k: v.get_payload(decode=True).decode() for k, v in files.items()} == mail[
            "attachments"
        ]
        for value in (mail["body"], sender, *recipients):
            assert value.encode() not in store.path.read_bytes()


def test_review_is_specific_and_expires(tmp_path, store, mail, monkeypatch):
    with smtp_sink() as (transport, deliveries):
        digest = case_delivery.preview(store, mail, transport=transport)["digest"]
        for changes in [
            {"sender": "other@example.test"},
            {"action_id": "other"},
            {"evidence": "b" * 64},
            {"subject": "不同"},
            {"to": mail["to"][:1]},
            {"body": "不同"},
            {"attachments": {"plan.md": "# 变化"}},
        ]:
            with pytest.raises(ValueError, match="Preview"):
                case_delivery.send(store, {**mail, **changes}, transport=transport, digest=digest)
        with pytest.raises(ValueError, match="Preview"):
            case_delivery.send(store, mail, transport={**transport, "port": 1}, digest=digest)
        other = assistant.workspace(None, tmp_path / "other")
        with pytest.raises(ValueError, match="Preview"):
            case_delivery.send(other, mail, transport=transport, digest=digest)
        updated = case_delivery.preview(store, mail, transport=transport)["digest"]
        with pytest.raises(ValueError, match="Preview"):
            case_delivery.send(store, mail, transport=transport, digest=digest)
        later = reminders._now() + timedelta(minutes=11)
        monkeypatch.setattr(reminders, "_now", lambda: later)
        with pytest.raises(ValueError, match="expired"):
            case_delivery.send(store, mail, transport=transport, digest=updated)
        assert not deliveries


def test_concurrent_approval_is_single_use(store, mail):
    with smtp_sink() as (transport, deliveries):
        digest = case_delivery.preview(store, mail, transport=transport)["digest"]

        def submit():
            try:
                return case_delivery.send(store, mail, transport=transport, digest=digest)["status"]
            except ValueError:
                return "blocked"

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(submit) for _ in range(4)]
        assert sorted(f.result() for f in futures) == ["blocked"] * 3 + ["smtp_accepted"]
        assert len(deliveries) == 1
        with pytest.raises(ValueError, match="smtp_accepted"):
            case_delivery.preview(store, mail, transport=transport)


def test_lost_reply_does_not_trigger_resend(store, mail):
    with smtp_sink(disconnect=True) as (transport, deliveries):
        digest = case_delivery.preview(store, mail, transport=transport)["digest"]
        for _ in range(2):
            with pytest.raises(ValueError, match="uncertain"):
                case_delivery.send(store, mail, transport=transport, digest=digest)
        with pytest.raises(ValueError, match="uncertain"):
            case_delivery.preview(store, mail, transport=transport)
        assert case_delivery.status(store, mail["action_id"])["accepted_at"] is None
        assert len(deliveries) == 1


def test_partial_envelope_refusal_aborts_before_data(store, mail):
    with smtp_sink(refuse=mail["to"][1]) as (transport, deliveries):
        digest = case_delivery.preview(store, mail, transport=transport)["digest"]
        with pytest.raises(ValueError, match="rejected"):
            case_delivery.send(store, mail, transport=transport, digest=digest)
        with pytest.raises(ValueError, match="Preview"):
            case_delivery.send(store, mail, transport=transport, digest=digest)
        assert not deliveries


@pytest.mark.parametrize(
    "changes",
    [
        {"subject": "fake\r\nBcc: me@example.test"},
        {"to": ["boss@example.test, hidden@example.test"]},
        {"to": ["boss@outside.com"]},
        {"to": ["a@b.test", "A@b.test"]},
        {"sender": "x@example.test> <y@example.test"},
        {"attachments": {"../plan.md": "private"}},
        {"bcc": ["hidden@example.test"]},
    ],
)
def test_no_extra_recipients_or_injection(store, mail, changes):
    transport = {"mode": "loopback", "host": "127.0.0.1", "port": 55000}
    with pytest.raises(ValueError):
        case_delivery.preview(store, {**mail, **changes}, transport=transport)


@pytest.mark.parametrize("mode", ["ssl", "starttls"])
def test_external_requires_configured_target_and_verified_tls(store, mail, monkeypatch, mode):
    transport = {"mode": mode, "host": "smtp.example.test", "port": 465}
    events = []

    class Client:
        def __init__(self, **kwargs):
            if "context" in kwargs:
                events.append(("ssl", kwargs["context"].check_hostname))

        def ehlo_or_helo_if_needed(self):
            pass

        def starttls(self, *, context):
            events.append(("starttls", context.check_hostname))

        def login(self, username, password):
            events.append((username, password))
            raise OSError(password)

        def close(self):
            pass

    for name in ("SMTP", "SMTP_SSL"):
        monkeypatch.setattr(case_delivery.smtplib, name, Client)
    monkeypatch.setenv("CONTEXTDOCK_SMTP_USERNAME", "lin@example.test")
    monkeypatch.setenv("CONTEXTDOCK_SMTP_PASSWORD", "fixture-password")
    monkeypatch.setenv("CONTEXTDOCK_SMTP_HOST", "another.example.test")
    with pytest.raises(ValueError, match="HOST"):
        case_delivery.preview(store, mail, transport=transport)
    monkeypatch.setenv("CONTEXTDOCK_SMTP_HOST", transport["host"])
    with pytest.raises(ValueError):
        case_delivery.preview(store, mail, transport={**transport, "mode": "loopback"})
    review = case_delivery.preview(store, mail, transport=transport)
    monkeypatch.setenv("CONTEXTDOCK_SMTP_USERNAME", "changed")
    with pytest.raises(ValueError, match="stale"):
        case_delivery.send(store, mail, transport=transport, digest=review["digest"])
    monkeypatch.setenv("CONTEXTDOCK_SMTP_USERNAME", "lin@example.test")
    with pytest.raises(ValueError, match="rejected") as error:
        case_delivery.send(store, mail, transport=transport, digest=review["digest"])
    assert events == [(mode, True), ("lin@example.test", "fixture-password")]
    assert "fixture-password" not in str(error.value) + str(review)
    assert b"fixture-password" not in store.path.read_bytes()
