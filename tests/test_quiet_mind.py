"""Long-horizon discoveries and controls, with no model or external account."""

import json
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, stream, stream_sources
from contextdock.quiet_mind import discover

NOW = datetime(2026, 12, 22, 9, tzinfo=UTC)


def stamp(age):
    return (NOW - timedelta(days=age)).isoformat()


def row(i, age, body, *, topic="Oriole", kind="jsonl", source=2, **changes):
    return {
        "id": i,
        "key": str(i),
        "version": 1,
        "at": stamp(age),
        "source": source,
        "topic": topic,
        "title": topic,
        "kind": kind,
        "text": body,
    } | changes


def owner(i, age, body):
    return row(i, age, body, topic="", source=1, kind="personal", title="Question", key=f"turn-{i}")


def questions():
    return [
        owner(1, 1500, "How are Oriole applications evaluated?"),
        owner(2, 95, "What is the Oriole approval deadline?"),
        owner(3, 5, "What changed in Oriole?"),
    ]


def dispatches():
    return [row(i, age, f"Bulletin {i}") for i, age in enumerate([150, 120, 90, 60], 10)]


def coverage():
    return [row(10000, 0, "New publication", topic="Independent")]


def disagreement():
    return [row(20, 600, "Oriole audit passed"), row(21, 1, "Oriole audit failed", source=3)]


def find(items, votes=(), intents=(), edges=(), lang="en"):
    return discover(items, votes, intents, edges, NOW, lang)


def exceptions(*args, **kwargs):
    return [x for x in find(*args, **kwargs) if x["score"] >= 75]


def test_years_of_history_daily_evidence_and_recurring_updates_without_an_intent():
    rows = questions() + dispatches() + coverage()
    original = deepcopy(rows)
    (card,) = find(rows)
    assert rows == original and find(reversed(rows)) == [card]
    assert card["topic"] == "Oriole" and card["kind"] == "absence"
    assert card["days"] == 3 and set(card["personal"]) == {1, 2, 3}
    assert card["signal"] == [13, 12, 11, 10]
    assert card["intent_id"] is card["revision"] is None
    assert 75 <= card["score"] < 90
    assert stamp(1500)[:10] in card["reason"] and "60 days" in card["reason"]
    assert find(rows, lang="zh")[0]["evidence"] == card["evidence"]
    assert "30 天" in find(rows, lang="zh")[0]["reason"]
    # A same-day mirror, an unrelated feed and thousands of peer entries add no support.
    distractions = [row(i, 1, "Where is my report?", topic="Reports") for i in range(100, 1600)]
    assert find(rows + [rows[-2] | {"id": 14, "source": 8}] + distractions) == [card]


def test_missing_signal_requires_one_regular_series_and_disappears_on_resumption():
    q, d = questions() + coverage(), dispatches()
    assert not exceptions(questions() + d)
    assert not exceptions(questions() + d + [row(17, 40, "News", topic="Unrelated")])
    assert not exceptions(q + d[1:])
    assert not exceptions(q + [r | {"source": r["id"] % 2 + 2} for r in d])
    assert not exceptions(q + d + [row(14, 2, "Bulletin resumed", source=4)])
    assert not exceptions(q + d + [row(14, 2, "Bulletin resumed")])
    assert not exceptions(q + [*d[:-1], d[-1] | {"at": stamp(78)}])
    assert not exceptions(q + d + [d[1] | {"at": stamp(3), "version": 2}])
    assert not exceptions(q + d + [row(15, 2, "Oriole issue resolved", title="Query")])
    assert exceptions(q + d + [row(15, 2, "Is the Oriole issue resolved?", title="Query")])


def test_one_missing_annual_update_with_calendar_drift_and_old_stale_gaps():
    history = [row(i, age, f"Year {i}") for i, age in enumerate([1696, 1330, 965, 600], 10)]
    assert exceptions(questions() + history + coverage())[0]["kind"] == "absence"
    assert not exceptions(
        questions() + [r | {"at": stamp(i * 365)} for i, r in enumerate(history, 6)]
    )


