"""Workers use fake child processes here. No model or credentials are required."""

import json
import sys
import time
from pathlib import Path
from threading import Event

import pytest

from contextdock import worker
from contextdock.store import Store


@pytest.fixture
def project(tmp_path, monkeypatch):
    folder = tmp_path / "项目"
    folder.mkdir()
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "state"))
    return Store(folder, "reviewer"), Store(folder, "phone")


def fake_cli(tmp_path, monkeypatch, code):
    """Run an isolated Python fixture in place of each provider's CLI."""
    script = tmp_path / "fake_cli.py"
    script.write_text(
        "import json, os, sys, time\n"
        "from pathlib import Path\n"
        "prompt=sys.stdin.buffer.read().decode('utf-8')\n" + code,
        encoding="utf-8",
    )
    original = worker._command

    def fake(engine, root):
        flags = original(engine, root)[1:]
        return [sys.executable, "-I", str(script), engine, *flags]

    monkeypatch.setattr(worker.shutil, "which", lambda engine, *, path: sys.executable)
    monkeypatch.setattr(worker, "_command", fake)


def queue(project, monkeypatch):
    store, phone = project
    job = phone.handoff(
        "Review \n 请核对分页。 --dangerously-skip-permissions",
        files=["src/main.py"],
        to_agent=store.agent,
        task_title="A title with spaces / ; & $(id)",
    )

    original_claim = store.claim_dispatch

    def claim(*args, **kwargs):
        # The worker is online here. Simulate only the timing of the remote
        # action and exercise the real routing, dispatch and claim transactions.
        task = job["task"]
        assert original_claim(*args, **kwargs) is None
        preview = phone.preview_dispatch(task["id"], task["revision"])
        phone.route_task(
            task["id"], task["revision"], device="test-device", engine=preview["engine"]
        )
        return original_claim(*args, **kwargs)

    monkeypatch.setattr(store, "claim_dispatch", claim)
    return job["task"]["id"]


@pytest.mark.parametrize("engine", ["codex", "claude"])
def test_worker_uses_stdin_only_and_fixed_flags(engine, project, tmp_path, monkeypatch):
    store, phone = project
    task_id = queue(project, monkeypatch)
    other = phone.create_task("Other work", to_agent=store.agent)
    monkeypatch.setenv("UNRELATED_CREDENTIAL", "must not be passed")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic")
    capture = tmp_path / "input.json"
    fake_cli(
        tmp_path,
        monkeypatch,
        f"""
Path({str(capture)!r}).write_text(json.dumps({{
    'cwd':os.getcwd(), 'prompt':prompt, 'argv':sys.argv[1:],
    'env':sorted(os.environ.keys()),
}}), encoding='utf-8')
if sys.argv[1] == "codex":
    Path("answer.txt").write_text("已复核 👩‍💻", encoding='utf-8')
    print("diagnostics omitted")
else:
    print(json.dumps({{"subtype":"success","is_error":False,"result":"已复核 👩‍💻"}}))
""",
    )
    worker.run_worker(store, engine, once=True)
    data = json.loads(capture.read_text(encoding="utf-8"))
    request = json.loads(data["prompt"].split("\n", 1)[1])
    assert request == {
        "title": "A title with spaces / ; & $(id)",
        "handoff": "Review \n 请核对分页。 --dangerously-skip-permissions",
        "files": ["src/main.py"],
    }
    assert not Path(data["cwd"]).exists()
    assert "UNRELATED_CREDENTIAL" not in data["env"]
    args = data["argv"]
    assert request["title"] not in args and "--dangerously-skip-permissions" not in args
    if engine == "codex":
        assert "OPENAI_BASE_URL" in data["env"] and "ANTHROPIC_BASE_URL" not in data["env"]
        assert "ANTHROPIC_API_KEY" not in data["env"]
        assert args[1] == "exec" and args[-1] == "-"
        assert args[args.index("--sandbox") + 1] == "read-only"
        assert "--ephemeral" in args and "--ignore-user-config" in args
        assert "hooks" in args and "shell_tool" in args and "mcp_servers={}" in args
    else:
        assert "ANTHROPIC_BASE_URL" in data["env"] and "OPENAI_BASE_URL" not in data["env"]
        assert "OPENAI_API_KEY" not in data["env"]
        assert "--print" in args and "--safe-mode" in args
        assert "--strict-mcp-config" in args and args[args.index("--tools") + 1] == ""
    assert phone.get("task", task_id)["task"]["summary"] == "已复核 👩‍💻"
    assert phone.get("task", other["id"])["task"]["status"] == "open"
    assert not phone.search("diagnostics omitted")["notes"]


