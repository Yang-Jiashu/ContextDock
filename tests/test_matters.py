"""Public examples exercise the host through the normal, opt-in collector path."""

import base64
import hashlib
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import (
    assistant,
    backup,
    collector,
    google_source,
    operations,
    quiet,
    reminders,
    secretary,
    stream,
    stream_model,
    stream_sources,
)

NOW = datetime(2032, 4, 1, 8, tzinfo=UTC)
DAY = timedelta(days=1)
SUBJECT = "Harbour access renewal"
ASK = "Please choose one entrance by April 6, 2032 at 14:30 UTC."
MODEL = {"model": "private-review", "port": 19876}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    with closing(assistant.workspace(None, tmp_path / "local")) as store:
        quiet.configure(store, enabled=True)
        yield store


def message(text=ASK, *, title=SUBJECT, key="a", thread=None, account="one", label="INBOX", at=NOW):
    value = base64.urlsafe_b64encode(text.encode()).decode()
    return google_source.mail_record(
        {
            "id": key,
            "threadId": thread or key,
            "labelIds": [label],
            "snippet": text,
            "internalDate": int(at.timestamp() * 1000),
            "payload": {
                "mimeType": "text/plain",
                "headers": [{"name": "Subject", "value": title}],
                "body": {"data": value},
            },
        },
        account=account,
        context=True,
    )


def write(path, rows, kind="mail"):
    body = b"".join(collector._line(r) for r in rows)
    path.write_bytes(
        collector._line(
            {
                "format": "contextdock.collector.v1",
                "kind": kind,
                "source": stream_sources._id(kind, path.name),
                "records": len(rows),
                "checksum": hashlib.sha256(body).hexdigest(),
            }
        )
        + body
    )


def attach(app, tmp_path, rows, kind="mail"):
    p = tmp_path / (kind + ".jsonl")
    write(p, rows, kind)
    preview = stream.connect(app, kind, p)
    attached = stream.connect(app, kind, p, preview["digest"])
    return p, attached["id"]


def test_commitment_handled_then_new_choice_same_thread(app, tmp_path):
    p, source = attach(
        app, tmp_path, [message("I will send the site plans.", label="SENT", at=NOW - 2 * DAY)]
    )
    first = quiet.tick(app, lang="en")
    pledge = first["focus"]
    assert pledge["role"] == "owner" and pledge["draft"] and pledge["can_grant"]
    assert not first["grants"] and not reminders.list_items(app)
    quiet.grant(app, pledge["key"])
    tid = quiet.tick(app)["cards"][0]["todo_id"]
    assert tid and tid == quiet.tick(app)["cards"][0]["todo_id"]
    assert SUBJECT not in reminders.list_items(app)[0]["title"]
    write(
        p,
        [
            message("I will send the site plans.", label="SENT", at=NOW - 2 * DAY),
            message("I sent only the first page.", label="SENT", key="b", thread="a", at=NOW - DAY),
            message("Received it.", key="c", thread="a", at=NOW - timedelta(hours=2)),
            message(key="d", thread="a"),
        ],
    )
    stream.sync(app)
    cards = quiet.tick(app)["cards"]
    done = next(c for c in cards if c["kind"] == "promise")
    assert done["stage"] == "partial_ack" and not done["can_grant"]
    assert {t["stage"] for t in done["timeline"]} == {"partial_ack", "shown", "promised"}
    assert any(c["kind"] == "deadline" for c in cards)
    assert not reminders.list_items(app)
    with pytest.raises(ValueError):
        quiet.grant(app, done["key"])
    stream.disconnect(app, source)
    with stream.transaction(app) as db:
        for table in ["stream_context", "quiet_transitions", "quiet_bindings", "quiet_events"]:
            assert not db.execute("SELECT 1 FROM " + table).fetchone()


