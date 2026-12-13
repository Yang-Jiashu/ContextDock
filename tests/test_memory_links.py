"""User-authored graph links are private and pinned to reviewed revisions."""

from contextlib import closing

import pytest
from test_assistant import API, pair, post, session
from test_context_graph import EMPTY, by_id, edges
from test_context_graph import ask as ask  # noqa: PLC0414 - re-export the pytest fixture

from contextdock import (
    assistant,
    backup,
    memory_lifecycle,
    memory_links,
    memory_rank,
    personal,
    vault,
)
from contextdock.context_graph import graph, graph_sources
from contextdock.store import Store

LINK = {"source": 1, "target": 2, "source_revision": 1, "target_revision": 1, "kind": "related"}


@pytest.fixture
def phone(tmp_path):
    app = assistant.workspace(None, tmp_path)
    for i, body in enumerate(("Tripod", "Hold the bag steady", "Prefer back seats")):
        personal.remember(app, body=body, request_id=str(i))
    return app


def test_links_are_explicit_traversable_and_suggested_one_hop_only(phone):
    assert not edges(graph(phone, **EMPTY))
    assert memory_links.link(phone, **LINK)["changed"]
    assert not memory_links.link(phone, **dict(LINK, source=2, target=1))["changed"]
    second = dict(LINK, source=2, target=3, kind="supports")
    assert memory_links.link(phone, **second)["changed"]
    with pytest.raises(ValueError, match="different relation"):
        memory_links.link(phone, **dict(second, source=3, target=2))
    with pytest.raises(ValueError, match="different relation"):
        memory_links.unlink(phone, **dict(second, kind="related"))
    with phone._transaction() as db:
        assert memory_links.neighbors(db, [1, 2, 3, 7]) == {1: {2}, 2: {1, 3}, 3: {2}, 7: set()}
    result = graph(phone, query="Tripod", focus="")
    assert result["matches"] == ["memory:1"]
    assert set(edges(result)) == {
        ("memory:1", "related", "memory:2"),
        ("memory:2", "supports", "memory:3"),
    }
    assert edges(graph(phone, focus="memory:3", query="")) == edges(result)
    assert graph_sources(phone, ids=["memory:1", "memory:3"])["edges"] == []
    selected = graph_sources(phone, ids=["memory:3", "memory:2"])
    assert edges(selected) == [("memory:2", "supports", "memory:3")]
    suggestions = memory_rank.suggest(phone, query="Tripod")["memories"]
    assert [m["id"] for m in suggestions if m["reason"] == "related"] == [2]
    assert memory_links.unlink(phone, **dict(LINK, source=2, target=1))["changed"]
    assert not memory_links.unlink(phone, **LINK)["changed"]
    assert not edges(graph(phone, query="Tripod", focus=""))


@pytest.mark.parametrize(
    "bad",
    [
        {"target": 1},
        {"target": 0},
        {"source": "1"},
        {"source": True},
        {"target": 2**63},
        {"source_revision": False},
        {"target_revision": 0},
        {"target": 4},
        {"kind": "inferred"},
    ],
)
def test_bad_ids_and_unsupported_relations_do_not_create_links(phone, bad):
    with pytest.raises(ValueError):
        memory_links.link(phone, **{**LINK, **bad})
    assert not edges(graph(phone, **EMPTY))


def test_new_link_to_an_old_memory_stays_visible_at_the_neighborhood_cap(phone):
    for i in range(25):
        memory = personal.remember(phone, body=f"Neighbor {i}", request_id=f"new{i}")
        memory_links.link(phone, **dict(LINK, target=memory["id"]))
    memory_links.link(phone, **LINK)
    result = graph(phone, query="", focus="memory:1")
    assert result["limited"] and len(result["edges"]) == 24
    assert ("memory:1", "related", "memory:2") in edges(result)


