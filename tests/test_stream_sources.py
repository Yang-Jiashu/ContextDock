"""Local export readers, their withdrawal semantics and input boundaries."""

import json
import os
import subprocess
from email.message import EmailMessage

import pytest
from test_attention_horizon import _repaired
from test_attention_workplace import _analysis
from test_docthinker_bridge import research, row
from test_extract import pdf

from contextdock import stream_sources
from contextdock.store import CredentialError
from contextdock.stream_sources import scan

STAMP = "2026-11-06T09:30:00+08:00"
UTC = "2026-11-06T01:30:00Z"
EVENT = {
    "key": "plan",
    "at": STAMP,
    "title": "Launch plan",
    "text": "Verify on cellular.",
    "topic": "Phone",
}


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def test_jsonl_exact_contract_utc_and_stable_identity(tmp_path):
    path = write(tmp_path / "input.jsonl", EVENT)
    (first,) = scan("jsonl", path)
    assert first == dict(EVENT, at=UTC)
    revised = dict(EVENT, text="Verified on cellular.")
    write(path, revised)
    assert scan("jsonl", str(path)) == [dict(revised, at=UTC)]
    assert scan("jsonl", write(tmp_path / "withdrawn.json", [])) == []


@pytest.mark.parametrize(
    "bad", ['{"at":', "null", '{"x":1,"x":2}', "NaN", "1e900", json.dumps(EVENT)]
)
def test_malformed_or_duplicate_entry_rejects_entire_source(tmp_path, bad):
    path = tmp_path / "batch.jsonl"
    path.write_text(json.dumps(EVENT) + "\n" + bad, encoding="utf-8")
    with pytest.raises(ValueError):
        scan("jsonl", path)


@pytest.mark.parametrize(
    "change",
    [
        {"at": "2026-01-01T08:00:00"},
        {"at": True},
        {"at": None},
        {"title": "中\u202etest"},
        {"text": "x" * 1801},
        {"text": "a\x00b"},
        {"key": " "},
        {"key": []},
        {"text": "\ud800"},
    ],
)
def test_invalid_fields_fail_privately(tmp_path, change):
    path = tmp_path / "private-fixture-name.jsonl"
    path.write_text(json.dumps({**EVENT, **change}), encoding="utf-8")
    with pytest.raises(ValueError) as caught:
        scan("jsonl", path)
    assert "private-fixture" not in str(caught.value)


@pytest.mark.parametrize("field", ("title", "topic", "text", "key"))
def test_check_entire_field_for_secrets_before_clipping(tmp_path, field):
    prefix = "x " * (85 if field in ("title", "topic") else 1)
    event = dict(EVENT)
    event[field] = prefix + "数据库密码是 sentinel321"
    with pytest.raises(CredentialError) as caught:
        scan("jsonl", write(tmp_path / "private.jsonl", event))
    assert "sentinel321" not in str(caught.value)


def test_docthinker_revision_visibility_scope_and_full_length(tmp_path):
    path = tmp_path / "page.json"
    visible = row("A" * 1999 + "B", recorded_at=1760000000)
    research(
        path,
        visible,
        row(id="future", valid_from=253402300799),
        row(id="inactive", status="deleted"),
        row(id="infer", confirmed_by_user=False),
        row(id="expired", valid_until=1),
        row(id="past", historical=True),
        row(id="private", redacted=True),
    )
    original = scan("docthinker", path)
    assert len(original) == 2 and all(r["title"].endswith("v1") for r in original)
    assert sorted(len(r["text"]) for r in original) == [200, 1800]
    research(path, row("New", revision=2))
    (revision,) = scan("docthinker", path)
    assert revision["key"] in {r["key"] for r in original}
    assert revision["title"].endswith("v2") and revision["text"] == "New"
    research(path, row(archived=True))
    assert scan("docthinker", path) == []
    for bad in [row(revision=False), row(session_id="#00002"), row(id=""), row(memory_id="other")]:
        with pytest.raises(ValueError):
            scan("docthinker", research(path, bad))


