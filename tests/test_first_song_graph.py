"""Exercise the same live reader before, during and after a case, without trace files."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace

import pytest

from contextdock import assistant, backup, case_flow, context_graph
from examples.first_song import append, at, calendar, setup


@pytest.fixture
def work(tmp_path):
    settings = setup(tmp_path, {"mode": "loopback", "host": "127.0.0.1"})
    settings.pop("budget")
    settings.pop("personal_alerts")
    settings["id"] = "different-case"
    settings["agenda"]["owner"] = "person"

    def invoke(when="05-18 17:40", op="check", clear=False):
        return case_flow.step(
            SimpleNamespace(
                directory=tmp_path,
                home=tmp_path / "home",
                project=tmp_path / "project",
                operation=op,
                clear=clear,
                at=at(when),
            )
        )

    def configure(**kwargs):
        settings.update(kwargs)
        (tmp_path / "config.json").write_text(json.dumps(settings), encoding="utf-8")

    configure()
    return invoke, configure


def pair(root, day="04-25", sender="Alex", topic="阿言"):
    append(root, day + " 14:00", sender, topic=topic, text="来听吗？", kind="invite")
    append(root, day + " 14:30", "person", topic=topic, text="下次一定。", kind="decline")


def events(graph):
    return [n["event"] for n in graph["nodes"]]


def test_links_exist_before_calendar_arrives_and_before_notifying(work, tmp_path):
    run, _ = work
    pair(tmp_path)
    pair(tmp_path, "05-09")
    # Reading a graph is never a trigger to ingest files.
    assert run("04-25 14:32", "graph")["nodes"] == []
    assert not run("04-25 14:32")["alerts"]
    first = run("04-25 14:32", "graph")
    assert events(first) == ["invitation", "decline"]
    assert first["nodes"][0]["observed_at"] == at("04-25 14:32")
    assert first["nodes"][0]["at"] == at("04-25 14:00")
    assert first["edges"][0]["relation"] == "declined"
    assert not run("05-09 14:32")["alerts"]
    second = run("05-09 14:32", "graph")
    assert len(second["nodes"]) == 4 and second["nodes"][:2] == first["nodes"]
    assert second["edges"][1]["relation"] == "same_correspondent_and_topic"
    calendar(tmp_path)
    assert not run("05-11 17:40")["alerts"]
    assert events(run("05-11 17:40", "graph"))[-1] == "commitment"
    assert run()["agenda"]["status"] == "conflict"
    final = run(op="graph")
    assert events(final)[-2:] == ["meeting", "conflict"]
    assert {e["relation"] for e in final["edges"]} >= {
        "at_risk",
        "delays_departure",
        "matched_topic",
    }
    text = json.dumps(final, ensure_ascii=False)
    assert all(x not in text for x in ("来听", "下次一定", "Alex", "阿言", "首演", "weekly"))
    assert all(len(n["evidence"]) == 64 for n in final["nodes"])
    assert not run()["alerts"]
    assert run(op="graph") == final


@pytest.mark.parametrize("sender,topic", [("Blair", "阿言"), ("Alex", "different-topic")])
def test_unrelated_invites_never_become_a_repeat(tmp_path, work, sender, topic):
    run, _ = work
    pair(tmp_path)
    pair(tmp_path, "05-09", sender, topic)
    calendar(tmp_path)
    assert not run()["alerts"]
    graph = run(op="graph")
    assert all(e["relation"] == "declined" for e in graph["edges"])
    assert "commitment" not in events(graph)


def test_personal_graph_visibility_bidirectional_focus_and_scope_clear(tmp_path, work):
    run, configure = work
    pair(tmp_path)
    configure(personal_graph=False)
    run()
    private = run(op="graph")
    private_id = private["nodes"][0]["id"]
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        assert context_graph.graph(store, query="", focus="")["nodes"] == []
        with pytest.raises(ValueError):
            context_graph.graph_sources(store, ids=[private_id])
        configure(id="visible-case", personal_graph=True)
        run()
        visible = run(op="graph")
        assert len(visible["nodes"]) == 2
        assert private["nodes"][0]["evidence"] != visible["nodes"][0]["evidence"]
        for node in visible["nodes"]:
            result = context_graph.graph(store, query="", focus=node["id"])
            assert len(result["nodes"]) == 2 and len(result["edges"]) == 1
            assert result["edges"][0]["kind"] == "observed"
            assert all("evidence" not in n for n in result["nodes"])
        assert run(op="graph", clear=True) == {"removed": 2}
        assert run(op="graph")["nodes"] == []
        assert context_graph.graph(store, query="", focus="")["edges"] == []
        configure(id="different-case", personal_graph=False)
        assert run(op="graph") == private
        with store._transaction() as db:
            assert db.execute("SELECT count(*) FROM case_edges").fetchone()[0] == 1


def test_no_duplicates_across_concurrent_checks_and_no_graph_in_backup(tmp_path, work):
    run, _ = work
    pair(tmp_path)
    run(op="graph")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(not result["alerts"] for result in pool.map(lambda _: run(), range(8)))
    graph = run(op="graph")
    assert len(graph["nodes"]) == 2 and len(graph["edges"]) == 1
    path = tmp_path / "copy.contextdock"
    backup.create(tmp_path / "home", path)
    with closing(sqlite3.connect(path)) as db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('case_nodes','case_edges')"
        ).fetchall()


def test_pinned_calendar_does_not_adopt_unrelated_chat_history(tmp_path, work):
    run, configure = work
    settings = json.loads((tmp_path / "config.json").read_text())
    configure(agenda={**settings["agenda"], "event_uid": "show"})
    pair(tmp_path, topic="税务课程")
    pair(tmp_path, "05-09", topic="税务课程")
    calendar(tmp_path)
    assert run()["agenda"]["status"] == "quiet"
    assert "commitment" not in events(run(op="graph"))
    pair(tmp_path, "05-10", topic="阿言")
    pair(tmp_path, "05-11", topic="阿言")
    assert run()["agenda"]["status"] == "conflict"
    assert events(run(op="graph")).count("commitment") == 1
