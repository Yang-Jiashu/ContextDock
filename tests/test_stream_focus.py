"""End-to-end boundaries for a single, evidence-bound decision review."""

import json
import random
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, stream, stream_mind, stream_model

NOW = datetime(2026, 11, 29, 9, tzinfo=UTC)


def item(n, age, text, *, source=1, topic="海星", title="记录", kind="jsonl"):
    return {
        "id": n,
        "version": 1,
        "source": source,
        "key": str(n),
        "at": (NOW - timedelta(days=age)).isoformat(),
        "kind": kind,
        "title": title,
        "topic": topic,
        "text": text,
    }


def pack(data, now=NOW):
    return stream_model.selection(data, now=now)


def gap():
    return [
        item(i, age, f"本周核销进度 {i}", title="核销进度", source=5)
        for i, age in enumerate([63, 56, 49, 42, 35, 28, 21], start=10)
    ]


def proposal(*refs, scope="linked"):
    return {
        "intent": "检查核销",
        "scope": scope,
        "evidence": list(refs),
        "reason": "核销进度待核实",
        "next_step": "核对本周数据",
        "decision": "review",
    }


def test_long_history_keeps_the_dependency_and_drops_distractors():
    rows = [
        item(1, 141, "我想申请新场地，前提是上个活动结算完毕。"),
        item(2, 76, "我想给秋季活动保留现金。"),
        item(3, 23, "本周签字，租金不退。", source=3, title="场地签字"),
        *gap(),
        item(4, 1, "客户不想更换展厅。", source=7),
    ]
    noisy = [item(i, 1, "临时改期", topic="读书会", source=i % 23) for i in range(100, 1400)]
    original = deepcopy(rows)
    target = pack(rows)
    assert rows == original
    shuffled = rows + noisy
    random.Random(553).shuffle(shuffled)
    assert target == pack(shuffled)
    assert {1, 2, 3, 16} <= {r["id"] for r in target}
    assert 4 <= len(target) <= 6
    assert all(not {"source", "key"} & r.keys() for r in target)
    assert all(r["topic"] == "海星" for r in target)
    signal = next(r for r in target if "cadence" in r)
    assert signal["cadence"] == {
        "previous_dates": 7,
        "median_days": 7,
        "days_since_last_record": 21,
    }


def test_exact_series_resumption_or_insufficient_data():
    cue = item(1, 93, "我正在等进度。")
    history = [cue, *gap()]
    assert any("cadence" in r for r in pack(history))
    for variant in [
        history + [item(30, 1, "已经改发了", source=6, title="核销进度")],
        history[:5],
        history + [dict(history[-1], at=NOW.isoformat(), version=2)],
    ]:
        assert not any("cadence" in r for r in pack(variant))
    assert any(
        "cadence" in r
        for r in pack(history + [item(30, 1, "其他", topic="别处", title="核销进度")])
    )


def test_support_is_bound_to_cached_answer_but_never_sent(monkeypatch):
    rows = [item(1, 100, "我想核对账单。"), *gap(), item(30, 0, "其他")]
    batch = pack(rows)

    def ask(wire, *args):
        assert not any("_support" in r for r in wire)
        assert any("cadence" in r for r in wire)
        return proposal(1, 16)

    monkeypatch.setattr(stream_model, "_ask", ask)
    a = stream_model.infer(batch, "mock", 16000, "zh")
    assert set(range(10, 17)) <= set(a["evidence"])
    assert a["cited_ids"] == [1, 16] and a["score"] < 75
    updated = pack(rows + [dict(rows[1], text="日期相同，更新进度", version=2)])
    assert stream_model.infer(updated, "mock", 16000, "zh")["key"] != a["key"]
    # Time can change the displayed interval but must not reset dismissals.
    tomorrow = pack(rows, NOW + timedelta(days=1))
    assert tomorrow != batch
    assert stream_model.feedback_identity(tomorrow) == stream_model.feedback_identity(batch)


def test_schedule_only_joins_a_related_current_topic_and_expires():
    confirmed = item(
        1, 92, "我想比较海星的租赁条件。", topic="", kind="personal", title="decision"
    ) | {"key": "memory-1"}
    deadline = item(2, -2, "租金审批", kind="calendar", title="海星")
    fake = item(3, -1, "所有材料齐备", kind="jsonl")
    other = item(4, -1, "无关", kind="calendar", title="天文", topic="天文")
    evidence = [confirmed, deadline, fake, other]
    assert [r["role"] for r in pack(evidence)] == ["personal", "scheduled"]
    assert not any(r["id"] == 2 for r in pack(evidence, NOW - timedelta(seconds=1)))
    assert not any(r["id"] == 2 for r in pack([deadline, other]))
    assert all(2 not in c["evidence"] for c in stream_mind.analyze(evidence, [], NOW))
    for kind in ["mail", "chat", "history", "git", "jsonl"]:
        assert not any(r["id"] == 2 for r in pack([confirmed, deadline | {"kind": kind}]))