def test_workplace_quotes_only_direct_low_sensitivity_evidence(tmp_path):
    case = _analysis()
    case["hidden_hypotheses"] = [{"title": "private claim"}]
    (result,) = scan("workplace", write(tmp_path / "work.json", case))
    assert result["text"] == case["evidence"][0]["text"]
    assert "private claim" not in str(result)
    case["evidence"][0]["sensitivity"] = "high"
    assert scan("workplace", write(tmp_path / "work.json", case)) == []


def test_long_horizon_status_and_graph_stop_when_verified(tmp_path):
    view = _repaired()
    task = view["tasks"]["Record notification"]
    task["artifact"] = "/only/private"
    (result,) = scan("horizon", write(tmp_path / "task.json", view))
    assert result["text"].startswith("stale · Record notification\n")
    assert "Edit demo" in result["text"] and "private" not in str(result)
    task["validity"] = "verified"
    assert (
        scan("horizon", write(tmp_path / "graph.json", {"goal": view["goal"], "view": view})) == []
    )


def test_email_plain_part_only_stable_maildir_move(tmp_path):
    mail = EmailMessage()
    mail["Subject"] = "回复：实拍验收"
    mail["From"] = "private@example.org"
    mail["Message-ID"] = "<private-id@example.org>"
    mail["Date"] = "Fri, 06 Nov 2026 09:30:00 +0800"
    mail.set_content("需要真机录屏。")
    mail.add_alternative("<b>other text</b>", subtype="html")
    mail.add_attachment("private attachment", filename="notes.txt")
    path = tmp_path / "mail.eml"
    path.write_bytes(mail.as_bytes())
    (first,) = scan("mail", path)
    assert first["text"] == "需要真机录屏。" and first["topic"] == "实拍验收" and first["at"] == UTC
    assert "private" not in str(first)
    (tmp_path / "cur").mkdir()
    (tmp_path / "new").mkdir()
    original = path.rename(tmp_path / "new" / "one")
    assert scan("mail", tmp_path) == [first]
    original.rename(tmp_path / "cur" / "one-read")
    assert scan("mail", tmp_path) == [first]


def test_ical_unfold_escape_cancel_and_ignore_alarm(tmp_path):
    path = tmp_path / "schedule.ics"
    raw = (
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:one\r\nDTSTART:20261106T013000Z\r\n"
        "SUMMARY:Review\\, then\r\n  record\r\nDESCRIPTION:Line 1\\nLine 2\r\n"
        "BEGIN:VALARM\r\nDESCRIPTION:private\r\nACTION:EMAIL\r\nEND:VALARM\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:cancelled\r\nSTATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    path.write_bytes(raw.encode())
    (event,) = scan("calendar", path)
    assert event["title"] == "Review, then record" and event["at"] == UTC
    assert event["text"] == "Line 1\nLine 2"
    path.write_bytes(
        raw.replace("DTSTART:20261106T013000Z", "DTSTART;VALUE=DATE:20261106").encode()
    )
    assert scan("calendar", path)[0]["at"] == "2026-11-06T00:00:00Z"
    for bad in [
        raw[:-22],
        raw.replace("013000Z", "013000"),
        raw.replace("SUMMARY:", "RRULE:FREQ=DAILY\r\nSUMMARY:"),
    ]:
        path.write_bytes(bad.encode())
        with pytest.raises(ValueError):
            scan("calendar", path)


def test_browser_export_omits_address_and_search_terms(tmp_path):
    visit = {
        "at": STAMP,
        "title": "Portable tooling",
        "url": "https://example.org/private?q=sensitive#anchor",
    }
    (event,) = scan("history", write(tmp_path / "records.json", [visit]))
    assert event["topic"] == "example.org"
    assert all(part not in str(event) for part in ("private", "sensitive", "anchor"))
    with pytest.raises(ValueError):
        scan("history", write(tmp_path / "records.json", [dict(visit, url="file:///private")]))


@pytest.mark.parametrize("kind", ["chat", "agent"])
def test_conversation_role_preserved_without_tool_logs(tmp_path, kind):
    entries = [
        {"role": role, "timestamp": STAMP, "content": "Result", "topic": "Build"}
        for role in ("user", "assistant", "system", "tool")
    ]
    got = scan(kind, write(tmp_path / "log.json", entries))
    assert sorted(r["text"] for r in got) == ["assistant · Result", "user · Result"]


def test_github_issue_transition_preserves_identity_without_author(tmp_path):
    export = tmp_path / "issues.json"
    data = {
        "number": 42,
        "title": "Lock screen",
        "body": "Test on cellular",
        "state": "OPEN",
        "updatedAt": STAMP,
        "author": "private",
    }
    (first,) = scan("github", write(export, [data]))
    (closed,) = scan("github", write(export, [dict(data, state="CLOSED")]))
    assert first["key"] == closed["key"] and "private" not in str(first)
    assert first["text"].startswith("open") and closed["text"].startswith("closed")


def test_git_uses_only_explicit_local_checkout(tmp_path, monkeypatch):
    root = tmp_path / "repository"
    root.mkdir()

    def git(*args):
        subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "user.email=private@example.org",
                "-c",
                "user.name=private",
                *args,
            ],
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    git("commit", "--allow-empty", "-m", "Check mobile", "-m", "private body")
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other"))
    (first,) = scan("git", root)
    assert first["text"] == first["title"] == "Check mobile" and "private" not in str(first)
    with pytest.raises(ValueError):
        scan("git", tmp_path)