@pytest.mark.parametrize("account,thread", [("two", "a"), ("one", "another")])
def test_same_title_cannot_inherit_grant_or_feedback(app, tmp_path, account, thread):
    a = message()
    b = message(key="b", account=account, thread=thread)
    p, _ = attach(app, tmp_path, [a])
    lead = quiet.tick(app)["focus"]
    quiet.grant(app, lead["key"])
    first = quiet.tick(app)["cards"][0]
    assert first["todo_id"]
    write(p, [a, b])
    stream.sync(app)
    other = next(c for c in quiet.tick(app)["cards"] if c["episode"] != first["episode"])
    assert not other["todo_id"]
    quiet.feedback(app, other["key"], "done")
    assert reminders.list_items(app)[0]["id"] == first["todo_id"]
    write(p, [b])
    stream.sync(app)
    view = quiet.tick(app)
    assert not view["grants"] and not reminders.list_items(app)
    assert view["cards"][0]["policy"] == "done"


def test_revised_source_must_be_reviewed_again(app, tmp_path, monkeypatch):
    p, _ = attach(app, tmp_path, [message()])
    seen = []

    def evaluate(model, port, prompt, content, schema, limit):
        assert "evidence" in content and schema["additionalProperties"] is False
        seen.append(content)
        return {"verdict": "confirm"}

    monkeypatch.setattr(stream_model, "_complete", evaluate)
    quiet.review_mode(app, **MODEL)
    assert not quiet.tick(app)["focus"]
    first = quiet.tick(app, **MODEL)["focus"]
    assert first["due"] == "2032-04-06T14:30:00+00:00"
    assert quiet.tick(app, **MODEL)["calls"] == 0 and len(seen) == 1
    quiet.grant(app, first["key"])
    quiet.tick(app)
    assert reminders.list_items(app)
    write(p, [message(ASK.replace("April 6", "April 5"))])
    stream.sync(app)
    pending = quiet.tick(app)
    assert not pending["focus"] and not pending["grants"] and not reminders.list_items(app)
    assert quiet.tick(app, **MODEL)["calls"] == 1 and len(seen) == 2
    with pytest.raises(ValueError):
        quiet.feedback(app, first["key"], "done")
    write(p, [message(label="DRAFT")])
    stream.sync(app)
    assert not quiet.tick(app, **MODEL)["cards"]


@pytest.mark.parametrize(
    "body",
    [
        "Registration opens on April 5, 2032 at 19:00 UTC.",
        "Please review the brochure.\n> Please submit by April 2 at 11:30 UTC.",
        "No action required. Please submit by April 5 at 11:30 UTC.",
        "Invitation will expire in five days.",
        "Newsletter. Choose only one by April 6, 2032 at 14:30 UTC.",
    ],
)
def test_no_action_from_passive_content(app, tmp_path, body):
    attach(app, tmp_path, [message(body)])
    assert not quiet.tick(app)["focus"]


def test_unknown_clock_or_zone_remains_a_check(app, tmp_path):
    attach(app, tmp_path, [message("Please confirm by April 4, 2032.")])
    c = quiet.tick(app)["focus"]
    assert c["stage"] == "verify" and not c["can_grant"] and c["due"] is None
    with pytest.raises(ValueError):
        quiet.grant(app, c["key"])


def test_quote_per_option_and_priority(app, tmp_path):
    text = "You may send a question by April 2 at 18:00 UTC. Choose only one entrance by April 5 at 16:00 UTC."
    attach(app, tmp_path, [message(text)])
    c = quiet.tick(app)["focus"]
    assert c["due"] == "2032-04-05T16:00:00+00:00" and c["role"] == "choice"
    assert len(c["options"]) == 2 and all(c["option_quotes"][d] in text for d in c["options"])
    assert "only one" in c["condition"]


