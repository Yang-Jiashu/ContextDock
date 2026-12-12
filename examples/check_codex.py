"""Run 'uv run python examples/check_codex.py' with Git and Codex CLI installed.

Use the local app-server protocol in a disposable, signed-out home. No model turn.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Timer


def verify(server, project):
    def send(**message):
        print(json.dumps(message), file=server.stdin, flush=True)

    def rpc(method, **params):
        # Only one request is outstanding. Skip startup notifications.
        send(id=1, method=method, params=params)
        for line in server.stdout:
            reply = json.loads(line)
            if reply.get("id") == 1 and "method" not in reply:
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                return reply["result"]
        raise RuntimeError(f"Codex stopped or timed out during {method}")

    rpc(
        "initialize",
        clientInfo={"name": "contextdock_check", "version": "0.3.0"},
        capabilities={"experimentalApi": True},
    )
    send(method="initialized", params={})
    thread = rpc("thread/start", cwd=str(project), ephemeral=True)["thread"]["id"]
    inventory = rpc("mcpServerStatus/list", threadId=thread, serverName="contextdock")["data"]
    if not inventory or inventory[0]["runtimeStatus"] != "connected":
        raise RuntimeError("Codex did not connect to the project MCP server")
    print("Connected:", ", ".join(sorted(inventory[0]["tools"])))

    def call(tool, **arguments):
        reply = rpc(
            "mcpServer/tool/call",
            threadId=thread,
            server="contextdock",
            tool=tool,
            arguments=arguments,
        )
        if reply.get("isError"):
            raise RuntimeError(reply["content"])
        return reply["structuredContent"]

    if "context_brief" not in inventory[0]["tools"]:
        raise RuntimeError("Compact handoff tool not found")
    result = call("context_search", query="API", kind="handoff", to_agent="codex")
    if result["notes"][0]["body"] != "请接手 API 单测":
        raise RuntimeError("Codex did not receive the CLI handoff")
    task = call("task_list", status="open", to_agent="codex")["tasks"][0]
    if task["handoff_id"] != result["notes"][0]["id"]:
        raise RuntimeError("Task is missing its original handoff")
    linked = call("context_get", record_type="task", record_id=task["id"])
    if linked["note"] != result["notes"][0] or linked["task"] != task:
        raise RuntimeError("The exact-ID read did not return the same task and message")
    call("task_claim", task_id=task["id"])
    conflicts = call("task_conflicts", files=["tests/api.py"])["conflicts"]
    if conflicts[0]["owner"] != "codex":
        raise RuntimeError("Codex did not own the declared path")
    call("task_finish", task_id=task["id"], summary="单测完成")
    call("context_handoff", body="单测完成", to_agent="cli")
    brief = rpc(
        "mcpServer/resource/read",
        threadId=thread,
        server="contextdock",
        uri="contextdock://project/brief",
    )
    return json.loads(brief["contents"][0]["text"])["notes"][0]


def check(home):
    project, config = home / "project", home / ".codex"
    project.mkdir()
    config.mkdir()
    # Do not inherit credentials, real configuration, or an active Codex session.
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "PATHEXT") if k in os.environ}
    env.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CODEX_HOME=str(config),
        OPENAI_BASE_URL="http://127.0.0.1:1/v1",
        PYTHONUTF8="1",
    )
    (config / "config.toml").write_text(
        'cli_auth_credentials_store = "file"\n'
        f'[projects.{json.dumps(str(project), ensure_ascii=False)}]\ntrust_level = "trusted"\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=project, env=env, check=True, timeout=10)

    def cli(*args):
        command = [sys.executable, "-m", "contextdock", "--agent", "cli", *args]
        return json.loads(subprocess.check_output(command, cwd=project, env=env, timeout=15))

    cli("init", "codex")
    cli("handoff", "请接手 API 单测", "--task", "API", "--file", "tests/api.py", "--to", "codex")
    with subprocess.Popen(
        ["codex", "app-server", "--stdio"],
        cwd=project,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ) as server:
        timeout = Timer(45, server.kill)
        timeout.start()
        try:
            note = verify(server, project)
        finally:
            server.stdin.close()
            server.wait()
            timeout.cancel()
    if note != cli("read")["notes"][0] or note["agent"] != "codex" or note["body"] != "单测完成":
        raise RuntimeError("CLI and MCP resource failed to read back the Codex handoff")
    print("OK: CLI → Codex → CLI and MCP resource")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