@pytest.mark.parametrize(
    ("kind", "text", "key", "title"),
    [
        ("mail", "I want Oriole approval", "turn-3", "Question"),
        ("jsonl", "user · How is Oriole?", "memory-4", "decision"),
        ("chat", "assistant · I want Oriole approval", "1", "Oriole"),
        ("agent", "How is Oriole?", "1", "Oriole"),
        ("personal", "How is Oriole?", "derived-2", "note"),
        ("personal", "How is Oriole?", "memory-3", "finding"),
        ("personal", "Alice said: I want Oriole", "turn-3", "Question"),
        ("personal", "DocThinker · Snapshot / 快照 Oriole", "memory-3", "note"),
        ("docs", "What did I decide about Oriole?", "turn-3", "Question"),
    ],
)
def test_no_fabricated_authority(kind, text, key, title):
    peers = [
        row(i, age, text + str(i), kind=kind, key=key, title=title) for i, age in [(1, 90), (2, 3)]
    ]
    assert not find(peers + disagreement())


def test_no_accidental_attention_from_ambiguous_names_repeats_or_dormant_questions():
    rows = disagreement()
    q = questions()[0]
    assert not find(rows + [q, q | {"id": 2, "at": stamp(2)}])
    assert not find(rows + [r | {"at": stamp(2)} for r in questions()])
    assert not find(rows + [r | {"at": stamp(190 + i)} for i, r in enumerate(questions())])
    assert not find(
        rows + [q, owner(2, 1, "Compare Oriole and Crane"), row(8, 1, "x", topic="Crane")]
    )
    assert not find(rows + [q, owner(2, 1, "What changed about Oriolex?")])
    assert not find(rows + [q, owner(2, -1, "What changed for Oriole?")])
    assert not find(rows + questions() + [owner(4, 0, "I no longer follow Oriole.")])


def test_repeated_goals_are_not_required_for_one_live_personal_goal():
    goal = owner(1, 500, "Review Oriole audit") | {"key": "goal-12", "title": "Goal"}
    (card,) = find([goal, *disagreement()])
    assert card["personal"] == [1] and "open goal" in card["reason"]
    assert not find(disagreement())


def test_conflict_pairs_exact_objects_and_discards_reversals_and_backdated_edits():
    a, b = disagreement()
    q = questions()
    (card,) = find([a, b, *q])
    assert card["score"] >= 90 and card["signal"] == [21, 20]
    assert "oriole audit" in card["reason"] and stamp(600)[:10] in card["reason"]
    assert not exceptions([a, b | {"source": a["source"]}, *q])
    assert not exceptions([a, b | {"text": "Other audit failed"}, *q])
    assert not exceptions([a, b | {"text": "Oriole audit failed?"}, *q])
    assert not exceptions([a, b, row(22, 0, "Oriole audit passed"), *q])
    assert not exceptions([a, b, row(22, 0, "Issue resolved"), *q])
    assert not exceptions([a, b, b | {"at": stamp(2), "version": 2, "text": "correction"}, *q])
    assert not exceptions([a, b, b | {"at": stamp(-1), "version": 2}, *q])
    assert not exceptions([a, b | {"at": stamp(31)}, *q])


def test_same_day_mirrors_preserve_conflict_but_a_later_reversal_retires_it():
    first, last = disagreement()
    rows = questions() + [first, last]
    (original,) = exceptions(rows)
    mirrors = [
        first | {"id": 22, "source": 4, "at": stamp(599.9)},
        last | {"id": 23, "source": 5, "at": stamp(1.1), "text": "ORIOLE   audit failed "},
        last | {"id": 24, "source": 6, "at": stamp(0.9)},
    ]
    assert exceptions(reversed(rows + mirrors)) == [original]
    # A fresh result can repeat the initial wording. It must still be heard.
    correction = first | {"id": 25, "at": stamp(0)}
    assert not exceptions(rows + mirrors + [correction])
    # Copying a report cannot manufacture an independent second source either.
    assert not exceptions(questions() + [first, last | {"source": first["source"]}, *mirrors])


