"""The scheduler operates on the same private SQLite workspace as the personal UI."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from contextdock import assistant, cli, goals, reminders, secretary, stream
from contextdock.secretary_clock import advance

START = datetime(2024, 1, 31, 1, tzinfo=UTC)
DAY = timedelta(days=1)
PARAMS = {
    "title": "供应商续约",
    "topic": "供应商",
    "why": "我担心费用超标，优先锁定上限",
    "next": "复核报价",
    "constraint": "除非书面确认，否则不签约",
    "at": "2024-01-31T09:00",
    "zone": "+08:00",
    "every": "month",
}


@pytest.fixture
def app(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        yield store


def track(store, **updates):
    return secretary.track(store, **(PARAMS | updates), now=START - DAY)["intent"]


def review(store, when=START):
    (only,) = secretary.tick(store, now=when)["reviews"]
    return only


def learn(app, start=START - 3 * DAY, value="remind", prefix="week"):
    for i in range(3):
        result = secretary.choose(app, "供应商", value, f"{prefix}{i}", now=start + i * DAY)
    return result["preference"]


def test_no_implicit_subscription_or_project_leak(app, tmp_path):
    assert secretary.tick(app) == {"reviews": []}
    assert secretary.overview(app) == {"intents": [], "reviews": []}
    with app._transaction() as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE 'secretary_%'"
        ).fetchall()
    with (
        closing(assistant.workspace(tmp_path, tmp_path / "project")) as project,
        pytest.raises(ValueError),
    ):
        track(project)


@pytest.mark.parametrize(
    ("cadence", "due"),
    [
        ("hour", "2024-01-31T02:00:00+00:00"),
        ("day", "2024-02-01T01:00:00+00:00"),
        ("week", "2024-02-07T01:00:00+00:00"),
        ("month", "2024-02-29T01:00:00+00:00"),
        ("year", "2025-01-31T01:00:00+00:00"),
    ],
)
def test_local_anchor_across_cadences(app, cadence, due):
    track(app, every=cadence)
    assert not secretary.tick(app, now=START - timedelta(microseconds=1))["reviews"]
    assert review(app)["decision"] == "brief"
    assert secretary.show(app, 1)["intent"]["next_at"] == due
    assert not reminders.list_items(app)


def test_monthly_and_annual_no_drift_after_sleep_and_restart(app, tmp_path):
    track(app)
    review(app)
    with closing(assistant.workspace(None, tmp_path / "home")) as second:
        assert review(second, START + 29 * DAY)["skipped"] == 0
        assert secretary.show(second, 1)["intent"]["next_at"] == "2024-03-31T01:00:00+00:00"
        late = review(second, datetime(2030, 2, 28, 1, tzinfo=UTC))
        assert late["skipped"] == 71 and "不签约" in late["summary"]
        assert not secretary.tick(second, now=datetime(2030, 2, 28, 1, tzinfo=UTC))["reviews"]
    annual = PARAMS | {"at": "2024-02-29T09:00", "every": "year"}
    assert advance(annual, datetime(2027, 3, 1, tzinfo=UTC)) == (
        4,
        datetime(2028, 2, 29, 1, tzinfo=UTC),
    )


def test_dst_gap_and_fold_fire_once_and_restore_original_hour(app):
    try:
        ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:
        pytest.skip("Timezone database not installed")
    track(app, every="day", zone="America/New_York", at="2024-03-10T02:30")
    assert (
        review(app, datetime(2024, 3, 10, 7, 30, tzinfo=UTC))["scheduled"]
        == "2024-03-10T07:30:00+00:00"
    )
    assert secretary.show(app, 1)["intent"]["next_at"] == "2024-03-11T06:30:00+00:00"
    secretary.change(app, 1, 1, changes={"at": "2024-11-03T01:30"})
    review(app, datetime(2024, 11, 3, 5, 30, tzinfo=UTC))
    assert not secretary.tick(app, now=datetime(2024, 11, 3, 6, 30, tzinfo=UTC))["reviews"]
    assert secretary.show(app, 1)["intent"]["next_at"] == "2024-11-04T06:30:00+00:00"


def test_retries_and_concurrent_workers(app, tmp_path):
    assert track(app, policy="remind", request_id="client-1") == track(
        app, policy="remind", request_id="client-1"
    )
    with pytest.raises(ValueError):
        track(app, request_id="client-1", title="changed")

    def concurrent(_):
        with closing(assistant.workspace(None, tmp_path / "home")) as second:
            return secretary.tick(second, now=START)["reviews"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(len(x) for x in pool.map(concurrent, range(8))) == 1
    assert len(reminders.list_items(app)) == 1


def test_reminder_delivery_cancellation_and_new_next_step(app, monkeypatch):
    track(app, policy="remind")
    first = review(app)
    monkeypatch.setattr(reminders, "_now", lambda: START + timedelta(seconds=6))
    pending = reminders.due_since(app, reminders._stamp(START))[1]
    assert [r["id"] for r in pending] == [first["todo_id"]]
    assert reminders.ttl_remaining(app, first["todo_id"]) > 0
    second = review(app, START + 29 * DAY)
    assert second["todo_id"] == first["todo_id"]
    with pytest.raises(ValueError, match="closed"):
        secretary.acknowledge(app, 1, 1, first["id"])
    secretary.acknowledge(app, 1, 1, second["id"])
    assert not reminders.ttl_remaining(app, first["todo_id"])
    third = review(app, START + 60 * DAY)
    assert third["todo_id"] != first["todo_id"]
    secretary.change(app, 1, 1, changes={"next": "改为核对终止条款"})
    assert all(item["done"] for item in reminders.list_items(app))
    with pytest.raises(ValueError, match="revision is 2"):
        secretary.acknowledge(app, 1, 1, third["id"])
    info = secretary.show(app, 1)
    assert info["intent"]["constraint"] == PARAMS["constraint"]
    assert info["history"][-1]["snapshot"]["next"] == PARAMS["next"]
    assert {"field": "why", "cue": "concern"} in info["cues"]


def test_goal_progress_and_archive_stop_notifications_without_copying_bodies(app):
    goal = goals.create(
        app,
        title="Private",
        request_id="goal",
        steps=[
            {"title": "Sensitive", "due_at": START.isoformat()},
            {"title": "Expenses", "due_at": None},
        ],
    )
    track(app, policy="remind", goal_id=goal["id"])
    first = review(app)
    assert "Sensitive" not in first["summary"] and "已到期 1" in first["summary"]
    reminders.set_done(app, item_id=goal["items"][0], done=True)
    assert "1/2" in review(app, START + 29 * DAY)["summary"]
    reminders.remove(app, item_id=goal["items"][1])
    last = review(app, START + 60 * DAY)
    assert last["reason"] == "goal_changed" and not last["todo_id"]
    assert all(t["done"] for t in reminders.list_items(app))


def test_preference_votes_need_different_days_and_respond_to_reversal(app):
    for i in range(9):
        secretary.choose(app, "供应商", "remind", str(i), now=START - 4 * DAY)
    assert secretary.preference(app, "供应商", now=START)["preference"]["origin"] == "unknown"
    inferred = learn(app)
    assert inferred["origin"] == "inferred" and inferred["evidence_count"] == 12
    assert learn(app) == inferred
    with pytest.raises(ValueError):
        secretary.choose(app, "供应商", "brief", "week0", now=START)
    track(app, policy="adaptive", every="day")
    assert review(app)["decision"] == "remind"
    secretary.choose(app, "供应商", "brief", "switch", now=START + DAY)
    assert secretary.show(app, 1, now=START + DAY)["preference"]["origin"] == "changing"
    assert review(app, START + DAY)["decision"] == "brief"
    assert reminders.list_items(app)[0]["done"]
    assert learn(app, START + 2 * DAY, "brief", "switch")["value"] == "brief"
    assert secretary.forget_preference(app, "供应商")["deleted"] == 16
    assert secretary.preference(app, "供应商")["preference"]["evidence_count"] == 0


def test_old_signals_do_not_authorize_reminders_and_owner_correction_wins(app):
    learn(app)
    track(app, policy="adaptive", every="year")
    assert review(app, START + 366 * DAY)["decision"] == "brief"
    secretary.choose(app, "供应商", "remind", "explicit", explicit=True, now=START + 367 * DAY)
    conflicting = learn(app, START + 370 * DAY, "brief", "switch")
    assert conflicting["possible_change"] and conflicting["origin"] == "explicit"
    assert review(app, START + 731 * DAY)["decision"] == "remind"
    secretary.choose(app, "供应商", "brief", "corrected", explicit=True, now=START + 732 * DAY)
    assert review(app, START + 1096 * DAY)["decision"] == "brief"
    assert secretary.forget_preference(app, "供应商", source="corrected")["deleted"] == 1


def test_live_feedback_can_silence_inferred_interruptions(app):
    learn(app)
    track(app, policy="adaptive", every="day")
    with stream.transaction(app, write=True) as db:
        for action in ("snooze", "dismiss"):
            db.execute(
                "INSERT INTO stream_feedback(key,topic,kind,action,at,sources) VALUES('a','供应商','test',?,?,',1,')",
                (action, START.isoformat()),
            )
    assert review(app)["reason"] == "recent_dismissals"
    assert review(app, START + 31 * DAY)["decision"] == "remind"


def test_web_transitions_owner_review_and_untrusted_fields(app):
    api = lambda key, **data: secretary.web(app, "secretary_" + key, data)
    with pytest.raises(ValueError):
        api("track", **PARAMS, now=START)
    api("track", **PARAMS, policy="review")
    assert api("list")["intents"][0]["state"] == "active"
    assert review(app)["reason"] == "owner_review_required"
    api("state", id=1, revision=1, state="paused")
    assert not secretary.tick(app, now=START + 365 * DAY)["reviews"]
    api("revise", id=1, revision=2, why="重新确认")
    api("state", id=1, revision=3, state="active")
    assert "重新确认" in review(app, START + 365 * DAY)["summary"]
    api("state", id=1, revision=4, state="stopped")
    with pytest.raises(ValueError):
        api("state", id=1, revision=5, state="active")
    assert not api("show", id=1)["intent"]["next_at"]


@pytest.mark.parametrize(
    "update",
    [
        {"every": "minute"},
        {"zone": "../etc"},
        {"at": "2024-02-30T23:59"},
        {"goal_id": True},
        {"policy": "send"},
        {"next": "a" * 241},
        {"title": " "},
        {"at": None},
        {"zone": "+24:00"},
    ],
)
def test_invalid_inputs_fail_closed(app, update):
    with pytest.raises(ValueError):
        track(app, **update)


def test_cli_reopen_and_timezone(tmp_path, capsys):
    def run(*argv):
        assert cli.main(["--home", str(tmp_path), "secretary", *argv]) == 0
        return json.loads(capsys.readouterr().out)

    run(
        "track",
        "New",
        "--why",
        "Cost",
        "--next",
        "Quote",
        "--at",
        "2024-01-31T09:00",
        "--zone",
        "+08:00",
        "--every",
        "month",
        "--policy",
        "adaptive",
    )
    run("choose", "New", "remind", "--source", "s", "--explicit")
    assert run("tick")["reviews"][0]["reason"] == "explicit"
    assert run("show", "1")["intent"]["zone"] == "+08:00"
    assert run("stop", "1", "--revision", "1")["intent"]["state"] == "stopped"


def test_assistant_local_edits_and_revocable_mobile_read(app, monkeypatch):
    def call(key, local=False, **data):
        return assistant.mutate(app, "/api/personal/secretary_" + key, data, "owner", local=local)

    call("track", local=True, **PARAMS)
    with pytest.raises(ValueError):
        call("list")
    stream.configure(app, mobile="on")
    assert call("list")["intents"][0]["title"] == PARAMS["title"]
    assert call("show", id=1)["intent"]["id"] == 1
    for key, data in [
        ("track", PARAMS),
        ("revise", {"id": 1, "revision": 1, "why": "changed"}),
        ("state", {"id": 1, "revision": 1, "state": "done"}),
        ("choose", {"topic": "P", "value": "remind", "source": "a"}),
        ("ack", {"id": 1, "revision": 1, "review_id": 1}),
    ]:
        with pytest.raises(ValueError):
            call(key, **data)
    monkeypatch.setattr(reminders, "_now", lambda: START)
    assert stream.cycle(app)["secretary"]["reviews"][0]["intent_id"] == 1
    assert "secretary" not in stream.cycle(app)
    stream.configure(app, mobile="off")
    with pytest.raises(ValueError):
        call("show", id=1)
    assert call("state", local=True, id=1, revision=1, state="done")["intent"]["state"] == "done"


def test_transfer_continuity_without_external_reauthorization(app, tmp_path):
    from contextdock import backup

    goal = goals.create(app, title="Goal", steps=[{"title": "Go", "due_at": None}], request_id="g")
    learn(app)
    track(app, policy="adaptive", request_id="stable", goal_id=goal["id"])
    secretary.change(app, 1, 1, changes={"why": "控制成本"})
    review(app)
    current = review(app, START + 29 * DAY)
    track(app, title="Completed")
    secretary.change(app, 2, 1, state="done")
    stream.configure(app, mobile="on")
    archive = tmp_path / "private"
    target = tmp_path / "other"
    assert backup.create(tmp_path / "home", archive)["intentions"] == 2
    backup.restore(target, archive)
    with pytest.raises(ValueError, match="already exists"):
        backup.restore(target, archive)
    with closing(assistant.workspace(None, target)) as clone:
        assert secretary.show(clone, 1) == secretary.show(app, 1)
        assert not stream.allowed(clone, False)
        assert not stream.sources(clone)
        assert secretary.show(clone, 2)["intent"]["state"] == "done"
        assert (
            track(clone, policy="adaptive", request_id="stable", goal_id=goal["id"])["revision"]
            == 2
        )
        assert not secretary.tick(clone, now=START + 29 * DAY)["reviews"]
        assert review(clone, START + 60 * DAY)["todo_id"] == current["todo_id"]
        assert track(clone, title="New")["id"] == 3
        with clone._transaction() as db:
            assert not db.execute("SELECT * FROM dispatches").fetchall()
            assert not db.execute("SELECT * FROM tasks").fetchall()


@pytest.mark.parametrize(
    "corrupt",
    [
        "UPDATE secretary_reviews SET todo_id=1",
        "UPDATE secretary_intents SET config='{}'",
        "DELETE FROM secretary_history",
        "UPDATE secretary_intents SET revision=10",
        "UPDATE secretary_intents SET next_at=NULL",
        "UPDATE secretary_reviews SET decision='send'",
    ],
)
def test_invalid_history_rejected_before_restore(app, tmp_path, corrupt):
    import sqlite3

    from contextdock import backup

    reminders.add(app, title="Unrelated", request_id="unrelated")
    track(app, policy="remind")
    review(app)
    archive = tmp_path / "private"
    backup.create(tmp_path / "home", archive)
    with closing(sqlite3.connect(archive)) as db:
        db.execute(corrupt)
        db.commit()
    with pytest.raises(ValueError):
        backup.restore(tmp_path / "new", archive)
    assert not (tmp_path / "new" / "personal" / "assistant.sqlite3").exists()


def test_multi_year_replay(tmp_path):
    from examples.secretary_year import replay

    result = replay(tmp_path)
    assert result["state"] == "done"
    assert len(result["timeline"]) == 9
    assert result["owner_choices"] == 7


def test_live_evidence_changes_do_not_leave_quotes_in_backup(app, tmp_path):
    from contextdock import backup

    source = tmp_path / "source.json"
    source.write_text(
        json.dumps(
            [
                {
                    "key": "a",
                    "topic": "供应商",
                    "at": datetime.now(UTC).isoformat(),
                    "title": "Owner",
                    "text": "我担心供应商报价过高，内部编号 privateX345",
                }
            ]
        ),
        encoding="utf8",
    )
    digest = stream.connect(app, "jsonl", source)["digest"]
    ident = stream.connect(app, "jsonl", source, digest)["id"]
    track(app)
    context = secretary.show(app, 1)["context"]
    assert context and context[0]["kind"] == "concern"
    review(app)
    stream.disconnect(app, ident)
    assert secretary.show(app, 1)["context"] == []
    file = tmp_path / "transfer.contextdock"
    backup.create(tmp_path / "home", file)
    assert b"privateX345" not in file.read_bytes()


@pytest.mark.parametrize("action", ["complete", "delete"])
def test_todo_completion_closes_only_this_reminder_and_survives_restore(app, tmp_path, action):
    from contextdock import backup

    track(app, every="day", policy="remind")
    first = review(app)
    if action == "complete":
        reminders.set_done(app, item_id=first["todo_id"], done=True)
    else:
        reminders.remove(app, item_id=first["todo_id"])
    assert not secretary.overview(app)["reviews"][0]["open"]
    assert not secretary.show(app, 1)["reviews"][0]["open"]
    with pytest.raises(ValueError, match="closed"):
        secretary.acknowledge(app, 1, 1, first["id"])
    backup.create(tmp_path / "home", tmp_path / "snapshot")
    backup.restore(tmp_path / "restored", tmp_path / "snapshot")
    with closing(assistant.workspace(None, tmp_path / "restored")) as clone:
        assert not secretary.show(clone, 1)["reviews"][0]["open"]
        second = review(clone, START + DAY)
        assert second["todo_id"] != first["todo_id"]
        assert [x["id"] for x in reminders.list_items(clone) if not x["done"]] == [
            second["todo_id"]
        ]
        with pytest.raises(ValueError):
            reminders.set_done(clone, item_id=first["todo_id"], done=False)


def test_undo_latest_reminder_reuses_one_row_and_pause_cancels_it(app):
    track(app, every="day", policy="remind")
    first = review(app)
    secretary.acknowledge(app, 1, 1, first["id"])
    reminders.set_done(app, item_id=first["todo_id"], done=False)
    assert secretary.show(app, 1)["reviews"][0]["open"]
    assert review(app, START + DAY)["todo_id"] == first["todo_id"]
    assert len(reminders.list_items(app)) == 1
    secretary.change(app, 1, 1, state="paused")
    assert reminders.list_items(app)[0]["done"]
    with pytest.raises(ValueError, match="no longer current"):
        reminders.set_done(app, item_id=first["todo_id"], done=False)


def test_todo_edits_cannot_replace_an_owner_review(app):
    track(app, every="day", policy="review")
    first = review(app)
    reminders.set_done(app, item_id=first["todo_id"], done=True)
    assert secretary.show(app, 1)["reviews"][0]["open"]
    secretary.acknowledge(app, 1, 1, first["id"])
    with pytest.raises(ValueError, match="no longer current"):
        reminders.set_done(app, item_id=first["todo_id"], done=False)


@pytest.mark.parametrize("action", ["forget", "forget_one", "quiet", "mixed"])
def test_withdrawn_adaptive_preference_cancels_private_alert_immediately(
    app, monkeypatch, tmp_path, action
):
    from test_reminders import service

    from contextdock import backup

    now = START
    monkeypatch.setattr(reminders, "_now", lambda: now)
    push, sender = service(app)
    track(app, every="day", policy="adaptive")
    track(app, every="day", policy="remind")
    track(app, every="day", policy="review")
    if action == "mixed":
        learn(app)
    else:
        secretary.choose(app, "供应商", "remind", "one", explicit=True)
    scheduled = secretary.tick(app)["reviews"]
    item = scheduled[0]["todo_id"]
    now += timedelta(seconds=1)
    if action in ("forget", "forget_one"):
        secretary.forget_preference(app, "供应商", source="one" if action == "forget_one" else None)
    else:
        secretary.choose(app, "供应商", "brief", "two", explicit=action == "quiet")
    assert not secretary.show(app, 1)["reviews"][0]["open"]
    assert not reminders.ttl_remaining(app, item)
    now += timedelta(seconds=5)
    push.poll()
    assert {msg["todo_id"] for _, msg, _ in sender.messages} == {
        s["todo_id"] for s in scheduled[1:]
    }
    assert not reminders.ttl_remaining(app, item)
    backup.create(tmp_path / "home", tmp_path / "snapshot")
    backup.restore(tmp_path / "restored", tmp_path / "snapshot")
    with closing(assistant.workspace(None, tmp_path / "restored")) as clone:
        with pytest.raises(ValueError, match="no longer current"):
            reminders.set_done(clone, item_id=item, done=False)
        assert secretary.tick(clone, now=START + DAY)["reviews"][0]["decision"] == "brief"


def test_reused_reminder_delivers_once_for_each_new_slot_even_after_migration(
    app, monkeypatch, tmp_path
):
    from test_reminders import service

    from contextdock import backup

    now = START
    monkeypatch.setattr(reminders, "_now", lambda: now)
    track(app, every="day", policy="remind")
    push, sender = service(app)
    item = review(app)["todo_id"]
    now += timedelta(seconds=6)
    push.poll()
    assert len(sender.messages) == 1
    backup.create(tmp_path / "home", tmp_path / "snapshot")
    backup.restore(tmp_path / "restored", tmp_path / "snapshot")
    with closing(assistant.workspace(None, tmp_path / "restored")) as clone:
        push, sender = service(clone)
        for days in (1, 2, 8):
            now = START + DAY * days
            current = review(clone, now)
            assert current["todo_id"] == item
            assert reminders.list_items(clone)[0]["due_at"] == reminders._stamp(
                now + timedelta(seconds=5)
            )
            now += timedelta(seconds=6)
            push.poll()
            push.poll()
        assert [msg["todo_id"] for _, msg, _ in sender.messages] == [item, item, item]
        assert len(reminders.list_items(clone)) == 1
    backup.create(tmp_path / "restored", tmp_path / "second")
