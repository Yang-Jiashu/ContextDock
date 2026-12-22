"""End-to-end approved plan tests. Fixtures use real files and a temporary workspace."""

import hashlib
import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser

import pytest

from contextdock import assistant, personal, reminders
from contextdock import stream_actions as actions
from contextdock.store import Store

INSIGHT = {
    "key": "report-v3",
    "headline": "下周是否展示手机验收结果？",
    "topic": "验收",
    "kind": "commitment",
    "reason": "第一轮只做了模拟测试。\n尚缺锁屏实录。",
    "suggestion": "提前向两位同事收集真机证据。",
    "score": 88,
    "evidence": [18, 99],
    "confidence": 0.9,
}
DUE = "2032-03-12T14:00:00+08:00"
KEYS = {INSIGHT["key"]}


@pytest.fixture
def phone(tmp_path):
    return assistant.workspace(None, tmp_path)


@pytest.fixture
def advance(monkeypatch):
    now = datetime(2030, 12, 1, tzinfo=UTC)

    def move(seconds):
        monkeypatch.setattr(reminders, "_now", lambda: now + timedelta(seconds=seconds))

    move(0)
    return move


def submit(phone, action="prepare", due_at=DUE, insight=INSIGHT):
    args = {"action": action, "due_at": due_at}
    review = actions.preview(phone, insight, **args)
    return actions.approve(phone, insight, digest=review["digest"], **args)


def tick(phone):
    (result,) = actions.tick(phone, KEYS)
    return result


def test_review_is_read_only_and_bound_to_space_evidence_scope_and_time(phone, tmp_path, advance):
    review = actions.preview(phone, INSIGHT, action="prepare", due_at=DUE)
    assert review["due_at"] == "2032-03-12T06:00:00.000Z"
    assert review["steps"] == ["brief", "calendar", "mail", "todo"]
    assert INSIGHT["suggestion"] in review["content"]
    assert actions.plans(phone) == actions.tick(phone, KEYS) == []
    with phone._transaction() as db:
        assert not personal._exists(db, "stream_plans")
    assert not (phone.root / "outbox").exists()
    kwargs = {"digest": review["digest"], "action": "prepare", "due_at": DUE}
    other = assistant.workspace(None, tmp_path / "other")
    with pytest.raises(ValueError, match="changed"):
        actions.approve(other, INSIGHT, **kwargs)
    for item in [{"key": "new"}, {"evidence": [18]}, {"reason": "new"}]:
        with pytest.raises(ValueError, match="changed"):
            actions.approve(phone, {**INSIGHT, **item}, **kwargs)
    for item in [{"action": "todo"}, {"due_at": "2033-01-01T01:02:03Z"}, {"digest": "invalid"}]:
        with pytest.raises(ValueError):
            actions.approve(phone, INSIGHT, **{**kwargs, **item})
    advance(600)
    with pytest.raises(ValueError, match="expired"):
        actions.approve(phone, INSIGHT, **kwargs)
    assert actions.plans(phone) == []


def test_prepare_restarts_between_steps_and_proves_every_result(tmp_path, phone):
    plan = submit(phone)
    assert plan["status"] == "queued"
    assert not (phone.root / "outbox").exists()
    for n in range(4):
        fresh = assistant.workspace(None, tmp_path)
        current = tick(fresh)
        assert current["completed"] == n + 1
        assert current["status"] == ("done" if n == 3 else "running")
        assert len(current["events"]) == n + 2
    assert actions.tick(fresh, KEYS) == []
    outputs = [phone.root / p for p in plan["outputs"]]
    for step, path in enumerate(outputs):
        assert (
            current["events"][step + 1]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        )
    brief, calendar, mail = outputs
    assert brief.read_text(encoding="utf8") == plan["content"] + "\n"
    assert b"DTSTART:20320312T060000Z\r\n" in calendar.read_bytes()
    assert b"DURATION:PT30M" in calendar.read_bytes()
    message = BytesParser(policy=policy.default).parsebytes(mail.read_bytes())
    assert message["X-Unsent"] == "1" and message["To"] is None
    assert str(message["Subject"]) == INSIGHT["headline"]
    assert message.get_content().replace("\r\n", "\n").strip() == plan["content"]
    (todo,) = reminders.list_items(phone)
    assert todo["title"] == plan["headline"]
    assert todo["id"] == current["todo_id"]
    assert todo["due_at"] == plan["due_at"]
    assert not phone.read()["notes"] and not phone.list_tasks()["tasks"]
    assert actions.plans(phone) == [current]