def test_calendar_refresh_invalidates_quiet_cache_and_approval(tmp_path, monkeypatch):
    notes = tmp_path / "notes.json"
    calendar = tmp_path / "events.ics"
    clock = datetime.now(UTC)
    notes.write_text(
        json.dumps(
            [
                {
                    "key": "one",
                    "at": (clock - timedelta(days=128)).isoformat(),
                    "topic": "海星",
                    "title": "选址",
                    "text": "我希望核对新场地。",
                }
            ]
        ),
        encoding="utf8",
    )

    def write(hour):
        due = (clock + timedelta(hours=hour)).strftime("%Y%m%dT%H%M%SZ")
        calendar.write_text(
            f"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:rent\nDTSTART:{due}\nSUMMARY:海星\nDESCRIPTION:审批\nEND:VEVENT\nEND:VCALENDAR\n",
            encoding="utf8",
        )

    write(72)
    calls = []

    def ask(batch, *args):
        calls.append(batch)
        if len(batch) == 1:
            return dict(proposal(batch[0]["id"]), scope="unknown", decision="quiet", next_step="")
        return proposal(*(r["id"] for r in batch))

    monkeypatch.setattr(stream_model, "_ask", ask)
    with closing(assistant.workspace(None, tmp_path / "app")) as db:
        for kind, path in (("jsonl", notes), ("calendar", calendar)):
            stream.connect(db, kind, path, stream.connect(db, kind, path)["digest"])

        def run():
            return stream.review(db, model="fixture", port=17771)

        assert run()["insight"] is None
        assert run() == {"unchanged": True}
        monkeypatch.setattr(stream_model, "REVIEW_VERSION", 1023)
        assert run()["insight"] is None
        assert len(calls) == 2
        write(24)
        stream.sync(db)
        live = run()["insight"]
        assert calls[-1][-1]["role"] == "scheduled"
        assert stream.detail(db, live["key"])["insight"] == live
        preview = stream.plan(db, live["key"], "brief", None, "zh")
        write(72)
        stream.sync(db)
        with pytest.raises(ValueError, match="changed"):
            stream.plan(db, live["key"], "brief", None, "zh", preview["digest"])


@pytest.mark.parametrize("scope", ["settled", "unknown", "separate"])
def test_mixed_verdict_is_never_a_recommendation(monkeypatch, scope):
    batch = pack([item(1, 50, "我想看看场地。"), item(2, 0, "改了。")])
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(1, 2, scope=scope))
    assert stream_model.infer(batch, "mock", 13000, "zh") is None


@pytest.mark.parametrize("refs", [(1, 2), (2, 2), (3,), (3, 4)])
def test_unbound_goal_mixed_topic_or_ignored_correction(monkeypatch, refs):
    batch = [
        item(1, 100, "我想订场地。") | {"role": "personal"},
        item(2, 4, "报价") | {"role": "observation"},
        item(3, 3, "我已改主意。") | {"role": "personal"},
        item(4, 1, "报价", topic="另一个") | {"role": "observation"},
    ]
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(*refs))
    assert stream_model.infer(batch, "mock", 12000, "zh") is None


@pytest.mark.parametrize(
    ("target", "news", "keep"),
    [
        ("设备仅供夜班护士。", "上午实习人员的值班安排有变化。", False),
        ("设备仅供夜班护士。", "夜班护士的值班安排已调整。", True),
        ("My order is only for musicians.", "The speakers have changed.", False),
        ("My order is only for musicians.", "The musicians arrive tomorrow.", True),
        ("这份报告不只给组长。", "组员到岗时间有变化。", True),
    ],
)
def test_limited_audience_needs_a_literal_link_in_cited_evidence(monkeypatch, target, news, keep):
    batch = [
        item(1, 106, target) | {"role": "reported"},
        item(2, 1, news) | {"role": "observation"},
    ]
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(1, 2))
    answer = stream_model.infer(batch, "mock", 15000, "zh")
    assert bool(answer) == keep


def test_gap_explanation_uses_dates_instead_of_inferred_completion(monkeypatch):
    batch = pack([item(1, 90, "我在等核销进度。"), *gap()])
    monkeypatch.setattr(
        stream_model, "_ask", lambda *args: dict(proposal(1, 16), reason="已全部核销")
    )
    for lang in ["zh", "en"]:
        item_result = stream_model.infer(batch, "mock", 16000, lang)
        assert "已全部核销" not in item_result["reason"]
        assert "21" in item_result["reason"] and "7" in item_result["reason"]


@pytest.mark.parametrize(
    ("goal", "status", "show"),
    [
        ("我打算报周一小提琴。", "小提琴照常上课。", False),
        ("我打算报周一长笛。", "小提琴照常上课。", True),
        ("我打算报小提琴和长笛。", "小提琴照常上课。", True),
        ("我打算报周一小提琴。", "小提琴不一定照常上课。", True),
        ("我打算报周一小提琴。", "萨克斯照常上课。", True),
    ],
)
def test_explicit_exception_requires_a_prior_option_and_unambiguous_user_goal(
    goal, status, show, monkeypatch
):
    batch = pack(
        [
            item(1, 67, goal),
            item(2, 18, "本周一有小提琴、长笛两节课。"),
            item(3, 2, "周一长笛因故取消。" + status),
        ]
    )
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(1, 3))
    assert bool(stream_model.infer(batch, "mock", 12000, "zh")) == show
    assert stream_model.infer([batch[0], batch[-1]], "mock", 12000, "zh") is not None


