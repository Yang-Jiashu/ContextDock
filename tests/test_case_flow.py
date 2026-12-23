"""Fast CLI regression cases. The separate month replay requires a real model."""

import json
from contextlib import closing

import pytest

from contextdock import assistant, case_advice, cli, project_memory, reminders
from contextdock.store import Store
from examples.first_song import append, at, calendar, quote, setup
from examples.first_song_smtp import smtp_sink


@pytest.fixture
def case(tmp_path, monkeypatch, capsys):
    with smtp_sink() as (transport, deliveries):
        setup(tmp_path, transport)

        def invoke(op, *options, when="04-18 15:05", fail=False):
            base = [
                "--home",
                str(tmp_path / "home"),
                "--project",
                str(tmp_path / "project"),
                "--envelope",
                "case",
                str(tmp_path),
                "--at",
                at(when),
            ]
            code = cli.main([*base, op, *options])
            result = json.loads(capsys.readouterr().out)
            assert code == int(fail) and result["ok"] != fail, result
            return result["error"] if fail else result["result"]

        monkeypatch.setattr(
            case_advice.stream_model,
            "_complete",
            lambda *args: {"展台搭建": 120000, "宣传物料": 80000},
        )
        yield invoke, deliveries


def approve(call):
    draft = call("propose", "--model", "local", "--port", "18876")
    return call("apply", "--confirm", draft["digest"])


def test_project_memory_is_authoritative_and_previews_expire(case, tmp_path):
    call, deliveries = case
    approved = approve(call)
    quote(tmp_path, 1)
    preview = call("client")
    with closing(Store(tmp_path / "project", "editor", home=tmp_path / "home")) as project:
        project_memory.change(project, "archive", approved["memory_id"], revision=1)
    call("client", "--confirm", preview["digest"], fail=True)
    assert not deliveries


def test_replaced_or_deleted_quote_cannot_restore_permission(case, tmp_path):
    call, deliveries = case
    approve(call)
    quote(tmp_path, 1)
    preview = call("client")
    quote(tmp_path, 2, wrong=True)
    assert call("check")["quote"]["status"] == "blocked"
    (tmp_path / "inbox" / "2.eml").unlink()
    assert call("check")["quote"]["status"] == "changed"
    call("client", "--confirm", preview["digest"], fail=True)
    assert not deliveries


def test_overdue_creates_one_personal_reminder_across_restarts(case, tmp_path):
    call, _ = case
    approve(call)
    result = call("check")
    assert call("check")["alerts"] == []
    with closing(assistant.workspace(None, tmp_path / "home")) as private:
        [entry] = reminders.list_items(private)
        assert entry["id"] == result["alerts"][0]["todo_id"]
        assert "报价" in entry["title"]


def test_proposal_cannot_be_redirected(case, tmp_path):
    call, _ = case
    draft = call("propose", "--model", "local", "--port", "18876")
    cfg = tmp_path / "config.json"
    data = json.loads(cfg.read_bytes())
    data["client"] = "different@example.test"
    cfg.write_text(json.dumps(data))
    call("apply", "--confirm", draft["digest"], fail=True)


def test_replay_never_targets_external_smtp(case, tmp_path):
    call, _ = case
    cfg = tmp_path / "config.json"
    data = json.loads(cfg.read_bytes())
    data["transport"] = {"mode": "ssl", "host": "mail.example.test", "port": 465}
    cfg.write_text(json.dumps(data))
    assert "Replay" in call("check", fail=True)["message"]


def test_weekly_from_project_only_and_no_cancel_after_withdrawal(tmp_path, case):
    call, deliveries = case
    for day in ("04-25", "05-09"):
        append(tmp_path, day + " 16:00", "阿言", topic="阿言", text="来听吗？")
        append(tmp_path, day + " 16:03", "lin", topic="阿言", text="下次一定。")
    calendar(tmp_path)
    with closing(Store(tmp_path / "project", "author", home=tmp_path / "home")) as project:
        project.write("internal-only", kind="progress")
        project.write("prepared note", kind="progress", to_agent="weekly")
    assert call("check", when="05-18 17:40")["agenda"]["can_propose"]
    preview = call("weekly", when="05-18 17:42")
    assert "internal-only" not in preview["body"] and "prepared note" in preview["body"]
    call("weekly", "--confirm", preview["digest"], when="05-18 17:42")
    assert len(deliveries) == 1
    for i in range(1, 7):
        append(tmp_path, "05-18 17:45", f"p{i}", kind="confirm", meeting_uid="weekly", sequence=1)
    digest = call("cancel", when="05-18 17:46")["digest"]
    append(tmp_path, "05-18 17:47", "p1", kind="reject", meeting_uid="weekly", sequence=1)
    call("cancel", "--confirm", digest, when="05-18 17:48", fail=True)
    assert b"CANCELLED" not in (tmp_path / "calendar.ics").read_bytes()
    history = call("graph", when="05-18 17:48")
    assert [n["event"] for n in history["nodes"]][-3:] == ["weekly", "ready", "withdrawal"]
    assert history["edges"][-1]["relation"] == "revoked"
    append(tmp_path, "05-18 17:49", "p1", kind="confirm", meeting_uid="weekly", sequence=1)
    call("cancel", "--confirm", digest, when="05-18 17:50", fail=True)
    fresh = call("cancel", when="05-18 17:50")
    call("cancel", "--confirm", fresh["digest"], when="05-18 17:51")
    assert b"CANCELLED" in (tmp_path / "calendar.ics").read_bytes()
    history = call("graph", when="05-18 17:51")
    assert [n["event"] for n in history["nodes"]][-3:] == ["withdrawal", "ready", "cancelled"]
    assert history["edges"][-1]["relation"] == "approved_cancel"


@pytest.mark.parametrize("model_choice", ["ask_team", "ask_priority"])
def test_suggestion_facts_do_not_come_from_the_model(monkeypatch, model_choice):
    monkeypatch.setattr(
        case_advice.stream_model, "_complete", lambda *args: {"choice": model_choice}
    )
    state = {
        "can_propose": True,
        "missed": [],
        "meeting": {"summary": "明天的评审"},
        "event": {"summary": "演出"},
        "minutes_left": 18,
        "early_minutes": 9,
        "late_minutes": 32,
        "reason": "评审后出发将迟到 32 分钟。",
    }
    result = case_advice.suggest(state, "local", 18876)
    assert result["answer"]["question"].startswith(state["reason"])
    assert "错过了" not in result["answer"]["question"]
    monkeypatch.setattr(
        case_advice.stream_model, "_complete", lambda *args: {"choice": "错过了本周的项目会"}
    )
    with pytest.raises(ValueError):
        case_advice.suggest(state, "local", 18876)


def test_personal_backup_does_not_reauthorize_delivery(case, tmp_path):
    from contextdock import backup

    call, _ = case
    approve(call)
    call("check")
    pending = call("followup")
    path = tmp_path / "snapshot.db"
    backup.create(tmp_path / "home", path)
    assert pending["digest"].encode() not in path.read_bytes()
    destination = tmp_path / "moved"
    backup.restore(destination, path)
    with closing(assistant.workspace(None, destination)) as private:
        with private._transaction() as db:
            assert not db.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'case_%'").fetchall()
        assert len(reminders.list_items(private)) == 1
