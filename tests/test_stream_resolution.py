"""A direct confirmation can retire a particular wait, never a whole topic."""

from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime

import pytest

from contextdock import assistant, personal, stream, stream_model
from contextdock.stream_mind import _active, analyze
from contextdock.stream_resolution import is_owner, resolved_waits

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)
WAIT = "我在等秋水项目的验收回信。"
RECEIVED = "我已经收到秋水的验收回信，验收材料已归档。"


def owner(ident, age, body):
    return {
        "id": ident,
        "source": 1,
        "kind": "personal",
        "key": f"memory-{ident}",
        "version": 1,
        "at": (NOW - timedelta(days=age)).isoformat(),
        "topic": "",
        "text": body,
        "title": "note",
    }


def history(update=RECEIVED):
    return [
        owner(1, 58, WAIT),
        *[
            owner(i, age, f"验收回信：第 {i} 周进展")
            | {"kind": "mail", "source": 2, "topic": "秋水", "title": "Re: 秋水"}
            for i, age in enumerate((56, 49, 42, 35, 28, 21), 2)
        ],
        owner(8, 1, update),
    ]


def kinds(data):
    return [card["kind"] for card in analyze(data, [], NOW)]


@pytest.mark.parametrize(
    "update",
    [
        RECEIVED,
        "我已经收到秋水的验收回信，改去工作群跟进，不再等邮件。",
        "我不再等秋水项目的验收回信，这项申请已经撤销。",
        "我不再等秋水的验收回信，改去工作群。",
        "我已经取消等待秋水项目的验收回信。",
        "我不再等秋水的验收回信，改到项目群跟进。",
    ],
)
def test_exact_owner_correction_drops_only_matching_mail_gap(update):
    rows = history(update)
    before = deepcopy(rows)
    assert "absence" in kinds(rows[:-1])
    assert kinds(rows) == ["trend"]
    assert analyze(rows, [], NOW) == analyze(reversed(rows), [], NOW)
    assert rows == before
    assert resolved_waits(_active(rows, NOW)["秋水"]) == {1: 8}
    # On a shorter timeline, also retire the matching commitment but retain an unrelated goal.
    rows[0] = owner(1, 53, WAIT)
    rows.append(owner(9, 54, "我希望秋水项目持续改进。"))
    assert "commitment" in kinds(rows[:-2] + rows[-1:])
    assert "commitment" not in kinds(rows)
    assert "goal" in kinds(rows)


@pytest.mark.parametrize(
    "kind", ["mail", "calendar", "docs", "jsonl", "docthinker", "agent", "chat"]
)
def test_imported_key_or_role_never_authorizes_closure(kind):
    for index in [0, -1]:
        rows = history()
        rows[index].update(kind=kind, topic="秋水")
        assert not is_owner(rows[index])
        assert "absence" in kinds(rows)


@pytest.mark.parametrize(
    "change",
    [
        {"title": "finding"},
        {"key": "derived-8"},
        {"key": "goal-8", "title": "Goal"},
        {"key": ""},
        {"text": "我已经收到秋水的验收回信？"},
        {"text": "对方说，我已经收到秋水的验收回信。"},
        {"text": "我还没收到秋水的验收回信。"},
        {"text": "我已收到秋水的验收回信草稿。"},
        {"text": "我已收到秋水的发票。"},
        {"text": "我已收到春江的验收回信。"},
        {"text": "如果我已收到秋水的验收回信，就发货。"},
        {"text": "我已收到秋水的验收回信，但没有签字。"},
        {"text": "我不再等邮件，改去工作群。"},
    ],
)
def test_no_secondhand_ambiguous_or_wrong_item_cancellation(change):
    rows = history()
    rows[-1].update(change)
    assert "absence" in kinds(rows)


@pytest.mark.parametrize("age", [59, 58, 32, 21, -1])
def test_closure_must_follow_wait_and_last_observation_and_not_be_future(age):
    rows = history()
    rows[-1] = owner(8, age, RECEIVED)
    assert "absence" in kinds(rows)


@pytest.mark.parametrize(
    "extra",
    [
        owner(9, 59, "我在等秋水的发票。"),
        owner(9, 2, "我在等秋水的发票。"),
        owner(9, 0, "我又在等秋水的验收回信。"),
        owner(9, 1, "我仍在等秋水项目的验收回信。"),
        owner(9, 0, "上次认错，秋水验收回信还没来。"),
        owner(8, 0, "需要再等秋水的验收回信。") | {"version": 2},
    ],
)
def test_ambiguity_reopening_and_revisions_preserve_gap(extra):
    assert "absence" in kinds(history() + [extra])


