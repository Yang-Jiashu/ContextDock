"""Public format examples use synthetic data. Parsing never contacts a project."""

import json
import socket
import subprocess
from pathlib import Path

import pytest
from test_remote import Browser, remote

from contextdock import bridges, reminders
from contextdock.store import Store


def parse(text, kind="auto"):
    return bridges.parse_import(kind=kind, text=text)


def titles(plan):
    return [step["title"] for step in plan["steps"]]


def event(name, start, *lines):
    return "\r\n".join(("BEGIN:VEVENT", "SUMMARY:" + name, start, *lines, "END:VEVENT"))


def calendar(*events):
    return "\r\n".join(("BEGIN:VCALENDAR", "VERSION:2.0", *events, "END:VCALENDAR", ""))


def test_longhorizon_task_file_reads_only_open_subtasks(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("A preview must not access external resources")

    for target, name in (
        (Path, "open"),
        (socket, "getaddrinfo"),
        (socket.socket, "connect"),
        (subprocess, "Popen"),
    ):
        monkeypatch.setattr(target, name, forbidden)
    task = {
        "goal": "Test a project",
        "nodes": [
            {
                "temp_id": "n1",
                "kind": "subtask",
                "title": "Check requirements",
                "specification": "private instructions",
                "schedulable": True,
                "verification_spec": {"type": "command", "command": "private command"},
                "metadata": {"script": {"produced_artifacts": [{"path": "private-file"}]}},
            },
            {"temp_id": "n2", "kind": "subtask", "title": "Review"},
            {"kind": "subtask", "title": "Already finished", "state": "verified"},
            {"kind": "subtask", "title": "Disabled", "schedulable": False},
            {"kind": "fact", "title": "Context"},
        ],
        "edges": [{"source": "n2", "target": "n1", "kind": "depends_on"}],
    }
    source = json.dumps(task)
    plan = parse(source)
    assert plan == parse(source, "longhorizon")
    assert plan == {
        "title": task["goal"],
        "steps": [
            {"title": "Check requirements", "due_at": None},
            {"title": "Review", "due_at": None},
        ],
        "warnings": [],
    }
    schedule = calendar(
        event(
            "Review",
            "DTSTART;TZID=Asia/Shanghai:20310804T090000",
            "ATTACH:file:///private-file",
            "URL:https://example.invalid",
        )
    )
    assert parse(schedule)["steps"][0]["due_at"] is None
    assert "private" not in repr(capsys.readouterr())


def test_workplace_analysis_excludes_people_risks_and_evidence():
    source = json.dumps(
        {
            "people": [{"name": "private name"}],
            "risks": [{"title": "private hypothesis"}],
            "evidence": [{"text": "private chat"}],
            "recommended_questions": ["谁确认交付？", "需要哪些材料？", "谁确认交付？"],
        }
    )
    result = parse(source, "workplace")
    assert result == parse(source)
    assert result["title"] == "WorkplaceThinker"
    assert titles(result) == ["谁确认交付？", "需要哪些材料？"]
    assert result["warnings"] == ["Skipped duplicate items."]
    assert "private" not in str(result)


def test_docthinker_snapshot_or_only_action_items():
    actions = {"action_items": ["Check appendix", "Edit references"]}
    source = json.dumps(
        {
            "source_name": "private file",
            "nodes": [{"title": "private node"}],
            "chunks": ["private passage"],
            "metadata": {"summary": "private summary", **actions},
        }
    )
    result = parse(source, "docthinker")
    assert result == parse(source) == parse(json.dumps(actions))
    assert result["title"] == "DocThinker"
    assert titles(result) == actions["action_items"]
    assert "private" not in str(result)


def test_markdown_boxes_ignore_fences_notes_and_checked_items():
    source = """\ufeff# 周末
- 提示信息
- [x] 已完成
- [X] Done
- [ ] 买牛奶
  * [ ] 还书
~~~md
+ [ ] example
~~~
```
- [ ] another example
```
1. [ ] 带伞
"""
    result = parse(source)
    assert result == parse(source, "markdown")
    assert result["title"] == "周末"
    assert titles(result) == ["买牛奶", "还书", "带伞"]
    assert all(step["due_at"] is None for step in result["steps"])


def test_markdown_plain_list_unicode_duplicates_and_preview_limit():
    lines = ["1) Café   chat", "+ CAFE\u0301 chat", "- " + "🤚" * 121]
    lines += [f"* Task {n}" for n in range(25)]
    result = parse("\n".join(lines))
    assert titles(result) == ["Café chat"] + [f"Task {n}" for n in range(11)]
    assert result["warnings"] == [
        "Skipped duplicate items.",
        "Skipped invalid or oversized items.",
        "Showing the first 12 items.",
    ]


def test_calendar_utc_folding_unescaping_and_nested_alarm_are_safe():
    source = calendar(
        event(
            "Review\\, first\\;\\nre\r\n port",
            "DTSTART:20320412T070500Z",
            "BEGIN:VALARM",
            "ACTION:EMAIL",
            "SUMMARY:private message",
            "END:VALARM",
        ),
        event("Review, first; report", "DTSTART;TZID=UTC:20320412T070500"),
        event("Review, first; report", "DTSTART:20320413T070500Z"),
    )
    assert (
        parse(source)
        == parse(source, "ical")
        == {
            "title": "iCalendar",
            "steps": [
                {"title": "Review, first; report", "due_at": "2032-04-12T07:05:00.000Z"},
                {"title": "Review, first; report", "due_at": "2032-04-13T07:05:00.000Z"},
            ],
            "warnings": ["Skipped duplicate items."],
        }
    )


def test_dates_without_utc_remain_visible_without_guessing_the_timezone():
    source = calendar(
        event("Holiday", "DTSTART;VALUE=DATE:20320229"),
        event("Dinner", "DTSTART:20320229T184500"),
        event("Meeting", 'DTSTART;TZID="America/New_York":20321107T013000'),
    )
    result = parse(source)
    assert titles(result) == [
        "Holiday [2032-02-29]",
        "Dinner [2032-02-29 18:45]",
        "Meeting [2032-11-07 01:30 America/New_York]",
    ]
    assert all(step["due_at"] is None for step in result["steps"])
    assert result["warnings"] == ["Set dates and local times manually."]


def test_cancelled_recurring_and_invalid_events_are_skipped():
    start = "DTSTART:20300402T090000Z"
    result = parse(
        calendar(
            event("Daily", start, "RRULE:FREQ=DAILY"),
            event("Changed", start, "RECURRENCE-ID:20300402T090000Z"),
            event("Cancelled", start, "STATUS:CANCELLED"),
            event("Invalid", "DTSTART:20300229T090000Z"),
            event("Invalid zone", "DTSTART;TZID=../../private:20300402T090000"),
            event("One time", start),
        )
    )
    assert titles(result) == ["One time"]
    assert result["warnings"] == [
        "Skipped recurring or cancelled events.",
        "Skipped invalid or oversized items.",
    ]


@pytest.mark.parametrize(
    "source",
    [
        '{"action_items":["draft"],"action_items":["second"]}',
        '{"recommended_questions":[],"action_items":["a"]}',
        '{"recommended_questions":["draft"],"number":NaN}',
        '{"goal":1,"nodes":[]}',
        '{"action_items":"draft"}',
        '{"action_items":["\\ud800"]}',
        '{"action_items":["private\\u0000"]}',
        "[" * 4000 + "]" * 4000,
        "BEGIN:VCALENDAR\nEND:VEVENT",
        "BEGIN:VEVENT\nSUMMARY:Incomplete",
        "BEGIN:VEVENT\nSUMMARY:Duplicate\nSUMMARY:Duplicate\nEND:VEVENT",
        "BEGIN:VCALENDAR\nMETHOD:CANCEL\nEND:VCALENDAR",
        "- [X] Completed\n- informational note",
        "- [ ] private\u202edirection",
        "   ",
        "/local/private/file.json",
        "https://example.invalid/tasks.json",
        42,
        None,
    ],
)
def test_invalid_or_empty_input_never_leaks_source(source):
    with pytest.raises(ValueError) as error:
        parse(source)
    assert "private" not in str(error.value)


@pytest.mark.parametrize("kind", [None, "shell", 4, [], {}])
def test_explicit_kinds_are_a_closed_set(kind):
    with pytest.raises(ValueError, match="supported import format"):
        parse("- [ ] read", kind)


def test_input_limits_use_utf8_bytes_and_screen_credentials():
    raw = "- [ ] read\n"
    assert titles(parse(raw.ljust(bridges.MAX_BYTES))) == ["read"]
    with pytest.raises(ValueError, match="120 KiB"):
        parse(raw + "字" * (bridges.MAX_BYTES // 3))
    for source in ("- password=private", '{"action_items":["pass\\u0077ord=private"]}'):
        with pytest.raises(ValueError, match="Remove credentials") as exc:
            parse(source)
        assert "private" not in str(exc.value)


def test_only_the_callers_explicit_confirmation_creates_a_personal_todo(tmp_path):
    store = Store(tmp_path, "phone", home=tmp_path / "state")
    result = parse(event("Visit", "DTSTART:20320229T150000Z"))
    assert reminders.list_items(store) == []
    item = reminders.add(store, request_id="confirmed-visit", **result["steps"][0])
    assert item["due_at"] == "2032-02-29T15:00:00.000Z"
    assert len(reminders.list_items(store)) == 1
    assert store.revision() == 0


def test_http_import_requires_a_paired_personal_editor(tmp_path):
    store = Store(tmp_path, "phone", home=tmp_path / "state")
    payload = {"kind": "markdown", "text": "- [ ] Review"}
    path = "personal/import"
    with remote(store, personal=False, edit=True) as server:
        Browser(server).pair(server.codes[0]).api(path, payload, expect=404)
    with remote(store, personal=True, edit=False) as server:
        browser = Browser(server)
        browser.api(path, payload, expect=401)
        browser.pair(server.codes[0]).api(path, payload, expect=403)
    assert reminders.list_items(store) == []


def test_http_import_is_bounded_and_only_reviewed_steps_are_saved(tmp_path, capsys):
    store = Store(tmp_path, "phone", home=tmp_path / "state")
    source = "# Plans\n- [ ] Bring notes\n- [ ] Private draft\n"
    payload = {"kind": "auto", "text": source.ljust(bridges.MAX_BYTES)}
    path = "personal/import"
    with remote(store, personal=True, edit=True) as server:
        browser = Browser(server).pair(server.codes[0])
        browser.api(path, {}, headers={"Origin": "https://other.invalid"}, expect=403)
        browser.api(path, {}, headers={"Content-Length": str(256 * 1024 + 1)}, expect=413)
        browser.api(path, {**payload, "text": payload["text"] + "x"}, expect=409)
        browser.api(path, {**payload, "file": "ignored"}, expect=409)
        preview = browser.api(path, payload)
        assert titles(preview) == ["Bring notes", "Private draft"]
        before = browser.api("personal")
        assert before["todos"] == before["goals"] == []
        preview["steps"][0]["title"] = "Bring handouts"
        approved = {
            "title": preview["title"],
            "steps": preview["steps"][:1],
            "request_id": "confirmed",
        }
        goal = browser.api("personal/goal", approved)
        assert goal == browser.api("personal/goal", approved)
        after = browser.api("personal")
        assert [row["title"] for row in after["todos"]] == ["Bring handouts"]
        assert after["goals"] == [goal]
        assert after["threads"] == [] and store.revision() == 0
    with store._transaction() as db:
        data = "\n".join(db.iterdump())
    out, err = capsys.readouterr()
    assert "Private draft" not in data + out + err
