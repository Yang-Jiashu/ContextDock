"""Synthetic source identities, conversation boundaries and graph revocation."""

from contextlib import closing
from datetime import datetime, timedelta

import pytest

from contextdock import assistant, collector, google_source, matter_graph, stream, stream_graph

NOW = datetime.fromisoformat("2026-03-19T14:00:00Z")


def mail(n, title, *, account="a", thread="thread", feed=1, text="Please review."):
    stamp = NOW - timedelta(minutes=10 - n)
    message = {
        "id": f"m{n}",
        "internalDate": str(int(stamp.timestamp() * 1000)),
        "threadId": thread,
        "labelIds": ["SENT" if feed == 2 else "INBOX"],
        "snippet": text,
        "payload": {"headers": [{"name": "Subject", "value": title}]},
    }
    return {
        **google_source.mail_record(message, account=account, context=True),
        "id": n,
        "kind": "mail",
        "source": feed,
        "dt": stamp,
    }


def groups(*rows, rejected=()):
    return {tuple(r["id"] for r in group) for _, group in matter_graph.threads(rows, NOW, rejected)}


def links(*rows):
    return [(a["id"], b["id"], info["relation"]) for a, b, info in matter_graph.links(rows)]


def test_only_same_account_and_thread_can_carry_a_reply_across_feeds():
    a = mail(1, "Request OR-825")
    reply = mail(2, "Re: Revised plans", feed=2)
    other_thread = mail(3, a["title"], thread="separate")
    other_account = mail(4, a["title"], account="b")
    missing = mail(5, a["title"], thread=None)
    future = mail(11, a["title"])
    assert matter_graph.identity(a) == matter_graph.identity(reply)
    assert groups(reply, a, other_thread, other_account, missing, future) == {
        (1, 2),
        (3,),
        (4,),
        (5,),
    }
    assert links(a, reply, other_thread, other_account, missing) == [(1, 2, "thread")]
    assert groups(a, reply, rejected={(1, 2)}) == {(1,), (2,)}
    # An unscoped thread from an older exporter is confined to its own feed.
    for row in (a, reply):
        del row["meta"]["account"]
    assert groups(a, reply) == {(1,), (2,)}


def test_namespaced_reference_is_not_a_reply_or_a_global_code_match():
    a = mail(1, "[Service] Ticket OR-825", thread="first")
    b = mail(2, "[Service] Update OR-825", thread="second")
    other = mail(3, "[Service] Update OR-825", account="b", thread="third")
    unrelated = mail(4, "[Elsewhere] Update OR-825", thread="fourth")
    assert links(a, b, other, unrelated) == [(1, 2, "reference")]
    assert groups(a, b, other, unrelated) == {(1,), (2,), (3,), (4,)}
    assert not links(
        mail(5, "Nacre OR-825 sample overdue"), mail(6, "Threshold for OR-825", thread="other")
    )


@pytest.mark.parametrize(
    "a,b", [("Order #123", "Order #456"), ("订单编号：123", "订单编号：456"), ("OR-123", "OR-456")]
)
def test_same_day_distinct_items_do_not_share_an_ambiguous_acknowledgement(a, b):
    assert groups(
        mail(1, a),
        mail(2, b),
        mail(3, "Re: " + a, feed=2),
        mail(4, "Thanks", text="I received it."),
        mail(5, "Both items", text=f"{a} and {b}"),
        mail(6, "Revised", text=f"{b} has changed."),
    ) == {(1, 3), (2, 6), (4,), (5,)}
    assert not matter_graph.references("Project 2026")


def test_common_project_number_cannot_hide_separate_orders_in_the_body():
    assert groups(
        mail(1, "Project #123", text="Order #456 is ready."),
        mail(2, "Project #123", text="Order #789 is still pending."),
        mail(3, "Project #123", text="I received Order #456."),
    ) == {(1, 3), (2,)}


@pytest.mark.parametrize("kind", ["agent", "chat"])
def test_only_labeled_user_turns_in_one_feed_share_a_conversation(kind):
    def turn(n, topic="Pier access", *, feed=1, text="user · Please confirm."):
        return {
            "id": n,
            "kind": kind,
            "source": feed,
            "key": str(n),
            "text": text,
            "topic": topic,
            "title": topic,
            "dt": NOW,
        }

    first, second = turn(1), turn(2, "Pier access", text="user · I sent the report.")
    assert links(first, second) == [(1, 2, "conversation")]
    assert groups(first, second, turn(3, feed=2), turn(4, text="assistant · I sent it.")) == {
        (1, 2),
        (3,),
        (4,),
    }
    for ambiguous in ("", "user · Please confirm.", "Weekly meeting", "x" * 100):
        assert groups(turn(1, ambiguous), turn(2, ambiguous)) == {(1,), (2,)}


def test_run_links_require_an_exact_repository_and_run():
    url = "https://github.com/acme/demo/actions/runs/42"
    a = mail(1, "Build", text=url)
    b = dict(mail(2, "Workflow"), kind="github", meta={}, text=url + "/attempts/2")
    assert links(a, b) == [(1, 2, "execution")]
    for bad in (
        "https://example.test/?next=" + url,
        url + "extra",
        url + "/wrong",
        url.replace("demo", "other"),
        url + " " + url + "0",
    ):
        assert not links(a, dict(b, text=bad))


def test_live_thread_only_graph_reject_restore_and_disconnect(tmp_path, monkeypatch):
    account = "operator@example.test"
    monkeypatch.setattr(google_source, "identify", lambda *_: account)

    def attach(store, label, n, title):
        path = tmp_path / (label + ".jsonl")
        row = mail(n, title, feed=n, account=account)
        for key in ("kind", "source", "id", "dt"):
            del row[key]
        monkeypatch.setattr(google_source, "fetch", lambda *_: [row])
        assert (
            collector.main(
                ["gmail", "--client", "unused", "--label", label, "--out", str(path), "--context"]
            )
            == 0
        )
        preview = stream.connect(store, "mail", path)
        return stream.connect(store, "mail", path, preview["digest"])["id"]

    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        attach(store, "INBOX", 1, "Ticket #123 repair")
        source = attach(store, "SENT", 2, "Updated design")
        (edge,) = stream_graph.snapshot(store)["edges"]
        assert edge["basis"] == "identity" and edge["relation"] == "thread"
        assert account not in str(edge) and "Please review." not in str(edge)
        stream_graph.reject(store, edge["source"], edge["target"])
        assert not stream_graph.snapshot(store)["edges"]
        stream_graph.restore(store, edge["source"], edge["target"])
        assert len(stream_graph.snapshot(store)["edges"]) == 1
        stream.disconnect(store, source)
        assert stream_graph.snapshot(store) == {"nodes": [], "edges": []}
