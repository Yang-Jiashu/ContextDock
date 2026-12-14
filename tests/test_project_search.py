"""Recall parity with and without term postings, including an older writer."""

import pytest

from contextdock import project_backup, project_search, transfer
from contextdock import project_memory as pm
from contextdock.journal_maintenance import maintain
from contextdock.memory_rank import rank
from contextdock.store import Store, _now


@pytest.fixture
def project(tmp_path):
    path = tmp_path / "shop"
    path.mkdir()
    return Store(path, "user", home=tmp_path / "home")


def assert_parity(store):
    with store._transaction() as db:
        active = pm.active(db)
    for query in (
        "付款重试",
        "login",
        "PAYMENT",
        "模型",
        "retry limit",
        "登录",
        "下一步",
        "我的偏好",
        "模",
    ):
        expected = rank(query, active, limit=20, min_score=0)
        assert pm.recall(store, query, limit=20, min_score=0)["memories"] == expected


def test_auto_build_and_candidate_filter_preserve_scores(project, monkeypatch):
    for i in range(125):
        pm.publish(project, f"Batch report {i}")
    pm.publish(project, "支付失败最多重试两次", kind="decision")
    pm.publish(project, "ＬＯＧＩＮ policy and payment retries", kind="decision")
    pm.publish(project, "模型", kind="preference")
    with project._transaction() as db:
        count, hits = project_search.shortlist(db, _now(), "付款")
        assert count == 128
        assert [r["id"] for r in hits] == [126]
    assert_parity(project)
    pm.change(project, "correct", 126, 1, body="每次登录重试两次")
    pm.change(project, "archive", 127, 1)
    assert_parity(project)
    pm.change(project, "restore", 127, 2)
    pm.change(project, "forget", 128, 1)
    with project._transaction() as db:
        assert not db.execute("SELECT 1 FROM project_search_terms WHERE memory_id=128").fetchone()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
    assert_parity(project)
    monkeypatch.setattr(pm, "_rank_rows", lambda *_: (_ for _ in ()).throw(AssertionError("scan")))
    assert pm.recall(project, "login")["memories"]


def test_old_writer_falls_back_and_rebuild_repairs_index(project):
    pm.publish(project, "登录问题", kind="decision")
    assert maintain(project, reindex=True)["indexed_memories"] == 1
    with project._transaction(write=True) as db:
        db.execute("UPDATE project_memories SET revision=2 WHERE id=1")
        db.execute(
            "INSERT INTO project_memory_versions SELECT memory_id,2,'支付失败重试',kind,"
            "source_note,valid_until,archived,editor,updated_at FROM project_memory_versions WHERE revision=1"
        )
    with project._transaction() as db:
        assert project_search.shortlist(db, _now(), "付款") is None
    assert pm.recall(project, "付款")["memories"][0]["revision"] == 2
    assert not pm.recall(project, "登录")["memories"]
    before = project.revision()
    report = maintain(project, reindex=True, vacuum=True)
    assert report["vacuumed"] and report["integrity"] == "ok"
    assert project.revision() == before
    assert_parity(project)


def test_import_and_backup_refresh_search_in_same_snapshot(project, tmp_path, monkeypatch):
    monkeypatch.setattr(project_search, "_THRESHOLD", 1)
    pm.publish(project, "支付失败重试", kind="decision")
    folder = tmp_path / "destination"
    folder.mkdir()
    other = Store(folder, "qa", home=tmp_path / "b")
    path = tmp_path / "shared.json"
    transfer.export_bundle(project, path)
    transfer.import_bundle(other, path)
    assert_parity(other)
    pm.change(
        project, "correct", 1, 1, body="支付失败后优先登录", valid_until="2099-01-01T00:00:00Z"
    )
    second = tmp_path / "second.json"
    transfer.export_bundle(project, second)
    transfer.import_bundle(other, second)
    assert_parity(other)
    backup = tmp_path / "copy.enc"
    project_backup.save(other, backup, "synthetic test input")
    restored = Store(folder, "tester", home=tmp_path / "c")
    project_backup.restore(restored, backup, "synthetic test input")
    with restored._transaction() as db:
        size, hits = project_search.shortlist(db, _now(), "登录")
        assert size == 1 and len(list(hits)) == 1
    monkeypatch.setattr(pm, "_now", lambda: "2099-01-05T00:00:00.000+00:00")
    assert not pm.recall(restored, "登录")["memories"]
