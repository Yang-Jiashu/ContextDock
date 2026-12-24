"""Private secretary integration tests with real SQLite stores and local snapshots."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from contextdock import (
    assistant,
    autonomy,
    backup,
    quiet,
    quiet_review,
    reminders,
    secretary,
    stream,
    stream_alerts,
    stream_model,
)

NOW = datetime(2031, 2, 20, tzinfo=UTC)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
TOPIC = "Skybridge"
MODEL = {"model": "test-reviewer", "port": 18789}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    monkeypatch.setattr(stream_model, "_complete", lambda *a: pytest.fail("Unexpected inference"))
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        yield store


def record(age, text, topic=TOPIC):
    return {"at": (NOW - age * DAY).isoformat(), "topic": topic, "text": text}


def write(path, rows):
    path.write_text(json.dumps(rows), encoding="utf-8")


def connect(store, path, rows, kind="jsonl"):
    write(path, rows)
    preview = stream.connect(store, kind, path)
    return stream.connect(store, kind, path, preview["digest"])["id"]


def questions(store, folder):
    return connect(
        store,
        folder / "chat.json",
        [
            record(age, text) | {"role": "user"}
            for age, text in [
                (520, "Can wheelchair users reach Skybridge?"),
                (32, "When is the Skybridge lift inspection?"),
                (5, "What happened at the Skybridge lift inspection?"),
            ]
        ],
        "chat",
    )


def report(age=1):
    return [record(age, "Skybridge lift inspection failed") | {"key": "report"}]


@pytest.fixture
def desk(app, tmp_path):
    questions(app, tmp_path)
    connect(app, tmp_path / "registry.json", [record(12, "Skybridge lift inspection passed")])
    connect(app, tmp_path / "office.json", report())
    quiet.configure(app, enabled=True)
    return app


def candidate(app):
    (card,) = quiet.overview(app, lang="en")["cards"]
    return card


def grant(app):
    return quiet.grant(app, candidate(app)["key"])


def track(store, *, zone="UTC", policy="adaptive", age=25):
    return secretary.track(
        store,
        title="Accessible route",
        topic=TOPIC,
        why="Need step-free access",
        next="Check the lift",
        at="2031-04-01T10:00",
        zone=zone,
        every="month",
        policy=policy,
        now=NOW - age * DAY,
    )["intent"]


def test_disabled_and_attached_project_are_not_subscribed(app, tmp_path):
    assert not quiet.overview(app)["enabled"]
    assert quiet.tick(app, **MODEL)["calls"] == 0
    with app._transaction() as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'quiet_%'").fetchall()
    with (
        closing(assistant.workspace(tmp_path, tmp_path / "project")) as project,
        pytest.raises(ValueError),
    ):
        quiet.configure(project, enabled=True)
    for args in (
        {"enabled": 1},
        {"enabled": True, "forget": True},
        {"enabled": False, "forget": 1},
    ):
        with pytest.raises(ValueError):
            quiet.configure(app, **args)
    for args in ({"limit": True}, {"limit": 0}, {"limit": 11}, {"lang": "fr"}):
        with pytest.raises(ValueError):
            quiet.tick(app, **args)


def test_quiet_web_operations_remain_host_only_even_with_mobile_access(desk):
    stream.configure(desk, mobile="on")
    key = candidate(desk)["key"]

    def web(suffix, local=True, **kwargs):
        return assistant.mutate(
            desk,
            "/api/personal/secretary_quiet" + suffix,
            {"lang": "en", **kwargs},
            None,
            local=local,
        )

    for name in ("", "_set", "_feedback", "_forget", "_grant", "_revoke"):
        with pytest.raises(ValueError, match="computer"):
            web(name, local=False)
    with pytest.raises(ValueError):
        web("_grant", key=key, send=True)
    with pytest.raises(ValueError):
        web("_feedback", key=key, action="dispatch")
    assert web("")["focus"]["key"] == key
    assert web("_feedback", key=key, action="useful")["history"][0]["action"] == "useful"
    result = web("_grant", key=key)
    assert result["cards"][0]["state"] == "handled"
    assert not web("_revoke", grant_id=result["grants"][0]["id"])["grants"]
    assert web("_set", enabled=False)["paused"]
    assert not web("_forget")["paused"]


def test_watch_grant_waits_for_change_and_updates_one_private_task(app, tmp_path):
    questions(app, tmp_path)
    connect(app, tmp_path / "registry.json", [record(12, "Skybridge lift inspection passed")])
    path = tmp_path / "office.json"
    connect(app, path, [])
    quiet.configure(app, enabled=True)
    watch = candidate(app)
    assert watch["state"] == "watch" and watch["kind"] == "interest"
    permission = grant(app)
    assert datetime.fromisoformat(permission["until"]) == NOW + 30 * DAY
    with pytest.raises(ValueError):
        grant(app)
    assert not quiet.tick(app)["focus"] and not reminders.list_items(app)
    write(path, report())
    stream.cycle(app)
    card = candidate(app)
    assert card["state"] == "handled" and len(card["signal"]) == 2
    (todo,) = reminders.list_items(app)
    assert todo["id"] == card["todo_id"] and not todo["done"] and todo["due_at"] is None
    assert TOPIC in todo["title"] and "failed" not in todo["title"]
    write(path, report(0))
    before = path.read_bytes()
    stream.cycle(app)
    assert candidate(app)["todo_id"] == todo["id"]
    assert len(reminders.list_items(app)) == 1 and path.read_bytes() == before
    assert [r["action"] for r in quiet.overview(app)["history"]] == ["updated", "created", "grant"]
    with pytest.raises(ValueError):
        quiet.feedback(app, card["key"], "done")
    quiet.revoke(app, permission["id"])
    assert quiet.tick(app)["focus"]["kind"] == "conflict"
    assert not reminders.list_items(app)
    with pytest.raises(ValueError):
        quiet.revoke(app, permission["id"])


def test_read_only_overview_concurrent_poll_and_expiry(desk, tmp_path):
    grant(desk)
    assert not reminders.list_items(desk)

    def poll(_):
        with closing(assistant.workspace(None, tmp_path / "home")) as other:
            return quiet.tick(other)["cards"][0]["todo_id"]

    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(poll, range(6)))
    (todo,) = reminders.list_items(desk)
    assert set(ids) == {todo["id"]}
    assert quiet.tick(desk, now=NOW + 29 * DAY)["grants"]
    assert not quiet.tick(desk, now=NOW + 30 * DAY)["grants"]
    assert not reminders.list_items(desk)


@pytest.mark.parametrize("remove", [False, True])
def test_checkbox_retires_episode_delete_revokes_authority(desk, tmp_path, remove):
    grant(desk)
    tid = quiet.tick(desk)["cards"][0]["todo_id"]
    if remove:
        reminders.remove(desk, item_id=tid)
        assert not quiet.tick(desk)["grants"] and not reminders.list_items(desk)
    else:
        reminders.set_done(desk, item_id=tid, done=True)
        assert quiet.tick(desk)["cards"][0]["policy"] == "completed"
        assert all(t["done"] for t in reminders.list_items(desk))
        with pytest.raises(ValueError):
            reminders.set_done(desk, item_id=tid, done=False)
    write(tmp_path / "office.json", report(0))
    stream.cycle(desk)
    active = [t for t in reminders.list_items(desk) if not t["done"]]
    assert len(active) == int(not remove)
    assert all(t["id"] != tid for t in active)


def test_pause_preserves_feedback_but_forget_removes_private_derivatives(desk):
    manual = reminders.add(desk, title="Pack lunch", request_id="lunch")
    grant(desk)
    tid = quiet.tick(desk)["cards"][0]["todo_id"]
    reminders.set_done(desk, item_id=tid, done=True)
    quiet.configure(desk, enabled=False)
    assert quiet.overview(desk)["paused"]
    quiet.configure(desk, enabled=True)
    assert candidate(desk)["policy"] == "completed"
    assert not quiet.overview(desk)["grants"]
    quiet.configure(desk, enabled=False, forget=True)
    assert reminders.list_items(desk) == [manual]
    quiet.configure(desk, enabled=True)
    assert not quiet.overview(desk)["history"]
    assert candidate(desk)["state"] == "focus" and len(stream.sources(desk)) == 3


def test_source_error_then_disconnect_retires_scope(desk, tmp_path):
    grant(desk)
    quiet.tick(desk)
    path = tmp_path / "office.json"
    path.unlink()
    stream.cycle(desk)
    assert not reminders.list_items(desk)
    assert candidate(desk)["policy"] == "stale"
    with pytest.raises(ValueError):
        grant(desk)
    write(path, report())
    stream.cycle(desk)
    assert candidate(desk)["state"] == "handled"
    source = next(s["id"] for s in stream.sources(desk, paths=True) if s["path"] == str(path))
    stream.disconnect(desk, source)
    assert not quiet.overview(desk)["grants"] and not reminders.list_items(desk)
    connect(desk, path, report())
    after = quiet.tick(desk)
    assert not after["history"] and after["focus"]["kind"] == "conflict"


def test_backup_keeps_user_todos_and_drops_active_and_completed_derivatives(desk, tmp_path):
    manual = reminders.add(desk, title="Read proof", request_id="manual")
    grant(desk)
    tid = quiet.tick(desk)["cards"][0]["todo_id"]
    reminders.set_done(desk, item_id=tid, done=True)
    write(tmp_path / "office.json", report(0))
    stream.cycle(desk)
    original = reminders.list_items(desk)
    assert len(original) == 3
    archive, away = tmp_path / "backup", tmp_path / "restored"
    backup.create(tmp_path / "home", archive)
    backup.restore(away, archive)
    with closing(assistant.workspace(None, away)) as restored:
        assert not quiet.overview(restored)["enabled"]
        assert not stream.sources(restored) and reminders.list_items(restored) == [manual]
        quiet.configure(restored, enabled=True)
        view = quiet.tick(restored)
        assert not any(view[k] for k in ("cards", "grants", "history", "rhythms"))
        new = reminders.add(restored, title="New reminder", request_id="later")
        assert new["id"] > max(t["id"] for t in original)
    assert reminders.list_items(desk) == original


@pytest.mark.parametrize("verdict", ["uncertain", "dismiss", "confirm"])
def test_model_review_is_cached_and_can_veto_but_never_grant(desk, monkeypatch, verdict):
    review = Mock(return_value=verdict)
    monkeypatch.setattr(quiet_review, "review", review)
    first = quiet.tick(desk, **MODEL)
    assert first["calls"] == 1 and first["cards"][0]["verdict"] == verdict
    assert bool(first["focus"]) == (verdict == "confirm")
    assert not first["grants"] and not reminders.list_items(desk)
    assert quiet.tick(desk, **MODEL)["calls"] == 0
    review.assert_called_once()
    grant(desk)
    stream.cycle(desk)
    assert bool(reminders.list_items(desk)) == (verdict == "confirm")
    assert quiet.tick(desk, **(MODEL | {"port": 18790}))["calls"] == 1


@pytest.mark.parametrize("change", ["revoked", "paused", "less", "rewritten", "removed", "brief"])
def test_revalidate_live_evidence_and_policy_after_slow_model(desk, tmp_path, monkeypatch, change):
    permission = grant(desk)
    initial = candidate(desk)

    def delayed(*_):
        # Use another real connection while the inference request is in flight.
        with closing(assistant.workspace(None, tmp_path / "home")) as other:
            if change == "revoked":
                quiet.revoke(other, permission["id"])
            elif change == "paused":
                quiet.configure(other, enabled=False)
            elif change == "less":
                quiet.feedback(other, initial["key"], "less")
            elif change == "rewritten":
                write(tmp_path / "office.json", report(0))
            elif change == "removed":
                stream.disconnect(other, stream.sources(other)[0]["id"])
            elif change == "brief":
                secretary.choose(other, TOPIC, "brief", "owner", explicit=True)
        return "confirm"

    monkeypatch.setattr(quiet_review, "review", delayed)
    with pytest.raises(ValueError, match="changed"):
        quiet.tick(desk, **MODEL)
    assert not reminders.list_items(desk)
    assert all(c["verdict"] == "local" for c in quiet.overview(desk)["cards"])


def test_failed_inference_does_not_apply_partial_action_or_cache(desk, monkeypatch):
    grant(desk)
    reviewer = Mock(side_effect=[ValueError("not available"), "confirm"])
    monkeypatch.setattr(quiet_review, "review", reviewer)
    with pytest.raises(ValueError, match="not available"):
        quiet.tick(desk, **MODEL)
    assert not reminders.list_items(desk) and candidate(desk)["verdict"] == "local"
    assert quiet.tick(desk, **MODEL)["calls"] == 1
    assert len(reminders.list_items(desk)) == 1


def test_required_reviewer_blocks_unattended_action_when_evidence_changes(
    desk, tmp_path, monkeypatch
):
    quiet.review_mode(desk, **MODEL)
    grant(desk)
    stream.cycle(desk)
    assert candidate(desk)["policy"] == "pending" and not reminders.list_items(desk)
    reviewer = Mock(side_effect=["confirm", "dismiss"])
    monkeypatch.setattr(quiet_review, "review", reviewer)
    quiet.tick(desk, **MODEL)
    assert len(reminders.list_items(desk)) == 1
    write(tmp_path / "office.json", report(0))
    stream.cycle(desk)
    assert not reminders.list_items(desk)
    assert reviewer.call_count == 1 and candidate(desk)["policy"] == "pending"
    quiet.tick(desk, **MODEL)
    assert candidate(desk)["policy"] == "model" and not reminders.list_items(desk)


def test_new_session_rejects_stale_click_but_retains_model_veto(desk, monkeypatch):
    old = candidate(desk)
    monkeypatch.setattr(quiet_review, "review", lambda *_: "dismiss")
    quiet.tick(desk, **MODEL)
    quiet.configure(desk, enabled=False)
    quiet.configure(desk, enabled=True)
    assert candidate(desk)["verdict"] == "dismiss" and not quiet.tick(desk)["focus"]
    with pytest.raises(ValueError):
        quiet.grant(desk, old["key"])
    with pytest.raises(ValueError):
        quiet.feedback(desk, old["key"], "useful")
    quiet.configure(desk, enabled=False, forget=True)
    quiet.configure(desk, enabled=True)
    assert candidate(desk)["verdict"] == "local"


def test_changed_file_between_display_and_grant_cannot_authorize_new_evidence(desk, tmp_path):
    shown = candidate(desk)
    write(tmp_path / "office.json", report(0))
    with pytest.raises(ValueError):
        quiet.grant(desk, shown["key"])
    assert not quiet.tick(desk)["grants"] and not reminders.list_items(desk)


def test_unrelated_conflict_requires_review_and_cannot_open_an_automatic_task(
    desk, tmp_path, monkeypatch
):
    write(
        tmp_path / "chat.json",
        [
            record(age, text) | {"role": "user"}
            for age, text in [
                (91, "Who paints the Skybridge mural?"),
                (2, "What color is the mural?"),
            ]
        ],
    )
    stream.sync(desk)
    assert candidate(desk)["policy"] == "scope"
    assert quiet.tick(desk)["focus"] is None
    grant(desk)
    stream.cycle(desk)
    assert not reminders.list_items(desk)
    monkeypatch.setattr(quiet_review, "review", lambda *_: "dismiss")
    view = quiet.tick(desk, **MODEL)
    assert view["calls"] == 1 and not view["focus"] and not reminders.list_items(desk)


def test_model_input_is_bounded_and_untrusted_output_rolls_back(desk, tmp_path, monkeypatch):
    connect(desk, tmp_path / "private.json", [record(2, "Another private note", "Marigold")])
    grant(desk)
    complete = Mock(return_value={"verdict": "confirm", "action": "send"})
    monkeypatch.setattr(stream_model, "_complete", complete)
    with pytest.raises(ValueError):
        quiet.tick(desk, **MODEL)
    assert not reminders.list_items(desk)
    wire = json.dumps(complete.call_args.args[3])
    assert "Skybridge lift inspection" in wire
    assert "Another private note" not in wire and str(tmp_path) not in wire
    assert candidate(desk)["verdict"] == "local"


def test_failed_second_review_cannot_apply_first_answer(desk, tmp_path, monkeypatch):
    connect(
        desk,
        tmp_path / "plans.json",
        [
            record(40, "Is the rooftop garden open?", "Terrace") | {"role": "user"},
            record(3, "Did the rooftop garden inspection pass?", "Terrace") | {"role": "user"},
        ],
        "chat",
    )
    for day, result in [(6, "passed"), (1, "failed")]:
        connect(
            desk,
            tmp_path / f"day{day}.json",
            [record(day, f"Rooftop garden inspection {result}", "Terrace")],
        )
    cards = quiet.overview(desk)["cards"]
    assert len(cards) == 2
    for card in cards:
        quiet.grant(desk, card["key"])
    reviewer = Mock(side_effect=["confirm", ValueError("offline")])
    monkeypatch.setattr(quiet_review, "review", reviewer)
    with pytest.raises(ValueError, match="offline"):
        quiet.tick(desk, limit=2, **MODEL)
    assert not reminders.list_items(desk)
    assert {c["verdict"] for c in quiet.overview(desk)["cards"]} == {"local"}


def test_learning_requires_independent_events_and_allows_explicit_reversal(app, tmp_path):
    questions(app, tmp_path)
    path = tmp_path / "bulletins.json"
    connect(app, path, [])
    quiet.configure(app, enabled=True)

    def episode(day):
        now = NOW + day * DAY
        write(
            path,
            [record(age - day, f"Lift bulletin {age}") for age in (10, 8, 6, 4)]
            + [record(-day, "Depot status", "Other")],
        )
        stream.sync(app)
        return quiet.tick(app, now=now)

    first = episode(0)["focus"]
    assert first["kind"] == "absence"
    quiet.feedback(app, first["key"], "less")
    quiet.feedback(app, first["key"], "less", now=NOW + DAY)
    second = episode(12)["focus"]
    assert second["kind"] == "absence"
    quiet.feedback(app, second["key"], "less", now=NOW + 12 * DAY)
    quieted = episode(24)
    assert not quieted["focus"] and quieted["cards"][0]["policy"] == "learned"
    quiet.feedback(app, quieted["cards"][0]["key"], "useful", now=NOW + 24 * DAY)
    assert episode(36)["focus"]["kind"] == "absence"
    assert not reminders.list_items(app)


def test_daily_focus_budget_allows_a_fresh_conflict_to_break_through(app, tmp_path):
    questions(app, tmp_path)
    connect(
        app,
        tmp_path / "other.json",
        [
            record(40, "When is the bus due?", "Greenline") | {"role": "user"},
            record(3, "Is the accessible bus running?", "Greenline") | {"role": "user"},
        ],
        "chat",
    )
    connect(
        app,
        tmp_path / "bulletins.json",
        [
            record(age, f"{topic} bulletin {age}", topic)
            for topic in (TOPIC, "Greenline")
            for age in (10, 8, 6, 4)
        ]
        + [record(0, "New timetable", "Trains")],
    )
    quiet.configure(app, enabled=True)
    first = quiet.tick(app)
    assert len(first["cards"]) == 2 and first["focus"]["kind"] == "absence"
    quiet.feedback(app, first["focus"]["key"], "done")
    assert not quiet.tick(app, now=NOW + 23 * HOUR)["focus"]
    second = quiet.tick(app, now=NOW + DAY)["focus"]
    assert second["kind"] == "absence" and second["topic"] != first["focus"]["topic"]
    connect(app, tmp_path / "registry.json", [record(12, "Skybridge lift inspection passed")])
    connect(app, tmp_path / "office.json", report(-1))
    assert quiet.tick(app, now=NOW + DAY + HOUR)["focus"]["kind"] == "conflict"


def test_insight_push_rechecked_after_rejection_and_manual_preference(desk):
    stream.configure(desk, mobile="on", alerts="on")
    ticket = stream_alerts.reserve(desk)
    assert ticket and stream_alerts.remaining(desk, ticket) > 0
    key = candidate(desk)["key"]
    quiet.feedback(desk, key, "less")
    assert stream_alerts.remaining(desk, ticket) == 0
    quiet.feedback(desk, key, "useful")
    assert candidate(desk)["state"] == "focus"
    grant(desk)
    assert quiet.tick(desk)["cards"][0]["state"] == "handled"
    secretary.choose(desk, TOPIC, "brief", "owner", explicit=True)
    view = quiet.tick(desk)
    assert not view["focus"] and view["cards"][0]["policy"] == "brief"
    assert not reminders.list_items(desk)


@pytest.mark.parametrize("reason", ["review", "waiting", "blocked", "year_without_update"])
def test_owner_only_and_unresolved_intents_prevent_grants(desk, reason):
    track(
        desk,
        policy="review" if reason == "review" else "adaptive",
        age=380 if reason == "year_without_update" else 25,
    )
    if reason in ("waiting", "blocked"):
        secretary.checkpoint(
            desk, 1, 1, status=reason, outcome="Await survey", next="Hold", now=NOW - 17 * DAY
        )
    assert candidate(desk)["policy"] == "owner"
    assert not quiet.tick(desk, **MODEL)["calls"]
    with pytest.raises(ValueError):
        grant(desk)
    assert not reminders.list_items(desk)


def test_revision_invalidates_previous_grant_and_evidence(desk):
    track(desk)
    old = candidate(desk)
    grant(desk)
    assert quiet.tick(desk)["cards"][0]["state"] == "handled"
    secretary.change(desk, 1, 1, changes={"next": "Check ramp instead"})
    assert not reminders.list_items(desk)
    revised = quiet.tick(desk)
    assert not revised["grants"] and not revised["focus"]
    with pytest.raises(ValueError):
        quiet.grant(desk, old["key"])


def block(app, day, *, ident=1, **options):
    start = NOW + day * DAY
    return autonomy.grant(
        app,
        ident,
        1,
        now=start,
        minutes=30,
        deadline=(start + 10 * HOUR).isoformat(),
        window_start="09:00",
        window_end="18:00",
        calendar_free=True,
        **options,
    )["grant"]


def complete(app, day, hour):
    planned = block(app, day)
    autonomy.finish(app, planned["id"], done=True, now=NOW + day * DAY + hour * HOUR)
    return planned


def test_completion_rhythm_uses_local_checkoff_time_and_respects_user_override(app):
    track(app, zone="+08:00")
    quiet.configure(app, enabled=True)
    for day in range(3):
        # The planner picks 09:00 local, the owner checks it off at 14:00.
        scheduled = complete(app, day, 6)
        assert not scheduled["preference"]
        assert datetime.fromisoformat(scheduled["start"]).hour == 1
    now = NOW + 3 * DAY
    assert not quiet.overview(app, now=now - DAY)["rhythms"]
    assert quiet.overview(app, now=now)["rhythms"] == [
        {"topic": TOPIC, "zone": "+08:00", "days": 3, "period": "afternoon"}
    ]
    assert not quiet.overview(app, now=now + 181 * DAY)["rhythms"]
    learned = block(app, 3)
    assert learned["preference"] == "afternoon"
    assert datetime.fromisoformat(learned["start"]) == now + 4 * HOUR
    secretary.choose(app, TOPIC, "morning", "manual", explicit=True, now=now)
    changed = autonomy.tick(app, now=now)["changes"][0]
    assert changed["preference"] == "morning"
    assert changed["todo_id"] == learned["todo_id"]
    assert datetime.fromisoformat(changed["start"]) == now + HOUR
    quiet.configure(app, enabled=False, forget=True, now=now)
    quiet.configure(app, enabled=True, now=now)
    assert not quiet.overview(app, now=now)["rhythms"]
    assert secretary.preference(app, TOPIC, now=now)["preference"]["origin"] == "explicit"


@pytest.mark.parametrize("event", ["early", "expired", "repeated_day", "paused", "mixed_day"])
def test_ambiguous_or_ineligible_checkoffs_never_train_a_rhythm(app, event):
    track(app, zone="+08:00")
    quiet.configure(app, enabled=True)
    if event == "paused":
        quiet.configure(app, enabled=False)
    for day in range(3):
        if event == "mixed_day" and day == 1:
            complete(app, day, 2)
        complete(
            app, 0 if event == "repeated_day" else day, {"early": 0, "expired": 10}.get(event, 6)
        )
    if event == "paused":
        quiet.configure(app, enabled=True, now=NOW + 3 * DAY)
    assert not quiet.overview(app, now=NOW + 3 * DAY)["rhythms"]
    assert not block(app, 3)["preference"]