def test_another_mailbox_ambiguous_message_or_other_channel():
    rows = history()
    other = rows[1] | {"source": 3, "id": 9}
    assert "absence" in kinds(rows + [other])
    # Even a second mail on a day that already has an observation should veto the suppression.
    assert "absence" in kinds(rows + [other | {"source": 2, "text": "合同审批"}])
    external = [
        r | {"source": 3, "kind": "chat", "id": r["id"] + 10} for r in rows if r["kind"] == "mail"
    ]
    [gap] = [c for c in analyze(rows + external, [], NOW) if c["kind"] == "absence"]
    assert gap["evidence"] == [r["id"] for r in external]


def test_english_wait_for_exact_subject():
    rows = history("I have received the Orion contract.")
    rows[0] = owner(1, 48, "I'm waiting for the Orion contract.") | {"key": "turn-20"}
    for row in rows[1:-1]:
        row.update(topic="Orion", text="Contract: weekly update")
    assert "commitment" not in kinds(rows)
    assert "absence" not in kinds(rows)
    assert "absence" in kinds(rows[:-1])


def test_optional_schedule_is_for_calendar_only_and_never_changes_factual_rules():
    early = owner(1, 0, "允许模拟推送") | {"topic": "秋水", "kind": "jsonl"}
    later = owner(2, -2, "禁止模拟推送") | {"topic": "秋水", "kind": "calendar"}
    too_far = owner(3, -3, "其他") | {"topic": "秋水", "kind": "calendar"}
    future_note = owner(4, -1, "我在等秋水的验收回信。")
    rows = [early, later, too_far, future_note]
    assert [r["id"] for r in _active(rows, NOW)["秋水"]] == [1]
    upcoming = _active(rows, NOW, schedule=timedelta(hours=48))
    assert [r["id"] for r in upcoming["秋水"]] == [1, 2]
    assert kinds(rows) == []


def test_save_sync_and_revoke_confirmation_without_a_topic_or_a_private_watcher(
    tmp_path, monkeypatch
):
    now = datetime.now(UTC) - timedelta(minutes=1)
    mail = tmp_path / "mail"
    mail.mkdir()
    for index, age in enumerate([56, 49, 42, 35, 28, 21]):
        message = EmailMessage()
        message["Subject"] = "Re: 秋水"
        message["Date"] = format_datetime(now - timedelta(days=age))
        message.set_content(f"验收回信：第 {index} 周进展")
        (mail / f"{index}.eml").write_bytes(message.as_bytes())
    with closing(assistant.workspace(None, tmp_path / "local")) as app:
        monkeypatch.setattr(personal, "_now", lambda: (now - timedelta(days=58)).isoformat())
        personal.remember(app, body=WAIT, request_id="wait")
        for kind, path in (("mail", mail), ("personal", None)):
            consent = stream.connect(app, kind, path)
            stream.connect(app, kind, path, consent["digest"])
        [gap] = [c for c in stream.insights(app) if c["kind"] == "absence"]
        monkeypatch.setattr(personal, "_now", lambda: now.isoformat())
        confirmation = personal.remember(app, body=RECEIVED, kind="decision", request_id="received")
        stream.sync(app)
        assert "absence" not in {c["kind"] for c in stream.insights(app)}
        with stream.transaction(app) as db:
            batch = stream_model.selection(stream._snapshot(db)[0])
        assert RECEIVED in {r["text"] for r in batch}
        with pytest.raises(ValueError, match="Evidence changed"):
            stream.detail(app, gap["key"])
        personal.forget(app, memory_id=confirmation["id"])
        assert stream.detail(app, gap["key"])["insight"] == gap


@pytest.mark.parametrize("text", ["我已完成秋水项目。", "我在等另一份材料。", "我不再关注此事。"])
def test_imported_retraction_does_not_override_owner_commitment(text):
    rows = history()[:-1]
    rows[0] = owner(1, 52, WAIT)
    rows.append(owner(8, 1, text) | {"kind": "jsonl", "source": 4, "topic": "秋水"})
    [card] = [c for c in analyze(rows, [], NOW) if c["kind"] == "commitment"]
    assert card["evidence"][0] == 1


def test_confirmed_docthinker_decision_is_not_direct_journal_authority(tmp_path):
    from test_docthinker_bridge import invoke, research, row

    page = research(tmp_path / "page.json", row(RECEIVED, kind="decision"))
    invoke(page, digest=invoke(page)["digest"])
    with closing(assistant.workspace(None, tmp_path / "private")) as app:
        consent = stream.connect(app, "personal")
        stream.connect(app, "personal", confirm=consent["digest"])
        with stream.transaction(app) as db:
            (imported,) = stream._snapshot(db)[0]
        assert imported["text"] == RECEIVED and imported["kind"] == "personal"
        assert imported["key"].startswith("derived-") and not is_owner(imported)


def test_generic_project_mail_cannot_be_silenced_by_an_unbound_receipt():
    rows = history()
    for row in rows:
        if row["kind"] == "mail":
            row["text"] = "本周进展"
    assert "absence" in kinds(rows)
    assert "absence" in kinds(
        [r | {"text": "验收回信草稿：本周进展"} if r["kind"] == "mail" else r for r in rows]
    )
