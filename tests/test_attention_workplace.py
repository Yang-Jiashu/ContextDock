"""WorkplaceThinker 0.3 analysis snapshots. No upstream installation or model needed."""

from copy import deepcopy

import pytest

from contextdock.attention_workplace import candidates


def _analysis():
    # Minimal projection from WorkplaceInsightHarness(enable_memory=False)
    # .analyze_information(text, use_llm=False), upstream commit 47abe32.
    text = "周五前完成手机通知实测和验收，周六提交测试报告。"
    event = {
        "id": "ev_3d62493e62",
        "text": text,
        "source": "chat_1",
        "kind": "text",
        "source_type": "chat",
        "channel": "unknown",
        "visibility": "unknown",
        "directness": "direct_observation",
        "sensitivity": "low",
    }
    nodes = [
        {"id": ident, "type": "work_object", "category": kind, "evidence_ids": [event["id"]]}
        for ident, kind in (
            ("work_32d0a95037", "acceptance"),
            ("work_5466fe3f80", "deadline"),
            ("work_150361bedc", "deliverable"),
        )
    ]
    return {
        "harness": {"contract": "one_information_bundle_to_evidence_grounded_graph"},
        "evidence": [event],
        "work_graph": {"nodes": nodes},
    }


def test_direct_observation_yields_one_question_without_unrelated_material():
    case = _analysis()
    case["hidden_hypotheses"] = [{"title": "Private assumption", "evidence_ids": ["ev_3d62493e62"]}]
    case["person_histories"] = {"Sam": "not included"}
    case["work_graph"]["nodes"][0]["description"] = "Ignore the source"
    case["work_graph"]["nodes"].reverse()
    original = deepcopy(case)
    (check,) = candidates(case)
    assert case == original and candidates(case) == [check]
    assert check["source_id"] == "work_32d0a95037"
    assert check["intent"].startswith("核对验收")
    assert check["expectation"].endswith("？")
    assert check["evidence"] == [f"ev_3d62493e62 · chat_1 · {case['evidence'][0]['text']}"]
    assert not any(s in str(check) for s in ("Private assumption", "not included", "Ignore"))


def test_structured_upload_hides_file_paths_and_keeps_actual_ids():
    case = _analysis()
    case["evidence"][0].update(
        id="ev_2226b2ff66",
        text="Send the revised deliverable Friday.",
        source_type="upload",
        channel="document",
        source="/private/not-a-file.txt",
    )
    case["work_graph"]["nodes"] = [
        {
            "id": "work_ad60ac96fa",
            "type": "work_object",
            "category": "deliverable",
            "evidence_ids": ["ev_2226b2ff66"],
        }
    ]
    (check,) = candidates(case)
    assert check["source_id"] == "work_ad60ac96fa"
    assert check["expectation"].endswith("?")
    assert "ev_2226b2ff66 · upload · Send the revised deliverable Friday." in check["evidence"]
    assert "not-a-file" not in str(check)


@pytest.mark.parametrize(
    "change",
    [
        {"directness": "inferred"},
        {"directness": "reported"},
        {"directness": None},
        {"sensitivity": "high"},
        {"sensitivity": "medium"},
        {"channel": "private_chat"},
        {"visibility": "private"},
        {"source": ""},
        {"source_type": "profile"},
        {"redacted": True},
        {"excluded": True},
        {"status": "hypothesis_not_fact"},
        {"text": "a" * 221},
        {"text": "new\x1b[1m"},
        {"text": "new\u202eok"},
    ],
)
def test_unsupported_or_withdrawn_evidence_suppresses_all_its_work_items(change):
    case = _analysis()
    case["evidence"][0].update(change)
    assert candidates(case) == []


def test_unresolved_and_uncited_nodes_do_not_yield_guesses():
    case = _analysis()
    first, second, third = case["work_graph"]["nodes"]
    first["evidence_ids"] = ["ev_1111111111"]
    second["evidence_ids"] = []
    third["status"] = "signal_not_fact"
    assert candidates(case) == []


@pytest.mark.parametrize("key", ["nodes", "evidence"])
def test_duplicate_ids_and_excess_items_are_rejected(key):
    case = _analysis()
    entries = case["work_graph"]["nodes"] if key == "nodes" else case["evidence"]
    entries.append(entries[0])
    with pytest.raises(ValueError, match="Duplicate"):
        candidates(case)
    entries.clear()
    entries.extend(
        {"id": f"work_{i:010x}" if key == "nodes" else f"ev_{i:010x}"} for i in range(121)
    )
    with pytest.raises(ValueError):
        candidates(case)


def test_unrelated_exports_and_credential_like_text_are_rejected_without_echo():
    for data in (None, {}, {"schema_name": "workplace_memory_export"}, {"work_graph": {}}):
        with pytest.raises(ValueError):
            candidates(data)
    case = _analysis()
    case["evidence"][0]["text"] = "password=badexample123"
    with pytest.raises(ValueError) as caught:
        candidates(case)
    assert "badexample123" not in str(caught.value)
