"""Private delegation and reconciliation against a live, changeable calendar."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, autonomy, backup, reminders, secretary, stream

NOW = datetime(2032, 3, 14, 8, tzinfo=UTC)
HOUR = timedelta(hours=1)
WINDOW = {
    "minutes": 45,
    "window_start": "09:00",
    "window_end": "18:00",
    "deadline": "2032-03-14T18:00:00Z",
}


@pytest.fixture
def app(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        yield store


def track(store, title="Registration", **kwargs):
    return secretary.track(
        store,
        title=title,
        why="Preserve the option",
        next="Check dates",
        constraint="Never sign or pay",
        zone="UTC",
        every="month",
        at="2032-03-14T20:00",
        now=NOW,
        **kwargs,
    )["intent"]


def plan(app, ident=1, revision=1, **kwargs):
    return autonomy.grant(app, ident, revision, now=NOW, **(WINDOW | kwargs))["grant"]


def calendar(path, end):
    path.write_text(
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nDTSTART:20320314T090000Z\n"
        "SUMMARY:Private appointment\n"
        + (f"DTEND:20320314T{end}0000Z\n" if end else "")
        + "END:VEVENT\nEND:VCALENDAR\n",
        encoding="utf-8",
    )


def connect(app, path):
    preview = stream.connect(app, "calendar", path)
    return stream.connect(app, "calendar", path, preview["digest"])["id"]


def first(app):
    return autonomy.overview(app)["grants"][0]


def test_calendar_conflicts_reschedule_without_duplication_restart_revoke(app, tmp_path):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    connect(app, path)
    block = plan(app)
    assert block["state"] == "planned" and block["start"] == (NOW + 2 * HOUR).isoformat()
    assert block["end"] == (NOW + 2 * HOUR + timedelta(minutes=45)).isoformat()
    assert block["evidence"] == ["signal:1@1"]
    assert block["reason"] == "conflict_resolved"
    assert "Private appointment" not in str(autonomy.overview(app))
    assert autonomy.tick(app, now=NOW)["changes"] == []
    assert plan(app) == block
    assert len(autonomy.overview(app)["history"]) == 1
    calendar(path, 11)
    with closing(assistant.workspace(None, tmp_path / "home")) as other:
        stream.sync(other)
        updated = autonomy.tick(other, now=NOW)["changes"][0]
        assert updated["start"] == (NOW + 3 * HOUR).isoformat()
        assert updated["todo_id"] == block["todo_id"]
        assert updated["evidence"] == ["signal:1@2"]
    assert len(reminders.list_items(app)) == 1
    assert reminders.list_items(app)[0]["due_at"] == "2032-03-14T11:00:00.000Z"
    assert autonomy.finish(app, block["id"], now=NOW)["grant"]["state"] == "revoked"
    assert not reminders.list_items(app)
    assert not autonomy.tick(app, now=NOW)["changes"]
    assert first(app)["start"] is None
    assert "DTEND:20320314T110000Z" in path.read_text()


def test_stale_calendar_pauses_then_recovers_and_revocation_stops(app, tmp_path):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    source = connect(app, path)
    block = plan(app)
    path.unlink()
    stream.sync(app)
    autonomy.tick(app, now=NOW)
    assert first(app)["reason"] == "calendar_unavailable"
    assert not reminders.list_items(app)
    calendar(path, 12)
    stream.sync(app)
    autonomy.tick(app, now=NOW)
    assert first(app)["todo_id"] == block["todo_id"]
    assert first(app)["start"] == (NOW + 4 * HOUR).isoformat()
    stream.disconnect(app, source)
    autonomy.tick(app, now=NOW)
    assert first(app)["state"] == "stale"
    assert first(app)["evidence"] == []
    assert not reminders.list_items(app)
    connect(app, path)
    assert autonomy.tick(app, now=NOW)["changes"] == []


def test_unknown_duration_no_optimistic_assumption(app, tmp_path):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, None)
    connect(app, path)
    assert plan(app)["reason"] == "no_slot"
    assert not reminders.list_items(app)
    calendar(path, 15)
    stream.sync(app)
    assert autonomy.tick(app, now=NOW)["changes"][0]["state"] == "planned"


def test_prioritize_conflicting_requests_and_refuse_to_interrupt_started_work(app):
    track(app)
    track(app, "Family")
    track(app, "Deadline")
    a = plan(app, priority=1, calendar_free=True)
    b = plan(app, 2, priority=4, calendar_free=True)
    assert b["start"] == a["start"]
    assert autonomy.overview(app)["grants"][1]["start"] == b["end"]
    new = autonomy.grant(app, 3, 1, now=NOW + HOUR, priority=5, calendar_free=True, **WINDOW)[
        "grant"
    ]
    assert new["start"] == b["end"]
    assert autonomy.overview(app)["grants"][1]["start"] == a["start"]
    assert len(reminders.list_items(app)) == 3


def test_private_preference_changes_amend_future_block(app):
    track(app)
    secretary.choose(app, "Registration", "afternoon", "owner-1", explicit=True, now=NOW)
    first_block = plan(app, calendar_free=True)
    assert first_block["start"] == (NOW + 4 * HOUR).isoformat()
    secretary.choose(app, "Registration", "morning", "owner-2", explicit=True, now=NOW)
    changed = autonomy.tick(app, now=NOW)["changes"][0]
    assert changed["start"] == (NOW + HOUR).isoformat()
    assert changed["todo_id"] == first_block["todo_id"]
    assert len(reminders.list_items(app)) == 1


@pytest.mark.parametrize("event", ["paused", "done", "stopped", "changed"])
def test_any_intent_revision_cancels_the_grant(app, event):
    track(app)
    plan(app, calendar_free=True)
    if event == "changed":
        secretary.change(app, 1, 1, changes={"next": "Wait for instructions"}, now=NOW)
    else:
        secretary.change(app, 1, 1, state=event, now=NOW)
    assert first(app)["state"] == "stale"
    assert not reminders.list_items(app)
    with pytest.raises(ValueError, match="revision"):
        plan(app, calendar_free=True)


@pytest.mark.parametrize("status", ["waiting", "blocked"])
def test_unresolved_checkpoint_cannot_trigger_action(app, status):
    track(app)
    secretary.checkpoint(app, 1, 1, status=status, outcome="Await the office", next="Hold", now=NOW)
    block = plan(app, revision=2, calendar_free=True)
    assert block["state"] == "review" and block["reason"] == status
    assert not reminders.list_items(app)


def test_owner_review_not_automated(app):
    track(app, policy="review")
    assert plan(app, calendar_free=True)["reason"] == "owner_review"
    assert not reminders.list_items(app)


def test_incomplete_block_escalates_and_is_not_silently_reissued(app):
    track(app)
    plan(app, calendar_free=True)
    assert autonomy.tick(app, now=NOW + 2 * HOUR)["changes"][0]["reason"] == "missed"
    assert not reminders.list_items(app)
    assert not autonomy.tick(app, now=NOW + 3 * HOUR)["changes"]
    assert autonomy.tick(app, now=NOW + 10 * HOUR)["changes"][0]["state"] == "expired"


def test_todo_done_does_not_finish_intent(app):
    track(app)
    block = plan(app, calendar_free=True)
    reminders.set_done(app, item_id=block["todo_id"], done=True)
    assert first(app)["state"] == "done"
    with pytest.raises(ValueError):
        reminders.set_done(app, item_id=block["todo_id"], done=False)
    assert secretary.show(app, 1)["intent"]["state"] == "active"
    assert not autonomy.tick(app, now=NOW)["changes"]


def test_duplicate_delegation_threads_and_no_calendar_without_opt_in(app):
    track(app)
    with pytest.raises(ValueError, match="calendar"):
        plan(app)
    with ThreadPoolExecutor(4) as workers:
        results = list(workers.map(lambda _: plan(app, calendar_free=True), range(5)))
    assert {x["todo_id"] for x in results} == {1}
    with pytest.raises(ValueError, match="Revoke"):
        plan(app, minutes=60, calendar_free=True)
    assert len(autonomy.overview(app)["history"]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        {"minutes": True},
        {"priority": 0},
        {"priority": False},
        {"window_start": "19:30"},
        {"window_start": "09:60"},
        {"minutes": 181},
        {"calendar_free": "yes"},
        {"deadline": "2032-03-14T14:00"},
        {"deadline": "2032-10-12T10:00Z"},
        {"deadline": 34},
        {"not_before": "2032-03-14T18:00Z"},
    ],
)
def test_invalid_scope(app, bad):
    track(app)
    with pytest.raises(ValueError):
        plan(app, **({"calendar_free": True} | bad))
    assert not autonomy.overview(app)["grants"]


def test_web_rejects_extended_capabilities(app):
    track(app)
    with pytest.raises(ValueError):
        autonomy.web(app, "autonomy_grant", {"id": 1, "revision": 1, "send": True, **WINDOW})
    with pytest.raises(ValueError):
        autonomy.web(app, "autonomy_dispatch", {})
    assert not reminders.list_items(app)


def test_migration_withdraws_only_interim_blocks(app, tmp_path):
    track(app)
    reminders.add(app, title="Take water", request_id="home")
    grant = plan(app, calendar_free=True)
    archive = tmp_path / "backup"
    destination = tmp_path / "away"
    backup.create(tmp_path / "home", archive)
    backup.restore(destination, archive)
    assert len(reminders.list_items(app)) == 2
    with closing(assistant.workspace(None, destination)) as clone:
        assert [x["title"] for x in reminders.list_items(clone)] == ["Take water"]
        assert not autonomy.overview(clone)["grants"]
        assert plan(clone, calendar_free=True)["todo_id"] > grant["todo_id"]


def test_real_cli_and_automatic_stream_cycle(tmp_path, monkeypatch, capsys):
    import json

    from contextdock import cli

    monkeypatch.setattr(reminders, "_now", lambda: NOW)

    def call(*args):
        assert cli.main(["--home", str(tmp_path / "local"), *args]) == 0
        return json.loads(capsys.readouterr().out)

    path = tmp_path / "work.ics"
    calendar(path, 10)
    digest = call("stream", "connect", "calendar", str(path))["digest"]
    call("stream", "connect", "calendar", str(path), "--confirm", digest)
    i = call(
        "secretary",
        "track",
        "课程续期",
        "--why",
        "要保留名额",
        "--next",
        "先问报名时间",
        "--at",
        "2032-03-14T20:00",
        "--zone",
        "UTC",
        "--every",
        "month",
    )
    assert i["intent"]["revision"] == 1
    block = call(
        "autonomy",
        "grant",
        "1",
        "--revision",
        "1",
        "--deadline",
        "2032-03-14T18:00+00:00",
        "--minutes",
        "45",
        "--not-before",
        "2032-03-14T09:00+00:00",
    )["grant"]
    assert block["start"] == "2032-03-14T10:00:00+00:00"
    calendar(path, 11)
    call("stream", "sync")
    assert call("autonomy", "list")["grants"][0]["state"] == "review"
    with closing(assistant.workspace(None, tmp_path / "local")) as other:
        assert not reminders.list_items(other)
        assert (
            stream.cycle(other)["autonomy"]["changes"][0]["start"] == (NOW + 3 * HOUR).isoformat()
        )
    assert call("autonomy", "tick") == {"changes": []}
    assert call("autonomy", "revoke", "1")["grant"]["state"] == "revoked"


def test_api_is_desktop_only_even_when_streams_are_mobile(app, monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    track(app)
    stream.configure(app, mobile="on")
    path = "/api/personal/autonomy_grant"
    data = {"id": 1, "revision": 1, "calendar_free": True, **WINDOW}
    with pytest.raises(ValueError):
        assistant.mutate(app, path, data, "phone", local=False)
    assert assistant.mutate(app, path, data, "desktop", local=True)["grant"]["state"] == "planned"
    assert (
        assistant.mutate(
            app, "/api/personal/autonomy_done", {"grant_id": 1}, "desktop", local=True
        )["grant"]["state"]
        == "done"
    )
    with pytest.raises(ValueError):
        autonomy.finish(app, 1, now=NOW)


def test_google_event_duration_and_timeout_escalation(app, tmp_path, monkeypatch):
    from contextdock import collector, google_source

    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    path = tmp_path / "private.jsonl"
    event = {
        "id": "appointment",
        "summary": "Owner's confidential appointment",
        "start": {"dateTime": "2032-03-14T17:00:00+08:00"},
        "end": {"dateTime": "2032-03-14T18:25:00+08:00"},
    }

    def fake_fetch(args, deadline):
        yield google_source.calendar_record(event, "Asia/Shanghai")

    monkeypatch.setattr(collector, "_ical", fake_fetch)
    assert (
        collector.main(
            ["ical", "--out", str(path), "--host", "calendar.example", "--feed-env", "CD_FEED"]
        )
        == 0
    )
    connect(app, path)
    track(app)
    block = plan(app)
    assert block["start"] == "2032-03-14T10:25:00+00:00"
    assert block["reason"] == "conflict_resolved"
    assert "confidential" not in str(block)
    assert "confidential" not in str(reminders.list_items(app))


def test_calendar_conflict_after_work_starts_needs_owner(app, tmp_path, monkeypatch):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    connect(app, path)
    plan(app)
    monkeypatch.setattr(reminders, "_now", lambda: NOW + 2 * HOUR)
    calendar(path, 11)
    stream.sync(app)
    assert first(app)["reason"] == "active_conflict"
    assert not autonomy.tick(app, now=NOW + 3 * HOUR)["changes"]
    assert not reminders.list_items(app)


def test_year_without_update_cannot_trigger_action(app):
    track(app)
    later = NOW + 370 * 24 * HOUR
    block = autonomy.grant(
        app,
        1,
        1,
        now=later,
        calendar_free=True,
        **(WINDOW | {"deadline": (later + 12 * HOUR).isoformat()}),
    )["grant"]
    assert block["state"] == "review" and block["reason"] == "year_without_update"
    assert not reminders.list_items(app)


def test_deleting_focus_todo_revokes_instead_of_reporting_success(app):
    track(app)
    block = plan(app, calendar_free=True)
    reminders.remove(app, item_id=block["todo_id"])
    assert first(app)["state"] == "revoked"
    assert first(app)["reason"] == "todo_removed"
    assert not autonomy.tick(app, now=NOW)["changes"]
    assert not reminders.list_items(app)


@pytest.mark.parametrize("offset,reason", [(9, "active_conflict"), (45, "missed"), (60, "missed")])
def test_calendar_outage_during_or_after_work_does_not_repeat(
    app, tmp_path, monkeypatch, offset, reason
):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    connect(app, path)
    assert plan(app)["start"] == "2032-03-14T10:00:00+00:00"
    interrupted = NOW + 2 * HOUR + timedelta(minutes=offset)
    monkeypatch.setattr(reminders, "_now", lambda: interrupted)
    path.unlink()
    stream.sync(app)
    assert first(app)["reason"] == reason
    assert not reminders.list_items(app)
    monkeypatch.setattr(reminders, "_now", lambda: NOW + 3 * HOUR)
    calendar(path, 10)
    stream.sync(app)
    assert autonomy.tick(app)["changes"] == []
    assert first(app)["state"] == "review"
    assert first(app)["reason"] == reason
    assert not reminders.list_items(app)


def test_empty_calendar_changes_scope_at_connect_without_tick(app, tmp_path):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    connect(app, path)
    assert plan(app)["state"] == "planned"
    empty = tmp_path / "empty.ics"
    empty.write_text("BEGIN:VCALENDAR\nEND:VCALENDAR\n")
    connect(app, empty)
    assert first(app)["state"] == "stale"
    assert first(app)["reason"] == "calendar_scope_changed"
    assert not reminders.list_items(app)
    stream.sync(app)
    assert not autonomy.tick(app, now=NOW)["changes"]


def _ics(path, fields):
    path.write_text(
        "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:1\nSUMMARY:Seminar\n"
        + fields
        + "\nEND:VEVENT\nEND:VCALENDAR\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize("end", ["", "\nDTEND;VALUE=DATE:20320315", "\nDURATION:P1D"])
def test_ics_all_day_uses_work_zone_and_exclusive_end(app, tmp_path, monkeypatch, end):
    before = NOW - 12 * HOUR
    monkeypatch.setattr(reminders, "_now", lambda: before)
    secretary.track(
        app,
        title="Clinic",
        why="Get an appointment",
        next="Call the office",
        zone="Asia/Shanghai",
        every="month",
        at="2032-03-15T20:00",
        now=before,
    )
    path = tmp_path / "work.ics"
    _ics(path, "DTSTART;VALUE=DATE:20320314" + end)
    connect(app, path)
    block = autonomy.grant(
        app,
        1,
        1,
        now=before,
        minutes=45,
        window_start="06:30",
        window_end="08:00",
        deadline="2032-03-15T08:00:00+08:00",
    )["grant"]
    assert block["start"] == "2032-03-14T22:30:00+00:00"
    assert block["evidence"] == ["signal:1@1"]
    # A new floating event on that next local day withdraws the same alarm
    # immediately, even before reconciliation runs.
    _ics(path, "DTSTART;VALUE=DATE:20320315" + end.replace("20320315", "20320316"))
    stream.sync(app)
    assert first(app)["reason"] == "calendar_changed"
    assert not reminders.list_items(app)


def test_ics_duration_spans_multiple_days_and_recovers(app, tmp_path):
    track(app)
    path = tmp_path / "work.ics"
    _ics(path, "DTSTART:20320313T090000Z\nDURATION:P2D")
    connect(app, path)
    assert plan(app)["reason"] == "no_slot"
    _ics(path, "DTSTART:20320313T090000Z\nDURATION:P1DT1H15M")
    stream.sync(app)
    assert autonomy.tick(app, now=NOW)["changes"][0]["start"] == "2032-03-14T10:15:00+00:00"


@pytest.mark.parametrize(
    "bad",
    [
        "DURATION:PT0S",
        "DURATION:-P1D",
        "DURATION:P1Y",
        "DTEND:20320315T090000Z\nDURATION:PT1H",
        "DTEND;VALUE=DATE:20320315",
    ],
)
def test_malformed_calendar_durations_suspend_planning(app, tmp_path, bad):
    track(app)
    path = tmp_path / "work.ics"
    calendar(path, 10)
    connect(app, path)
    plan(app)
    _ics(path, "DTSTART:20320314T090000Z\n" + bad)
    assert "error" in stream.sync(app)[0]
    assert first(app)["reason"] == "calendar_unavailable"
    assert not reminders.list_items(app)


def test_calendar_description_is_never_an_interval_and_end_only_changes_version(
    app, tmp_path, monkeypatch
):
    from contextdock import stream_sources

    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    track(app)
    path = tmp_path / "timetable.ics"
    body = "Event · 2032-03-14T09:00:00Z → 2032-03-14T09:01:00Z"

    def update(end):
        calendar(path, end)
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "END:VEVENT", f"DESCRIPTION:{body}\nEND:VEVENT"
            ),
            encoding="utf-8",
        )
        return stream_sources.scan("calendar", str(path))[0]

    assert update(10)["text"] == body
    connect(app, path)
    assert plan(app)["start"] == (NOW + 2 * HOUR).isoformat()
    assert update(11)["text"] == body
    stream.sync(app)
    autonomy.tick(app, now=NOW)
    assert first(app)["start"] == (NOW + 3 * HOUR).isoformat()
    assert first(app)["evidence"] == ["signal:1@2"]
    assert "until" not in update(None)
    stream.sync(app)
    autonomy.tick(app, now=NOW)
    assert first(app)["state"] == "review"
    with stream.transaction(app) as db:
        assert db.execute("SELECT COUNT(*) FROM stream_intervals").fetchone()[0] == 0