@pytest.mark.parametrize(
    ("engine", "code"),
    [
        ("codex", "print('Do not publish diagnostics', file=sys.stderr); sys.exit(1)"),
        ("codex", "Path('answer.txt').write_text('x'*1200+' sk-'+'z'*30)"),
        ("codex", "Path('answer.txt').write_bytes(b'bad'+bytes([0,5]))"),
        ("claude", "print(json.dumps({'subtype':'success','is_error':True,'result':'oops'}))"),
        ("claude", "print('malformed output')"),
        ("claude", "print('x'*70000)"),
        ("claude", "time.sleep(10)"),
    ],
)
def test_failure_releases_and_records_blocker(project, tmp_path, monkeypatch, engine, code):
    store, phone = project
    task_id = queue(project, monkeypatch)
    fake_cli(tmp_path, monkeypatch, code)
    worker.run_worker(store, engine, timeout=1, once=True)
    assert phone.get("task", task_id)["task"]["status"] == "open"
    blockers = [r for r in phone.read()["notes"] if r["kind"] == "blocker"]
    assert Store.claim_dispatch(store) is None
    assert len(blockers) == 1 and f"Task #{task_id}" in blockers[0]["body"]
    assert ("timed out" in blockers[0]["body"]) == ("time.sleep" in code)
    assert not any(term in str(blockers) for term in ("Do not publish", "sk-", "oops"))


def test_stale_worker_never_finishes_or_releases_newer_claim(project, monkeypatch):
    store, phone = project
    task_id = queue(project, monkeypatch)
    with worker._lease(store, "codex"):
        job = store.claim_dispatch()
    store.change_task(task_id, "release")
    newer = store.change_task(task_id, "claim")
    monkeypatch.setattr(worker, "_answer", lambda *args: "Stale result")
    worker._process(store, [], "codex", job, 1, Event())
    assert phone.get("task", task_id)["task"] == newer


