"""Portable snapshots include journal data, never active tasks or filesystem contents."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from contextdock import transfer
from contextdock.store import Store
from contextdock.transfer import annotate_origins, export_bundle, import_bundle


@pytest.fixture
def pair(tmp_path):
    home = tmp_path / "home"
    src, dst = tmp_path / "甲", tmp_path / "乙"
    src.mkdir()
    dst.mkdir()
    return Store(src, "codex", home=home), Store(dst, "cursor", home=home), tmp_path / "notes.json"


def test_snapshot_round_trip(pair):
    src, dst, path = pair
    (src.root / "sample").write_text("never copy file contents")
    note = src.write("Verify 中文", "handoff", ["sample"], "cursor", "hidden_request_key")
    task = src.create_task("test changes")
    src.change_task(task["id"], "claim")
    src.change_task(task["id"], "finish", "all checks passed")
    out = export_bundle(src, path)
    assert out == {
        "project": "甲",
        "notes": 4,
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    text = path.read_text(encoding="utf-8")
    for excluded in ("never copy file contents", str(src.root), "request_id", "hidden_request_key"):
        assert excluded not in text
    assert import_bundle(dst, path, dry_run=True) == {
        "project": "乙",
        "source": "甲",
        "notes": 4,
        "dry_run": True,
        "imported": 4,
        "skipped": 0,
    }
    assert dst.read()["revision"] == 0
    with dst._transaction() as db:
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='transfer_origins'"
        ).fetchone()
    assert import_bundle(dst, path)["imported"] == 4
    assert import_bundle(dst, path)["skipped"] == 4
    assert dst.list_tasks()["tasks"] == []
    data = dst.read(after=0)
    with dst._transaction() as db:
        annotate_origins(db, data["notes"])
    assert data["notes"][0] == {**note, "origin": {"project": "甲", "id": note["id"]}}
    assert "all checks passed" in data["notes"][-1]["body"]
    # Re-export from another machine and merge back without duplicating native notes.
    dst.write("回执")
    other = path.with_name("return.json")
    export_bundle(dst, other)
    assert import_bundle(src, other)["imported"] == 1
    assert import_bundle(src, other)["skipped"] == 5
    assert src.read()["notes"][0]["body"] == "回执"


def test_overlapping_bundles_and_same_name_projects(pair):
    src, dst, path = pair
    checkout = dst.root / src.root.name
    checkout.mkdir()
    copy = Store(checkout, "codex", home=dst.path.parent)
    src.write("original")
    copy.write("different text with same ID and project")
    export_bundle(src, path)
    assert import_bundle(copy, path)["imported"] == 1
    src.write("additional entry")
    full = path.with_name("full.json")
    export_bundle(src, full)
    data = json.loads(full.read_bytes())
    data["notes"] += data["notes"]
    full.write_text(json.dumps(data))
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: import_bundle(copy, full), range(4)))
    assert sum(r["imported"] for r in results) == 1
    assert copy.read()["revision"] == 3


def test_notes_only_reports_digest_of_actual_bytes(pair):
    src, _, path = pair
    src.write("First draft")
    preview = export_bundle(src, path, dry_run=True, notes_only=True)
    src.write("Another agent updated the journal")
    actual = export_bundle(src, path, notes_only=True)
    assert actual["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert actual["sha256"] != preview["sha256"]


@pytest.mark.parametrize(
    "unsafe",
    ["../test", "a\\b", "a\nb", "a\u2028b", "a\u202eb", "a\x00b", "\u200d", ".\u200d."],
)
def test_project_labels_still_reject_controls_paths_and_empty_labels(unsafe):
    with pytest.raises(ValueError):
        transfer._project(unsafe)


def test_atomic_export_no_overwrite(pair):
    src, _, path = pair
    src.write("here")
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(export_bundle, src, path) for _ in range(3)]
    assert sum(f.exception() is None for f in futures) == 1
    original = path.read_bytes()
    src.write("new")
    with pytest.raises(FileExistsError):
        export_bundle(src, path)
    assert path.read_bytes() == original
    assert not list(path.parent.glob("tmp*"))


@pytest.mark.parametrize(
    "bad",
    [
        {"body": "sk-" + "a" * 32},
        {"body": "x" * 4001},
        {"body": "look at /home/someone/test"},
        {"agent": "bad name"},
        {"kind": "unknown"},
        {"files": ["../elsewhere"]},
        {"files": ["C:/Users/me/test"]},
        {"files": ["/outside"]},
        {"files": None},
        {"origin": {"project": "x", "id": True}},
        {"created_at": "2020-03-01"},
        {"request_id": "unused"},
    ],
)
def test_bad_entry_rejects_whole_import(pair, bad):
    src, dst, path = pair
    src.write("first")
    src.write("last")
    export_bundle(src, path)
    data = json.loads(path.read_bytes())
    data["notes"][-1].update(bad)
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        import_bundle(dst, path)
    assert dst.read()["revision"] == 0


def test_malformed_and_oversized_input(pair, monkeypatch):
    src, dst, path = pair
    src.write("one")
    for raw in (b"[]", b"\x80", b"{", b'{"format":"v2"}', b'{"a":1,"a":1}'):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            import_bundle(dst, path)
    monkeypatch.setattr(transfer, "MAX_BYTES", 32)
    path.write_bytes(b" " * 33)
    with pytest.raises(ValueError, match="too large"):
        import_bundle(dst, path)
    path.unlink()
    with pytest.raises(ValueError):
        export_bundle(src, path)
    assert not path.exists()
    assert dst.read()["revision"] == 0


def test_batch_rollback(pair):
    src, dst, path = pair
    src.write("first")
    src.write("second")
    export_bundle(src, path)
    with dst._transaction(write=True) as db:
        db.execute("""CREATE TRIGGER stop_second BEFORE INSERT ON notes WHEN NEW.body='second'
                      BEGIN SELECT RAISE(FAIL,'simulate failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        import_bundle(dst, path)
    assert dst.read()["revision"] == 0
    with dst._transaction() as db:
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='transfer_origins'"
        ).fetchone()


