import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from contextdock.brief import brief
from contextdock.store import Store


@pytest.fixture
def pair(tmp_path):
    return tuple(
        Store(tmp_path, agent, home=tmp_path / "sessions") for agent in ("codex", "claude")
    )


def test_search_fields_are_literal(pair):
    db, other = pair
    db.write("nothing")
    assert not db.search("[]")["notes"]
    msg = db.write("核对支付 API", kind="decision", files=['docs/test"quote.md'])
    assert db.search('docs/test"quote.md')["notes"] == [msg]
    other.write("核对支付 api", kind="handoff", to_agent="codex")
    assert db.search("核对", kind="decision")["notes"] == [msg]
    assert db.search("API", agent="codex")["notes"] == [msg]
    assert db.search("支付", file='docs/test"quote.md')["notes"] == [msg]
    assert db.search("核对", to_agent="codex")["notes"][0]["kind"] == "handoff"
    assert db.search("核对 API", match_all=True)["notes"][0]["agent"] == "claude"
    assert not db.search("核对 API")["notes"]


def test_blocker_and_owned_task_survive_busy_journal(pair):
    db, other = pair
    mine = db.create_task("Own this change")
    db.change_task(mine["id"], "claim")
    for n in range(52):
        other.create_task(f"Other work {n}")
    for n in range(10):
        db.write(f"Older decision {n} " + ("y" * 1200), kind="decision")
    other.write("Latest blocker", kind="blocker")
    state = db.read()
    assert state["tasks"][0]["id"] == mine["id"]
    assert state["tasks_truncated"]
    for size in (500, 1000, 4000):
        result = brief(state, "en", size)
        assert "Latest blocker" in result and "Own this change" in result
        assert len(result) <= size


def test_atomic_handoff_with_task_is_retry_safe(pair):
    db, other = pair
    args = {
        "body": "Fix pagination",
        "files": ["api.py", "./api.py"],
        "to_agent": "claude",
        "task_title": "Test cursor",
        "request_id": "retry-ticket1",
    }
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda _: db.handoff(**args), range(10)))
    assert len({r["note"]["id"] for r in results}) == 1
    assert len({r["task"]["id"] for r in results}) == 1
    assert len(other.list_tasks()["tasks"]) == 1
    task = results[0]["task"]
    assert task["files"] == ["api.py"] and task["to_agent"] == "claude"
    assert task["handoff_id"] == results[0]["note"]["id"]
    assert other.read()["revision"] == 2
    other.change_task(task["id"], "claim")
    assert db.handoff(**args)["task"]["status"] == "claimed"
    with pytest.raises(ValueError):
        db.handoff(**{**args, "task_title": "different"})
    assert other.read()["revision"] == 3
    with pytest.raises(ValueError):
        db.handoff("must not be saved", task_title=" ")
    assert not db.search("must not")["notes"]
    assert db.handoff("only a message")["task"] is None


