"""Private milestones, deliberate changes of mind and cross-year recall."""

import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, backup, reminders, secretary

START = datetime(2024, 2, 29, 1, tzinfo=UTC)
PARAMS = {
    "title": "县图书馆开放计划",
    "topic": "图书馆",
    "why": "先增加开放天数",
    "next": "联系志愿者",
    "at": "2024-02-29T09:00",
    "zone": "+08:00",
    "every": "year",
    "policy": "adaptive",
    "constraint": "不能超过人员预算",
}


@pytest.fixture
def app(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "original")) as store:
        secretary.track(store, **PARAMS, now=START)
        yield store


def mark(app, revision, **extras):
    options = {
        "status": "waiting",
        "outcome": "已提交预算，等人事确认",
        "next": "向人事索取书面答复",
    }
    return secretary.checkpoint(app, 1, revision, **(options | extras))["continuity"]


def test_recall_after_transfer_change_of_mind_and_completion(app, tmp_path):
    secretary.choose(app, "图书馆", "remind", "order", explicit=True, now=START)
    before = secretary.tick(app, now=START)["reviews"][0]
    assert before["todo_id"]
    waiting = mark(app, 1, evidence="预算 2024 第三版", now=START + timedelta(days=2))
    assert waiting["uncertainties"] == ["waiting"]
    assert waiting["last"]["evidence"] == "预算 2024 第三版"
    assert reminders.list_items(app)[0]["done"]
    after_gap = datetime(2032, 2, 29, 1, tzinfo=UTC)
    latest = secretary.tick(app, now=after_gap)["reviews"][0]
    assert "已提交预算" in latest["summary"] and latest["skipped"] == 7
    assert (
        "year_without_update"
        in secretary.recap(app, 1, now=after_gap)["continuity"]["uncertainties"]
    )
    changed = mark(
        app,
        2,
        status="changed",
        outcome="调查发现夜间需求更强",
        next="申请夜间开放",
        why="优先保障晚班职工",
        now=after_gap,
    )
    assert changed["age_days"] == 2922
    assert changed["previous_decision"]["why"] == PARAMS["why"]
    assert changed["current"]["why"] == "优先保障晚班职工"
    assert changed["current"]["constraint"] == PARAMS["constraint"]
    assert changed["unresolved"] == "申请夜间开放"
    assert changed["uncertainties"] == []
    mark(
        app,
        3,
        status="blocked",
        outcome="夜间照明没有验收",
        next="联系工程负责人",
        now=after_gap + timedelta(minutes=1),
    )
    archive = tmp_path / "local.backup"
    backup.create(tmp_path / "original", archive)
    backup.restore(tmp_path / "new", archive)
    future = datetime(2036, 2, 29, 1, tzinfo=UTC)
    with closing(assistant.workspace(None, tmp_path / "new")) as clone:
        assert secretary.recap(clone, 1, now=future) == secretary.recap(app, 1, now=future)
        info = secretary.show(clone, 1, now=future)["continuity"]
        assert info["uncertainties"] == ["blocked", "year_without_update"]
        assert info["unresolved"] == "联系工程负责人"
        assert info["years"] == {"2032": {"changed": 1, "blocked": 1}, "2024": {"waiting": 1}}
        summary = secretary.tick(clone, now=future)["reviews"][0]["summary"]
        assert (
            "照明没有验收" in summary and "向人事" not in summary and PARAMS["why"] not in summary
        )
        final = secretary.checkpoint(
            clone, 1, 4, status="completed", outcome="核验通过，按期开放", now=future
        )
        assert not final["continuity"]["unresolved"]
        assert final["continuity"]["last"]["status"] == "completed"
        assert all(r["done"] for r in reminders.list_items(clone))
        assert not secretary.tick(clone, now=datetime(2060, 1, 1, tzinfo=UTC))["reviews"]
        with pytest.raises(ValueError, match="ended"):
            mark(clone, 5)
    backup.create(tmp_path / "new", tmp_path / "another.backup")


