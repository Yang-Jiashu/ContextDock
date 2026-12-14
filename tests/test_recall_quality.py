"""Offline relevance benchmark. Each query has one target or none and hard negatives."""

import pytest

from contextdock import project_memory
from contextdock.memory_rank import rank
from contextdock.store import Store


def decisions(*texts):
    return [{"id": i, "kind": "decision", "body": text} for i, text in enumerate(texts, start=1)]


CORPUS = decisions(
    "支付失败最多重试三次",
    "付款凭据归档到周报",
    "登录后会话超时",
    "回滚到最近的稳定版本",
    "Payment retries limited to three",
    "Payment receipts go to Finance",
    "Retried searches stop after ten",
    "Use UTC for all release timestamps.",
    "京都行程安排",
    "数据库连接断开后重试",
    "模型评估",
    "rapid response",
)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("支付失败", [1]),
        ("付款失败", [1]),
        ("付款失败后再试", [1]),
        ("支付失败后可以再试几次", [1]),
        ("回退", [4]),
        ("maximum payment retry", [5]),
        ("How many times can failed payments be retried?", [5]),
        ("Do we retry payments after failures?", [5]),
        ("Check release timestamps", [8]),
        ("ＵＴＣ", [8]),
        ("重试上限改了几次", []),
        ("退款下一步", []),
        ("Next steps for shipping", []),
        ("api", []),
    ],
)
def test_recall_quality(query, expected):
    assert [row["id"] for row in rank(query, CORPUS)] == expected
    if expected:
        # A new workspace with just one decision should still find it.
        assert rank(query, [CORPUS[expected[0] - 1]])[0]["id"] == expected[0]


def test_evidence_uses_actual_terms_in_query_order():
    hit = rank("付款失败", CORPUS)[0]
    assert hit["matched_terms"] == ["支付", "失败"]
    assert hit["match_type"] == "alias"
    assert hit["alias_matches"] == [{"query": "付款", "term": "支付"}]
    literal = rank("ＰＡＹＭＥＮＴ retries", CORPUS)[0]
    assert literal["matched_terms"] == ["payment", "retries"]
    assert literal["match_type"] == "phrase"
    assert literal["alias_matches"] == []
    assert rank("payment payments payment", CORPUS)[0]["matched_terms"] == ["payment"]
    assert rank("api", CORPUS, min_score=0) == []


def test_threshold_is_inclusive_and_weak_hits_are_opt_in(tmp_path):
    work = tmp_path / "project"
    work.mkdir()
    store = Store(work, "writer", home=tmp_path / "data")
    project_memory.publish(store, CORPUS[0]["body"], kind="decision")

    def recall(**params):
        return project_memory.recall(store, "重试上限改了几次", **params)["memories"]

    assert not recall()
    weak = recall(min_score=0)
    assert weak[0]["matched_terms"] == ["重试", "最多"]
    score = weak[0]["score"]
    assert 0 < score < project_memory.DEFAULT_MIN_SCORE
    assert recall(min_score=score) == weak
    assert not recall(min_score=score + 0.000001)


@pytest.mark.parametrize(
    "value", [None, True, False, -1, "0", float("-inf"), float("inf"), float("nan")]
)
def test_invalid_threshold_rejected_even_for_empty_results(value):
    with pytest.raises(ValueError, match="min_score"):
        rank("", [], min_score=value)


def test_single_character_search_and_retirement():
    rows = decisions(*(f"模型训练记录 {i:03d}" for i in range(120)))
    rows += [dict(rows[0], id=121, status="archived"), dict(rows[0], id=122, status="expired")]
    assert rank("模", rows) == []
    hits = rank("模", rows, min_score=0, limit=3)
    assert [hit["id"] for hit in hits] == [120, 119, 118]
    assert all(hit["matched_terms"] == ["模"] and hit["match_type"] == "literal" for hit in hits)
    assert rank("模型", rows, limit=1)[0]["id"] == 120


def test_intent_only_results_never_claim_term_matches():
    rows = [*CORPUS, {"id": 13, "kind": "preference", "body": "Green tea"}]
    for query, kind in (
        ("下一步", "recent"),
        ("我的习惯", "preference"),
        ("My preferences?", "preference"),
    ):
        hit = rank(query, rows)[0]
        assert hit["match_type"] == hit["reason"] == kind
        assert hit["matched_terms"] == []
        assert not rank(query, rows, min_score=3)
    assert not rank("my travel preferences", rows, min_score=0)
