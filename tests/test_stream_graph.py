"""Live mail / calendar links through the regular source and personal graph APIs."""

import json
from contextlib import closing
from email.message import EmailMessage

import pytest

from contextdock import assistant, cli, context_graph, stream, stream_graph


def attach(store, kind, path):
    preview = stream.connect(store, kind, path)
    return stream.connect(store, kind, path, preview["digest"])["id"]


def mail(path, title):
    msg = EmailMessage()
    msg["From"] = "sender@example.test"
    msg["Subject"] = title
    msg["Message-ID"] = "<one@example.test>"
    msg["Date"] = "Sun, 17 May 2026 09:00:00 +0800"
    msg.set_content("mail body stays private")
    path.write_bytes(msg.as_bytes())


def calendar(path, title):
    path.write_text(
        f"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:one\nSUMMARY:{title}\n"
        "DTSTART:20260518T140000Z\nDESCRIPTION:calendar body stays private\n"
        "END:VEVENT\nEND:VCALENDAR\n",
        encoding="utf8",
    )


def test_live_topic_links_access_revalidation_failure_and_disconnect(tmp_path, capsys):
    home = tmp_path / "data"
    note = tmp_path / "mail.eml"
    plan = tmp_path / "calendar.ics"
    with closing(assistant.workspace(None, home)) as store:
        mail(note, "Re: North Pier opening")
        calendar(plan, "North Pier opening")
        attach(store, "mail", note)
        assert stream_graph.snapshot(store)["nodes"] == []
        ident = attach(store, "calendar", plan)
        links = stream_graph.snapshot(store)
        assert [n["origin"] for n in links["nodes"]] == ["mail", "calendar"]
        assert len(links["edges"]) == 1
        assert "stays private" not in json.dumps(links)
        key = links["nodes"][1]["id"]
        assert not context_graph.graph(store, query="", focus="")["nodes"]
        data = {"query": "", "focus": key}
        result = assistant.mutate(store, "/api/personal/graph", data, "test", local=True)
        assert len(result["nodes"]) == 2 and result["edges"][0]["kind"] == "topic"
        with pytest.raises(ValueError):
            assistant.mutate(store, "/api/personal/graph", data, "test")
        stream.configure(store, mobile="on")
        assert context_graph.graph_sources(store, ids=[key])["nodes"]
        stream.configure(store, mobile="off")
        with pytest.raises(ValueError):
            context_graph.graph_sources(store, ids=[key])
        stream.sync(store)
        assert stream_graph.snapshot(store) == links
        assert cli.main(["--home", str(home), "--envelope", "stream", "graph"]) == 0
        assert json.loads(capsys.readouterr().out)["result"] == links
        plan.write_text("incomplete")
        stream.sync(store)
        assert not stream_graph.snapshot(store)["nodes"]
        calendar(plan, "North Pier opening")
        stream.sync(store)
        assert len(stream_graph.snapshot(store)["edges"]) == 1
        calendar(plan, "North Pier opening postponed")
        stream.sync(store)
        assert not stream_graph.snapshot(store)["edges"]
        mail(note, "Re: North Pier opening postponed")
        stream.sync(store)
        assert len(stream_graph.snapshot(store)["edges"]) == 1
        stream.disconnect(store, ident)
        assert stream_graph.snapshot(store) == {"nodes": [], "edges": []}
        with pytest.raises(ValueError):
            context_graph.graph_sources(store, ids=[key], local=True)


@pytest.mark.parametrize(
    "title",
    [
        "Weekly meeting",
        "Daily standup",
        "Out of office",
        "Working from home",
        "Happy birthday",
        "每周例行会议",
        "2026-10-10",
        "(No subject)",
        "会议通知",
        "工作汇报",
        "June 10, 2026",
        "Mon Dec 21, 2026",
        "A" * 101,
    ],
)
def test_no_date_boilerplate_or_truncated_prefix_links(tmp_path, title):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        note = tmp_path / "mail.eml"
        plan = tmp_path / "calendar.ics"
        mail(note, title)
        calendar(plan, title)
        attach(store, "calendar", plan)
        attach(store, "mail", note)
        assert not stream_graph.snapshot(store)["edges"]