def test_late_revision_no_op_cannot_revive_old_intent(app):
    mark(app, 1, now=START)
    with pytest.raises(ValueError, match="revision is 2"):
        mark(app, 1, now=START)
    secretary.change(app, 1, 2, state="paused", now=START)
    assert not secretary.recap(app, 1)["continuity"]["unresolved"]
    secretary.change(app, 1, 3, changes={"every": "week"}, now=START)
    secretary.change(app, 1, 4, state="active", now=START)
    assert secretary.show(app, 1, now=START)["continuity"]["last"]["status"] == "waiting"
    secretary.change(app, 1, 5, changes={"why": "改为新馆建设"}, now=START)
    secretary.change(app, 1, 6, changes={"why": PARAMS["why"]}, now=START)
    info = secretary.recap(app, 1, now=START)["continuity"]
    assert info["last"] is None
    assert info["previous_decision"]["why"] == "改为新馆建设"
    assert "已提交预算" not in secretary.tick(app, now=START)["reviews"][0]["summary"]


def test_multi_process_cli_recall_and_bounded_history(app, tmp_path):
    def run(*args):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "contextdock",
                    "--home",
                    str(tmp_path / "original"),
                    "secretary",
                    *args,
                ],
                encoding="utf-8",
            )
        )

    post = run(
        "checkpoint",
        "1",
        "--revision",
        "1",
        "--status",
        "changed",
        "--outcome",
        "New rule",
        "--why",
        "Keep weekends open",
        "--next",
        "Ask for Saturday coverage",
    )
    assert post["intent"]["revision"] == 2
    for rev in range(2, 31):
        mark(app, rev, status="progress", outcome=f"Stage {rev}", next=f"Stage {rev + 1}")
    data = run("recap", "1")
    assert "history" not in data
    info = data["continuity"]
    assert len(info["progress"]) == 5
    assert info["last"]["revision"] == 31
    assert info["unresolved"] == "Stage 31"
    assert info["current"]["why"] == "Keep weekends open"
    assert info["previous_decision"]["why"] == PARAMS["why"]


def test_concurrent_checkpoint_and_web_privilege(app, tmp_path):
    def attempt(n):
        with closing(assistant.workspace(None, tmp_path / "original")) as other:
            try:
                return bool(mark(other, 1, outcome=f"Approval {n}"))
            except ValueError as exc:
                assert "revision is 2" in str(exc)
                return False

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(attempt, range(8))) == 1
    data = {
        "id": 1,
        "revision": 2,
        "status": "blocked",
        "outcome": "No staff",
        "next": "Contact supervisor",
    }
    path = "/api/personal/secretary_checkpoint"
    with pytest.raises(ValueError):
        assistant.mutate(app, path, data, "guest", local=False)
    assert assistant.mutate(app, path, data, "owner", local=True)["intent"]["revision"] == 3
    with pytest.raises(ValueError):
        assistant.mutate(app, path, data | {"revision": 3, "approve": True}, "owner", local=True)


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "completed", "next": "create new project"},
        {"status": "changed"},
        {"status": "changed", "why": PARAMS["why"]},
        {"status": "waiting", "why": "unannounced"},
        {"status": "progress", "next": None},
        {"status": "send"},
        {"outcome": ""},
        {"outcome": "x" * 721},
        {"evidence": "x" * 181},
        {"evidence": "password = sampleValueOnly123"},
        {"evidence": None},
    ],
)
def test_bad_input_never_invalidates_existing_revision(app, changes):
    with pytest.raises(ValueError):
        mark(app, 1, **changes)
    assert secretary.show(app, 1)["intent"]["revision"] == 1


