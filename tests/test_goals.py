"""Private goals use ordinary reminders and never dispatch a model on creation."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, goals, reminders


@pytest.fixture
def store(tmp_path):
    return assistant.workspace(None, tmp_path / "home")


def step(title, due_at=None):
    return {"title": title, "due_at": due_at}


def save(store, **changes):
    values = {
        "title": "准备出行",
        "steps": [
            step("查证件"),
            step("收拾行李", "2026-12-13T23:00:20Z"),
            step("确认车次", "2026-12-13T23:00:10+00:00"),
        ],
        "request_id": "trip",
        **changes,
    }
    return goals.create(store, **values)


def test_persistent_ordered_goals_and_normal_todos(store, tmp_path, monkeypatch):
    monkeypatch.setattr(reminders, "_now", lambda: datetime(2026, 12, 13, 23, tzinfo=UTC))
    assert goals.snapshot(store) == ([], []) and goals.list_goals(store) == []
    with pytest.raises(ValueError):
        goals.archive(store, goal_id=1)
    ordinary = reminders.add(store, title="独立待办", request_id="trip")
    first = save(store)
    assert first == {
        "id": 1,
        "title": "准备出行",
        "items": [2, 3, 4],
        "done": 0,
        "total": 3,
        "removed": 0,
        "completed": False,
        "created_at": "2026-12-13T23:00:00.000Z",
    }
    second = save(store, title="另一个目标", request_id="another", steps=[step("选书")])
    reopened = assistant.workspace(None, tmp_path / "home")
    todos, rows = goals.snapshot(reopened)
    assert rows == goals.list_goals(reopened) == [second, first]
    assert todos == reminders.list_items(store)
    assert [item["id"] for item in todos] == [4, 3, 5, 2, 1]
    assert todos[0]["due_at"] == "2026-12-13T23:00:10.000Z" and todos[-1] == ordinary
    assert store.revision() == 0 and not store.read()["tasks"] and not store.read()["notes"]
    assert save(reopened) == first
    assert reminders.list_items(store) == todos


def test_progress_tracks_reopens_and_deletions_even_after_retry(store):
    goal = save(store)
    one, two, three = goal["items"]
    for ident in (one, two, three):
        reminders.set_done(store, item_id=ident, done=True)
    assert goals.list_goals(store) == [{**goal, "done": 3, "completed": True}]
    reminders.set_done(store, item_id=one, done=False)
    assert save(store) == {**goal, "done": 2}
    reminders.remove(store, item_id=two)
    partial = {**goal, "items": [one, three], "done": 1, "total": 2, "removed": 1}
    assert save(store) == partial
    reminders.remove(store, item_id=one)
    assert save(store) == {
        **goal,
        "items": [three],
        "done": 1,
        "total": 1,
        "removed": 2,
        "completed": True,
    }
    reminders.remove(store, item_id=three)
    assert save(store) == {**goal, "items": [], "total": 0, "removed": 3}
    assert reminders.list_items(store) == []
    assert reminders.add(store, title="新待办", request_id="next")["id"] > three
    assert goals.list_goals(store)[0]["items"] == []


def test_archive_keeps_todos_and_opt_in_alarms(store, monkeypatch):
    now = datetime(2026, 12, 13, 23, tzinfo=UTC)
    monkeypatch.setattr(reminders, "_now", lambda: now)
    before = reminders.now_utc()
    goal = save(store)
    other = save(store, title="Read", steps=[step("Read")], request_id="read")
    todos = reminders.list_items(store)
    for _ in range(2):
        assert goals.archive(store, goal_id=goal["id"]) == {"id": goal["id"], "archived": True}
    with pytest.raises(ValueError, match="archived"):
        save(store)
    assert goals.snapshot(store) == (todos, [other])
    assert reminders.due_since(store, before)[1] == []
    now += timedelta(seconds=20)
    _, alarms = reminders.due_since(store, before)
    assert [row["id"] for row in alarms] == [3, 2]
    assert reminders.ttl_remaining(store, 2) == 300
    reminders.set_done(store, item_id=2, done=True)
    assert reminders.ttl_remaining(store, 2) == 0


def test_check_step_rejects_mismatches_and_observes_caller_transaction(store):
    def check(goal_id, item_id, *, valid=False):
        with store._transaction() as db:
            if valid:
                assert goals.check_step(db, goal_id, item_id) is None
            else:
                with pytest.raises(ValueError):
                    goals.check_step(db, goal_id, item_id)

    check(1, 1)
    goal = save(store)
    second = save(store, request_id="two", steps=[step("Another")])
    for ident in (True, 1.0, "1", 0, None, {}, 2**63, 999):
        check(ident, 1)
        check(1, ident)
        with pytest.raises(ValueError):
            goals.archive(store, goal_id=ident)
    check(second["id"], 1)
    check(goal["id"], second["items"][0])
    check(1, 1, valid=True)
    with store._transaction(write=True) as db:
        db.execute("UPDATE personal_todos SET done=1 WHERE id=1")
        with pytest.raises(ValueError):
            goals.check_step(db, 1, 1)
    check(1, 1)
    reminders.set_done(store, item_id=1, done=False)
    check(1, 1, valid=True)
    reminders.remove(store, item_id=1)
    check(1, 1)
    goals.archive(store, goal_id=1)
    check(1, 2)
    check(second["id"], second["items"][0], valid=True)


def test_step_revisions_ignore_noops_and_track_legacy_edits_in_one_tick(store):
    save(store)
    with store._transaction(write=True) as db:
        assert goals.step_revision(db, 1, 1) == 0
        db.execute("UPDATE personal_todos SET done=done WHERE id=1")
        assert goals.step_revision(db, 1, 1) == 0
        # Older clients only touch the to-do table. The clock may not advance.
        db.execute("UPDATE personal_todos SET done=1 WHERE id=1")
        db.execute("UPDATE personal_todos SET done=0 WHERE id=1")
        assert goals.step_revision(db, 1, 1) == 2
        db.execute("UPDATE personal_todos SET title='Edited' WHERE id=1")
        assert goals.step_revision(db, 1, 1) == 3
        assert goals.step_revision(db, 1, 2) == 0


def test_retry_id_is_atomic_and_bound_to_canonical_content(store):
    with ThreadPoolExecutor(6) as pool:
        copies = list(pool.map(lambda _: save(store), range(12)))
    assert copies == goals.list_goals(store) * 12
    assert len(reminders.list_items(store)) == 3
    steps = [
        step(" 查证件 "),
        step("收拾行李", "2026-12-13T23:00:20.000+00:00"),
        step("确认车次", "2026-12-13T23:00:10Z"),
    ]
    assert save(store, title="准备出行 ", steps=steps) == copies[0]
    for changes in (
        {"title": "Different"},
        {"steps": steps[::-1]},
        {"steps": [*steps[:-1], step("确认车次")]},
        {"steps": [step("Different")]},
    ):
        with pytest.raises(ValueError, match="request_id"):
            save(store, **changes)
    assert goals.list_goals(store) == [copies[0]] and len(reminders.list_items(store)) == 3


def test_failure_mid_batch_rolls_back_all_changes_and_retry_state(store):
    prior = save(store, request_id="existing", steps=[step("Unrelated")])
    before = goals.snapshot(store)
    with store._transaction(write=True) as db:
        db.execute(
            "CREATE TRIGGER reject_third BEFORE INSERT ON personal_goal_steps "
            "WHEN NEW.position=2 BEGIN SELECT RAISE(FAIL,'third step failed'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="third step"):
        save(store)
    assert goals.snapshot(store) == before
    with store._transaction(write=True) as db:
        assert db.execute("SELECT COUNT(*) FROM personal_goals").fetchone()[0] == 1
        db.execute("DROP TRIGGER reject_third")
    committed = save(store)
    assert committed["items"] == [2, 3, 4]
    assert goals.list_goals(store) == [committed, prior]


def test_validate_entire_batch_before_writing(store):
    for title in ("", " ", None, 1, [], "a" * 241, "x\x00", "password=secret"):
        for change in (
            {"title": title},
            {"steps": [step("First"), step(title)]},
            {"request_id": title},
        ):
            with pytest.raises(ValueError):
                save(store, **change)
    invalid = (
        "text",
        None,
        {},
        [],
        [None],
        [False],
        [step("x")] * 13,
        [{"title": "missing time"}],
        [{"due_at": None}],
        [dict(step("x"), done=True)],
        [step("a"), step(" a ")],
        [step("a", "2026-12-13T23:00:10+00:00"), step("a", "2026-12-13T23:00:10.000Z")],
    )
    for steps in invalid:
        with pytest.raises(ValueError):
            save(store, steps=steps)
    for due_at in (0, True, "", "2026-01-01", "2026-01-01T10:00:00+01:00", "2026-11-31T09:00:00Z"):
        with pytest.raises(ValueError):
            save(store, steps=[step("First"), step("Invalid", due_at)])
    with pytest.raises(ValueError):
        save(store, request_id="x" * 129)
    assert goals.snapshot(store) == ([], [])
    goal = save(store, title="a" * 240, request_id="x" * 128, steps=[step("b" * 240)])
    assert goal["total"] == 1


def test_large_snapshot_resolves_all_referenced_steps(store):
    for i in range(26):
        save(
            store,
            request_id=str(i),
            steps=[step("Review", f"2026-12-13T{h:02d}:00:00Z") for h in range(12)],
        )
    todos, rows = goals.snapshot(store)
    assert len(rows) == 26 and len(todos) == 312
    assert {item["id"] for item in todos} == {item_id for row in rows for item_id in row["items"]}
