"""No recordings, personal accounts or models required."""

import hashlib
import json

import pytest

from examples import first_song_graph


@pytest.fixture
def trace():
    events = []

    def add(op, result, time="17:40", ok=True):
        events.append(
            {"operation": op, "result": result, "at": f"2026-05-18T{time}:00+08:00", "ok": ok}
        )

    fee = {"name": "测试费", "quantity": 1, "unit_price": 40000, "protected": True}
    add("propose", {"budget": {"total": 240000, "lines": [fee]}})
    handoff = {"memory_id": 3, "handoff_id": 7, "fingerprint": "hash"}
    add("apply", {"status": "published", "to": "auditor", **handoff})
    add("check", {"agent": "auditor", "handoff": handoff})
    meeting = {"uid": "sync", "sequence": 5, "summary": "部门周会"}
    users = list("abcdef")
    add(
        "check",
        {
            "agenda": {
                "status": "conflict",
                "missed": [
                    {
                        "at": "2026-04-25T08:30:00Z",
                        "sender": "阿言",
                        "invitation": "今晚来听排练吗？",
                        "reply": "下次一定",
                    },
                    {
                        "at": "2026-05-09T09:00:00Z",
                        "sender": "阿言",
                        "invitation": "老地方？",
                        "reply": "下次一定",
                    },
                ],
                "event": {"summary": "阿言首演"},
                "meeting": meeting,
                "late_minutes": 17,
                "pending": users,
            }
        },
    )
    add("cancel", {"status": "preview", "meeting": meeting, "confirmed": users.copy()}, "17:53")
    add(
        "cancel",
        {"message": "All current participants must consent before local cancellation"},
        "17:54",
        False,
    )
    add(
        "cancel",
        {"status": "cancelled", "meeting": {**meeting, "sequence": 6, "cancelled": True}},
        "17:57",
    )
    return {
        "summary": {"before": 300000, "after": 240000, "test_fee": 40000},
        "events": events,
        "checks": ["即使已有预览，撤回同意仍阻止改会"],
    }


def test_readback_matching_edges_and_isolation(trace, tmp_path, monkeypatch):
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path))
    raw = json.dumps(trace).encode()
    result = first_song_graph.reconstruct(raw)
    assert result["trace_sha256"] == hashlib.sha256(raw).hexdigest()
    assert not list(tmp_path.iterdir())
    nodes = {n["id"]: n["text"] for n in result["graph"]["nodes"]}
    edges = {(e["source"], e["target"]): e["kind"] for e in result["graph"]["edges"]}
    assert set(nodes) == set(result["evidence"])
    assert len(nodes) == 10 and len(edges) == 7
    for chain in result["chains"].values():
        a, b, c = chain
        assert (a, b) in edges and (b, c) in edges
    _, withdraw, keep = result["chains"]["vote"]
    assert edges[withdraw, keep] == "supports" and nodes[keep] == "保留周会"
    assert any("17:57" in text for text in nodes.values())


@pytest.mark.parametrize("change", ["handoff", "date", "votes", "unchanged", "fee"])
def test_no_unsupported_story(trace, change):
    rows = [event["result"] for event in trace["events"]]
    if change == "handoff":
        rows[2]["handoff"]["fingerprint"] = "other"
    elif change == "date":
        rows[3]["agenda"]["missed"][1]["at"] = "2026-04-25T11:30:00Z"
    elif change == "votes":
        rows[4]["confirmed"][-1] = "a"
    elif change == "unchanged":
        trace["checks"].clear()
    else:
        rows[0]["budget"]["lines"][0]["unit_price"] = 20000
    with pytest.raises(ValueError):
        first_song_graph.reconstruct(json.dumps(trace).encode())


def test_no_missing_edge_in_artifact(monkeypatch, trace):
    real = first_song_graph.context_graph.graph

    def incomplete(*args, **kwargs):
        graph = real(*args, **kwargs)
        graph["edges"].pop()
        return graph

    monkeypatch.setattr(first_song_graph.context_graph, "graph", incomplete)
    with pytest.raises(ValueError, match="read-back"):
        first_song_graph.reconstruct(json.dumps(trace).encode())
