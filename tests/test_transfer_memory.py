"""Shared-memory snapshots must merge without reviving or overwriting a decision."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from contextdock import personal
from contextdock import project_memory as pm
from contextdock.store import Store
from contextdock.transfer import export_bundle, import_bundle, inspect_bundle


@pytest.fixture
def pair(tmp_path):
    src, dst = tmp_path / "源项目", tmp_path / "clone"
    src.mkdir()
    dst.mkdir()
    return (
        Store(src, "alpha", home=tmp_path / "machine-a"),
        Store(dst, "beta", home=tmp_path / "machine-b"),
        tmp_path / "review.json",
    )


def test_versions_round_trip_and_remap_sources(pair, monkeypatch):
    a, b, path = pair
    personal.remember(
        Store(a.root, "phone", home=a.path.parent), body="Private rule", request_id="r"
    )
    note = a.write("API review", kind="handoff", files=["api.py"])
    monkeypatch.setattr(pm, "_now", lambda: "2024-01-01T00:00:00.000+00:00")
    pm.publish(a, "重试三次", kind="decision", source_note=note["id"], request_id="private_key_id")
    pm.change(a, "correct", 1, 1, body="重试两次")
    pm.change(a, "archive", 1, 2)
    pm.change(a, "restore", 1, 3, from_revision=1)
    pm.publish(a, "Legacy")
    pm.change(a, "archive", 2, 1)
    pm.change(a, "correct", 2, 2, body="Still archived")
    pm.publish(a, "Expires", valid_until="2024-03-03T00:00:00Z")
    monkeypatch.setattr(pm, "_now", lambda: "2025-01-01T00:00:00.000+00:00")
    preview = export_bundle(a, path, dry_run=True)
    assert not path.exists() and preview["memories"] == 3 and preview["revisions"] == 8
    out = export_bundle(a, path)
    assert out["format"] == "contextdock.project.v2"
    assert out["sha256"] == preview["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    text = path.read_text(encoding="utf-8")
    for private in ("Private rule", "private_key_id", "request_id", str(a.path.parent)):
        assert private not in text
    assert "重试" not in str(preview)
    assert inspect_bundle(path) == {
        "format": out["format"],
        "source": "源项目",
        "sha256": out["sha256"],
        "notes": 9,
        "memories": 3,
        "revisions": 8,
    }
    pm.publish(b, "Local decision", kind="decision")
    preview = import_bundle(b, path, dry_run=True)
    assert preview["memories_imported"] == 3 and preview["revisions_imported"] == 8
    assert len(pm.page(b)["memories"]) == len(b.read()["notes"]) == 1
    actual = import_bundle(b, path, confirm=preview["sha256"])
    assert actual == {**preview, "dry_run": False}
    for ident in (1, 2, 3):
        before = pm.page(a, memory_id=ident)["memories"]
        after = pm.page(b, memory_id=ident + 1)["memories"]
        assert after == [
            {**v, "id": ident + 1, "source_note": 2 if ident == 1 else None} for v in before
        ]
    assert b.get("note", 2)["note"]["body"] == "API review"
    assert pm.get(b, 3)["memory"]["status"] == "archived"
    assert pm.get(b, 4)["memory"]["status"] == "expired"
    assert pm.indexed(b, b.read(), include_decision=True)["brief_decision"] == {
        "id": 2,
        "revision": 4,
        "body": "重试三次",
    }


def test_idempotence_and_bidirectional_updates(pair):
    a, b, path = pair
    note = a.write("Verify release", kind="handoff")
    pm.publish(a, "Version 1", kind="decision", source_note=note["id"])
    pm.publish(b, "Destination first")
    export_bundle(a, path)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: import_bundle(b, path), range(4)))
    assert sum(r["memories_imported"] for r in results) == 1
    assert sum(r["imported"] for r in results) == 2
    pm.change(b, "correct", 2, 1, body="Version 2")
    returned = path.with_name("return.json")
    export_bundle(b, returned)
    result = import_bundle(a, returned)
    assert result["memories_updated"] == result["memories_imported"] == 1
    assert pm.get(a, 1)["memory"]["body"] == "Version 2"
    assert pm.get(a, 1)["memory"]["source_note"] == 1
    assert import_bundle(a, returned)["memories_skipped"] == 2
    assert import_bundle(b, path)["memories_skipped"] == 1
    assert pm.get(b, 2)["memory"]["revision"] == 2
    pm.change(a, "archive", 1, 2)
    reexport = path.with_name("again.json")
    export_bundle(a, reexport)
    assert import_bundle(b, reexport)["revisions_imported"] == 1
    assert pm.get(b, 2)["memory"]["status"] == "archived"
    assert len(a.read()["notes"]) == len(b.read()["notes"]) == 5


@pytest.mark.parametrize("reason", ["forgotten", "diverged"])
def test_incompatible_changes_block_entire_merge(pair, reason):
    a, b, path = pair
    pm.publish(a, "Original")
    export_bundle(a, path)
    import_bundle(b, path)
    pm.change(a, "correct", 1, 1, body="Upstream")
    pm.publish(a, "Independent")
    if reason == "forgotten":
        pm.change(b, "forget", 1, 1)
    else:
        pm.change(b, "correct", 1, 1, body="Downstream")
    before = b.read(), pm.page(b)
    updated = path.with_name("next.json")
    export_bundle(a, updated)
    preview = import_bundle(b, updated, dry_run=True)
    assert preview["blocked"] and preview["conflicts"] == 1
    assert preview["conflict_details"][0]["reason"] == reason
    with pytest.raises(ValueError, match="conflict"):
        import_bundle(b, updated)
    assert (b.read(), pm.page(b)) == before


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("body", "数据库密码是 Passw0rd123"),
        ("body", "/Users/alice/file"),
        ("archived", 0),
        ("revision", True),
        ("revision", 2),
        ("kind", "unknown"),
        ("editor", None),
        ("updated_at", "2020-01-01"),
        ("source_note", "0" * 64),
        ("event_note", True),
        ("unexpected", 1),
        ("body", None),
        ("body", "a" * 1001),
    ],
)
def test_invalid_historical_revision_never_partially_imports(pair, field, value):
    a, b, path = pair
    pm.publish(a, "Original")
    pm.change(a, "correct", 1, 1, body="Safe")
    export_bundle(a, path)
    data = json.loads(path.read_bytes())
    data["memories"][0]["versions"][0][field] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        import_bundle(b, path)
    assert b.read()["notes"] == [] and not pm.page(b)["memories"]


def test_unsafe_history_and_missing_source_omit_complete_chains(pair):
    a, b, path = pair
    note = a.write("See /home/alice/data", kind="handoff")
    pm.publish(a, "Linked", source_note=note["id"])
    pm.publish(a, "Old /Users/alice/private")
    pm.change(a, "correct", 2, 1, body="Revised")
    pm.publish(a, "Safe")
    preview = export_bundle(a, path, dry_run=True)
    assert preview["blocked"] and preview["flagged"] == 3
    assert preview["memories_skipped"] == 2 and preview["memories"] == 1
    assert "alice" not in str(preview)
    with pytest.raises(ValueError, match="Cannot export"):
        export_bundle(a, path)
    assert not path.exists()
    export_bundle(a, path, skip_unsafe=True)
    assert all(w not in path.read_text(encoding="utf-8") for w in ("Linked", "Revised", "alice"))
    import_bundle(b, path)
    assert pm.get(b, 1)["memory"]["body"] == "Safe"


def test_notes_only_v1_then_upgrade_and_verify_exact_bytes(pair):
    a, b, path = pair
    note = a.write("Evidence", kind="handoff")
    pm.publish(a, "Reviewed", kind="decision", source_note=note["id"])
    export_bundle(a, path, notes_only=True)
    assert inspect_bundle(path)["format"] == "contextdock.notes.v1"
    assert "Reviewed" not in path.read_text(encoding="utf-8")
    import_bundle(b, path)
    assert not pm.page(b)["memories"]
    full = path.with_name("full.json")
    export_bundle(a, full)
    digest = inspect_bundle(full)["sha256"]
    full.write_bytes(full.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest changed"):
        import_bundle(b, full, confirm=digest)
    assert not pm.page(b)["memories"]
    result = import_bundle(b, full)
    assert result["imported"] == 0 and result["memories_imported"] == 1
    assert pm.get(b, 1)["memory"]["source_note"] == note["id"]
    assert import_bundle(b, full)["memories_skipped"] == 1
    assert pm.indexed(b, b.read(), include_decision=True)["brief_decision"]["body"] == "Reviewed"


def test_legacy_memory_fallback_works_without_mutating_sender(pair):
    a, b, path = pair
    pm.publish(a, "Pre-2.1 decision", kind="decision")
    with a._transaction(write=True) as db:
        db.execute("DROP TABLE project_memory_ids")
        db.execute("DROP TABLE project_memory_events")
    export_bundle(a, path)
    with a._transaction() as db:
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='project_memory_ids'"
        ).fetchone()
    import_bundle(b, path)
    pm.change(b, "correct", 1, 1, body="Updated")
    returned = path.with_name("return.json")
    export_bundle(b, returned)
    assert import_bundle(a, returned)["memories_updated"] == 1
    assert pm.get(a, 1)["memory"]["body"] == "Updated"


def test_database_error_rolls_back_notes_and_memory_heads(pair):
    a, b, path = pair
    pm.publish(a, "Original")
    pm.publish(b, "Keep this")
    export_bundle(a, path)
    before = b.read(), pm.page(b)
    with b._transaction(write=True) as db:
        db.execute("""CREATE TRIGGER fail BEFORE INSERT ON project_memory_versions
                      BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        import_bundle(b, path)
    assert (b.read(), pm.page(b)) == before


