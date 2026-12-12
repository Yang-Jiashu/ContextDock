"""Round trips across independent CLI, stdio, Python and MCP clients."""

import asyncio
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from contextdock.cli import main
from contextdock.context import MAX_LINE, Context
from contextdock.server import build_server
from contextdock.store import Store


@pytest.fixture
def flags(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    return ["--project", str(project), "--home", str(tmp_path / "store")]


@pytest.fixture
def cli(flags, capsys):
    def run(*args, agent="editor", ok=True):
        code = main([*flags, "--agent", agent, "context", *map(str, args)])
        output = capsys.readouterr()
        assert not output.err
        result = json.loads(output.out)
        assert code == (0 if ok else 1)
        assert result["v"] == 1 and result["ok"] is ok
        return result["result" if ok else "error"]

    return run


def test_publication_and_delivery_across_clients(flags, cli, monkeypatch):
    body = "已完成接口。\nPlease verify empty queries."
    monkeypatch.setattr(sys, "stdin", io.StringIO(body + "\n"))
    cmd = ["--to", "qa", "--file", "api.py", "--task", "Review", "--request-id", "ui-1"]
    created = cli("publish", "-", *cmd)
    assert cli("publish", body, *cmd) == created
    assert cli("publish", "different", *cmd, ok=False)
    qa = Context(flags[1], "qa", home=flags[3])
    response = qa.request({"v": 1, "op": "snapshot", "id": "t1"})
    assert response["id"] == "t1" and response["scope"] == qa.scope
    page = response["result"]
    assert page["tasks"] == [created["task"]]
    assert created["note"]["body"] == body
    assert cli("search", "完成", "--from", "editor", "--file", "api.py")["notes"] == [
        created["note"]
    ]
    task = created["task"]
    assert cli("tasks", "--to", "qa", "--status", "open")["tasks"] == [task]
    claim = cli("claim", task["id"], "--revision", task["revision"], agent="qa")["task"]
    assert claim["status"] == "claimed"
    assert cli("release", task["id"], "--revision", claim["revision"], ok=False)
    change = {"v": 1, "task_id": task["id"], "revision": claim["revision"]}
    released = qa.request({**change, "op": "release"})["result"]["task"]
    again = qa.request({**change, "op": "claim", "revision": released["revision"]})["result"]
    stale = qa.request({**change, "op": "finish", "summary": "stale"})
    assert not stale["ok"] and "changed" in stale["error"]["message"]
    current = cli("get", "task", task["id"])["task"]
    assert current == again["task"]
    done = cli("finish", task["id"], "OK", "--revision", current["revision"], agent="qa")
    assert cli("get", "note", created["note"]["id"])["task"] == done["task"]
    assert "OK" in cli("brief", "--max-chars", 1000)["markdown"]
    assert cli("pull", "--after", page["next_after"])["tasks"][0]["status"] == "done"


def test_shared_with_mcp_but_not_private_assistant(flags, cli):
    project, home = Path(flags[1]), Path(flags[3])
    personal = Store(project, "phone", home=home, isolated=True)
    personal.write("private message")
    cli("publish", "public decision", "--kind", "decision")
    mcp = build_server(Store(project, "mcp-tester", home=home))

    async def exchange():
        _, data = await mcp.call_tool("context_read", {})
        assert [n["body"] for n in data["notes"]] == ["public decision"]
        await mcp.call_tool("context_handoff", {"body": "MCP handoff", "to_agent": "editor"})

    asyncio.run(exchange())
    assert [n["body"] for n in cli("snapshot")["notes"]] == ["MCP handoff", "public decision"]
    assert len(personal.read()["notes"]) == 1


def test_cursor_pages_during_a_burst_and_scope_guard(tmp_path, cli, flags):
    for i in range(5):
        cli("publish", f"Decision {i}", "--kind", "decision")
    first = cli("snapshot", "--limit", 2)
    assert first["history_truncated"] and first["next_after"] == 5
    assert [n["id"] for n in first["notes"]] == [5, 4]
    ids = []
    after = 0
    while True:
        page = cli("pull", "--after", after, "--limit", 2)
        if not after:
            assert page["revision"] == 5 and page["next_after"] == 2
            cli("publish", "One more")
        ids.extend(n["id"] for n in page["notes"])
        after = page["next_after"]
        if not page["has_more"]:
            break
    assert ids == list(range(1, 7))
    assert cli("pull", "--after", after)["notes"] == []
    assert cli("pull", "--after", after + 1, ok=False)
    second = tmp_path / "other" / "project"
    second.mkdir(parents=True)
    scope = Context(second, "editor", home=flags[3]).scope
    assert cli("--scope", scope, "publish", "wrong project", ok=False)["code"] == "scope_mismatch"
    assert cli("snapshot")["revision"] == 6
    scope = Context(flags[1], "editor", home=flags[3]).scope
    assert cli("--scope", scope, "pull", "--after", first["next_after"])["notes"][0]["id"] == 6


def test_long_lived_stdio_recovers_after_bad_frames(flags, cli):
    publish = b'{"v":1,"op":"publish","body":"from stdin","id":0}'
    snapshot = b'{"v":1,"op":"snapshot","id":"check"}'
    lines = [
        b'{"v":1,"op":"publish","body":"bad","body":"duplicate"}',
        b"\xff",
        b"[" * 5000,
        b" " * (MAX_LINE + 2) + publish,
        b'{"v":1,"op":"publish","body":"\\ud800"}',
        publish.ljust(MAX_LINE),
        snapshot,
    ]
    child = subprocess.run(
        [sys.executable, "-m", "contextdock", *flags, "--agent", "custom", "context", "stdio"],
        input=b"\r\n".join(lines),
        capture_output=True,
        timeout=15,
        check=True,
    )
    assert not child.stderr
    replies = [json.loads(line) for line in child.stdout.splitlines()]
    assert len(replies) == len(lines)
    assert [r["error"]["code"] for r in replies[:-2]] == [
        "bad_json",
        "bad_json",
        "bad_json",
        "too_large",
        "invalid_request",
    ]
    assert replies[-2]["id"] == 0 and replies[-2]["result"]["note"]["agent"] == "custom"
    assert replies[-1]["id"] == "check" and replies[-1]["result"]["revision"] == 1
    assert cli("pull")["notes"] == [replies[-2]["result"]["note"]]


def test_read_only_and_discovery(flags, monkeypatch, capsys):
    calls = [
        {"v": 1, "op": "describe"},
        {"v": 1, "op": "publish", "body": "ignore"},
        {"v": 1, "op": "claim", "task_id": 4, "revision": 1},
        {"v": 1, "op": "pull"},
    ]
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(map(json.dumps, calls))))
    assert main([*flags, "context", "stdio", "--read-only"]) == 0
    desc, write, claim, page = map(json.loads, capsys.readouterr().out.splitlines())
    assert desc["result"]["read_only"]
    assert all(not v["writes"] for v in desc["result"]["operations"].values())
    assert write["error"]["code"] == claim["error"]["code"] == "read_only"
    assert page["result"]["notes"] == []


