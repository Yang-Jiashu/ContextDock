"""Brief priorities follow original timestamps and current assignments, not import IDs."""

import json

import pytest

from contextdock import project_memory, transfer, worker
from contextdock.brief import brief
from contextdock.store import Store


@pytest.fixture
def agents(tmp_path):
    folder = tmp_path / "current"
    folder.mkdir()
    return tuple(Store(folder, name, home=tmp_path / "home") for name in ("dev", "qa1", "qa2"))


def glance(store, *, limit=None, lang="en"):
    text = brief(project_memory.brief_state(store, limit=limit), lang=lang)
    heading = "交接重点" if lang == "zh" else "At a glance"
    return text.split(f"## {heading}\n")[1].split("\n## ")[0]


def legacy(tmp_path, monkeypatch, *, kind, recipient=None, count=25):
    folder = tmp_path / "old"
    folder.mkdir()
    source = Store(folder, "dev", home=tmp_path / "home")
    with monkeypatch.context() as clock:
        clock.setattr("contextdock.store._now", lambda: "2001-01-01T00:00:00.000+00:00")
        for i in range(count):
            source.write(f"Old policy {i}", kind=kind, to_agent=recipient)
    bundle = tmp_path / "old.json"
    transfer.export_bundle(source, bundle, notes_only=True)
    return bundle


def test_decisions_use_creation_time_but_journal_pages_keep_local_ids(
    agents, tmp_path, monkeypatch
):
    dev, qa, _ = agents
    for i in range(3):
        dev.write(f"Current policy {i}", kind="decision")
    bundle = legacy(tmp_path, monkeypatch, kind="decision")
    transfer.import_bundle(dev, bundle)
    state = project_memory.brief_state(qa)
    top = glance(qa)
    assert [line.split(" · ")[-1] for line in top.splitlines()] == [
        "Current policy 2",
        "Current policy 1",
        "Current policy 0",
    ]
    assert all(brief(state, "en").count(f"Current policy {i}") == 1 for i in range(3))
    assert "[old #25]" in brief(state, "en")
    assert [n["id"] for n in state["notes"]] == list(range(28, 8, -1))
    page = qa.read(after=3, limit=2)
    assert [n["id"] for n in page["notes"]] == [4, 5]
    assert page["has_more"] and page["next_after"] == 5


@pytest.mark.parametrize("recipient", [None, "qa1"])
def test_recent_handoff_survives_import_beyond_page(agents, tmp_path, monkeypatch, recipient):
    dev, qa, _ = agents
    dev.handoff("New instructions", to_agent=recipient)
    bundle = legacy(tmp_path, monkeypatch, kind="handoff", recipient=recipient)
    transfer.import_bundle(dev, bundle)
    top = glance(qa)
    assert "New instructions" in top and "Old policy" not in top


def test_exact_task_handoff_stays_with_task_after_merge(agents, tmp_path, monkeypatch):
    dev, qa, _ = agents
    dev.handoff("Use two retries", to_agent="qa1", task_title="Test retry policy")
    bundle = legacy(tmp_path, monkeypatch, kind="handoff", recipient="qa1", count=1)
    transfer.import_bundle(dev, bundle)

    def check_match():
        top = glance(qa)
        assert "Use two retries" in top and "Test retry policy" in top
        assert "Old policy" not in top and "Unrelated" not in top

    check_match()
    for j in range(25):
        dev.handoff(f"Unrelated {j}", to_agent="qa1")
    check_match()
    assert "Unrelated 24" in brief(project_memory.brief_state(qa), "en")


@pytest.mark.parametrize("updates", [0, 25])
def test_reassigned_handoff_follows_current_worker(agents, updates):
    dev, old, current = agents
    original = dev.handoff("Use two retries", to_agent="qa1", task_title="Test retry policy")
    task = original["task"]
    routed = dev.route_task(task["id"], task["revision"], to_agent="qa2")
    for i in range(updates):
        dev.write(f"Progress {i}", kind="progress")
    state = project_memory.brief_state(current)
    assert brief(state, "en").count("Use two retries") == 1
    assert "reassigned to qa2" in glance(current) and "已改派给 qa2" in glance(current, lang="zh")
    old_text = brief(project_memory.brief_state(old), "en").split("## Recent updates")[0]
    assert "Use two retries" not in old_text
    assert "Use two retries" in glance(current, limit=1)
    assert old.get("task", task["id"])["note"] == original["note"]
    with worker._lease(current, "codex") as (_, token):
        dev.route_task(task["id"], routed["revision"], device="phone", engine="codex")
        job = current.claim_dispatch(token=token)
        payload = json.loads(worker._prompt(job).decode().split("\n", 1)[1])
        assert payload["handoff"] == original["note"]["body"]
        assert payload["handoff"] in glance(current)


def test_claim_overrides_the_open_task_recipient(agents):
    dev, old, current = agents
    task = dev.handoff("Read the patch", to_agent="qa1", task_title="Check diff")["task"]
    current.change_task(task["id"], "claim")
    assert "Read the patch" not in brief(old.read(), "en").split("## Recent updates")[0]
    assert "Read the patch" in glance(current)
    assert "claimed by qa2" in glance(current)
    current.change_task(task["id"], "finish", "Reviewed")
    for agent in (old, current):
        assert "Read the patch" not in brief(agent.read(), "en").split("## Recent updates")[0]


def test_truncated_task_list_does_not_resurrect_old_assignment(agents):
    dev, old, current = agents
    for i in range(50):
        dev.create_task(f"Pending {i}", to_agent="qa1")
    item = dev.handoff("Read the patch", to_agent="qa1", task_title="Check diff")
    task = item["task"]
    dev.route_task(task["id"], task["revision"], to_agent="qa2")
    state = project_memory.brief_state(old)
    assert state["tasks_truncated"]
    assert "brief_handoffs" not in project_memory.indexed(old, state)
    assert "Read the patch" not in brief(state, "en").split("## Recent updates")[0]
    assert "Read the patch" in glance(current)