def test_handoff_rolls_back_both_entries(pair):
    db, _ = pair
    with sqlite3.connect(db.path) as conn:
        conn.execute(
            "CREATE TRIGGER fail BEFORE INSERT ON tasks BEGIN SELECT RAISE(FAIL,'simulate'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        db.handoff("hello", task_title="test")
    assert db.read()["revision"] == 0


def test_file_claim_is_atomic_and_releases(pair):
    a, b = pair
    ta = a.create_task("Fix", files=["src\\lib.py"], request_id="A")
    tb = b.create_task("Test", files=["./src/lib.py"], request_id="A")
    assert a.create_task("Fix", files=["src/lib.py"], request_id="A") == ta
    with pytest.raises(ValueError):
        a.create_task("other", request_id="A")

    def claim(pair):
        agent, task = pair
        try:
            return agent.change_task(task["id"], "claim")
        except ValueError as exc:
            assert "src/lib.py" in str(exc)

    with ThreadPoolExecutor(2) as pool:
        result = list(pool.map(claim, ((a, ta), (b, tb))))
    assert sum(r is not None for r in result) == 1
    owner, loser = (a, b) if result[0] else (b, a)
    win, lose = (ta, tb) if result[0] else (tb, ta)
    assert loser.conflicts(["src/lib.py"])["conflicts"][0]["id"] == win["id"]
    owner.change_task(win["id"], "release")
    assert not loser.conflicts(["src/lib.py"])["conflicts"]
    loser.change_task(lose["id"], "claim")
    loser.change_task(lose["id"], "finish", "ok")
    assert not owner.conflicts(["src/lib.py"])["conflicts"]


def test_explicit_overlap_and_task_filters(pair):
    a, b = pair
    one = a.create_task("Backend", files=["main.py"])
    two = b.create_task("QA", files=["main.py"])
    a.change_task(one["id"], "claim")
    b.change_task(two["id"], "claim", allow_overlap=True)
    assert [t["id"] for t in a.list_tasks(owner="claude")["tasks"]] == [two["id"]]
    assert len(b.conflicts(["main.py"])["conflicts"]) == 2
    with pytest.raises(ValueError):
        b.create_task("invalid", files=["../secret.txt"])


def test_old_database_migration_is_repeatable(tmp_path: Path):
    db = Store(tmp_path, "a", home=tmp_path / "data")
    old = db.write("from v0.2")
    with sqlite3.connect(db.path) as conn:
        conn.execute("DROP TABLE tasks")
        conn.execute("""CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            status TEXT NOT NULL, owner TEXT, created_by TEXT NOT NULL, summary TEXT,
            updated_at TEXT NOT NULL, revision INTEGER NOT NULL REFERENCES notes(id))""")
        conn.execute(
            "INSERT INTO tasks VALUES(1,'old','claimed','a','a',NULL,?,1)", (old["created_at"],)
        )
    for _ in range(2):
        restored = Store(tmp_path, "a", home=tmp_path / "data")
        assert restored.read()["tasks"][0]["files"] == []
        assert restored.read()["notes"] == [old]
    restored.change_task(1, "finish", "migrated")


def test_long_messages_leave_room_for_work_and_blockers(pair):
    db, other = pair
    db.change_task(db.create_task("API tests")["id"], "claim")
    other.handoff("Check results " + "x" * 2900, to_agent="codex", task_title="New tests")
    other.write("No access " + "y" * 3900, kind="blocker")
    other.write("Keep API " + "z" * 1500, kind="decision")
    for lang in ["zh", "en"]:
        result = brief(db.read(), lang, 500)
        assert all(t in result for t in ["Check results", "API tests", "No access"])
        assert len(result) <= 500


def test_v02_paths_on_retry_and_search(pair):
    db, _ = pair
    with db._transaction(write=True) as conn:
        old = db._add(conn, "source", "note", ["./src//main.py"], request_id="old")
    assert db.write("source", files=["./src//main.py"], request_id="old") == old
    assert db.search("source", file="src/main.py")["notes"] == [old]
    for unsafe in ("./C:secret", "./c:/test", "../file", "file:///test", "~/.env", "."):
        with pytest.raises(ValueError):
            db.create_task("check", files=[unsafe])


def test_lookup_links_past_the_window_and_separates_id_spaces(pair):
    db, other = pair
    note = db.write("No task")
    item = db.handoff("Original assignment", task_title="Fix", files=["index.ts"])
    review = other.create_task("Review", files=["index.ts"])
    assert item["task"]["id"] == note["id"] != item["note"]["id"]
    other.change_task(review["id"], "claim")
    for i in range(60):
        db.write(f"routine update {i}")
    assert item["note"] not in other.read()["notes"]
    by_task = other.get("task", item["task"]["id"])
    assert by_task == other.get("note", item["note"]["id"])
    assert by_task["note"] == item["note"]
    assert by_task["conflicts"] == [{"id": review["id"], "owner": "claude", "files": ["index.ts"]}]
    assert other.get("note", note["id"]) == {"note": note, "task": None, "conflicts": []}
    assert db.get("task", review["id"])["note"] is None
    assert not db.get("task", review["id"])["conflicts"]
    for typ, identifier in (("bad", 1), ("note", 999), ("task", 999), ("task", 2**63)):
        with pytest.raises(ValueError):
            db.get(typ, identifier)


def test_lookup_imported_note_keeps_provenance(tmp_path, pair):
    from contextdock.transfer import export_bundle, import_bundle

    db, _ = pair
    db.handoff("Original assignment", task_title="Fix")
    path = tmp_path / "source.json"
    export_bundle(db, path)
    copy = Store(tmp_path, "destination", home=tmp_path / "other-state")
    import_bundle(copy, path)
    record = copy.get("note", 1)
    assert record["note"]["origin"] == {"project": db.project, "id": 1}
    assert record["task"] is None