def test_source_type_must_differ_and_long_messages_do_not_duplicate(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        note = tmp_path / "mail.eml"
        plan = tmp_path / "calendar.ics"
        mail(note, "春季展会验收")
        with note.open("ab") as f:
            f.write(b"extra content " * 500)
        attach(store, "mail", note)
        assert not stream_graph.snapshot(store)["edges"]
        calendar(plan, "春季展会验收")
        attach(store, "calendar", plan)
        assert len(stream_graph.snapshot(store)["edges"]) == 1


def _pair(store, root, left, right):
    note, plan = root / "mail.eml", root / "calendar.ics"
    mail(note, left)
    calendar(plan, right)
    attach(store, "mail", note)
    return attach(store, "calendar", plan)


def test_live_implicit_conflict_feedback_and_revision(tmp_path, capsys):
    home = tmp_path / "home"
    topic = "鹊桥项目报销已批准"
    with closing(assistant.workspace(None, home)) as store:
        ident = _pair(store, tmp_path, topic, "鹊桥项目审批不通过")
        [edge] = stream_graph.snapshot(store)["edges"]
        assert edge["kind"] == "semantic"
        assert edge["basis"] == "rule" and edge["relation"] == "conflict"
        assert edge["source_quote"] == topic
        assert edge["target_quote"] == "鹊桥项目审批不通过"
        with stream.transaction(store) as db:
            assert stream_graph.live_related(db, topic)[0]["relation"] == "conflict"
            assert topic not in db.execute("SELECT evidence FROM stream_semantics").fetchone()[0]
        assert context_graph.graph(store, query="", focus="", local=True)["edges"] == [edge]
        stream.configure(store, mobile="on")
        url = "/api/personal/stream_reject_link"
        data = {k: edge[k] for k in ("source", "target", "source_version", "target_version")}
        with pytest.raises(ValueError):
            assistant.mutate(store, url, data, "test")
        with pytest.raises(ValueError):
            assistant.mutate(store, url, {**data, "source_version": 50}, "test", local=True)
        assistant.mutate(store, url, data, "test", local=True)
        stream.sync(store)
        assert not stream_graph.snapshot(store)["edges"]
        assert not stream_graph.candidates(store, discover=True)
        with stream.transaction(store) as db:
            assert not stream_graph.live_related(db, topic)
        for action, expected in (("restore-link", "restored"), ("reject-link", "rejected")):
            assert (
                cli.main(
                    [
                        "--home",
                        str(home),
                        "--envelope",
                        "stream",
                        action,
                        edge["source"],
                        edge["target"],
                    ]
                )
                == 0
            )
            assert json.loads(capsys.readouterr().out)["result"][expected]
            assert bool(stream_graph.snapshot(store)["edges"]) == (action == "restore-link")
        calendar(tmp_path / "calendar.ics", "鹊桥项目审批已通过")
        stream.sync(store)
        [new] = stream_graph.snapshot(store)["edges"]
        assert new["target_version"] > edge["target_version"]
        assert new["relation"] == "supports"
        stream.disconnect(store, ident)
        with stream.transaction(store) as db:
            assert not stream_graph.live_related(db, topic)


@pytest.mark.parametrize(
    "left,right,discover",
    [
        ("Nacre OR-825 sample overdue", "Threshold for OR-825", False),
        ("山谷低温预警", "户外排练改在室内", True),
    ],
)
def test_local_review_validates_evidence_and_withdraws_stale_pairs(tmp_path, left, right, discover):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        _pair(store, tmp_path, left, right)
        assert not stream_graph.snapshot(store)["edges"]
        assert bool(stream_graph.candidates(store)) == (not discover)
        [pair] = stream_graph.candidates(store, discover=discover)
        edge = {k: pair[k]["id"] for k in pair}
        edge.update(
            source_version=pair["source"]["version"],
            target_version=pair["target"]["version"],
            source_quote=left,
            target_quote=right,
            relation="depends",
            confidence=0.91,
        )
        if discover:
            assert stream_graph.apply_model(store, [edge])["ignored"] == 1
        invalid = [
            dict(edge, **change)
            for change in (
                {"target_version": 200},
                {"source": True},
                {"confidence": 0.74},
                {"confidence": float("nan")},
                {"relation": "execute"},
                {"source_quote": "invented premise"},
                {"target_quote": ""},
            )
        ]
        assert stream_graph.apply_model(store, invalid + [edge, edge], discover=discover) == {
            "accepted": 1,
            "ignored": len(invalid) + 1,
        }
        assert not stream_graph.candidates(store, discover=True)
        stream.sync(store)
        [current] = stream_graph.snapshot(store)["edges"]
        assert current["basis"] == "model" and current.get("discovered", False) == discover
        assert current["source_quote"] == left
        assert stream_graph.clear_model(store)["removed"] == 1
        assert not stream_graph.snapshot(store)["edges"]
        assert (
            stream_graph.apply_model(
                store, [dict(edge, source_quote="mail body")], discover=discover
            )["accepted"]
            == 1
        )
        calendar(tmp_path / "calendar.ics", right + " revised")
        stream.sync(store)
        assert not stream_graph.snapshot(store)["edges"]
        assert stream_graph.apply_model(store, [edge], discover=discover)["accepted"] == 0


@pytest.mark.parametrize(
    "left,right,relation",
    [
        ("OR824 配送物流", "OR824 shipment confirmed", "related"),
        ("Orchid contract renewal", "Orchid contract extension moved to Monday", "change"),
        ("Orchid renewal only if funded", "Orchid contract extension", "depends"),
        ("蓝鹊工程 合约续签", "蓝鹊工程 服务续约", "related"),
        ("OR-824 shipment delayed", "OR-825 delivery confirmed", None),
    ],
)
def test_implicit_bilingual_links(tmp_path, left, right, relation):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        _pair(store, tmp_path, left, right)
        edges = stream_graph.snapshot(store)["edges"]
        if relation is None:
            assert not edges and not stream_graph.candidates(store, discover=True)
        else:
            assert [e["relation"] for e in edges] == [relation]
