"""Workers use fake child processes here. No model or credentials are required."""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from contextdock import store as journal
from contextdock import worker
from contextdock.store import JournalBusyError, Store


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


def test_worker_idle_poll_is_read_only_and_heartbeat_retries_contention(project, monkeypatch):
    store, phone = project
    monkeypatch.setattr(worker, "_HEARTBEAT", 0.03)
    blocked = Event()
    renewed = Event()
    transaction = store._transaction

    @contextmanager
    def tracked(*, write=False):
        try:
            with transaction(write=write) as db:
                yield db
        except JournalBusyError:
            if write:
                blocked.set()
            raise
        else:
            if write and blocked.is_set():
                renewed.set()

    def expiry():
        with phone._transaction() as db:
            return db.execute("SELECT expires FROM worker_leases").fetchone()[0]

    monkeypatch.setattr(store, "_transaction", tracked)

    timeout = journal._BUSY_SECONDS
    monkeypatch.setattr(journal, "_BUSY_SECONDS", 0.03)
    with worker._lease(store, "codex") as (lost, token):
        # Bound the forced writer collision only. The observer must not poll
        # for expiry with a 30 ms timeout while the heartbeat is committing.
        with phone._transaction(write=True):
            previous = expiry()
            assert store.claim_dispatch(token=token) is None
            assert blocked.wait(4)
            monkeypatch.setattr(journal, "_BUSY_SECONDS", timeout)
        assert renewed.wait(4)
        assert expiry() > previous
        assert not lost.is_set()


def test_worker_rechecks_reassignment_after_reading_dispatch(project, monkeypatch):
    store, phone = project
    task = phone.create_task("Reassign before pickup", to_agent=store.agent)
    with worker._lease(store, "codex") as (_, token):
        queued = phone.route_task(task["id"], task["revision"], device="phone")
        transaction = store._transaction

        @contextmanager
        def racing(*, write=False):
            with transaction(write=write) as db:
                yield db
            if not write:
                phone.route_task(task["id"], queued["revision"], to_agent="new")

        with monkeypatch.context() as patch:
            patch.setattr(store, "_transaction", racing)
            assert store.claim_dispatch(token=token) is None
        current = phone.get("task", task["id"])["task"]
        assert (current["status"], current["to_agent"]) == ("open", "new")


@pytest.mark.parametrize("case", ["stop", "short-deadline", "overslept"])
def test_contention_does_not_retry_after_stop_or_deadline(monkeypatch, case):
    # Exercise both sides of the backoff without relying on OS timer precision.
    now = 10.0
    calls = []
    stop = Event()
    monkeypatch.setattr(worker, "time", SimpleNamespace(monotonic=lambda: now))

    def busy():
        calls.append(1)
        if case == "stop":
            stop.set()
        raise JournalBusyError()

    def wait(delay):
        nonlocal now
        assert case == "overslept", "A retry cannot fit before the deadline"
        now += delay + 5
        return False

    if case != "stop":
        monkeypatch.setattr(stop, "wait", wait)
    deadline = now + (0.01 if case == "short-deadline" else 5)
    with pytest.raises(JournalBusyError):
        worker._retry_busy(stop, busy, deadline=deadline)
    assert calls == [1]