def test_ctrl_c_releases_and_removes_lease(project, tmp_path, monkeypatch):
    store, phone = project
    task_id = queue(project, monkeypatch)
    fake_cli(tmp_path, monkeypatch, "sys.exit(1)")

    def stop(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(worker, "_answer", stop)
    with pytest.raises(KeyboardInterrupt):
        worker.run_worker(store, "codex", once=True)
    assert phone.get("task", task_id)["task"]["status"] == "open"
    with phone._transaction() as db:
        assert worker.active_workers(db) == set()


def test_heartbeat_name_exclusivity_and_lost_lease(project, monkeypatch):
    store, phone = project
    monkeypatch.setattr(worker, "_HEARTBEAT", 0.02)

    def deadline():
        with phone._transaction() as db:
            return db.execute("SELECT expires FROM worker_leases").fetchone()[0]

    with phone._transaction() as db:
        assert worker.active_workers(db) == set()
    with worker._lease(store, "codex") as (lost, _):
        start = deadline()
        with pytest.raises(ValueError, match="already running"), worker._lease(store, "claude"):
            pytest.fail("duplicate worker")
        limit = time.monotonic() + 2
        while deadline() == start and time.monotonic() < limit:
            time.sleep(0.01)
        assert deadline() > start
        with phone._transaction(write=True) as db:
            assert worker.active_workers(db) == {"reviewer"}
            db.execute("UPDATE worker_leases SET expires=0")
            assert worker.active_workers(db) == set()
        assert lost.wait(2)
        with worker._lease(store, "claude"), phone._transaction() as db:
            assert worker.active_workers(db) == {"reviewer"}


def test_only_safe_worker_options_and_local_installations(project, monkeypatch):
    store, phone = project
    with pytest.raises(ValueError):
        worker.run_worker(phone, "claude")
    with pytest.raises(ValueError):
        worker.run_worker(store, "not-an-engine")
    for options in ({"timeout": 0}, {"timeout": True}, {"interval": 0}, {"interval": float("inf")}):
        with pytest.raises(ValueError):
            worker.run_worker(store, "claude", **options)
    monkeypatch.setattr(worker.shutil, "which", lambda *a, **kw: str(store.root / "codex"))
    with pytest.raises(ValueError, match="outside this project"):
        worker.run_worker(store, "codex", once=True)


def test_disconnect_clears_queued_work_without_cancelling_other_agents(project):
    store, phone = project
    other = Store(store.root, "second")
    task = phone.create_task("Queued work", to_agent=store.agent)
    second = phone.create_task("Concurrent work", to_agent=other.agent)
    with worker._lease(other, "claude"):
        with worker._lease(store, "codex"):
            phone.route_task(task["id"], task["revision"], device="a", engine="codex")
            phone.route_task(second["id"], second["revision"], device="b", engine="claude")
        with worker._lease(store, "claude"):
            assert store.claim_dispatch() is None
            assert phone.get("task", task["id"])["task"]["status"] == "open"
            assert other.claim_dispatch()["task"]["id"] == second["id"]


def test_replacement_after_crash_requires_fresh_dispatch(project):
    store, phone = project
    task = phone.create_task("Queued work", to_agent=store.agent)
    with worker._lease(store, "codex") as (_, old_token):
        phone.route_task(task["id"], task["revision"], device="a", engine="codex")
        with store._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET expires = 0")
        with worker._lease(store, "claude"):
            assert store.claim_dispatch() is None
            current = phone.get("task", task["id"])["task"]
            assert current["status"] == "open"
            with pytest.raises(ValueError):
                phone.route_task(task["id"], current["revision"], device="b", engine="codex")
            phone.route_task(task["id"], current["revision"], device="b", engine="claude")
            with pytest.raises(ValueError):
                store.claim_dispatch(token=old_token)
            assert store.claim_dispatch()["task"]["id"] == task["id"]


def test_once_waits_for_explicit_dispatch(project, tmp_path, monkeypatch):
    store, phone = project
    task_id = queue(project, monkeypatch)
    fake_cli(tmp_path, monkeypatch, 'Path("answer.txt").write_text("OK")')
    dispatch = store.claim_dispatch
    calls = []

    def delayed_claim(*, token):
        calls.append(token)
        return None if len(calls) == 1 else dispatch(token=token)

    monkeypatch.setattr(store, "claim_dispatch", delayed_claim)
    worker.run_worker(store, "codex", once=True, interval=1)
    assert len(calls) == 2 and calls[0] == calls[1]
    assert phone.get("task", task_id)["task"]["summary"] == "OK"


def wait_until(predicate):
    deadline = time.monotonic() + 8
    while not predicate():
        if time.monotonic() > deadline:
            pytest.fail("worker did not reach expected state")
        time.sleep(0.02)


def test_group_starts_two_engines_in_same_custom_home(tmp_path, monkeypatch):
    folder = tmp_path / "example"
    folder.mkdir()
    phone = Store(folder, "phone", home=tmp_path / "different-home")
    fake_cli(
        tmp_path,
        monkeypatch,
        """
if sys.argv[1]=="codex":
    Path("answer.txt").write_text("Codex answer")
else:
    print(json.dumps({"result":"Claude answer","is_error":False,"subtype":"success"}))
""",
    )
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.05)
    with worker.worker_group(phone, ["codex=analyst", "claude=reviewer"]) as alive:
        assert alive()
        with phone._transaction() as db:
            assert worker.active_workers(db) == {"analyst", "reviewer"}
        for label, engine in [("analyst", "codex"), ("reviewer", "claude")]:
            task = phone.create_task("Check spec", to_agent=label)
            phone.route_task(task["id"], task["revision"], device="test", engine=engine)
        wait_until(lambda: len(phone.list_tasks(status="done")["tasks"]) == 2)
        assert alive()
    assert not alive()
    with phone._transaction() as db:
        assert not worker.active_workers(db)
    assert {t["owner"]: t["summary"] for t in phone.read()["tasks"]} == {
        "analyst": "Codex answer",
        "reviewer": "Claude answer",
    }


