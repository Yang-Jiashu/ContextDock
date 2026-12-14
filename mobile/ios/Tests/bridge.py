"""Relay the Swift client's HTTP fixtures to an isolated loopback server without a model."""

import base64
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from contextdock import assistant, memory_lifecycle, planner, remote
from contextdock.store import Store
from contextdock.worker import _lease

HOST = "laptop.example.ts.net:8443"


def relay(server, packet):
    headers = packet["headers"]
    headers.update({"Host": HOST, "X-Forwarded-Host": HOST, "X-Forwarded-Proto": "https"})
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        conn.request(
            packet["method"], packet["path"], base64.b64decode(packet.get("body", "")), headers
        )
        result = conn.getresponse()
        if result.status == 409:
            assert packet["path"] in {"/api/personal/cancel", "/api/personal/forget"}
        else:
            assert result.status in (200, 304), (packet["path"], result.status)
        return {
            "status": result.status,
            "body": base64.b64encode(result.read()).decode(),
            "cookie": result.getheader("Set-Cookie"),
            "tag": result.getheader("ETag"),
        }
    finally:
        conn.close()


def run(root):
    private = assistant.workspace(None, root)
    reviewer, writer = (
        Store(private.root, name, home=private.path.parent, isolated=True)
        for name in ("reviewer", "writer")
    )
    with (
        remote.make_remote_server(
            private,
            "https://" + HOST,
            edit=True,
            personal=True,
            sender=SimpleNamespace(public_key="fixture"),
        ) as server,
        _lease(reviewer, "codex") as (_, token),
        _lease(writer, "stdio") as (_, second_token),
        subprocess.Popen(
            [sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as swift,
    ):
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            print(server.codes[0], file=swift.stdin, flush=True)
            sent = scheduled = deletions = 0
            for line in swift.stdout:
                packet = json.loads(line)
                if packet["path"] == "/api/personal/forget":
                    deletions += 1
                    request = json.loads(base64.b64decode(packet["body"]))
                    assert request["expected_revision"] == deletions
                    if deletions == 1:
                        memory_lifecycle.revise(
                            private,
                            **request,
                            body="Corrected on desktop",
                            kind="note",
                            valid_until=None,
                        )
                result = relay(server, packet)
                if packet["path"].endswith("/preview"):
                    assert reviewer.claim_dispatch(token=token) is None
                    assert writer.claim_dispatch(token=second_token) is None
                if packet["path"].endswith("/schedule"):
                    scheduled += 1
                    assert reviewer.claim_dispatch(token=token) is None
                    if scheduled == 3:
                        plan = json.loads(base64.b64decode(result["body"]))
                        instant = datetime.fromisoformat(plan["run_at"]).timestamp()
                        clock = SimpleNamespace(
                            time=lambda at=instant: at + 1, monotonic=time.monotonic
                        )
                        with server.lock, patch.object(planner, "time", clock):
                            server.planner.tick()
                            server.planner.tick()
                        job = reviewer.claim_dispatch(token=token)
                        assert job["task"]["title"] == "整理周报"
                        assert reviewer.claim_dispatch(token=token) is None
                if packet["path"].endswith("/send"):
                    sent += 1
                    if sent == 1:
                        job = reviewer.claim_dispatch(token=token)
                        reviewer.change_task(job["task"]["id"], "finish", "先做计划")
                    if sent == 3:
                        assert writer.claim_dispatch(token=second_token) is not None
                print(json.dumps(result), file=swift.stdin, flush=True)
            assert swift.wait(timeout=5) == 0 and sent == 3 and scheduled == 3 and deletions == 2
        finally:
            swift.stdin.close()
            server.shutdown()
            thread.join(timeout=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        run(Path(home))
    print("Swift personal API contract passed")