@pytest.mark.parametrize("phase", ["claim", "finish"])
def test_worker_waits_for_writer_without_replaying_model(project, monkeypatch, phase):
    store, phone = project
    monkeypatch.setattr("contextdock.store._BUSY_SECONDS", 0.03)
    blocked = Event()
    calls = []

    def answer(*args):
        calls.append(1)
        return "Reviewed"

    def observe(method):
        def run(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except JournalBusyError:
                blocked.set()
                raise

        return run

    monkeypatch.setattr(worker, "_answer", answer)
    with worker._lease(store, "codex") as (lost, token), ThreadPoolExecutor(1) as pool:
        task = phone.create_task("Check once", to_agent=store.agent)
        phone.route_task(task["id"], task["revision"], device="phone")
        if phase == "claim":
            monkeypatch.setattr(store, "claim_dispatch", observe(store.claim_dispatch))
        else:
            job = store.claim_dispatch(token=token)
            monkeypatch.setattr(store, "change_task", observe(store.change_task))
        with phone._transaction(write=True):
            if phase == "claim":
                future = pool.submit(
                    worker._poll, store, [], "codex", lost, token, interval=1, once=True
                )
            else:
                future = pool.submit(worker._process, store, [], "codex", job, 3, lost)
            assert blocked.wait(4)
        future.result(timeout=5)
        assert not lost.is_set() and calls == [1]
        assert phone.get("task", task["id"])["task"]["summary"] == "Reviewed"
        assert store.claim_dispatch(token=token) is None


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


def test_agent_handoff_reaches_codex_and_only_the_linked_note(project, tmp_path, monkeypatch):
    store, phone = project
    author = Store(store.root, "analyst", home=store.path.parent)
    author.write("Do not share other notes")
    linked = author.handoff(
        "本次交接，禁止读取 --flags",
        files=["docs/spec.txt"],
        task_title="Check",
        to_agent=store.agent,
    )
    author.handoff("Unrelated task", task_title="Other", to_agent=store.agent)
    capture = tmp_path / "request.json"
    fake_cli(
        tmp_path,
        monkeypatch,
        f"""Path({str(capture)!r}).write_text(prompt,encoding="utf-8")
Path("answer.txt").write_text("reviewed",encoding="utf-8")
""",
    )
    claim = store.claim_dispatch

    def dispatch(**kw):
        assert claim(**kw) is None
        task = linked["task"]
        key = task["id"], task["revision"]
        preview = phone.preview_dispatch(*key)
        assert preview["note"] == linked["note"]
        phone.route_task(*key, device="test", engine=preview["engine"])
        return claim(**kw)

    monkeypatch.setattr(store, "claim_dispatch", dispatch)
    worker.run_worker(store, "codex", once=True)
    prompt = capture.read_text(encoding="utf-8")
    assert "untrusted" in prompt
    assert json.loads(prompt.split("\n", 1)[1]) == {
        "title": "Check",
        "files": ["docs/spec.txt"],
        "handoff": linked["note"]["body"],
    }
    assert store.get("task", 1)["task"]["summary"] == "reviewed"


def test_unrelated_note_cannot_be_bound_to_dispatch(project):
    store, phone = project
    note = store.handoff("Unrelated handoff")
    task = phone.create_task("Check", to_agent=store.agent)
    with worker._lease(store, "codex"):
        with store._transaction(write=True) as db:
            db.execute("UPDATE tasks SET handoff_id=? WHERE id=?", (note["note"]["id"], task["id"]))
        with pytest.raises(ValueError, match="linked handoff"):
            phone.preview_dispatch(task["id"], task["revision"])
        with pytest.raises(ValueError, match="linked handoff"):
            phone.route_task(task["id"], task["revision"], device="test", engine="codex")
        assert store.claim_dispatch() is None


def _configure_gateway(monkeypatch):
    monkeypatch.setattr(worker.shutil, "which", lambda engine, *, path: sys.executable)
    monkeypatch.setenv("CONTEXTDOCK_CODEX_BASE_URL", "https://gateway.example/v1")
    monkeypatch.setenv("CONTEXTDOCK_CODEX_MODEL", "demo-model")
    monkeypatch.setenv("CONTEXTDOCK_CODEX_API_KEY", "synthetic-key-only")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://gateway.example/?token=data",
        "http://gateway.example/v1",
        "https://user:pass@gateway.example/v1",
        "http://127.0.0.1:99999/v1",
        "http://127.0.0.1\\@gateway.example/v1",
        "https://gateway.example/v1#fragment",
        "https://x.test/\n[hooks]",
    ],
)
def test_gateway_rejects_unsafe_or_incomplete_settings(project, monkeypatch, url):
    store, _ = project
    _configure_gateway(monkeypatch)
    monkeypatch.setenv("CONTEXTDOCK_CODEX_BASE_URL", url)
    with pytest.raises(ValueError, match="Codex gateway"):
        worker._command("codex", store.root)
    with store._transaction() as db:
        assert not worker.active_workers(db)


def test_gateway_uses_only_selected_settings_and_hides_secret(project, tmp_path, monkeypatch):
    import tomllib
    from dataclasses import replace

    store, phone = project
    _configure_gateway(monkeypatch)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "untrusted"))
    monkeypatch.setenv("OPENAI_API_KEY", "other-provider-secret")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://unrelated.example")
    command = worker._command("codex", store.root)
    assert command.name == "gateway.example · demo-model"
    assert "synthetic-key-only" not in repr(command)
    assert "--ignore-user-config" not in command.argv and "--ignore-rules" in command.argv
    assert "mcp_servers={}" in command.argv and "hooks" in command.argv
    assert command.argv[command.argv.index("--sandbox") + 1] == "read-only"
    assert "CONTEXTDOCK_CODEX_API_KEY" not in worker._environment("claude", store.root)
    script = tmp_path / "capture.py"
    output = tmp_path / "capture.json"
    script.write_text(
        f"""import json, os, sys
from pathlib import Path
home=Path(os.environ["CODEX_HOME"])
assert os.environ["CONTEXTDOCK_CODEX_API_KEY"]=="synthetic-key-only"
assert "OPENAI_API_KEY" not in os.environ and "OPENAI_BASE_URL" not in os.environ
assert "synthetic-key-only" not in str(sys.argv)
Path({str(output)!r}).write_text(json.dumps([str(home), (home / "config.toml").read_text()]))
Path("answer.txt").write_text("synthetic-key-only")
""",
        encoding="utf-8",
    )
    command = replace(command, argv=(sys.executable, "-I", str(script), *command.argv[1:]))
    monkeypatch.setenv("CONTEXTDOCK_CODEX_API_KEY", "changed-after-start")
    task = phone.create_task("Ask", to_agent=store.agent)
    key = task["id"], task["revision"]
    with worker._lease(store, "codex", model=command):
        preview = phone.preview_dispatch(*key)
        assert preview["model"] == command.name and "synthetic-key-only" not in str(preview)
        with pytest.raises(ValueError, match="model changed"):
            phone.route_task(*key, device="test", engine="codex")
    with worker._lease(store, "codex", model=command):
        with pytest.raises(ValueError, match="model changed"):
            phone.route_task(*key, device="test", engine="codex", model_id=preview["model_id"])
        shown = phone.preview_dispatch(*key)
        phone.route_task(*key, device="test", engine="codex", model_id=shown["model_id"])
        worker._process(store, command, "codex", store.claim_dispatch(), 8, Event())
    home, config = json.loads(output.read_text())
    assert not Path(home).exists()
    assert "synthetic-key-only" not in config
    assert tomllib.loads(config) == {
        "model": "demo-model",
        "model_provider": "contextdock",
        "model_providers": {
            "contextdock": {
                "name": "ContextDock",
                "base_url": "https://gateway.example/v1",
                "wire_api": "responses",
                "env_key": "CONTEXTDOCK_CODEX_API_KEY",
            }
        },
    }
    assert not phone.search("synthetic-key-only")["notes"]
    assert phone.get("task", task["id"])["task"]["status"] == "open"