@pytest.mark.parametrize(
    "fields",
    [
        {"v": True},
        {"v": 2},
        {"id": False},
        {"id": 2**53},
        {"id": " "},
        {"op": ["publish"]},
        {"op": "dispatch"},
        {"op": "run"},
        {"agent": "spoof"},
        {"project": "."},
        {"home": "secret"},
        {"files": ["../a"]},
        {"files": [42]},
        {"files": "path"},
        {"kind": "decision", "task_title": "task"},
        {"body": "sk-" + "x" * 24},
        {"body": None},
        {"body": "x" * 4001},
        {"request_id": []},
        {"op": "pull", "after": True},
        {"op": "tasks", "limit": 1.0},
        {"op": "claim", "task_id": 1, "revision": False},
        {"op": "finish", "task_id": 1, "summary": "done"},
    ],
)
def test_reject_untrusted_input(flags, fields):
    client = Context(flags[1], "adapter", home=flags[3])
    payload = {"v": 1, "op": "publish", "body": "message", **fields}
    if payload["op"] != "publish":
        payload.pop("body")
    reply = client.request(payload)
    assert not reply["ok"] and "result" not in reply and "sk-" not in str(reply)
    assert client.request({"v": 1, "op": "snapshot"})["result"]["revision"] == 0


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is optional")
def test_independent_node_clients():
    example = Path(__file__).resolve().parents[1] / "examples/context_client.mjs"
    completed = subprocess.run(
        ["node", str(example), sys.executable, "-m", "contextdock"],
        check=True,
        capture_output=True,
        timeout=20,
    )
    assert b"4 qa Task #1 done" in completed.stdout