def test_mail_and_calendar_escape_untrusted_text(phone):
    fields = {
        **INSIGHT,
        "headline": "演示, 不发邀请；" * 14,
        "reason": "END:VEVENT\r\nBEGIN:VALARM\nATTENDEE:other@example.invalid;\\,",
    }
    item = submit(phone, "calendar", DUE, fields)
    assert tick(phone)["status"] == "done"
    lines = (phone.root / item["outputs"][0]).read_bytes().split(b"\r\n")
    assert all(len(line) <= 75 and isinstance(line.decode(), str) for line in lines)
    assert lines.count(b"END:VEVENT") == 1
    assert not any(line.startswith((b"BEGIN:VALARM", b"ATTENDEE:")) for line in lines)
    assert b"\\nATTENDEE:" in b"".join(lines).replace(b" ", b"")
    for field in [
        {"headline": "ok\r\nBcc: external@example.invalid"},
        {"reason": "password=fixture-only"},
        {"evidence": [True]},
    ]:
        with pytest.raises(ValueError):
            actions.preview(phone, {**fields, **field}, action="mail")
    for action, due in [
        ("calendar", None),
        ("prepare", "2030-04-15T00:00"),
        ("brief", DUE),
        ("run", None),
    ]:
        with pytest.raises(ValueError):
            actions.preview(phone, INSIGHT, action=action, due_at=due)


def test_replay_concurrency_and_forgotten_approval(phone):
    digest = actions.preview(phone, INSIGHT, action="todo")["digest"]

    def retry(_):
        return actions.approve(phone, INSIGHT, action="todo", digest=digest)

    with ThreadPoolExecutor(max_workers=6) as pool:
        approved = list(pool.map(retry, range(6)))
        assert len({item["id"] for item in approved}) == 1
        updates = list(pool.map(lambda _: actions.tick(phone, KEYS), range(6)))
    assert sum(map(len, updates)) == 1
    done = retry(None)
    assert done["status"] == "done" and done["attempts"] == 1
    assert len(reminders.list_items(phone)) == 1
    reminders.remove(phone, item_id=done["todo_id"])
    assert retry(None) == done and not reminders.list_items(phone)
    assert actions.forget(phone, done["id"])["forgotten"]
    assert not actions.plans(phone)
    with pytest.raises(ValueError, match="forgotten"):
        retry(None)
    assert not actions.tick(phone, KEYS)


def test_cancel_and_source_invalidation_stop_downstream_work(phone):
    plan = submit(phone)
    tick(phone)
    assert actions.cancel(phone, plan["id"])["status"] == "cancelled"
    assert not actions.tick(phone, KEYS)
    assert (phone.root / plan["outputs"][0]).is_file()
    assert not (phone.root / plan["outputs"][1]).exists()
    submit(phone)
    tick(phone)
    (stale,) = actions.tick(phone, {"report-v4"})
    assert stale["status"] == "stale" and stale["completed"] == 1
    assert not actions.tick(phone, KEYS)
    assert not reminders.list_items(phone)
    for invalid in [True, -1, 9999]:
        with pytest.raises(ValueError):
            actions.cancel(phone, invalid)


def test_crash_after_file_publication_recovers_same_bytes(phone, tmp_path, monkeypatch):
    plan = submit(phone, "brief", None)

    def crash(*args, **kwargs):
        raise RuntimeError("simulate interrupted SQLite commit")

    with monkeypatch.context() as patch:
        patch.setattr(actions, "_save", crash)
        with pytest.raises(RuntimeError, match="interrupted"):
            tick(phone)
    path = phone.root / plan["outputs"][0]
    stamp = path.stat().st_mtime_ns
    resumed = assistant.workspace(None, tmp_path)
    assert actions.plans(resumed)[0]["status"] == "queued"
    assert tick(resumed)["status"] == "done"
    assert path.stat().st_mtime_ns == stamp
    assert list((phone.root / "outbox").iterdir()) == [path]


def test_no_overwrite_even_when_file_changes_after_step(phone):
    plan = submit(phone)
    tick(phone)
    path = phone.root / plan["outputs"][0]
    path.write_text("edited", encoding="utf8")
    result = tick(phone)
    assert result["status"] == "failed" and result["completed"] == 1
    assert result["events"][-1]["error"] == "artifact_conflict"
    assert not (phone.root / plan["outputs"][1]).exists()
    assert path.read_text(encoding="utf8") == "edited"
    next_plan = submit(phone, "mail", None)
    future = phone.root / next_plan["outputs"][0]
    future.write_bytes(b"existing")
    assert tick(phone)["status"] == "failed"
    assert future.read_bytes() == b"existing"


@pytest.mark.parametrize("link_dir", [True, False])
def test_reject_symlink_destinations(phone, tmp_path, link_dir):
    plan = submit(phone, "brief", None)
    target = tmp_path / "outside"
    outbox = phone.root / "outbox"
    if link_dir:
        target.mkdir()
    else:
        outbox.mkdir()
        target.write_bytes(b"outside")
    try:
        (outbox if link_dir else phone.root / plan["outputs"][0]).symlink_to(
            target, target_is_directory=link_dir
        )
    except OSError:
        pytest.skip("symlink creation denied by OS")
    assert tick(phone)["status"] == "failed"
    if link_dir:
        assert not list(target.iterdir())
    else:
        assert target.read_bytes() == b"outside"