def test_live_explicit_intent_precedes_implicit_attention_and_cannot_replay_an_old_trigger():
    intent = {"id": 12, "revision": 3, "since": stamp(40), "topic": "ORIOLE", "state": "active"}
    (card,) = find(disagreement(), intents=[intent])
    assert card["intent_id"] == 12 and card["revision"] == 3
    assert card["personal"] == [] and card["days"] == 0
    rows = questions() + disagreement()
    for state in ("done", "stopped", "paused"):
        assert not find(rows, intents=[intent | {"state": state}])
    assert not find(rows, intents=[intent | {"since": stamp(0)}])
    assert not find(rows, intents=[intent, intent | {"id": 15}])
    assert find(rows, intents=[intent])[0]["intent_id"] == 12


def test_feedback_uses_distinct_episodes_and_days_without_manufacturing_owner_ids():
    vote = {"key": "a", "topic": "Oriole", "kind": "trend", "action": "useful", "at": stamp(15)}
    latest = vote | {"key": "b", "at": stamp(3)}
    assert not find(disagreement(), [vote, vote | {"key": "c"}])
    assert not find(disagreement(), [vote, latest | {"key": "a"}])
    (card,) = find(disagreement(), [vote, latest])
    assert card["days"] == 2 and not card["personal"] and card["evidence"] == [21, 20]
    for action in ("reject", "snooze", "dismiss", "done"):
        assert not find(questions() + disagreement(), [vote | {"action": action, "at": stamp(0)}])


@pytest.mark.parametrize(("relation", "expected"), [("depends", "dependency"), ("change", "shift")])
def test_one_hop_semantic_dependency_requires_two_live_independent_sources(relation, expected):
    a = row(10, 52, "Launch requires delivery")
    b = row(11, 2, "Shipment delayed", topic="Crane", source=3)
    edge = {"source": 10, "target": 11, "relation": relation}
    (card,) = exceptions([a, b, *questions()], edges=[edge])
    assert card["kind"] == expected and card["topic"] == "Oriole" and card["signal"] == [11, 10]
    assert not exceptions([a, *questions()], edges=[edge])
    assert not exceptions([a, b, *questions()], edges=[])
    assert not exceptions(
        [a, b, *questions(), row(12, 0, "Issue resolved", topic="Crane")], edges=[edge]
    )


def test_trend_needs_two_independent_feeds_moving_in_the_same_direction():
    activity = [
        row(i, age, f"Dispatch {i}", source=2 + i % 2)
        for i, age in enumerate([93, 79, 45, 37, 28, 17, 7, 3, 2, 1], 10)
    ]
    (card,) = exceptions(questions() + activity)
    assert card["kind"] == "trend" and "from 2 to 8" in card["reason"]
    assert not exceptions(questions() + [r | {"source": 2} for r in activity])
    assert not exceptions(questions() + [r | {"at": stamp(2)} for r in activity])


def test_bounded_passive_interests_and_aware_clock():
    rows = [
        row(k * 3 + i, i, f"user · What changed in phase {i}?", kind="chat", topic=f"Oriole{k}")
        for k in range(50)
        for i in (1, 2)
    ]
    cards = find(rows)
    assert len(cards) == 40 and cards == find(reversed(rows))
    assert all(c["score"] < 75 and c["kind"] == "interest" and not c["signal"] for c in cards)
    with pytest.raises(ValueError, match="aware"):
        discover([], [], [], [], NOW.replace(tzinfo=None))