def test_credential_in_author_metadata_blocks_snapshot(pair):
    a, _, path = pair
    # A legacy agent could have been named after a leaked key.
    secret = "AKIA" + "X" * 16
    with pytest.raises(ValueError, match="credential"):
        Store(a.root, secret, home=a.path.parent)
    pm.publish(a, "ordinary text")
    with a._transaction(write=True) as db:
        db.execute("UPDATE notes SET agent=?", (secret,))
        db.execute("UPDATE project_memories SET created_by=?", (secret,))
        db.execute("UPDATE project_memory_versions SET editor=?", (secret,))
    preview = export_bundle(a, path, dry_run=True)
    assert preview["blocked"] and preview["memories_skipped"] == 1
    assert "AKIA" not in str(preview)
    with pytest.raises(ValueError, match="credential"):
        export_bundle(a, path)
    assert not path.exists()


def test_duplicate_and_truncated_chains_rejected_before_write(pair):
    a, b, path = pair
    pm.publish(a, "First")
    pm.change(a, "correct", 1, 1, body="Second")
    export_bundle(a, path)
    data = json.loads(path.read_bytes())
    data["memories"] *= 2
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        import_bundle(b, path)
    data["memories"].pop()
    data["memories"][0]["versions"].pop()
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Missing"):
        import_bundle(b, path)
    assert not b.read()["notes"] and not pm.page(b)["memories"]