@pytest.mark.parametrize("recovers", [True, False])
def test_io_retry_is_bounded_and_never_leaks_paths(phone, advance, monkeypatch, recovers):
    submit(phone, "brief", None)

    def interrupted(*args):
        raise OSError("private path")

    with monkeypatch.context() as patch:
        patch.setattr(actions, "_publish", interrupted)
        assert tick(phone)["status"] == "retry"
        advance(4)
        assert not actions.tick(phone, KEYS)
        advance(5)
        assert tick(phone)["status"] == "retry"
        advance(14)
        assert not actions.tick(phone, KEYS)
        advance(15)
        if not recovers:
            assert tick(phone)["status"] == "failed"
    if recovers:
        assert tick(phone)["status"] == "done"
    assert not actions.tick(phone, KEYS)
    (plan,) = actions.plans(phone)
    assert plan["attempts"] == 3 and "private path" not in str(plan)
    assert not list((phone.root / "outbox").glob("*.part"))


def test_only_local_personal_store_can_execute(phone, tmp_path):
    private_worker = Store(phone.root, "writer", home=phone.root, isolated=True)
    shared = Store(tmp_path, "phone", home=tmp_path / "project")
    for store in [private_worker, shared]:
        for operation in [actions.plans, lambda s: actions.tick(s, KEYS), lambda s: submit(s)]:
            with pytest.raises(ValueError):
                operation(store)
    submit(phone)
    other = assistant.workspace(None, tmp_path / "other")
    shutil.copyfile(phone.path, other.path)
    assert tick(other)["status"] == "stale"
    assert not (other.root / "outbox").exists()


@pytest.mark.parametrize("remove", ["source", "feedback"])
def test_concurrent_revocation_wins_against_a_stale_snapshot(phone, tmp_path, remove):
    import json

    from contextdock import stream

    path = tmp_path / "my-notes.jsonl"
    observation = {
        "key": "first",
        "at": reminders.now_utc(),
        "topic": "展会",
        "title": "现场准备",
        "text": "我计划下周展示手机。",
    }
    path.write_text(json.dumps(observation), encoding="utf8")
    confirm = stream.connect(phone, "jsonl", path)["digest"]
    source = stream.connect(phone, "jsonl", path, confirm=confirm)["id"]
    card = stream.insights(phone)[0]
    submit(phone, "todo", None, card)
    other = actions.preview(phone, card, action="brief")
    if remove == "source":
        stream.disconnect(phone, source)
    else:
        stream.feedback(phone, card["key"], "dismiss")
    with pytest.raises(ValueError, match="Evidence changed"):
        actions.approve(phone, card, action="brief", digest=other["digest"])
    (plan,) = actions.tick(phone, {card["key"]})
    assert plan["status"] == "stale"
    assert not reminders.list_items(phone)


@pytest.mark.parametrize("remove", [True, False])
def test_dependency_revoked_during_final_step_rolls_back_new_todo(phone, monkeypatch, remove):
    item = submit(phone)
    for _ in range(3):
        assert tick(phone)["status"] == "running"
    previous = phone.root / item["outputs"][1]
    create = actions._todo

    def midway(db, plan):
        proof = create(db, plan)
        if remove:
            previous.unlink()
        else:
            previous.write_bytes(b"new contents")
        return proof

    monkeypatch.setattr(actions, "_todo", midway)
    result = tick(phone)
    assert result["status"] == "failed"
    assert result["completed"] == 3 and result["todo_id"] is None
    assert result["events"][-1]["error"] == "artifact_conflict"
    assert reminders.list_items(phone) == []
    assert not previous.exists() if remove else previous.read_bytes() == b"new contents"


def test_missing_outbox_is_never_recreated_for_approved_dependency(phone):
    submit(phone)
    tick(phone)
    shutil.rmtree(phone.root / "outbox")
    assert tick(phone)["status"] == "failed"
    assert not (phone.root / "outbox").exists()


def test_calendar_and_message_round_trip_through_independent_source_readers(phone):
    from contextdock import stream_sources

    result = submit(phone)
    for _ in range(4):
        tick(phone)
    _, calendar, mail = (phone.root / name for name in result["outputs"])
    (event,) = stream_sources.scan("calendar", str(calendar))
    (draft,) = stream_sources.scan("mail", str(mail))
    assert event["at"] == "2032-03-12T06:00:00Z"
    assert event["title"] == draft["title"] == INSIGHT["headline"]
    for read_back in (event, draft):
        assert read_back["text"].replace("\r\n", "\n") == result["content"]


def test_plan_listing_limit_returns_newest_unforgotten_rows(phone):
    first = submit(phone)
    latest = submit(phone)
    discarded = submit(phone)
    actions.forget(phone, discarded["id"])
    assert actions.plans(phone) == [latest, first]
    assert actions.plans(phone, limit=1) == [latest]
    assert actions.plans(phone, limit=0) == []
    for limit in (True, -1, "all", 2**63):
        with pytest.raises(ValueError):
            actions.plans(phone, limit=limit)
