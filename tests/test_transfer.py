"""Portable snapshots include journal data, never active tasks or filesystem contents."""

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
    assert out == {"project": "甲", "notes": 4, "bytes": path.stat().st_size}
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