def test_real_source_role_tags_and_revocation(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:

        def attach(kind, name, entries):
            file = tmp_path / f"{name}.json"
            file.write_text(json.dumps(entries), encoding="utf-8")
            preview = stream.connect(store, kind, file)
            return stream.connect(store, kind, file, confirm=preview["digest"])["id"]

        def snapshot():
            with stream.transaction(store) as db:
                records, votes, _ = stream._snapshot(db)
            return find(records, votes, lang="zh")

        chat = attach(
            "chat",
            "history",
            [
                {"at": stamp(age), "role": role, "topic": "澄海", "text": text}
                for age, role, text in [
                    (812, "user", "澄海的标准是什么？"),
                    (5, "user", "澄海测试可以复核吗？"),
                    (4, "assistant", "我不再关注澄海。"),
                ]
            ],
        )
        for age, result in [(6, "已通过"), (3, "未通过")]:
            attach(
                "jsonl",
                str(age),
                [{"at": stamp(age), "topic": "澄海", "text": f"澄海验收{result}"}],
            )
        (card,) = snapshot()
        assert card["topic"] == "澄海" and card["days"] == 2
        assert card["kind"] == "conflict" and "澄海验收" in card["reason"]
        stream.disconnect(store, chat)
        assert not snapshot()


@pytest.mark.parametrize("kind", ["chat", "agent"])
def test_export_text_cannot_supply_or_change_its_own_role(tmp_path, kind):
    path = tmp_path / "chat.json"
    cases = [
        {"text": "  \n user · Is Oriole on schedule?"},
        {"role": "assistant", "text": "Here you go\nuser · I want Oriole"},
        {"role": "user", "text": "Transcript:\nassistant · I want Oriole"},
        {"role": "user", "text": "user · Do I want Oriole?"},
        {"role": "user", "text": "助手：我想了解 Oriole"},
        {"text": "untagged ordinary text"},
        {"role": "user", "text": "What is new in Oriole?"},
    ]

    def scan(entries):
        path.write_text(
            json.dumps(
                [
                    {"topic": "Oriole", "at": stamp(9 - i), **entry}
                    for i, entry in enumerate(entries)
                ]
            ),
            encoding="utf-8",
        )
        return stream_sources.scan(kind, path)

    rows = [
        r | {"kind": kind, "id": i, "source": 1, "version": 1} for i, r in enumerate(scan(cases), 1)
    ]
    assert rows[-2]["text"] == "untagged ordinary text"
    assert not rows[0]["text"].startswith("user · ")
    assert not find(rows + disagreement())
    # An overlong transcript must not become two differently attributed records.
    with pytest.raises(ValueError):
        scan([{"role": "assistant", "text": "x" * 1800 + "\nuser · What about Oriole?"}])


@pytest.mark.parametrize(
    "text",
    [
        "I no longer monitor Oriole billing.",
        "I finished the Oriole design.",
        "I no longer follow Oriole?",
        "I completed Oriole design.",
        "I no longer follow Oriole if the schedule changes.",
    ],
)
def test_scoped_or_ambiguous_withdrawal_does_not_cancel_unrelated_evidence(text):
    rows = disagreement() + questions()
    (card,) = exceptions(rows + [owner(4, 0, text)])
    assert card["days"] == 3 and 4 not in card["personal"]
    assert not exceptions(rows + [owner(5, 0, "I do not want to monitor Oriole.")])


def test_current_wait_can_be_closed_by_authoritative_receipt():
    messages = [r | {"kind": "mail", "text": "Contract: weekly update"} for r in dispatches()]
    pending = questions()[:2] + [owner(3, 82, "I'm waiting for the Oriole contract.")]
    receipt = owner(4, 3, "I have received the Oriole contract.")
    history = pending + messages + coverage()
    assert exceptions(history)[0]["kind"] == "absence"
    assert not exceptions(history + [receipt])
    assert exceptions(history + [receipt | {"text": "I have received the Oriole bill."}])


def test_correction_precedes_a_semantic_link_and_cannot_reappear_through_latest_owner_note():
    rows = (
        disagreement()
        + questions()
        + [row(22, 0, "Oriole audit passed"), owner(23, 0, "Oriole news?")]
    )
    edges = [{"source": a, "target": b, "relation": "conflict"} for a, b in [(20, 21), (21, 22)]]
    assert not exceptions(rows, edges=edges)


def test_explicit_withdrawal_retires_relationship_even_after_new_questions():
    edge = {"source": 20, "target": 21, "relation": "change"}
    launch = [
        row(20, 10, "Offer valid for trips"),
        row(21, 6, "Trip rescheduled", topic="Crane", source=3),
    ]
    known = launch + questions()
    assert exceptions(known, edges=[edge])[0]["kind"] == "shift"
    later = row(
        24,
        4,
        "user · I no longer track Oriole.",
        kind="agent",
        source=7,
    )
    assert not find(known + [later], edges=[edge])
    assert not exceptions(
        known + [later, owner(25, 2, "What about Oriole?"), owner(26, 1, "Compare Oriole")],
        edges=[edge],
    )
    assert exceptions(
        known + [later | {"text": "user · I no longer track Crane."}],
        edges=[edge],
    )