def test_prior_backup_without_milestone_table_remains_readable(app, tmp_path):
    path = tmp_path / "old.backup"
    backup.create(tmp_path / "original", path)
    with closing(sqlite3.connect(path)) as db:
        db.execute("DROP TABLE secretary_milestones")
        db.execute("DROP TABLE secretary_choice_floor")
        db.commit()
    backup.restore(tmp_path / "new", path)
    with closing(assistant.workspace(None, tmp_path / "new")) as clone:
        assert secretary.recap(clone, 1)["continuity"]["last"] is None
        assert mark(clone, 1)["last"]["revision"] == 2


@pytest.mark.parametrize(
    "query",
    [
        "DELETE FROM secretary_milestones",
        "UPDATE secretary_milestones SET status='completed'",
        "UPDATE secretary_milestones SET revision=1",
        "UPDATE secretary_milestones SET outcome=''",
        "UPDATE secretary_history SET event='done' WHERE revision=1",
    ],
)
def test_corrupt_milestone_restore_rejected(app, tmp_path, query):
    mark(app, 1)
    path = tmp_path / "archive"
    backup.create(tmp_path / "original", path)
    with closing(sqlite3.connect(path)) as db:
        db.execute(query)
        db.commit()
    with pytest.raises(ValueError, match="secretary"):
        backup.restore(tmp_path / "new", path)


def test_patterns_ignore_daily_duplicates_and_keep_provenance_after_reversal(app):
    for year, choice in ((2023, "brief"), (2024, "brief"), (2026, "remind")):
        for i in range(3):
            secretary.choose(
                app, "图书馆", choice, f"{year}-{i}", now=datetime(year, 4, i + 1, tzinfo=UTC)
            )
    for i in range(12):
        secretary.choose(
            app, "图书馆", "remind", f"same-day-{i}", now=datetime(2025, 5, 3, tzinfo=UTC)
        )
    now = datetime(2026, 6, 1, tzinfo=UTC)
    patterns = secretary.recap(app, 1, now=now)["patterns"]
    assert [p["signal"] for p in patterns] == ["first", "consistent", "insufficient", "shift"]
    assert patterns[2]["days"] == 1 and patterns[2]["evidence"] == []
    assert set(patterns[3]["evidence"]) == {"2026-0", "2026-1", "2026-2"}
    secretary.choose(app, "图书馆", "brief", "opposition", now=datetime(2026, 4, 1, tzinfo=UTC))
    last = secretary.recap(app, 1, now=now)["patterns"][-1]
    assert last["conflicted"] == 1 and last["signal"] == "insufficient"
    secretary.forget_preference(app, "图书馆")
    assert secretary.recap(app, 1, now=now)["patterns"] == []


def test_recap_rechecks_access_and_never_promotes_signal_to_order(app, tmp_path):
    from email.message import EmailMessage

    from contextdock import stream

    secretary.change(app, 1, 1, changes={"topic": "OR825 contract renewal"})
    a = tmp_path / "in.eml"
    b = tmp_path / "calendar.ics"
    mail = EmailMessage()
    mail["Subject"] = "OR825 contract renewal"
    mail["Date"] = "Sun, 17 May 2026 09:00:00 +0800"
    mail["Message-ID"] = "<example@office.test>"
    mail.set_content("Renewal requested")
    a.write_bytes(mail.as_bytes())
    b.write_text(
        "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:one\nSUMMARY:OR825 contract extension\n"
        "DTSTART:20260518T140000Z\nEND:VEVENT\nEND:VCALENDAR\n"
    )
    for kind, path in (("mail", a), ("calendar", b)):
        preview = stream.connect(app, kind, path)
        chosen = stream.connect(app, kind, path, preview["digest"])["id"]
    result = secretary.recap(app, 1)
    assert result["related"][0]["kind"] == "semantic"
    assert result["continuity"]["unresolved"] == PARAMS["next"]
    assert secretary.show(app, 1)["related"] == result["related"]
    stream.disconnect(app, chosen)
    assert not secretary.recap(app, 1)["related"]
    assert "OR825 contract extension" not in json.dumps(secretary.show(app, 1))


