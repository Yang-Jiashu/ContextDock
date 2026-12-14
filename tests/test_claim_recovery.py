"""Every retry, completion and recovery must refer to the original operation."""

import asyncio
import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from contextdock import assistant, cli, conversations, goals
from contextdock.server import build_server
from contextdock.store import Store
from contextdock.worker import _lease


@pytest.mark.parametrize("recipient", [None, "reader"])
@pytest.mark.parametrize("legacy", [False, True])
def test_retry_keeps_the_current_assignment(tmp_path, recipient, legacy):
    home = tmp_path / "data"
    writer = Store(tmp_path, "writer", home=home)
    phone = Store(tmp_path, "phone", home=home)
    fields = {
        "title": "Check a report",
        "files": ["报告.md"],
        "to_agent": recipient,
        "request_id": "id",
    }
    task = writer.create_task(**fields)
    if legacy:
        # Simulate a database created before task_requests existed.
        with writer._transaction(write=True) as db:
            db.execute("DROP TABLE task_requests")
    assigned = phone.route_task(task["id"], task["revision"], to_agent="new")
    retrying = Store(tmp_path, "writer", home=home)
    assert retrying.create_task(**fields) == assigned
    with pytest.raises(ValueError, match="different content"):
        retrying.create_task(**{**fields, "to_agent": "new"})
    assert writer.revision() == assigned["revision"]


def test_same_named_mcp_sessions_never_complete_another_claim(tmp_path):
    a, b = [Store(tmp_path, "reviewer", home=tmp_path / "home") for _ in range(2)]
    task = a.create_task("Review a report")

    async def run():
        first, second = build_server(a), build_server(b)
        args = {"task_id": task["id"]}
        await first.call_tool("task_claim", {**args, "expected_revision": task["revision"]})
        old = a.revision()
        await first.call_tool("task_release", {**args, "expected_revision": old})
        await second.call_tool("task_claim", args)
        current = b.revision()
        for revision in ({"expected_revision": old}, {}):
            for op, extra in (("task_finish", {"summary": "Outdated"}), ("task_release", {})):
                with pytest.raises(ToolError):
                    await first.call_tool(op, {**args, **extra, **revision})
        assert b.revision() == current
        await second.call_tool(
            "task_finish", {**args, "summary": "Current", "expected_revision": current}
        )
        assert a.get("task", task["id"])["task"]["summary"] == "Current"

    asyncio.run(run())


def test_cli_claim_release_and_finish_are_versioned(tmp_path, capsys):
    def run(*args, fails=False):
        prefix = ["--project", str(tmp_path), "--home", str(tmp_path / "data"), "task"]
        result = cli.main([*prefix, *args])
        output = capsys.readouterr()
        if fails:
            assert result == 1 and not output.out
            return
        assert result == 0, output.err
        return json.loads(output.out)

    created = run("create", "Check a report")
    old = str(run("claim", "1", "--revision", str(created["revision"]))["revision"])
    run("release", "1", "--revision", old)
    run("claim", "1", "--revision", old, fails=True)
    new = str(run("claim", "1")["revision"])
    run("finish", "1", "Wrong", fails=True)
    run("release", "1", "--revision", old, fails=True)
    run("finish", "1", "Wrong", "--revision", old, fails=True)
    assert run("finish", "1", "Verified", "--revision", new)["summary"] == "Verified"


def test_recover_after_lease_expiry_and_do_not_run_twice(tmp_path):
    phone = assistant.workspace(None, tmp_path)
    worker = Store(phone.root, "writer", home=phone.root, isolated=True)
    plan = goals.create(
        phone, title="Trip", steps=[{"title": "Gear", "due_at": None}], request_id="goal"
    )
    step = {"goal_id": plan["id"], "item_id": plan["items"][0]}
    fields = {
        "text": "Prepare",
        "agent": worker.agent,
        "memory_ids": [],
        "thread_id": None,
        "lang": "en",
    }
    with _lease(worker, "codex") as (_, token):
        preview = conversations.preview(phone, **fields, step=step)
        turn = conversations.send(
            phone, **fields, step=step, request_id="ask", device="phone", digest=preview["digest"]
        )
        claim = worker.claim_dispatch(token=token)["task"]
        with worker._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET expires=0")
        # An answer after expiry must be rejected even before a restart.
        with pytest.raises(ValueError, match="expired"):
            worker.change_task(claim["id"], "finish", "Late", expected_revision=claim["revision"])
        with _lease(worker, "claude") as (_, replacement):
            assert worker.claim_dispatch(token=replacement) is None
            assert conversations.history(phone)[0]["turns"][0]["status"] == "expired"
            assert conversations.latest_runs(phone)[0]["status"] == "expired"
            conversations.preview(phone, **{**fields, "thread_id": turn["thread_id"]})
            conversations.preview(phone, **fields, step=step)
            assert worker.claim_dispatch(token=replacement) is None
    assert len(phone.search("interrupted", kind="blocker")["notes"]) == 1


def test_worker_exit_does_not_release_manual_or_newer_claims(tmp_path):
    home = tmp_path / "data"
    worker = Store(tmp_path, "reviewer", home=home)
    phone = Store(tmp_path, "phone", home=home)
    manual = worker.change_task(phone.create_task("Manual")["id"], "claim")
    with _lease(worker, "codex") as (_, token):
        task = phone.create_task("First", to_agent=worker.agent)
        phone.route_task(task["id"], task["revision"], device="example")
        job = worker.claim_dispatch(token=token)["task"]
        # A pre-upgrade process may touch the task without updating claim metadata.
        with worker._transaction(write=True) as db:
            note = worker._add(db, "Newer claim", "progress", [])
            db.execute("UPDATE tasks SET revision=? WHERE id=?", (note["id"], job["id"]))
    assert worker.get("task", manual["id"])["task"] == manual
    assert worker.get("task", job["id"])["task"] == {
        **job,
        "revision": note["id"],
        "task_version": job["task_version"] + 1,
    }
    assert worker.revision() == note["id"]
