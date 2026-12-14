"""Exercise the real stdio worker boundary without a network or a model."""

import json
import os
import time
from pathlib import Path

import pytest

from contextdock import assistant, cli, conversations, personal, remote, stdio, worker
from contextdock.store import Store


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return tuple(Store(root, n, home=tmp_path / "data") for n in ("reader", "phone"))


@pytest.fixture
def script(tmp_path):
    path = tmp_path / "外部 worker=one.py"
    example = Path(__file__).resolve().parents[1] / "examples" / "stdio_agent.py"
    path.write_bytes(example.read_bytes())
    return path


def wait_for(condition):
    deadline = time.monotonic() + 8
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def queue(store, phone, monkeypatch, on_preview=None):
    result = phone.handoff(
        "Task detail\n保留这些文字。",
        files=["src/main.py"],
        to_agent=store.agent,
        task_title="A title with spaces ; --cli-flag",
    )
    task = result["task"]
    key = task["id"], task["revision"]
    claim = store.claim_dispatch

    def dispatch(**kwargs):
        assert claim(**kwargs) is None
        preview = phone.preview_dispatch(*key)
        assert preview["engine"] == "stdio" and preview["model"] == store.agent
        if on_preview:
            on_preview()
        phone.route_task(*key, device="demo", engine="stdio", model_id=preview["model_id"])
        return claim(**kwargs)

    monkeypatch.setattr(store, "claim_dispatch", dispatch)
    return result


def test_one_shot_receives_only_the_reviewed_material(project, script, tmp_path, monkeypatch):
    store, phone = project
    capture = tmp_path / "seen.json"
    script.write_text(
        f"""
import json, os, sys
from pathlib import Path
request = sys.stdin.buffer.read().decode("utf-8")
Path({str(capture)!r}).write_text(json.dumps([os.getcwd(), sys.argv, sorted(os.environ), request]))
print('local diagnostic', file=sys.stderr)
print(json.dumps({{"protocol":"contextdock.worker.v1","answer":"处理完成"}}))
""",
        encoding="utf-8",
    )
    hidden = {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "HTTPS_PROXY", "CONTEXTDOCK_HOME", "OTHER"}
    for key in hidden:
        monkeypatch.setenv(key, "test-private")
    message = queue(store, phone, monkeypatch)
    worker.run_worker(store, "stdio", adapter=str(script), once=True)
    cwd, argv, env, raw = json.loads(capture.read_text())
    assert not Path(cwd).exists()
    assert argv == [str(script.resolve())] and not hidden.intersection(env)
    assert raw.endswith("\n") and raw.count("\n") == 1
    request = json.loads(raw)
    assert set(request) == {"protocol", "instructions", "title", "handoff", "files"}
    assert request["protocol"] == stdio.PROTOCOL
    assert request["title"] == message["task"]["title"]
    assert request["handoff"] == message["note"]["body"]
    assert request["files"] == ["src/main.py"]
    assert phone.get("task", message["task"]["id"])["task"]["summary"] == "处理完成"
    assert not phone.search("local diagnostic")["notes"]


@pytest.mark.parametrize("reply", ["密码是必填项。", "A password is required.", "password=test"])
def test_adapter_form_messages_and_credential_diagnostics(project, script, monkeypatch, reply):
    store, phone = project
    response = json.dumps({"protocol": stdio.PROTOCOL, "answer": reply})
    script.write_text(f"print({response!r})", encoding="utf-8")
    task = queue(store, phone, monkeypatch)["task"]
    worker.run_worker(store, "stdio", adapter=str(script), once=True)
    updated = phone.get("task", task["id"])["task"]
    blockers = [n["body"] for n in phone.read()["notes"] if n["kind"] == "blocker"]
    if reply == "password=test":
        assert updated["status"] == "open" and updated["summary"] is None
        assert len(blockers) == 1 and "redacted reply" in blockers[0]
        assert "restart" not in blockers[0] and reply not in str(phone.read())
    else:
        assert updated["status"] == "done" and updated["summary"] == reply
        assert not blockers