def test_withdrawn_order_cannot_reactivate_old_reminders_even_after_restore(app, tmp_path):
    for i in range(3):
        secretary.choose(app, "图书馆", "remind", str(i), now=START - timedelta(days=3 - i))
    secretary.choose(app, "图书馆", "remind", "old", explicit=True, now=START)
    later = START + timedelta(days=1)
    secretary.choose(app, "图书馆", "brief", "new", explicit=True, now=later)
    assert secretary.preference(app, "图书馆", now=START)["preference"]["origin"] == "unknown"
    secretary.forget_preference(app, "图书馆", source="new", now=later)
    retired = secretary.preference(app, "图书馆", now=later)["preference"]
    assert retired["origin"] == "unknown" and retired["evidence_count"] == 4
    archive = tmp_path / "retired.backup"
    backup.create(tmp_path / "original", archive)
    backup.restore(tmp_path / "new", archive)
    with closing(assistant.workspace(None, tmp_path / "new")) as clone:
        assert secretary.tick(clone, now=later)["reviews"][0]["decision"] == "brief"
        secretary.choose(clone, "图书馆", "remind", "fresh", explicit=True, now=later)
        assert (
            secretary.preference(clone, "图书馆", now=later)["preference"]["origin"] == "explicit"
        )


def test_calendar_edits_do_not_renew_a_stale_mandate_or_unblock_scheduling(app):
    from contextdock import autonomy

    now = START + timedelta(days=390)
    changes = [
        {"every": "year"},  # Saving unchanged form fields is not a progress update.
        {"every": "month", "zone": "UTC", "at": "2027-01-02T09:30"},
        {"policy": "brief", "next": PARAMS["next"]},
    ]
    for revision, edit in enumerate(changes, 1):
        secretary.change(app, 1, revision, changes=edit, now=now)
        info = secretary.recap(app, 1, now=now)["continuity"]
        assert info["days_since_update"] == 390
        assert "year_without_update" in info["uncertainties"]
    scope = {
        "minutes": 45,
        "window_start": "09:00",
        "window_end": "18:00",
        "deadline": (now + timedelta(days=1)).isoformat(),
        "calendar_free": True,
    }
    block = autonomy.grant(app, 1, 4, now=now, **scope)["grant"]
    assert block["state"] == "review" and block["reason"] == "year_without_update"
    assert not reminders.list_items(app)

    secretary.change(app, 1, 4, changes={"next": "核实下一批志愿者名单"}, now=now)
    info = secretary.recap(app, 1, now=now)["continuity"]
    assert info["days_since_update"] == 0 and not info["uncertainties"]
    assert autonomy.grant(app, 1, 5, now=now, **scope)["grant"]["state"] == "planned"


def test_last_real_update_survives_scheduling_edits_and_migration(app, tmp_path):
    secretary.change(app, 1, 1, changes={"why": "调整为夜间开放"}, now=START + timedelta(days=4))
    then = START + timedelta(days=8)
    mark(app, 2, status="progress", now=then)
    later = then + timedelta(days=365)
    secretary.change(app, 1, 3, changes={"every": "week"}, now=later)
    archive = tmp_path / "old-mandate"
    backup.create(tmp_path / "original", archive)
    backup.restore(tmp_path / "restored", archive)
    with closing(assistant.workspace(None, tmp_path / "restored")) as clone:
        info = secretary.recap(clone, 1, now=later)["continuity"]
        assert info["days_since_update"] == 365 and info["last"]["revision"] == 3
        assert "year_without_update" in info["uncertainties"]
        mark(clone, 4, status="progress", next="确认志愿者可以参与", now=later)
        secretary.change(clone, 1, 5, changes={"zone": "UTC"}, now=later + timedelta(days=1))
        info = secretary.recap(clone, 1, now=later + timedelta(days=2))["continuity"]
        assert info["days_since_update"] == 2 and "year_without_update" not in info["uncertainties"]
