"""Public memory boundaries and a CLI → MCP → JSON Lines handoff."""

import asyncio
import io
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from contextdock import personal
from contextdock import project_memory as memories
from contextdock.cli import main
from contextdock.context import Context
from contextdock.server import build_server
from contextdock.store import Store


@pytest.fixture
def pair(tmp_path):
    project = tmp_path / "workspace"
    project.mkdir()
    return tuple(Store(project, agent, home=tmp_path / "data") for agent in ("alice", "bob"))


def test_publish_is_explicit_scoped_and_atomic(pair, tmp_path):
    a, b = pair
    private = Store(a.root, "phone", home=a.path.parent, isolated=True)
    personal.remember(private, body="Unrelated private decision", request_id="first")
    # Even a project hosting the opt-in personal assistant can have private rows.
    phone = Store(a.root, "phone", home=a.path.parent)
    personal.remember(phone, body="Hidden project preference", request_id="second")
    for store in (a, b):
        assert memories.page(store)["memories"] == []
    with pytest.raises(ValueError):
        build_server(private)
    for operation in (lambda: memories.publish(private, "Private"), lambda: memories.page(private)):
        with pytest.raises(ValueError):
            operation()
    note = a.write("User approved the switch", kind="decision")
    params = {
        "body": "Switch to structured logging",
        "kind": "decision",
        "request_id": "publish-operation-1",
        "source_note": note["id"],
    }
    for err in ({"source_note": 99}, {"body": "password=secret123"}, {"kind": "invalid"}):
        with pytest.raises(ValueError):
            memories.publish(a, **(params | err))
    assert a.revision() == note["id"]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: memories.publish(a, **params), range(6)))
    first = results[0]
    assert all(r == first for r in results)
    assert a.revision() == note["id"] + 1
    assert memories.get(b, 1) == first
    assert first["memory"]["source_note"] == note["id"]
    assert params["body"] not in str(a.read())
    assert "Hidden" not in str(memories.page(a))
    other = tmp_path / "other" / a.root.name
    other.mkdir(parents=True)
    assert not memories.page(Store(other, "alice", home=a.path.parent))["memories"]
    with pytest.raises(ValueError):
        memories.publish(a, **(params | {"body": "conflict"}))
    assert a.revision() == note["id"] + 1


def test_corrections_history_restore_and_no_resurrection(pair):
    a, b = pair
    params = {"body": "Shipping cutoff at 12", "request_id": "same"}
    memories.publish(a, **params)
    snapshot = memories.indexed(a, a.read())
    changed = memories.change(b, "correct", 1, 1, body="Shipping cutoff at 10")["memory"]
    assert (changed["revision"], changed["editor"], changed["created_by"]) == (2, "bob", "alice")
    assert "project_memories" not in memories.indexed(a, snapshot)
    assert memories.indexed(a, a.read())["project_memories"] == [{"id": 1, "revision": 2}]
    with pytest.raises(ValueError, match="changed"):
        memories.change(a, "archive", 1, 1)
    with pytest.raises(ValueError):
        memories.publish(a, **params)
    archived = memories.change(a, "archive", 1, 2)["memory"]
    assert archived["status"] == "archived"
    assert "body" not in memories.get(b, 1)["memory"]
    assert "Shipping" not in str(memories.page(b))
    assert "Shipping" not in str(a.read())
    history = memories.page(b, memory_id=1, limit=2)
    assert history["next_before"] == 2
    assert [r["status"] for r in history["memories"]] == ["archived", "superseded"]
    oldest = memories.page(b, memory_id=1, limit=2, before=2)
    assert oldest["next_before"] is None
    assert oldest["memories"][0]["body"] == params["body"]
    with pytest.raises(ValueError):
        memories.change(a, "restore", 1, 3, from_revision=4)
    restored = memories.change(a, "restore", 1, 3, from_revision=1)["memory"]
    assert (restored["revision"], restored["body"]) == (4, params["body"])
    assert memories.change(a, "forget", 1, 4) == {"id": 1, "deleted": True}
    assert memories.page(a)["memories"] == []
    with pytest.raises(ValueError, match="Unknown"):
        memories.page(b, memory_id=1)
    with pytest.raises(ValueError, match="already used"):
        memories.publish(a, **params)
    assert memories.publish(b, "unrelated item")["memory"]["id"] == 2
    with a._transaction() as db:
        assert "Shipping" not in "\n".join(db.iterdump())


