"""A read-only phone follows the computer's conversations, not its full journal."""

import pytest
from test_assistant import API, MEMORY, TODO, pair, post, session
from test_remote import Browser, remote, subscription

from contextdock import assistant, conversations, notifications, reminders
from contextdock.remote import serve_remote
from contextdock.store import Store
from contextdock.worker import _lease


def test_observer_is_paired_and_denied_workspace_access(tmp_path):
    store = assistant.workspace(None, tmp_path)
    with remote(store, personal=True, edit=False) as server:
        assert server.planner is None
        client = Browser(server)
        assert b'data-read-only="true"' in client.request("/")[1]
        assert client.request("/board")[0] == 404
        client.api("personal", expect=401)
        client.api("board", expect=401)
        client.api("result", {"task_id": 1}, expect=401)
        client.pair(server.codes[0])
        client.api("personal", headers={"Host": "wrong.example"}, expect=403)
        client.api("board", expect=403)
        for path in ("task", "handoff", "assign", "dispatch", "preview", "result"):
            client.api(path, {"task_id": 1}, expect=403)
        for path in assistant.ROUTES:
            assert client.request(path, {})[0] == 403
        client.api("personal/remember", MEMORY, expect=403)
        client.api("personal/add", TODO, expect=403)
        client.api("personal/graph", {"query": "", "focus": None}, expect=403)
        client.api("push/subscribe", subscription("A"))
        assert client.api("personal")["phone"]["subscribed"]
        client.api("push/test", {})
        assert server.sender.sent[0][0] == "A"
        client.api("push/unsubscribe", {})
        assert not client.api("personal")["phone"]["subscribed"]
        client.api("disconnect", {})
        client.api("personal", expect=401)
        client.api("push/subscribe", subscription("A"), expect=401)
    with session(store) as (full, editor):
        pair(full, editor)
        current = editor.get(API).json()
        assert current["phone"]["read_only"] is False
        assert not current["memories"] and not current["todos"]


def test_observer_cannot_launch_workers(tmp_path):
    store = assistant.workspace(None, tmp_path)
    for options in ({"workers": ["codex"]}, {"adapters": ["custom=file"]}):
        with pytest.raises(ValueError, match="--edit"):
            serve_remote(store, personal=True, edit=False, **options)


def test_phone_observes_local_edits_without_access_to_library_or_board(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    monkeypatch.setattr(
        reminders, "due_since", lambda *a: pytest.fail("observer queried reminders")
    )
    local = assistant.workspace(None, tmp_path)
    phone = assistant.workspace(None, tmp_path)
    agent = Store(local.root, "desk", home=local.root, isolated=True)
    with (
        session(local) as (desktop, editor),
        _lease(agent, "codex") as (_, token),
        remote(phone, personal=True, edit=False) as server,
    ):
        assert local.path == phone.path and desktop.server_port != server.server_port
        pair(desktop, editor)
        first, second = [Browser(server).pair(code) for code in server.codes.copy()]
        first.api("push/subscribe", subscription("A"))
        state = first.api("personal")
        assert state["phone"]["read_only"] and not state["phone"]["edit"]
        assert not second.api("personal")["phone"]["subscribed"]
        assert state["workers"] == [{"name": "desk", "engine": "codex"}]
        condition = {"If-None-Match": first.request(API)[2]["ETag"]}

        memory = post(editor, "remember", MEMORY)
        post(editor, "add", TODO)
        goal = post(
            editor,
            "goal",
            {
                "title": "Private plan",
                "steps": [{"title": "Private step", "due_at": None}],
                "request_id": "plan-1",
            },
        )
        local.write("Private journal note")
        board_id = agent.create_task("Private board task")["id"]
        agent.change_task(board_id, "claim")
        agent.change_task(board_id, "finish", "Private result")
        assert first.request(API, headers=condition)[:2] == (304, b"")
        first.api("result", {"task_id": board_id}, expect=403)
        server.notifications.poll()
        assert server.sender.sent == []

        ask = {
            "agent": "desk",
            "text": "Please review",
            "lang": "en",
            "thread_id": None,
            "memory_ids": [memory["id"]],
            "step": {"goal_id": goal["id"], "item_id": goal["items"][0]},
        }
        review = post(editor, "preview", ask)
        assert MEMORY["body"] in review["body"]
        approved = dict(ask, digest=review["digest"], request_id="dispatch-1")
        first.api("personal/send", approved, expect=403)
        assert agent.claim_dispatch(token=token) is None
        sent = post(editor, "send", approved)
        observed = first.api("personal", headers=condition)
        assert observed["threads"][0]["turns"][0]["status"] == "open"
        for name in ("goals", "todos", "plans", "memories", "runs"):
            assert observed[name] == []
        assert "Private" not in str(observed)
        assert TODO["title"] not in str(observed) and MEMORY["body"] not in str(observed)
        assert editor.get(API).json()["runs"]

        second.api("disconnect", {})
        job = agent.claim_dispatch(token=token)
        assert job["task"]["id"] == sent["task_id"]
        assert first.api("personal")["threads"][0]["turns"][0]["status"] == "claimed"
        agent.change_task(sent["task_id"], "finish", "Reviewed")
        reply = first.api("personal")["threads"][0]["turns"][0]
        assert reply["text"] == ask["text"] and reply["answer"] == "Reviewed"
        assert reply["status"] == "done"
        server.notifications.poll()
        assert [data["task_id"] for _, data in server.sender.sent] == [sent["task_id"]]
        first.api("disconnect", {})
        assert editor.get(API).json()["threads"][0]["turns"][0] == reply


def test_observer_push_respects_bounded_conversations(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    monkeypatch.setattr(conversations, "_MAX_THREADS", 1)
    store = assistant.workspace(None, tmp_path)
    agent = Store(store.root, "desk", home=store.root, isolated=True)
    with (
        _lease(agent, "codex") as (_, token),
        remote(store, personal=True, edit=False) as server,
    ):
        client = Browser(server).pair(server.codes[0])
        client.api("push/subscribe", subscription("A"))
        for key in ("first", "last"):
            ask = {"agent": "desk", "text": key, "lang": "en", "thread_id": None, "memory_ids": []}
            digest = conversations.preview(store, **ask)["digest"]
            sent = conversations.send(store, **ask, digest=digest, request_id=key, device="editor")
            agent.claim_dispatch(token=token)
            agent.change_task(sent["task_id"], "finish", "Done")
        assert [t["title"] for t in client.api("personal")["threads"]] == ["last"]
        server.notifications.poll()
        server.notifications.poll()
        assert [data["task_id"] for _, data in server.sender.sent] == [sent["task_id"]]
