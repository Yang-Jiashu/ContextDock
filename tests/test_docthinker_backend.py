"""Contract checks plus live integration when DocThinker is importable."""

import asyncio
import sys
from types import SimpleNamespace

import pytest

from contextdock import personal, project_memory
from contextdock.docthinker_backend import ProjectMemoryBackend, project_memory_core
from contextdock.store import Store


@pytest.fixture
def project(tmp_path):
    root, home = tmp_path / "workspace", tmp_path / "data"
    root.mkdir()
    writer = Store(root, "qa", home=home)
    personal.remember(Store(root, "phone", home=home), body="Payment private", request_id="one")
    project_memory.publish(writer, "Payment retries limited to three", kind="decision")
    return writer, ProjectMemoryBackend(root, home=home)


def _retrieve(backend, *, scopes=("project",), limit=3, threshold=0.35):
    return backend.retrieve(
        "arbitrary/session",
        "Payment",
        scopes=scopes,
        top_k=limit,
        min_confidence=threshold,
    )


def test_core_wiring_without_optional_dependency(project, monkeypatch):
    writer, _ = project
    # A constructor stub catches missing policy settings even in minimal CI.
    api = SimpleNamespace(
        AgentMemoryBackends=SimpleNamespace,
        AgentMemoryCore=SimpleNamespace,
        MemoryPolicy=SimpleNamespace,
    )
    monkeypatch.setitem(sys.modules, "docthinker.memory_core", api)
    core = project_memory_core(writer.root, home=writer.path.parent)
    assert core.policy.enabled_layers == ("long_horizon",)
    assert core.policy.long_horizon_scopes == ("project",)
    assert core.policy.allow_memory_writes is False
    backend = core.backends.long_horizon
    hits = _retrieve(backend, scopes=("user", "project", "session"))
    assert [row["summary"] for row in hits] == ["Payment retries limited to three"]
    assert hits[0]["scope"] == "project" and hits[0]["version"] == 1
    assert _retrieve(backend, scopes=("user", "session")) == []
    assert _retrieve(backend, threshold=0.8) == []
    assert _retrieve(backend, limit=0) == []
    assert backend.list_insights(scope="user") == []
    assert backend.stats()["active"] == 1


def test_revalidate_live_evidence_and_never_promote_raw_turns(project, tmp_path):
    writer, backend = project
    matches = _retrieve(backend)
    ident = matches[0]["id"]
    matches[0]["summary"] = "Injected content"
    block = backend.build_instruction(matches, limit=1)
    assert "limited to three" in block and "Injected" not in block
    other = tmp_path / "second"
    other.mkdir()
    project_memory.publish(Store(other, "qa", home=writer.path.parent), "Payment elsewhere")
    second = ProjectMemoryBackend(other, home=writer.path.parent)
    assert second.build_instruction(matches, limit=1) == ""
    assert not backend.update_insight(ident, {"summary": "Edit"})
    assert not backend.delete_insight(ident)
    assert not backend.consolidate(
        "session", "private question", "private answer", scope="project", concepts=[], timestamp=1
    )
    assert backend.last_write_decision()["written"] is False
    assert not backend.plan_edit(None, "edit")["candidates"]
    assert writer.revision() == 1
    project_memory.change(writer, "correct", 1, 1, body="Payment retries limited to two")
    assert backend.build_instruction(matches, limit=1) == ""
    assert _retrieve(backend)[0]["version"] == 2
    project_memory.change(writer, "archive", 1, 2)
    assert _retrieve(backend) == []
    assert backend.list_insights() == []
    assert "#1" not in backend.export_markdown()


def test_real_agent_memory_core(project):
    api = pytest.importorskip("docthinker.memory_core")
    writer, backend = project
    core = project_memory_core(writer.root, home=writer.path.parent)
    assert isinstance(core, api.AgentMemoryCore)

    async def workflow():
        fresh = await core.recall(session_id="first", query="Payment retries")
        assert fresh.trace.long_horizon_hits == 1
        assert "limited to three" in fresh.retrieval_instruction
        assert "private" not in fresh.retrieval_instruction
        assert (
            await core.recall(session_id="second", query="Payment", skip_memory=True)
        ).long_horizon_matches == []
        # Even with a write-enabled host policy, consolidating raw turns is blocked.
        host = api.AgentMemoryCore(backends=api.AgentMemoryBackends(long_horizon=backend))
        for client in (core, host):
            result = await client.after_response(
                session_id="second", question="Payment", answer="private", write_scope="project"
            )
            assert result["long_horizon_insight_added"] is False
        assert writer.revision() == 1
        project_memory.change(writer, "correct", 1, 1, body="支付重试最多两次")
        current = await core.recall(session_id="second", query="支付重试")
        assert current.long_horizon_matches[0]["version"] == 2
        assert "最多两次" in current.retrieval_instruction
        project_memory.change(writer, "forget", 1, 2)
        assert not (await core.recall(session_id="first", query="支付重试")).long_horizon_matches

    asyncio.run(workflow())