def test_expiry_keeps_history_and_invalidates_current_reads(pair, monkeypatch):
    a, b = pair
    monkeypatch.setattr(memories, "_now", lambda: "2025-01-01T00:00:00.000+00:00")
    for invalid in ("2024-01-01T00:00:00Z", "2029-01-01", "9999-12-31T23:59:59-11:00"):
        with pytest.raises(ValueError):
            memories.publish(a, "Release 2", valid_until=invalid)
    new = memories.publish(a, "Release 2", valid_until="2025-01-01T08:01:00+08:00")["memory"]
    assert new["valid_until"] == "2025-01-01T00:01:00.000+00:00"
    assert memories.indexed(b, b.read())["project_memories"] == [{"id": 1, "revision": 1}]
    monkeypatch.setattr(memories, "_now", lambda: new["valid_until"])
    assert memories.get(b, 1)["memory"]["status"] == "expired"
    assert "body" not in memories.get(b, 1)["memory"]
    assert "project_memories" not in memories.indexed(b, b.read())
    assert memories.page(a, memory_id=1)["memories"][0]["body"] == "Release 2"
    with pytest.raises(ValueError):
        memories.change(a, "restore", 1, 1)
    assert memories.change(a, "restore", 1, 1, valid_until="never")["memory"]["status"] == "active"


def test_recall_uses_latest_active_version_only(pair):
    a, b = pair
    memories.publish(a, "Payment retries are unlimited", kind="decision")
    memories.change(b, "correct", 1, 1, body="Payment retries are limited to three")
    for i in range(22):
        memories.publish(a, f"Report {i} is blue")
    matches = memories.recall(b, "Payment retries", limit=1)["memories"]
    assert [entry["revision"] for entry in matches] == [2]
    assert "unlimited" not in str(matches)
    memories.change(b, "archive", 1, 2)
    assert all(item["id"] != 1 for item in memories.recall(a, "Payment retries")["memories"])


def test_scope_and_read_only_guards(pair):
    a, b = pair
    context = Context(a.root, a.agent, home=a.path.parent)
    reader = Context(b.root, b.agent, home=b.path.parent, read_only=True)
    desc = reader.request({"v": 1, "op": "describe"})["result"]
    assert "memory_recall" in desc["operations"]
    assert "experience" in desc["memory_kinds"]
    for op in ("publish", "correct", "archive", "restore", "forget"):
        name = "memory_" + op
        assert name not in desc["operations"]
        assert reader.request({"v": 1, "op": name})["error"]["code"] == "read_only"
    invalid = [
        {"op": "memory_publish", "body": "data", "agent": "spoof"},
        {"op": "memory_publish", "body": "data", "source_note": True},
        {"op": "memory_publish", "body": "data", "scope": "other"},
        {"op": "memory_publish", "body": "data", "memory_id": 1},
        {"op": "memory_publish", "body": "data", "kind": None},
        {"op": "memory_publish", "body": "data", "source_task_id": 1},
        {"op": "memory_archive", "memory_id": 1, "revision": True},
        {"op": "memory_forget", "memory_id": 1},
        {"op": "memory_list", "limit": 21},
    ]
    for bad in invalid:
        assert not context.request({"v": 1, **bad})["ok"]
    assert a.revision() == 0


def test_cli_mcp_and_stdio_share_one_current_record(pair, capsys, monkeypatch):
    a, b = pair
    flags = ["--project", str(a.root), "--home", str(a.path.parent), "--agent", a.agent]
    monkeypatch.setattr("sys.stdin", io.StringIO("协议采用 UTF-8 编码"))
    assert main([*flags, "memory", "publish", "-", "--kind", "decision"]) == 0
    created = json.loads(capsys.readouterr().out)["result"]["memory"]
    assert main([*flags, "context", "memory_get", "1"]) == 0
    assert json.loads(capsys.readouterr().out)["result"]["memory"] == created
    a.write("Another event")
    assert main([*flags, "brief", "--limit", "1", "--max-chars", "500"]) == 0
    brief = capsys.readouterr().out
    assert "memory_recall" in brief and len(brief.strip()) <= 500
    assert created["body"] not in brief
    mcp = build_server(b)

    async def exchange():
        inventory = {tool.name: tool for tool in await mcp.list_tools()}
        assert inventory["memory_recall"].annotations.readOnlyHint
        assert inventory["memory_forget"].annotations.destructiveHint
        _, data = await mcp.call_tool("memory_get", {"memory_id": 1})
        assert data["memory"] == created
        _, data = await mcp.call_tool(
            "memory_correct",
            {"memory_id": 1, "revision": 1, "body": "协议采用 UTF-16 编码"},
        )
        assert data["memory"]["editor"] == b.agent
        _, data = await mcp.call_tool("memory_recall", {"query": "协议"})
        assert data["memories"][0]["body"] == "协议采用 UTF-16 编码"

    asyncio.run(exchange())
    requests = [
        {"v": 1, "op": "memory_history", "memory_id": 1},
        {"v": 1, "op": "memory_archive", "memory_id": 1, "revision": 2},
        {"v": 1, "op": "memory_recall", "query": "协议"},
    ]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(map(json.dumps, requests))))
    assert main([*flags, "context", "stdio"]) == 0
    history, archive, recall = [
        json.loads(row)["result"] for row in capsys.readouterr().out.splitlines()
    ]
    assert history["memories"][1]["body"] == created["body"]
    assert archive["memory"]["status"] == "archived"
    assert recall["memories"] == []
