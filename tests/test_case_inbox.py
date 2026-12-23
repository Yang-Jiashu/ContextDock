"""Bound reply channel and real loopback transport."""

from datetime import datetime
from email import policy
from email.message import EmailMessage

import pytest

from contextdock import case_inbox
from examples.first_song_lab import reply
from examples.first_song_smtp import smtp_sink

REFERENCE = "<weekly@example.test>"
SENDER = "member@example.test"
NOW = "2026-05-18T17:41:00+08:00"


def read(root):
    return case_inbox.read(
        root,
        {"m": SENDER},
        REFERENCE,
        {"uid": "weekly", "sequence": 4},
        datetime.fromisoformat(NOW),
    )


@pytest.mark.parametrize(
    "reference,address,when,text,kind",
    [
        (REFERENCE, SENDER, NOW, "确认", "confirm"),
        (REFERENCE, SENDER, NOW, "确认？", "reject"),
        (REFERENCE, SENDER, NOW, "确认\n\n不行", "reject"),
        (REFERENCE, SENDER, NOW, "撤销", "reject"),
        ("<other@example.test>", SENDER, NOW, "确认", None),
        (REFERENCE, "another@example.test", NOW, "确认", None),
        (REFERENCE, SENDER, "2026-05-18T17:42:00+08:00", "确认", None),
    ],
)
def test_reply_bound_to_sender_message_clock_and_content(
    tmp_path, reference, address, when, text, kind
):
    root = tmp_path / "replies"
    root.mkdir()
    with smtp_sink() as incoming:
        reply(tmp_path, incoming, when, address, reference, text)
    entries, digest = read(root)
    assert len(digest) == 64
    if kind:
        assert len(entries) == 1 and entries[0]["kind"] == kind and entries[0]["sequence"] == 4
        assert entries[0]["sender"] == "m"
    else:
        assert not entries


def test_ambiguous_reply_header_blocks_cancellation(tmp_path):
    msg = EmailMessage(policy=policy.SMTP)
    msg["From"] = SENDER
    msg["In-Reply-To"] = REFERENCE
    msg.set_content("确认")
    (tmp_path / "20260518093000-1.eml").write_bytes(
        b"From: other@example.test\r\n" + msg.as_bytes()
    )
    with pytest.raises(ValueError):
        read(tmp_path)
