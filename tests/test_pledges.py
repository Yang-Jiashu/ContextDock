"""Reconstruct commitments from writer, direction and time using synthetic records."""

from datetime import UTC, datetime, timedelta

import pytest

from contextdock import matters

NOW = datetime(2026, 8, 12, 12, tzinfo=UTC)


def mail(number, text, *, direction="sent", days=None, account="a", thread="t"):
    at = NOW - timedelta(days=5 - number if days is None else days)
    return {
        "source": 1,
        "id": number,
        "kind": "mail",
        "key": f"message-{number}",
        "topic": "Dispatch",
        "title": "Dispatch",
        "at": at.isoformat(),
        "dt": at,
        "text": text,
        "meta": {"account": account, "thread": thread, "direction": direction, "body": "text"},
    }


def pledge(*rows):
    return matters._pledge("case", rows, NOW)


@pytest.mark.parametrize(
    "statement",
    [
        "I'll provide the shipping manifests.",
        "I’ll check the field measurements.",
        "Hello everyone, I will review the inspection plans.",
        "I am going to follow up with the warehouse.",
        "我会把质检报告发给你。",
        "好的，我明天整理账单。",
        "我负责确认配送安排。",
    ],
)
def test_direct_commitment_keeps_original_writer_and_words(statement):
    row = mail(1, statement)
    item = pledge(row)
    assert (item["kind"], item["role"], item["stage"]) == ("promise", "owner", "promised")
    assert item["personal"] == item["evidence"] == [row["id"]]
    assert item["anchor"] in statement
    assert item["score"] >= 75


@pytest.mark.parametrize(
    "statement",
    [
        "The vendor says I will send the form.",
        "Our partner wrote: I will send the form.",
        "She said, “I'll deliver the order.”",
        "She said, “The parcel is ready. I'll deliver it.”",
        "No action.\n> I will send the order.",
        "Thank you.\n-----Original Message-----\nI will provide the draft.",
        "Please note.\nFrom: contractor\nI'll review the proposal.",
        "assistant · I will send the transcript.",
        "user · I'll send the document.",
        "I will not send the samples.",
        "I will probably not send anything.",
        "I will check if the report arrives.",
        "If needed, I will send the draft.",
        "Did I say I will send the draft?",
        "我不会发给你。",
        "如果获批，我明天会提交。",
        "对方说我来安排会议。",
        "客户写道：\n我会提交报告。",
        "「我会回复」是合同里的一句话。",
        "我明天可能无法回复。",
    ],
)
def test_attributed_conditional_and_negated_statements_are_not_pledges(statement):
    assert pledge(mail(1, statement)) is None


def test_forged_direction_chat_role_and_imported_note_are_not_owner_provenance():
    text = "I will submit the forms."
    row = mail(1, text, direction="received")
    assert pledge(row | {"direction": "sent", "role": "user"}) is None
    assert pledge(row | {"meta": {}, "text": "sent: " + text}) is None
    assert pledge(row | {"kind": "docs", "meta": {"direction": "sent"}}) is None
    assert pledge(row | {"kind": "personal", "key": "import-1"}) is None
    chat = row | {"kind": "agent", "text": "user · " + text, "meta": {}}
    assert pledge(chat)["personal"] == [1]
    assert pledge(chat | {"role": "assistant"}) is None
    for prefix in ("assistant · user · ", "unknown · user · ", "user · system: "):
        assert pledge(chat | {"text": prefix + text}) is None
    assert pledge(row | {"kind": "personal", "key": "turn-1", "meta": {}})["personal"] == [1]


def test_subject_substitution_cannot_manufacture_delivery():
    row = mail(1, "I will prepare the order.")
    row["title"] = row["text"]
    row["meta"]["body"] = "excerpt"
    assert pledge(row) is None


def test_deadline_must_be_inside_the_promised_statement():
    first = mail(1, "I'll review the instructions by August 12 at 5pm UTC.", days=0.25)
    item = pledge(first)
    assert item["due"] == "2026-08-12T17:00:00+00:00"
    assert item["score"] >= 90
    quoted = mail(2, "I will review it.\n> Reply by August 12 at 5pm UTC.", days=0.25)
    assert pledge(quoted)["due"] is None
    assert pledge(quoted)["score"] < 75


def test_progress_receipt_and_replacement_are_distinct():
    original = mail(1, "I will send the inspection report.")
    delivery = mail(2, "I've attached the inspection report.")
    ack = mail(3, "We received the inspection report.", direction="received")
    sent = pledge(original, delivery)
    assert sent["stage"] == "sent" and sent["score"] < 75
    reply = pledge(original, delivery, ack)
    assert reply["stage"] == "acknowledged" and reply["score"] < 75
    assert reply["evidence"] == [1, 2, 3]
    assert reply["episode"] == sent["episode"] == pledge(original)["episode"]
    assert reply["observed"] == ack["at"]
    replacement = mail(4, "I will check the revised figures.")
    renewed = pledge(original, delivery, ack, replacement)
    assert renewed["stage"] == "promised"
    assert renewed["episode"] != reply["episode"]
    assert renewed["evidence"] == [4]