def test_documents_secret_across_chunk_boundary_and_nonrecursive_directory(tmp_path):
    path = tmp_path / "meeting.md"
    path.write_text("# Phone\nMeeting transcript", encoding="utf-8")
    (tmp_path / "subdir").mkdir()
    (tmp_path / "subdir" / "other.md").write_text("private")
    (tmp_path / ".hidden.txt").write_text("private")
    (tmp_path / "archive.sqlite3").write_text("private")
    (item,) = scan("docs", tmp_path)
    assert item["title"] == "Phone" and "private" not in str(item)
    path.write_text("x" * 1795 + " password=sensitive")
    with pytest.raises(CredentialError):
        scan("docs", tmp_path)


def test_pdf_import_uses_existing_isolated_extractor(tmp_path):
    path = tmp_path / "decision.pdf"
    path.write_bytes(pdf())
    assert scan("docs", path)[0]["text"] == "Hello #0"
    path.write_bytes(pdf(11))
    with pytest.raises(ValueError):
        scan("docs", path)


def test_scan_rejects_malformed_input_and_limits(tmp_path):
    with pytest.raises(ValueError):
        scan("invalid", tmp_path)
    with pytest.raises(ValueError):
        scan("mail", tmp_path / "not-present.eml")
    with pytest.raises(ValueError):
        scan("jsonl", write(tmp_path / "too-many.json", [dict(EVENT, key=i) for i in range(1001)]))
    large = tmp_path / "large.txt"
    large.write_bytes(b"a" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ValueError):
        scan("docs", large)


def test_changed_after_first_read_rejects_entire_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "one.md"
    path.write_text("initial")
    real = stream_sources._parse

    def update(*args):
        yield from real(*args)
        path.write_text("changed while reading")

    monkeypatch.setattr(stream_sources, "_parse", update)
    with pytest.raises(ValueError, match="changed during"):
        scan("docs", tmp_path)


@pytest.mark.skipif(os.name == "nt", reason="Windows link creation requires device privileges")
def test_symlinks_and_hardlinks_not_followed(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    secret = tmp_path / "outside.txt"
    secret.write_text("private")
    link = folder / "linked.txt"
    link.symlink_to(secret)
    for path in (link, folder):
        with pytest.raises(ValueError):
            scan("docs", path)
    link.unlink()
    link.hardlink_to(secret)
    with pytest.raises(ValueError):
        scan("docs", folder)