def test_local_paths_in_prose_refuse_export(pair):
    src, _, path = pair
    src.write("记录位于：/home/testing/private.md")
    with pytest.raises(ValueError, match="local file path"):
        export_bundle(src, path)
    assert not path.exists()


def test_review_and_explicit_skip_unsafe(pair):
    src, dst, path = pair
    src.write("Safe 中文", "handoff", files=["docs/intro.md"], to_agent="cursor")
    src.write("Local /home/testing/private.py")
    # Earlier versions accepted this path. An upgrade must still protect existing notes.
    with pytest.raises(ValueError):
        src.write("Local link", files=["~/personal.txt"])
    with src._transaction(write=True) as db:
        src._add(db, "Local link", "note", ["~/personal.txt"])
    src.write("Run tests", "decision")
    preview = export_bundle(src, path, dry_run=True)
    assert preview["blocked"] and preview["dry_run"]
    assert preview["notes"] == 2
    assert preview["kinds"] == {"handoff": 1, "decision": 1}
    assert [issue["id"] for issue in preview["issues"]] == [2, 3]
    assert not path.exists()
    with pytest.raises(ValueError, match=r"note #2"):
        export_bundle(src, path)
    assert not path.exists()
    approved = export_bundle(src, path, dry_run=True, skip_unsafe=True)
    assert not approved["blocked"]
    assert not path.exists()
    out = export_bundle(src, path, skip_unsafe=True)
    assert out["skipped"] == 2 and not out["dry_run"]
    assert out["sha256"] == approved["sha256"]
    assert out["bytes"] == preview["bytes"] == path.stat().st_size
    for private in ("personal.txt", "private.py"):
        assert private not in json.dumps(preview) and private not in path.read_text(
            encoding="utf-8"
        )
    assert import_bundle(dst, path)["imported"] == 2
    assert [r["origin"]["id"] for r in dst.read(after=0)["notes"]] == [1, 4]
    assert src.read()["revision"] == 4


def test_skip_checks_remaining_notes_after_unsafe_rows(pair, monkeypatch):
    src, _, path = pair
    monkeypatch.setattr(transfer, "MAX_NOTES", 2)
    src.write("first")
    src.write("local /Users/colleague/path")
    src.write("second")
    src.write("third")
    with pytest.raises(ValueError, match="note limit"):
        export_bundle(src, path, skip_unsafe=True)
    assert not path.exists()


def test_legacy_credential_skipped_with_no_disclosure(pair):
    src, _, path = pair
    src.write("ok")
    src.write("temporary")
    secret = "sk-" + "q" * 38
    # Simulate a journal written before a credential pattern was recognized.
    with src._transaction(write=True) as db:
        db.execute("UPDATE notes SET body=? WHERE id=2", (secret,))
    with pytest.raises(ValueError, match="credential"):
        export_bundle(src, path)
    out = export_bundle(src, path, skip_unsafe=True)
    assert out["issues"] == [{"id": 2, "reason": "credential"}]
    assert secret not in json.dumps(out) and secret not in path.read_text(encoding="utf-8")


def test_do_not_silently_discard_corrupt_metadata(pair):
    src, _, path = pair
    src.write("first")
    with src._transaction(write=True) as db:
        db.execute("UPDATE notes SET kind='unknown'")
    with pytest.raises(ValueError, match="kind"):
        export_bundle(src, path, skip_unsafe=True)
    assert not path.exists()