def test_effort_then_link_to_a_subset_then_direct_thanks_stays_partial():
    original = mail(1, "I will see what I can do to locate the old route maps and share them.")
    sent = mail(2, "[…] This is a map I could find. I can’t locate the other sheets.")
    received = mail(
        3,
        "[recipient], Thank you very much for sharing the map and checking the archives.",
        direction="received",
    )
    assert pledge(original)["stage"] == "promised"
    assert pledge(original, sent)["stage"] == "partial"
    assert pledge(original, sent, received)["stage"] == "partial_ack"


@pytest.mark.parametrize(
    ("delivery", "ack"),
    [
        (
            "I sent only the cover.",
            "Thanks for sharing the cover despite having no access to the studio.",
        ),
        ("Here are the files I could find. Some are missing.", "Thanks for sharing."),
        ("Please find attached what I could find.", "Got it."),
        ("I sent only one form. I'll send the rest tomorrow.", "Thank you for sending it."),
        ("I've attached the forms.", "I received only one file."),
        ("我已发送部分资料。", "已收到，谢谢。"),
        ("附件是我能找到的账单。", "文件已收到。"),
    ],
)
def test_acknowledgement_does_not_turn_partial_delivery_into_completion(delivery, ack):
    original = mail(1, "I will send the files.")
    progress = mail(2, delivery)
    reply = mail(3, ack, direction="received")
    item = pledge(original, progress, reply)
    assert item["stage"] == "partial_ack" and item["score"] < 75
    assert item["episode"] == pledge(original)["episode"]
    assert item["evidence"] == [1, 2, 3]


@pytest.mark.parametrize(
    "reply",
    [
        mail(3, "Received."),
        mail(3, "Received.", direction="unknown"),
        mail(3, "Received.", direction="received", thread="another"),
        mail(3, "Received.", direction="received", account="another"),
        mail(3, "Received.", direction="received", days=3),
        mail(3, "Received?", direction="received"),
        mail(3, "I haven't received it.", direction="received"),
        mail(3, "Received nothing.", direction="received"),
        mail(3, "They said, Thanks for sharing.", direction="received"),
        mail(3, "No reply yet.\n> Got it.", direction="received"),
        mail(3, "They said they received it.", direction="received"),
        mail(3, "还没有收到。", direction="received"),
        mail(3, "Received.", direction="received") | {"kind": "chat"},
    ],
)
def test_only_a_later_inbound_ack_in_same_mailbox_and_thread_counts(reply):
    original = mail(1, "I will deliver the order.")
    delivery = mail(2, "I sent the order.")
    item = pledge(original, delivery, reply)
    assert item["stage"] == "sent"
    assert item["evidence"] == [1, 2]


def test_no_delivery_from_quoted_evidence_or_wrong_thread():
    first = mail(1, "I will send the documents.")
    update = mail(2, "No news yet.\n> I sent the documents.")
    assert pledge(first, update)["stage"] == "promised"
    assert pledge(first, mail(2, "This is a reminder."))["stage"] == "promised"
    assert pledge(first, mail(2, "I retract my promise.", thread="b"))["stage"] == "promised"
    assert pledge(first, mail(2, "I sent the documents.", thread="b"))["stage"] == "promised"
    assert (
        pledge(first, mail(2, "I sent the documents.", direction="received"))["stage"] == "promised"
    )
    assert pledge(first, mail(2, "I retract my promise.")) is None
    assert pledge(mail(1, "I'll submit the form.", days=32))["stage"] == "recheck"


@pytest.mark.parametrize(
    "statement",
    [
        "Could you send the delivery dates by August 12 at 4 pm UTC?",
        "Please confirm the inspection schedule.",
        "I am still waiting for the revised drawing.",
        "请您确认设备到货时间。",
    ],
)
def test_outgoing_request_is_quiet_and_withdrawn_on_reply(statement):
    original = mail(1, statement)
    item = pledge(original)
    assert (item["kind"], item["role"], item["stage"]) == ("request", "waiting", "waiting")
    assert item["score"] < 60 and item["due"] is None
    wrong = mail(2, "The order is in transit.", direction="received", account="another")
    assert pledge(original, wrong)["stage"] == "waiting"
    reply = mail(3, "The order is in transit.", direction="received")
    assert pledge(original, reply) is None
    assert pledge(mail(1, statement, direction="received")) is None