def test_standing_review_blocks_local_automation_and_inference(app, tmp_path, monkeypatch):
    attach(app, tmp_path, [message()])
    secretary.track(
        app,
        title="Entrance",
        topic=SUBJECT,
        why="Arrange access",
        next="Check route",
        at="2032-05-01T10:00",
        zone="UTC",
        every="month",
        policy="review",
        now=NOW - DAY,
    )
    monkeypatch.setattr(stream_model, "_complete", lambda *_: pytest.fail("unsolicited review"))
    view = quiet.tick(app, **MODEL)
    choice = next(c for c in view["cards"] if c["kind"] == "deadline")
    assert choice["policy"] == "owner" and "draft" not in choice
    with pytest.raises(ValueError):
        quiet.grant(app, choice["key"])


def test_same_evidence_one_alert_never_one_shared_permission(app, tmp_path):
    attach(app, tmp_path, [message(title="[Transport] Booking 983", key=k) for k in ("a", "b")])
    first = quiet.tick(app)["focus"]
    assert quiet.tick(app, now=NOW + DAY)["focus"]["episode"] == first["episode"]
    quiet.feedback(app, first["key"], "done")
    assert not quiet.tick(app, now=NOW + DAY)["focus"]
    assert len(quiet.overview(app)["cards"]) == 2


def test_fair_rotation_snooze_and_forget(app, tmp_path):
    attach(app, tmp_path, [message(title=n, key=n) for n in ("First", "Second")])
    first = quiet.tick(app)["focus"]
    second = quiet.tick(app, now=NOW + DAY)["focus"]
    assert first["topic"] != second["topic"]
    quiet.feedback(app, first["key"], "snooze", now=NOW + DAY)
    assert quiet.tick(app, now=NOW + DAY)["focus"]["topic"] == second["topic"]
    assert quiet.tick(app, now=NOW + DAY * 2)["focus"]["topic"] == first["topic"]
    quiet.configure(app, enabled=False, forget=True)
    with stream.transaction(app) as db:
        assert not db.execute("SELECT * FROM quiet_transitions").fetchone()
        assert not db.execute("SELECT * FROM quiet_events").fetchone()


def test_recovery_retracts_a_single_authorized_check_then_new_failure(app, tmp_path):
    def run(attempt, status):
        return operations.record(
            "sample/harbour",
            {
                "id": 55,
                "name": "Access",
                "status": "completed",
                "run_attempt": attempt,
                "conclusion": status,
                "updated_at": (NOW + (attempt - 2) * DAY).isoformat(),
                "workflow_id": 88,
                "head_branch": "demo",
                "pull_requests": [{"number": 9}],
            },
        )

    rows = [run(1, "failure")]
    p, _ = attach(app, tmp_path, rows, "github")
    c = quiet.tick(app)["focus"]
    quiet.grant(app, c["key"])
    assert quiet.tick(app)["cards"][0]["todo_id"]
    rows.append(run(2, "success"))
    write(p, rows, "github")
    stream.sync(app)
    resolved = quiet.tick(app)["cards"][0]
    assert resolved["stage"] == "resolved" and not reminders.list_items(app)
    rows.append(run(3, "failure"))
    write(p, rows, "github")
    stream.sync(app)
    view = quiet.tick(app, now=NOW + 2 * DAY)
    assert view["focus"]["episode"] != c["episode"] and not view["grants"]


def test_no_mail_metadata_or_bound_grants_in_portable_backup(app, tmp_path):
    attach(app, tmp_path, [message()])
    quiet.grant(app, quiet.tick(app)["focus"]["key"])
    quiet.tick(app)
    archive = tmp_path / "archive.zip"
    backup.create(tmp_path / "local", archive)
    backup.restore(tmp_path / "away", archive)
    with closing(assistant.workspace(None, tmp_path / "away")) as restored:
        assert not quiet.overview(restored)["enabled"]
        assert not stream.sources(restored) and not reminders.list_items(restored)


def test_replacement_does_not_transfer_same_thread_grant(app, tmp_path):
    p, _ = attach(app, tmp_path, [message(title="Ticket #723", thread="support")])
    quiet.grant(app, quiet.tick(app)["focus"]["key"])
    tid = quiet.tick(app)["cards"][0]["todo_id"]
    assert tid
    write(p, [message(title="Ticket #884", key="b", thread="support")])
    stream.sync(app)
    result = quiet.tick(app)
    assert not result["grants"] and not result["cards"][0]["todo_id"]
    assert not reminders.list_items(app)