def test_merge_between_instances_and_failed_reimport(pair):
    src, dst, path = pair
    src.write("Shared update")
    export_bundle(src, path)

    # Model independent processes each opening their own Store instance.
    def ingest(agent):
        instance = Store(dst.root, agent, home=dst.path.parent)
        return import_bundle(instance, path)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(ingest, ["alice", "bob", "charlie", "dan"]))
    assert sum(r["imported"] for r in results) == 1
    assert dst.read()["revision"] == 1
    src.write("second")
    src.write("third")
    later = path.with_name("newer.json")
    export_bundle(src, later)
    with dst._transaction(write=True) as db:
        db.execute("""CREATE TRIGGER stop_third BEFORE INSERT ON transfer_origins WHEN NEW.source_id=3
                      BEGIN SELECT RAISE(FAIL,'simulate failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        import_bundle(dst, later)
    assert dst.read()["revision"] == 1
    with dst._transaction(write=True) as db:
        db.execute("DROP TRIGGER stop_third")
    result = import_bundle(dst, later)
    assert result["skipped"] == 1 and result["imported"] == 2
    assert [n["body"] for n in dst.read(after=0)["notes"]] == ["Shared update", "second", "third"]


def test_review_reports_exact_counts_without_unbounded_issue_output(pair, monkeypatch):
    src, _, path = pair
    monkeypatch.setattr(transfer, "MAX_ISSUES", 2)
    for _ in range(3):
        src.write("Private paths C:/Users/worker/Documents/data.json")
    src.write("Public text mentioning https://example.com/users/123")
    preview = export_bundle(src, path, dry_run=True)
    assert preview["scanned"] == 4 and preview["flagged"] == 3
    assert preview["issues_truncated"] and len(preview["issues"]) == 2
    assert preview["notes"] == 1 and not path.exists()
    with pytest.raises(ValueError, match="local file path"):
        export_bundle(src, path)
    assert not path.exists()


def test_filtered_export_does_not_replace_an_existing_file(pair):
    src, _, path = pair
    path.write_bytes(b"existing contents")
    src.write("safe")
    src.write("Local path ~/private/file")
    assert export_bundle(src, path, dry_run=True)["blocked"]
    with pytest.raises(FileExistsError):
        export_bundle(src, path, skip_unsafe=True)
    assert path.read_bytes() == b"existing contents"


def test_v02_paths_survive_upgrade_forward_and_merge(pair):
    src, dst, path = pair
    legacy_files = ["./src//main.py", "src/main.py", "docs/./验证.txt"]
    with src._transaction(write=True) as db:
        src._add(db, "Keep the original handoff", "handoff", legacy_files)
    canonical = ["src/main.py", "docs/验证.txt"]
    export_bundle(src, path)
    snapshot = json.loads(path.read_bytes())
    original = snapshot["notes"][0]
    assert original["files"] == canonical

    # v0.2 serialized project-relative aliases verbatim, including duplicates
    # after normalization. Both spellings should yield the same portable note.
    legacy = path.with_name("old.json")
    original["files"] = legacy_files
    legacy.write_text(json.dumps(snapshot))
    assert import_bundle(src, legacy)["skipped"] == 1
    assert import_bundle(dst, legacy)["imported"] == 1
    assert dst.read()["notes"][0]["files"] == canonical
    assert import_bundle(dst, path)["skipped"] == 1

    # Simulate another machine where the same snapshot was already imported
    # under v0.2. Both the stored files and the digest used the old spelling.
    with dst._transaction(write=True) as db:
        legacy_digest = hashlib.sha256(transfer._encode(original)).digest()
        db.execute("UPDATE notes SET files=?", (json.dumps(legacy_files),))
        db.execute("UPDATE transfer_origins SET digest=?", (legacy_digest,))

    for snapshot_file in (legacy, path):
        assert import_bundle(dst, snapshot_file, dry_run=True)["skipped"] == 1
        assert import_bundle(dst, snapshot_file)["skipped"] == 1
    assert dst.read()["revision"] == 1
    forwarded = path.with_name("forwarded.json")
    export_bundle(dst, forwarded)
    assert json.loads(forwarded.read_bytes())["notes"] == json.loads(path.read_bytes())["notes"]
    assert import_bundle(src, forwarded)["skipped"] == 1
    assert import_bundle(dst, forwarded)["skipped"] == 1

    # Different workspaces with the same project label and local ID may have
    # different note contents. Comparing just the two origin fields loses data.
    original["body"] = "Different handoff"
    legacy.write_text(json.dumps(snapshot))
    assert import_bundle(dst, legacy)["imported"] == 1
    assert dst.read()["revision"] == 2


@pytest.mark.parametrize(
    "reference",
    [
        "./src/../../private",
        "./~/personal",
        "./file://etc/passwd",
        "./C:/private",
        "./C:private",
        "./https://example.com/doc",
        "./src/../main.py",
        "/tmp/./data",
        "./" + "sk-" + "x" * 30,
    ],
)
def test_legacy_normalization_cannot_bypass_path_checks(pair, reference):
    src, dst, path = pair
    src.write("Safe")
    export_bundle(src, path)
    snapshot = json.loads(path.read_bytes())
    snapshot["notes"][0]["files"] = [reference]
    path.write_text(json.dumps(snapshot))
    with pytest.raises(ValueError):
        import_bundle(dst, path)
    assert dst.read()["revision"] == 0