def test_two_independent_personal_adapters_with_memory_and_replies(script, tmp_path, monkeypatch):
    phone = assistant.workspace(None, tmp_path / "state")
    personal.remember(phone, body="上午开会。", request_id="m")
    second = tmp_path / "another.py"
    second.write_text(
        "import json, sys\n"
        "request=json.loads(sys.stdin.buffer.read())\n"
        'assert "上午开会。" in request["handoff"]\n'
        'assert "local_tools" in request\n'
        'print(json.dumps({"protocol":request["protocol"],"answer":"Reviewed"}))',
        encoding="utf-8",
    )
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.03)
    first = None
    with worker.worker_group(phone, [], adapters=[f"摘录={script}", f"next={second}"]) as alive:
        assert alive()
        snapshot = json.loads(assistant.snapshot(phone, {})[0])
        assert {w["name"] for w in snapshot["workers"] if w["engine"] == "stdio"} == {
            "摘录",
            "next",
        }
        for agent in ("摘录", "next"):
            args = {
                "text": "要点" if not first else "Check this",
                "agent": agent,
                "memory_ids": [] if first else [1],
                "thread_id": first["thread_id"] if first else None,
                "lang": "zh",
                "use_tools": bool(first),
            }
            preview = conversations.preview(phone, **args)
            assert preview["model"] == agent and preview["engine"] == "stdio"
            assert str(tmp_path) not in str(preview)
            send = dict(**args, digest=preview["digest"], device="fixture", request_id=agent)
            result = conversations.send(phone, **send)
            assert conversations.send(phone, **send) == result
            wait_for(
                lambda result=result: (
                    phone.get("task", result["task_id"])["task"]["status"] == "done"
                )
            )
            first = result
        turns = conversations.history(phone)[0]["turns"]
        assert len(turns) == 2 and turns[0]["answer"] == "• 要点\n• 上午开会。"
        assert turns[1]["answer"] == "Reviewed"
    assert not alive()


@pytest.mark.parametrize(
    "code",
    [
        'print("private debug")',
        'print(json.dumps({"protocol":"wrong", "answer":"private"}))',
        'print(json.dumps({"protocol":p, "answer":"private", "extra":1}))',
        'print(json.dumps({"protocol":p, "answer":"private"}));sys.exit(1)',
        'print(json.dumps({"protocol":p, "answer":"x"*1200+" sk-"+"z"*35}))',
        'print(json.dumps({"protocol":p, "answer":"private"}));print("{}")',
        'print(json.dumps({"protocol":p, "answer":"private"+chr(5)}))',
        'print("x"*1000000,flush=True);time.sleep(10)',
        "time.sleep(10)",
    ],
)
def test_error_releases_claim_without_leaking_output(project, script, code, monkeypatch):
    store, phone = project
    script.write_text(
        'import sys, time, json\np="contextdock.worker.v1"\n' + code,
        encoding="utf-8",
    )
    task = queue(store, phone, monkeypatch)["task"]
    worker.run_worker(store, "stdio", adapter=str(script), timeout=1, once=True)
    assert phone.get("task", task["id"])["task"]["status"] == "open"
    errors = [row["body"] for row in phone.read()["notes"] if row["kind"] == "blocker"]
    assert len(errors) == 1 and "private" not in errors[0] and "sk-" not in errors[0]
    assert ("timed out" in errors[0]) == (code == "time.sleep(10)")


def test_change_of_executable_rejects_job_before_invocation(project, script, monkeypatch):
    store, phone = project
    marker = script.parent / "invoked"

    def replace():
        script.write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()", encoding="utf-8"
        )

    queue(store, phone, monkeypatch, replace)
    worker.run_worker(store, "stdio", adapter=str(script), once=True)
    assert not marker.exists()
    assert phone.search("adapter", kind="blocker")["notes"]


def test_adapter_restart_invalidates_personal_preview(project):
    store, phone = project
    args = {
        "text": "Review",
        "agent": store.agent,
        "memory_ids": [],
        "thread_id": None,
        "lang": "en",
    }
    with worker._lease(store, "stdio"):
        preview = conversations.preview(phone, **args)
    with worker._lease(store, "stdio"):
        assert preview["model_id"] != conversations.preview(phone, **args)["model_id"]
        with pytest.raises(ValueError, match="changed"):
            conversations.send(
                phone, **args, digest=preview["digest"], device="demo", request_id="x"
            )
        assert store.claim_dispatch() is None