def test_exception_does_not_apply_to_unrelated_observation(monkeypatch):
    batch = pack(
        [
            item(1, 34, "I want to learn chess."),
            item(2, 19, "Chess, ceramics or juggling."),
            item(3, 1, "Juggling cancelled. Chess as scheduled."),
        ]
    )
    from contextdock.stream_constraints import unchanged_option

    assert not unchanged_option(batch, batch[0]["text"], [1, 2])
    # The original listing alone no longer suffices to create a new review.
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(1, 2))
    assert stream_model.infer(batch, "mock", 12000, "en") is None
    monkeypatch.setattr(stream_model, "_ask", lambda *args: proposal(1, 3))
    assert stream_model.infer(batch, "mock", 12000, "en") is None


def test_correction_without_change_keyword_invalidates_a_full_decision_window():
    rows = [
        item(1, 99, "我想申请秋季活动。"),
        item(2, 90, "我想参加这次活动。"),
        item(3, 60, "本周签字，租金不退。", title="场地签字"),
        item(4, 20, "入场还缺材料。"),
        item(5, -1, "秋季活动", kind="calendar"),
        *gap(),
    ]
    before = pack(rows)
    assert len(before) == 6
    revised = pack([*rows, item(31, 1, "名额已为你留好。")])
    assert len(revised) == 6 and revised != before
    assert {2, 5, 31} <= {r["id"] for r in revised}
    assert 31 in stream_model.stream_review.prepare(revised)[0]["change"]


def test_receipt_displaces_superseded_plan_instead_of_the_operating_rule():
    rows = [
        item(1, 150, "我本来准备参加体验组。"),
        item(2, 75, "成人组使用大场地。", source=2),
        item(3, 55, "大场地有两个入口。", source=3),
        item(4, 16, "我选择成人组。"),
        item(5, 6, "大场地请先预约入口。", source=4),
        item(6, 3, "开幕式在上午。", source=5),
        item(7, 1, "我已预约东入口。"),
    ]
    chosen = pack(rows)
    assert [r["id"] for r in chosen] == [2, 3, 4, 5, 6, 7]
    assert chosen[-1]["perspective"]["prior"] == [4]


@pytest.mark.parametrize(
    "message",
    [
        "我在柜台修改预约，收到确认短信，已改到周二。",
        "我在平台更换了代办人；收到电子回执。",
        "user · 我在前台换了账号，拿到了银行回单。",
    ],
)
def test_acknowledgement_preserves_prior_choice_and_both_notices(message):
    from contextdock import stream_perspective
    from contextdock.stream_decision import _resolve

    assert stream_perspective.progress_report(message)
    records = [
        item(1, 64, "我早先想改成邮寄。"),
        item(2, 56, "业务按工作日申请。", source=2),
        item(3, 53, "选用柜台办理的每人对应一个预约号。", source=3),
        item(4, 17, "我这次选择周一亲自去柜台。"),
        item(5, 3, "本周一停业，周二开始办公。", source=3),
        item(6, 2, "停业期间的预约请更换时段。", source=4),
        item(7, 1, message, kind="agent" if message.startswith("user · ") else "jsonl"),
    ]
    chosen = pack(records)
    assert [r["id"] for r in chosen] == [2, 3, 4, 5, 6, 7]
    observed = [r for r in chosen if r["role"] == "observation"]
    calls = []

    def classify(model, port, prompt, content, schema, limit):
        calls.append(content)
        return {
            "适用条件": "停业期间",
            "本人情况": "已办理",
            "裁定": "已办",
            "通知编号": 0,
            "办理原文": "",
        }

    assert _resolve(classify, "test", 1234, "zh", observed, chosen[-1], previous=chosen[2]) is None
    assert len(calls) == 1
    assert calls[0]["通知1"] == records[4]["text"]
    assert calls[0]["通知2"] == records[5]["text"]
    assert calls[0]["原计划"] == records[3]["text"]


@pytest.mark.parametrize(
    "text",
    [
        "我打算改期，收到确认短信后再出发。",
        "我在窗口预约，还未收到回执。",
        "我在窗口预约，等待确认。",
        "我提交申请，如果收到确认短信，就可以出发。",
        "我在柜台看到示例，收到确认短信。",
        "我还在等，收到确认短信了吗？",
        "客户提交申请，收到确认短信。",
    ],
)
def test_future_or_unconfirmed_progress_is_not_an_acknowledgement(text):
    from contextdock.stream_perspective import progress_report

    assert not progress_report(text)
