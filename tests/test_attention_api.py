"""Exercise scoped personal routes using a real local and proxy session."""

from datetime import UTC, datetime, timedelta

import pytest
from test_assistant import API, pair, post, session

from contextdock import assistant, attention, reminders


@pytest.mark.parametrize("local", [True, False])
def test_live_boundaries_and_time_trigger_without_external_events(tmp_path, local, monkeypatch):
    store = assistant.workspace(None, tmp_path)
    now = datetime(2030, 11, 5, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(reminders, "_now", lambda: now)
    with session(store, local=local) as (srv, client):
        pair(srv, client)
        params = {
            "intent": "发布预告",
            "expectation": "手机能收到通知",
            "request_id": "mobile",
            "check_at": "2030-11-05T20:01+08:00",
            "memory": None,
            "step": None,
        }
        assert (
            client.post(API + "/watch_create", json=dict(params, auto_send=True)).status_code == 409
        )
        watch = post(client, "watch_create", params)
        first = client.get(API).raise_for_status()
        assert first.json()["watches"] == [watch]
        assert first.json()["attention_version"] == attention.VERSION
        assert not watch["alert"] and watch["status"] == "waiting"
        condition = {"If-None-Match": first.headers["etag"]}
        assert client.get(API, headers=condition).status_code == 304
        now += timedelta(seconds=60)
        due = client.get(API, headers=condition).raise_for_status()
        assert due.json()["watches"][0]["alert"]
        assert post(client, "watch_suggest", {"query": ""}) == {"suggestions": []}
        ident = {"watch_id": watch["id"]}
        assert post(client, "watch_detail", ident)["evidence"] == []
        assert (
            post(
                client,
                "watch_edit",
                dict(
                    ident,
                    **{k: v for k, v in params.items() if k != "request_id"},
                    expected_revision=1,
                ),
            )["revision"]
            == 2
        )
        action = dict(ident, action="dismiss", until=None, expected_revision=1)
        conflict = client.post(API + "/watch_act", json=action)
        assert conflict.status_code == 409 and "2" in conflict.json()["error"]
        assert post(client, "watch_act", dict(action, expected_revision=2))["status"] == "dismissed"
        assert params["intent"] not in client.get("/api/board").text


def test_observer_has_no_access_and_cannot_detect_watch_edits(tmp_path):
    store = assistant.workspace(None, tmp_path)
    with session(store, local=False, edit=False) as (srv, client):
        pair(srv, client)
        before = client.get(API)
        assert not {"watches", "attention_version"} & before.json().keys()
        attention.create(
            store,
            intent="Private topic",
            expectation="Call",
            check_at="2000-02-01T10:00Z",
            request_id="r",
        )
        assert client.get(API, headers={"If-None-Match": before.headers["etag"]}).status_code == 304
        for verb in ["detail", "act", "create", "edit", "suggest"]:
            assert client.post(API + "/watch_" + verb, json={"watch_id": 1}).status_code == 403


def test_only_editable_client_notices_graph_link_removal(tmp_path):
    from contextdock import memory_links, personal

    store = assistant.workspace(None, tmp_path)
    a = personal.remember(store, body="Record a demo", request_id="a")
    b = personal.remember(store, body="Use cellular data", request_id="b")
    watch = attention.create(
        store,
        intent="Shoot",
        expectation="Film",
        memory={"id": a["id"], "revision": 1},
        request_id="w",
        check_at="2000-02-01T10:00Z",
    )
    edge = {
        "source": a["id"],
        "target": b["id"],
        "kind": "related",
        "source_revision": 1,
        "target_revision": 1,
    }
    memory_links.link(store, **edge)
    with session(store, local=False, edit=False) as (srv, client):
        pair(srv, client)
        observer = client.get(API)
        assert "watch_links" not in observer.json()
        before = assistant.snapshot(store, "test")[1]
        assert len(attention.detail(store, watch_id=watch["id"])["evidence"]) == 2
        memory_links.unlink(store, **edge)
        assert len(attention.detail(store, watch_id=watch["id"])["evidence"]) == 1
        assert before != assistant.snapshot(store, "test")[1]
        assert (
            client.get(API, headers={"If-None-Match": observer.headers["etag"]}).status_code == 304
        )