def test_shutdown_cancels_an_external_worker(project, script, monkeypatch):
    _, phone = project
    marker = script.parent / "started"
    script.write_text(
        f"import time\nfrom pathlib import Path\nPath({str(marker)!r}).touch()\ntime.sleep(30)",
        encoding="utf-8",
    )
    task = phone.create_task("Long task", to_agent="client")
    key = task["id"], task["revision"]
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.03)
    with worker.worker_group(phone, [], adapters=[f"client={script}"]):
        preview = phone.preview_dispatch(*key)
        phone.route_task(*key, device="demo", engine="stdio", model_id=preview["model_id"])
        wait_for(marker.exists)
        start = time.monotonic()
    assert time.monotonic() - start < 8
    assert phone.get("task", task["id"])["task"]["status"] == "open"
    assert phone.search("stopped", kind="blocker")["notes"]


def test_local_configuration_only_and_preflight(project, script, tmp_path):
    store, phone = project
    local = store.root / "bad.py"
    local.write_text("raise SystemExit(1)")
    batch = tmp_path / "batch.cmd"
    batch.touch(mode=0o700)
    for specs in (
        ["client"],
        ["phone=" + str(script)],
        ["a=relative/path"],
        ["a=" + str(local)],
        [f"a={script}", f"a={script}"],
        [f"a={script}", "b=/missing/agent.py"],
        [f"a={batch}"],
    ):
        with pytest.raises(ValueError), worker.worker_group(phone, [], adapters=specs):
            pytest.fail("Invalid adapter accepted")
    with phone._transaction() as db:
        assert not worker.active_workers(db)
    with pytest.raises(ValueError, match="absolute"):
        worker.run_worker(store, "stdio", once=True)
    with pytest.raises(ValueError, match="requires"):
        worker.run_worker(store, "claude", adapter=str(script), once=True)
    with pytest.raises(ValueError, match="--edit"):
        remote.serve_remote(phone, adapters=[f"a={script}"])


def test_cli_adapter_arguments(tmp_path, script, monkeypatch):
    options = []
    monkeypatch.setattr(remote, "serve_remote", lambda store, **kw: options.append(kw))
    monkeypatch.setattr(
        worker, "run_worker", lambda store, engine, **kw: options.append((store.agent, engine, kw))
    )
    prefix = ["--project", str(tmp_path), "--home", str(tmp_path / "state")]
    for command in (["personal", "--remote"], ["remote", "--edit"]):
        assert (
            cli.main(
                [
                    *prefix,
                    *command,
                    "--worker",
                    "claude",
                    "--adapter",
                    f"a={script}",
                    "--adapter",
                    f"b={script}",
                ]
            )
            == 0
        )
        assert options[-1]["adapters"] == [f"a={script}", f"b={script}"]
        assert options[-1]["workers"] == ["claude"]
    assert (
        cli.main([*prefix, "worker", "stdio", "--name", "mine", "--adapter", str(script), "--once"])
        == 0
    )
    assert options[-1][:2] == ("mine", "stdio") and options[-1][2]["adapter"] == str(script)


def test_one_line_replies_only():
    for extra in ('"answer":"other",', "\n", "\r", '"hidden":1,'):
        with pytest.raises(ValueError):
            stdio.decode('{"protocol":"contextdock.worker.v1",' + extra + '"answer":"ok"}')
    assert stdio.decode('{"protocol":"contextdock.worker.v1","answer":"ok"}\r\n') == "ok"


@pytest.mark.skipif(os.name != "posix", reason="POSIX shebang")
def test_posix_executable_adapter(project, script, monkeypatch):
    store, phone = project
    launcher = script.with_suffix("")
    launcher.write_bytes(b"#!/usr/bin/env python3\n" + script.read_bytes())
    launcher.chmod(0o700)
    task = queue(store, phone, monkeypatch)["task"]
    worker.run_worker(store, "stdio", adapter=str(launcher), once=True)
    assert phone.get("task", task["id"])["task"]["summary"] == "• Task detail\n• 保留这些文字。"