def test_capacity_keeps_nearest_cutoff_and_live_grant(app, tmp_path):
    initial = message(key="first")
    p, _ = attach(app, tmp_path, [initial])
    quiet.grant(app, quiet.tick(app)["focus"]["key"])
    tid = quiet.tick(app)["cards"][0]["todo_id"]
    rows = [message("Please register by April 1 at 09:00 UTC.", key="urgent", title="Early")]
    rows += [
        message(
            "Please submit by April 1 at 18:00 UTC.", title=f"Independent batch {n}", key=str(n)
        )
        for n in range(41)
    ]
    write(p, [initial] + rows)
    stream.sync(app)
    result = quiet.tick(app)
    assert result["grants"] and reminders.list_items(app)[0]["id"] == tid
    assert result["focus"]["topic"] == "Early"
    now = NOW + timedelta(hours=2)
    lead = quiet.tick(app, now=now)["focus"]
    assert lead["coinciding"]
    assert quiet.tick(app, now=now + timedelta(seconds=5))["focus"]["key"] == lead["key"]


def test_new_failure_after_only_latest_attempt_survives(app, tmp_path):
    def attempt(n, result):
        return operations.record(
            "sample/harbour",
            {
                "id": 67,
                "status": "completed",
                "conclusion": result,
                "run_attempt": n,
                "updated_at": (NOW + (n - 2) * DAY).isoformat(),
                "pull_requests": [{"number": 9}],
            },
        )

    p, _ = attach(app, tmp_path, [attempt(1, "failure")], "github")
    c = quiet.tick(app)["focus"]
    quiet.feedback(app, c["key"], "done")
    write(p, [attempt(2, "success")], "github")
    stream.sync(app)
    assert not quiet.tick(app)["focus"]
    write(p, [attempt(3, "failure")], "github")
    stream.sync(app)
    assert quiet.tick(app, now=NOW + 2 * DAY)["focus"]["episode"] != c["episode"]


def test_display_name_fallback_limits_bursts_without_combining_authority(app, tmp_path):
    rows = [
        operations.record(
            "sample/harbour",
            {
                "id": n,
                "name": "Build",
                "head_branch": "review",
                "status": "completed",
                "conclusion": "failure",
                "updated_at": (NOW - DAY).isoformat(),
                "pull_requests": [{"number": 9}],
            },
        )
        for n in [12, 13]
    ]
    attach(app, tmp_path, rows, "github")
    c = quiet.tick(app)["focus"]
    quiet.feedback(app, c["key"], "done")
    view = quiet.tick(app, now=NOW + DAY)
    assert not view["focus"] and len(view["cards"]) == 2
    assert {x["policy"] for x in view["cards"]} == {"done", "budget"}


def test_repeated_dated_subject_only_combines_attention(app, tmp_path):
    title = "Station: Please confirm by April 5 [Booking #845]"
    initial = message(title=title, text="Please reply by April 5.")
    reminder = message(
        title=title.replace("Station: ", "Station: Reminder - "),
        key="follow",
        text="Please confirm by April 5.",
        at=NOW + DAY,
    )
    p, _ = attach(app, tmp_path, [initial])
    lead = quiet.tick(app)["focus"]
    write(p, [initial, reminder])
    stream.sync(app)
    later = quiet.tick(app, now=NOW + DAY)
    assert len(later["cards"]) == 2 and later["focus"]["key"] == lead["key"]
    assert not any(c["can_grant"] or c["due"] for c in later["cards"])
    amended = message(
        title=title.replace("April 5", "April 6"),
        key="new",
        text="Please reply by April 6.",
        at=NOW + DAY,
    )
    write(p, [initial, reminder, amended])
    stream.sync(app)
    assert quiet.tick(app, now=NOW + DAY)["focus"]["topic"] == amended["topic"]