def test_edit_stales_past_dispatch_and_links_without_rewriting_history(phone, ask):
    memory_links.link(phone, **LINK)
    task = ask("Which item?", memories=[1])
    personal.remember(phone, body="Specific item", request_id="answer", source_task_id=task)
    memory_links.link(phone, **dict(LINK, source=4))
    before = graph(phone, **EMPTY)
    assert ("memory:1", "used", "turn:1") in edges(before)
    memory_lifecycle.revise(
        phone, memory_id=1, expected_revision=1, body="Monopod", kind="note", valid_until=None
    )
    after = graph(phone, **EMPTY)
    assert by_id(after)["turn:1"]["stale"]
    assert by_id(after)["turn:1"]["answer"] == "Answer"
    assert by_id(after)["memory:1"]["memory_revision"] == 2
    assert "memory:4" not in by_id(after)
    assert all(kind == "turn" for _, kind, _ in edges(after))
    with phone._transaction() as db:
        assert memory_links.neighbors(db, [1, 2]) == {1: set(), 2: set()}
    with pytest.raises(ValueError, match="outdated"):
        graph_sources(phone, ids=["turn:1"])
    for op in (memory_links.link, memory_links.unlink):
        with pytest.raises(ValueError, match="changed"):
            op(phone, **LINK)
    assert memory_links.link(phone, **dict(LINK, source_revision=2))["changed"]
    ask("Again?", memories=[1])
    assert ("memory:1", "used", "turn:2") in edges(graph(phone, **EMPTY))
    memory_lifecycle.archive(phone, memory_id=1, expected_revision=2, archived=True)
    assert "memory:1" not in by_id(graph(phone, **EMPTY))
    assert graph(phone, query="Monopod", focus="")["nodes"] == []
    with pytest.raises(ValueError, match="unavailable"):
        graph_sources(phone, ids=["memory:1"])
    memory_lifecycle.archive(phone, memory_id=1, expected_revision=3, archived=False)
    assert not edges(graph(phone, query="Monopod", focus=""))


def test_expired_heads_do_not_obscure_older_matches_or_neighbors(phone, ask):
    task = ask("Question")
    personal.remember(phone, body="Useful", request_id="current", source_task_id=task)
    for i in range(26):
        personal.remember(
            phone,
            body=f"Tripod {i}",
            request_id=f"expired{i}",
            valid_until="2000-01-01T12:00:00Z",
            source_task_id=task,
        )
    assert graph(phone, query="Tripod", focus="")["matches"] == ["memory:1"]
    assert ("turn:1", "source", "memory:4") in edges(graph(phone, query="", focus="turn:1"))
    with pytest.raises(ValueError, match="changed"):
        memory_links.link(phone, **dict(LINK, source=5))


def test_links_survive_encrypted_vault_reopen(tmp_path):
    password = "only for this test"
    with closing(vault.open_workspace(tmp_path, password, create=True)) as phone:
        personal.remember(phone, body="Equipment list", request_id="first")
        personal.remember(phone, body="Lake packing list", request_id="second")
        memory_links.link(phone, **LINK)
        assert b"personal_memory_links" not in phone.path.read_bytes()
    with closing(vault.open_workspace(tmp_path, password)) as reopened:
        assert edges(graph(reopened, **EMPTY)) == [("memory:1", "related", "memory:2")]


def test_links_restore_and_forget_cascades(tmp_path, phone):
    memory_links.link(phone, **LINK)
    path = tmp_path / "test.contextdock"
    backup.create(tmp_path, path)
    backup.restore(tmp_path / "restored", path)
    clone = assistant.workspace(None, tmp_path / "restored")
    assert edges(graph(clone, **EMPTY)) == [("memory:1", "related", "memory:2")]
    personal.forget(clone, memory_id=2)
    with clone._transaction() as db:
        assert not db.execute("SELECT * FROM personal_memory_links").fetchall()


def test_only_paired_personal_editor_can_change_links(phone):
    writer = Store(phone.root, "writer", home=phone.root, isolated=True)
    with pytest.raises(ValueError, match="phone"):
        memory_links.link(writer, **LINK)
    with session(phone) as (server, client):
        assert client.post(API + "/memory_link", json=LINK).status_code == 401
        pair(server, client)
        assert client.post(API + "/memory_link", json={**LINK, "extra": 1}).status_code == 409
        assert post(client, "memory_link", LINK) == {"changed": True}
        assert post(client, "memory_unlink", LINK) == {"changed": True}
    with session(phone, local=False, personal=True, edit=False) as (server, client):
        pair(server, client)
        for action in ("memory_link", "memory_unlink"):
            assert client.post(API + "/" + action, json=LINK).status_code == 403