def test_group_preflights_every_worker_and_unwinds_on_duplicate(project, tmp_path, monkeypatch):
    store, phone = project
    with worker.worker_group(phone, []) as alive:
        assert alive()
    for specs in (
        ["codex", "claude=codex"],
        ["codex=phone"],
        ["untrusted"],
        ["codex="],
        ["codex=../../dir"],
        ["codex=one", "codex=one"],
    ):
        with pytest.raises(ValueError), worker.worker_group(phone, specs):
            pytest.fail("invalid worker accepted")
    monkeypatch.setattr(
        worker.shutil,
        "which",
        lambda engine, *, path: None if engine == "claude" else sys.executable,
    )
    with pytest.raises(ValueError), worker.worker_group(phone, ["codex", "claude"]):
        pytest.fail("missing executable")
    with phone._transaction() as db:
        assert not worker.active_workers(db)
    with worker._lease(store, "codex"):
        with pytest.raises(ValueError), worker.worker_group(phone, ["codex", "codex=reviewer"]):
            pytest.fail("worker name already in use")
        with phone._transaction() as db:
            assert worker.active_workers(db) == {"reviewer"}


def test_group_exit_stops_child_and_releases_work(project, tmp_path, monkeypatch):
    _, phone = project
    marker = tmp_path / "running"
    fake_cli(tmp_path, monkeypatch, f"Path({str(marker)!r}).touch(); time.sleep(60)")
    monkeypatch.setattr(worker, "_GROUP_INTERVAL", 0.05)
    children = []
    popen = worker.subprocess.Popen

    def track(*args, **kwargs):
        process = popen(*args, **kwargs)
        if "fake_cli.py" in str(args[0]):
            children.append(process)
        return process

    monkeypatch.setattr(worker.subprocess, "Popen", track)
    with worker.worker_group(phone, ["codex", "claude"]) as alive:
        task = phone.create_task("Long task", to_agent="codex")
        phone.route_task(task["id"], task["revision"], device="s", engine="codex")
        wait_until(marker.exists)
        assert alive() and phone.get("task", task["id"])["task"]["status"] == "claimed"
        stopped_at = time.monotonic()
    assert time.monotonic() - stopped_at < 8
    assert len(children) == 1 and children[0].poll() is not None
    assert not alive() and phone.get("task", task["id"])["task"]["status"] == "open"
    assert phone.search("stopped", kind="blocker")["notes"]
    with phone._transaction() as db:
        assert not worker.active_workers(db)


def test_group_stops_if_one_lease_expires(project, tmp_path, monkeypatch):
    _, phone = project
    fake_cli(tmp_path, monkeypatch, "sys.exit(1)")
    monkeypatch.setattr(worker, "_HEARTBEAT", 0.03)
    with worker.worker_group(phone, ["codex", "claude"]) as alive:
        with phone._transaction(write=True) as db:
            db.execute("UPDATE worker_leases SET expires=0 WHERE agent='codex'")
        wait_until(lambda: not alive())
    with phone._transaction() as db:
        assert not worker.active_workers(db)
