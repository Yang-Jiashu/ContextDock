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
