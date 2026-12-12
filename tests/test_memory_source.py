"""Private, explicitly approved links to completed personal conversation turns."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from test_assistant import API, pair, post, session

from contextdock import assistant, backup, conversations, personal
from contextdock.store import Store
from contextdock.worker import _lease

QUESTION = {
    "agent": "reviewer",
    "text": "Private question",
    "memory_ids": [],
    "thread_id": None,
    "lang": "en",
}
ANSWER = "Private answer <script>"
MEMORY = {"body": "Prefer short answers", "request_id": "save"}


@pytest.fixture
def assistant_turn(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    worker = Store(phone.root, "reviewer", home=phone.root, isolated=True)
    with _lease(worker, "codex") as (_, token):
        draft = conversations.preview(phone, **QUESTION)
        sent = conversations.send(
            phone, **QUESTION, digest=draft["digest"], request_id="turn", device="test"
        )
        task = sent["task_id"]
        with pytest.raises(ValueError):
            personal.remember(phone, **MEMORY, source_task_id=task)
        worker.claim_dispatch(token=token)
        with pytest.raises(ValueError):
            personal.remember(phone, **MEMORY, source_task_id=task)
        worker.change_task(task, "finish", ANSWER)
        yield phone, task


def test_source_survives_history_limit_without_changing_model_context(assistant_turn, monkeypatch):
    phone, task = assistant_turn
    monkeypatch.setattr(conversations, "_MAX_THREADS", 0)
    with session(phone) as (server, client):
        endpoint = API + "/memory_source"
        assert client.post(endpoint, json={"memory_id": 1}).status_code == 401
        pair(server, client)
        revision = phone.revision()
        saved = post(client, "remember", {**MEMORY, "source_task_id": task})
        state = client.get(API).json()
        assert state["memories"] == [{**saved, "body": MEMORY["body"], "source_task_id": task}]
        assert state["threads"] == [] and ANSWER not in str(state)
        assert post(client, "memory_source", {"memory_id": saved["id"]}) == {
            "task_id": task,
            "text": QUESTION["text"],
            "answer": ANSWER,
            "agent": "reviewer",
        }
        assert client.post(endpoint, json={"source_task_id": task}).status_code == 409
        fresh = {**QUESTION, "text": "New topic"}
        assert MEMORY["body"] not in post(client, "preview", fresh)["body"]
        fresh["memory_ids"] = [saved["id"]]
        prompt = post(client, "preview", fresh)["body"]
        assert MEMORY["body"] in prompt and ANSWER not in prompt and QUESTION["text"] not in prompt
        assert phone.revision() == revision


def test_fake_and_unrelated_task_ids_are_rejected(assistant_turn):
    phone, _ = assistant_turn
    other = phone.create_task("Ordinary board task")["id"]
    phone.change_task(other, "claim")
    phone.change_task(other, "finish", "Board only")
    for value in (True, "1", other, -1, 0, 2**64, {}, []):
        with pytest.raises(ValueError):
            personal.remember(phone, **MEMORY, source_task_id=value)
        with pytest.raises(ValueError):
            personal.memory_source(phone, memory_id=value)
    assert personal.memories(phone) == []


def test_duplicates_bind_to_the_same_source_and_deletion_clears_the_link(assistant_turn):
    phone, task = assistant_turn
    manual = personal.remember(phone, body=MEMORY["body"], request_id="manual")
    with pytest.raises(ValueError):
        personal.memory_source(phone, memory_id=manual["id"])
    payload = {**MEMORY, "source_task_id": task}
    saved = personal.remember(phone, **payload)
    with ThreadPoolExecutor(max_workers=4) as pool:
        copies = pool.map(
            lambda n: personal.remember(phone, **{**payload, "request_id": str(n)}), range(6)
        )
        assert all(copy == saved for copy in copies)
    assert len(personal.memories(phone)) == 2 and manual["id"] != saved["id"]
    with pytest.raises(ValueError):
        personal.remember(phone, **MEMORY)
    personal.forget(phone, memory_id=saved["id"])
    with pytest.raises(ValueError):
        personal.memory_source(phone, memory_id=saved["id"])
    for request in ("save", "0"):
        with pytest.raises(ValueError):
            personal.remember(phone, **{**payload, "request_id": request})
    with phone._transaction() as db:
        assert not db.execute("SELECT * FROM personal_memory_sources").fetchall()
    assert personal.memories(phone) == [{**manual, "body": MEMORY["body"]}]
    assert conversations.history(phone)[0]["turns"][0]["answer"] == ANSWER


def test_source_backup_restore_and_invalid_reference(assistant_turn, tmp_path):
    phone, task = assistant_turn
    payload = {**MEMORY, "source_task_id": task}
    saved = personal.remember(phone, **payload)
    file = tmp_path / "linked.contextdock"
    backup.create(tmp_path, file)
    fresh = tmp_path / "moved"
    backup.restore(fresh, file)
    moved = assistant.workspace(None, fresh)
    assert personal.remember(moved, **payload) == saved
    assert personal.memory_source(moved, memory_id=saved["id"])["answer"] == ANSWER
    with closing(sqlite3.connect(file)) as db:
        db.execute("UPDATE tasks SET status='open' WHERE id=?", (task,))
        db.commit()
    with pytest.raises(ValueError):
        backup.restore(tmp_path / "invalid", file)


def test_old_memories_need_no_migration_and_empty_deletion_is_safe(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    assert not personal.forget(phone, memory_id=1)["deleted"]
    backup.create(tmp_path, tmp_path / "empty.contextdock")
    saved = personal.remember(phone, **MEMORY)
    data = tmp_path / "legacy.contextdock"
    backup.create(tmp_path, data)
    restored = tmp_path / "new"
    backup.restore(restored, data)
    moved = assistant.workspace(None, restored)
    assert personal.memories(moved) == [{**saved, "body": MEMORY["body"]}]
    assert personal.remember(moved, **MEMORY) == saved
    with pytest.raises(ValueError):
        personal.memory_source(moved, memory_id=saved["id"])


def test_source_api_requires_a_paired_personal_editor(assistant_turn):
    phone, task = assistant_turn
    saved = personal.remember(phone, **MEMORY, source_task_id=task)
    for personal_mode, status in ((False, 404), (True, 403)):
        with session(phone, local=False, personal=personal_mode, edit=False) as (server, client):
            pair(server, client)
            response = client.post(API + "/memory_source", json={"memory_id": saved["id"]})
            assert response.status_code == status
            assert ANSWER not in response.text and QUESTION["text"] not in response.text


def test_source_link_failure_rolls_back_the_memory_and_retry_key(assistant_turn):
    phone, task = assistant_turn
    payload = {**MEMORY, "source_task_id": task}
    with phone._transaction(write=True) as db:
        db.execute(personal._MEMORY)
        db.execute(personal._SOURCES)
        db.execute(
            "CREATE TRIGGER reject_source BEFORE INSERT ON personal_memory_sources "
            "BEGIN SELECT RAISE(FAIL,'busy'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        personal.remember(phone, **payload)
    assert not personal.memories(phone)
    with phone._transaction(write=True) as db:
        db.execute("DROP TRIGGER reject_source")
    personal.remember(phone, **payload)
    assert len(personal.memories(phone)) == 1
