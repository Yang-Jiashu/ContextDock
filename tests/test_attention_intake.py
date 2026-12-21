"""Confirm a single preview into a private workspace, preserving exact source content."""

import json

import pytest
from test_attention_workplace import _analysis

from contextdock import assistant, attention, attention_links, cli, personal
from contextdock.attention_intake import intake

AT = "2032-10-11T10:15+08:00"
STATUS = {
    "schema_version": "0.1",
    "run_id": "Release",
    "goal": "Release",
    "goal_state": "ACTIVE",
    "graph_version": 2,
    "tasks": {
        k: {"task_id": k, "lifecycle": "admitted", "validity": "stale", "in_repair_frontier": True}
        for k in ("Proof", "Unrelated")
    },
    "ready": ["Proof", "Unrelated"],
    "blocked": {},
}


@pytest.fixture
def review(tmp_path):
    file = tmp_path / "case.json"
    file.write_text(json.dumps(STATUS), encoding="utf-8-sig")
    store = assistant.workspace(None, tmp_path)
    return store, {"path": file, "source": "horizon", "source_id": "Proof", "check_at": AT}


def test_only_approved_record_is_stored_and_retry_is_idempotent(review):
    store, params = review
    preview = intake(store, **params)
    assert preview["preview"] and preview["target"]["space"] == store.workspace_id
    (item,) = preview["items"]
    assert item["source_id"] == "Proof" and "Unrelated" not in str(item)
    assert not attention.list_watches(store) and not personal.memories(store)
    params["confirm"] = item["digest"]
    watch = intake(store, **params)
    assert intake(store, **params) == watch
    (note,) = personal.memories(store)
    assert note["body"] == item["memory_note"]
    assert watch["memory"] == {"id": note["id"], "revision": 1}
    assert item["memory_note"] in str(
        attention.detail(store, watch_id=watch["id"])["evidence"][0]["text"]
    )
    assert "Unrelated" not in str(watch) + note["body"]
    attention.act(store, watch_id=watch["id"], expected_revision=1, action="delete")
    with pytest.raises(ValueError):
        intake(store, **params)
    assert not attention.list_watches(store) and personal.memories(store) == [note]


def test_approval_bound_to_source_time_file_and_workspace(review, tmp_path):
    store, params = review
    (item,) = intake(store, **params)["items"]
    params["confirm"] = item["digest"]
    other = assistant.workspace(None, tmp_path / "other")
    for target, diff in (
        (other, {}),
        (store, {"check_at": "2032-10-01T09:00Z"}),
        (store, {"source_id": "Unrelated"}),
        (store, {"confirm": "0" * 63}),
    ):
        with pytest.raises(ValueError, match="Preview changed"):
            intake(target, **{**params, **diff})
    params["path"].write_bytes(params["path"].read_bytes() + b" ")
    with pytest.raises(ValueError, match="Preview changed"):
        intake(store, **params)
    for target in (store, other):
        assert not personal.memories(target) and not attention.list_watches(target)


@pytest.mark.parametrize("data", [b"[]", b"\xff", b'{"x":2,"x":3}', b'{"x":NaN}', b"x" * 2097153])
def test_bad_file_leaves_no_memory(review, data):
    store, params = review
    params["path"].write_bytes(data)
    with pytest.raises(ValueError):
        intake(store, **params)
    assert not personal.memories(store)


def test_failed_watch_rolls_back_note_and_forgotten_note_stays_forgotten(review, monkeypatch):
    store, params = review
    params["confirm"] = intake(store, **params)["items"][0]["digest"]

    def fail(*args):
        raise ValueError("test rollback")

    with monkeypatch.context() as patch:
        patch.setattr(attention, "_create", fail)
        with pytest.raises(ValueError, match="test rollback"):
            intake(store, **params)
    assert not personal.memories(store) and not attention.list_watches(store)
    watch = intake(store, **params)
    personal.forget(store, memory_id=watch["memory"]["id"])
    with pytest.raises(ValueError):
        intake(store, **params)
    assert not personal.memories(store)
    assert attention.list_watches(store)[0]["status"] == "unavailable"


def test_workplace_public_cli_and_no_inferred_interests(tmp_path, capsys):
    file = tmp_path / "workplace.json"
    file.write_text(json.dumps(_analysis()), encoding="utf-8")
    command = [
        "--home",
        str(tmp_path),
        "--envelope",
        "attention",
        "intake",
        "workplace",
        str(file),
        "--at",
        AT,
    ]
    assert cli.main(command) == 0
    (draft,) = json.loads(capsys.readouterr().out)["result"]["items"]
    assert "验收" in draft["expectation"] and "ev_3d62493e62" in draft["memory_note"]
    assert cli.main([*command, "--confirm", draft["digest"]]) == 0
    watch = json.loads(capsys.readouterr().out)["result"]
    store = assistant.workspace(None, tmp_path)
    assert watch["memory"]["revision"] == 1
    attention.act(store, watch_id=watch["id"], expected_revision=1, action="delete")
    personal.remember(store, body="周五前完成手机通知实测和验收", request_id="own")
    assert not attention_links.suggest(store)
