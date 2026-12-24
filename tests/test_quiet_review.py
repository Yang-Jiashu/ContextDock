"""Replays against local file sources, including revocation between model calls."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, quiet, quiet_review, reminders, secretary, stream, stream_model

NOW = datetime(2030, 3, 5, 10, tzinfo=UTC)
MODEL = {"model": "private", "port": 19827}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda: NOW)
    with closing(assistant.workspace(None, tmp_path / "isolated")) as app:
        for index, messages in enumerate(
            [
                [
                    (390, "Can we relocate to the community center?"),
                    (18, "Is the west platform lift inspection complete?"),
                ],
                [(5, "west platform lift inspection passed")],
                [(2, "west platform lift inspection failed")],
            ]
        ):
            rows = [
                {
                    "topic": t,
                    "at": (NOW - timedelta(days=age)).isoformat(),
                    "text": f"{t} {msg}",
                    "role": "user",
                }
                for t in ("Baywatch", "Harbour")
                for age, msg in messages
            ]
            path = tmp_path / f"{index}.json"
            path.write_text(json.dumps(rows), encoding="utf-8")
            kind = "chat" if not index else "jsonl"
            stream.connect(app, kind, path, stream.connect(app, kind, path)["digest"])
        quiet.configure(app, enabled=True)
        assert len(quiet.overview(app)["cards"]) == 2
        yield app


def test_forgetting_between_model_calls_cancels_the_batch(store, monkeypatch):
    seen = []

    def forget(*args):
        seen.append(args[0]["topic"])
        quiet.configure(store, enabled=False, forget=True)
        return "confirm"

    monkeypatch.setattr(quiet_review, "review", forget)
    with pytest.raises(ValueError, match="changed"):
        quiet.tick(store, **MODEL, limit=2)
    assert len(seen) == 1
    assert not quiet.overview(store)["enabled"]


def test_background_does_not_skip_foreground_model_and_unrelated_intent_keeps_veto(
    store, monkeypatch
):
    monkeypatch.setattr(quiet_review, "review", lambda *a: "dismiss")
    head = quiet.overview(store)["focus"]
    quiet.grant(store, head["key"])
    quiet.review_mode(store, **MODEL)
    stream.cycle(store)
    assert not quiet.overview(store)["focus"]
    assert not reminders.list_items(store)
    checked = quiet.tick(store, **MODEL)
    assert checked["calls"] == 1 and not checked["focus"]
    assert {c["policy"] for c in checked["cards"]} == {"model", "pending"}
    quiet.review_mode(store, None, None)
    track(store, "Unrelated")
    assert quiet.tick(store)["focus"]["topic"] != head["topic"]
    assert not reminders.list_items(store)
    quiet.configure(store, enabled=False)
    quiet.configure(store, enabled=True)
    with pytest.raises(ValueError):
        quiet.grant(store, head["key"])
    assert quiet.overview(store)["focus"]["topic"] != head["topic"]


def track(store, topic):
    secretary.track(
        store,
        title="Travel",
        topic=topic,
        why="accessible transport",
        next="check the lift",
        at="2030-04-04T08:30",
        every="month",
        zone="UTC",
        now=NOW,
    )


def test_intent_supersedes_implicit_grant_even_without_a_current_signal(store):
    head = quiet.overview(store)["focus"]
    quiet.grant(store, head["key"])
    quiet.tick(store)
    assert len(reminders.list_items(store)) == 1
    track(store, head["topic"].upper())
    assert not quiet.overview(store)["grants"]
    assert not reminders.list_items(store)


def test_finished_signal_stays_retired_after_new_feedback(store):
    head = quiet.overview(store)["focus"]
    quiet.grant(store, head["key"])
    quiet.tick(store)
    for action in ("done", "snooze", "useful"):
        quiet.feedback(store, head["key"], action)
        view = quiet.tick(store, now=NOW + timedelta(days=2))
        assert not reminders.list_items(store)
        assert any(c["policy"] == "done" and c["key"] == head["key"] for c in view["cards"])


def test_grant_rechecks_authorized_file_before_action(store, tmp_path):
    key = quiet.overview(store)["focus"]["key"]
    (tmp_path / "2.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        quiet.grant(store, key)
    assert not quiet.overview(store)["grants"]


def test_other_object_at_same_facility_is_not_enough(store, tmp_path):
    for idx in (1, 2):
        path = tmp_path / f"{idx}.json"
        path.write_text(path.read_text().replace("west platform lift", "east platform kiosk"))
    stream.cycle(store)
    view = quiet.overview(store)
    assert not view["focus"] and {c["policy"] for c in view["cards"]} == {"scope"}


@pytest.mark.parametrize(
    "answer", [{"verdict": "grant"}, {"verdict": "confirm", "tool": "send"}, [], None]
)
def test_review_does_not_accept_actions_or_malformed_verdict(store, monkeypatch, answer):
    monkeypatch.setattr(stream_model, "_complete", lambda *a: answer)
    with pytest.raises(ValueError, match="Invalid local review"):
        quiet.tick(store, **MODEL)
    assert not reminders.list_items(store)
    assert all(c["verdict"] == "local" for c in quiet.overview(store)["cards"])


@pytest.mark.parametrize("change", ["swap", "pause", "forget"])
def test_obsolete_runner_cannot_resume_after_switch_or_reenable(change, store, monkeypatch):
    prior = quiet.review_mode(store, **MODEL)
    monkeypatch.setattr(quiet_review, "review", lambda *a: pytest.fail("Stale model call"))
    if change == "swap":
        quiet.review_mode(store, "another-model", MODEL["port"])
    else:
        quiet.configure(store, enabled=False, forget=change == "forget")
        quiet.configure(store, enabled=True)
    with pytest.raises(ValueError, match="session changed"):
        quiet.tick(store, **MODEL, runner=prior)


def test_more_recent_unrelated_disagreement_cannot_bury_the_owner_question(store, tmp_path):
    for idx, age, result in [(1, 4, "passed"), (2, 1, "failed")]:
        path = tmp_path / f"{idx}.json"
        rows = json.loads(path.read_text())
        rows.extend(
            {
                "topic": row["topic"],
                "at": (NOW - timedelta(days=age)).isoformat(),
                "text": f"{row['topic']} rooftop garden inspection {result}",
            }
            for row in rows.copy()
        )
        path.write_text(json.dumps(rows))
    stream.cycle(store)
    view = quiet.overview(store)
    assert view["focus"] and len(view["cards"]) == 2
    assert all("platform lift" in c["reason"] for c in view["cards"])


def test_named_requirement_gets_a_narrower_question_than_an_implicit_need(monkeypatch):
    queries = []

    def capture(model, port, prompt, data, *args):
        queries.append(data["question"])
        return {"verdict": "dismiss"}

    monkeypatch.setattr(stream_model, "_complete", capture)
    card = {
        "personal": [1],
        "kind": "conflict",
        "topic": "Harbour",
        "aligned": False,
        "signal": [2, 3],
    }

    def item(s):
        return {"text": s, "at": NOW.isoformat()}

    for request in [
        "Are the lift inspection results available?",
        "我在等大厅的安全验收结果。",
        "轮椅能上楼吗？",
    ]:
        records = {1: item(request), 2: item("Harbour lift failed"), 3: item("Harbour lift passed")}
        assert quiet_review.review(card, records, None, "private", 19827, NOW) == "dismiss"
    assert queries[2] not in queries[:2]
    assert "subject identity" in queries[0] and "exact requirement" in queries[1]


def test_function_review_keeps_the_object_and_excludes_repeated_source_name(monkeypatch):
    queries = []

    def capture(model, port, prompt, data, *args):
        queries.append(data)
        return {"verdict": "dismiss"}

    monkeypatch.setattr(stream_model, "_complete", capture)
    card = {
        "personal": [1],
        "kind": "conflict",
        "topic": "Harbour",
        "aligned": False,
        "signal": [2, 3],
    }

    def item(s):
        return {"text": s, "at": NOW.isoformat()}

    records = {
        1: item("Can I use a stair-free entrance?"),
        2: item("Harbour West lift failed"),
        3: item("Harbour West lift passed"),
    }
    quiet_review.review(card, records, None, "private", 19827, NOW)
    assert queries[0]["disputed_subject"] == "west lift"
    assert "observations" not in queries[0]
    records[3] = item("Harbour East lift passed")
    quiet_review.review(card, records, None, "private", 19827, NOW)
    assert "disputed_subject" not in queries[1] and len(queries[1]["observations"]) == 2


def test_named_check_compares_the_subject_without_guessing_whether_it_passed(monkeypatch):
    queries = []

    def capture(model, port, prompt, data, *args):
        queries.append(data)
        return {"verdict": "dismiss"}

    monkeypatch.setattr(stream_model, "_complete", capture)
    card = {
        "personal": [1],
        "kind": "conflict",
        "topic": "Crossing",
        "aligned": True,
        "signal": [2, 3],
    }

    def item(s):
        return {"text": s, "at": NOW.isoformat()}

    records = {
        1: item("Did the viaduct load test clear?"),
        2: item("Crossing viaduct load test failed"),
        3: item("Crossing viaduct load test passed"),
    }
    quiet_review.review(card, records, None, "private", 19827, NOW)
    assert queries[0]["disputed_subject"] == "viaduct load test"
    assert "observations" not in queries[0]
    assert "viaduct load test" in queries[0]["owner_need"][1]
