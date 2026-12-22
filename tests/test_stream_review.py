"""The resolver cannot delegate judgment to the user or trust the first model answer."""

import json

import httpx
import pytest

from contextdock import stream_model, stream_review


def row(i, text, role="observation", topic="海星"):
    return {
        "id": i,
        "topic": topic,
        "role": role,
        "title": "安排",
        "text": text,
        "at": f"2026-10-{i:02}T08:30:00Z",
    }


def sample():
    return [
        row(1, "我原想订周三的票。", "personal"),
        row(2, "我改成周四的票。", "personal"),
        row(3, "周三的票需现场领取。"),
        row(4, "周四的票要预订。"),
        row(5, "周日的票免费。", topic="星河"),
    ]


def analysis(**extra):
    return {
        "choice": "分析阶段的假设不进入回答",
        "affected": "周四",
        "exception": "",
        "scope": "linked",
        "evidence": [2, 4],
    } | extra


def answer(**extra):
    return {
        "intent": "周四订票",
        "reason": "已改到周四，需预订。",
        "next_step": "先列好预订信息。",
        "scope": "linked",
        "decision": "review",
        "evidence": [2, 4],
    } | extra


def test_two_fresh_requests_only_share_validated_records(monkeypatch):
    sent = []
    client = httpx.Client

    def handle(request):
        assert str(request.url) == "http://127.0.0.1:13579/v1/chat/completions"
        body = json.loads(request.content)
        sent.append(body)
        result = analysis() if len(sent) == 1 else answer()
        data = {
            "model": "fixture",
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}],
        }
        return httpx.Response(200, stream=httpx.ByteStream(json.dumps(data).encode()))

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    rows = sample()
    rows[3]["_support"] = [(21, 1)]
    card = stream_model.infer(rows, "fixture", 13579, "zh")
    assert card["evidence"] == [1, 2, 3, 4, 5, 21]
    assert card["cited_ids"] == [2, 4]
    assert len(sent) == 2
    for body in sent:
        assert body["model"] == "fixture"
        assert not ({"tools", "tool_choice"} & body.keys())
        prompt, payload = body["messages"]
        assert prompt["role"] == "system" and payload["role"] == "user"
        assert "订周三" not in prompt["content"] and "海星" not in prompt["content"]
        assert "星河" not in payload["content"] and "_support" not in payload["content"]
    assert "分析阶段的假设" not in json.dumps([sent, card], ensure_ascii=False)
    first, second = [json.loads(body["messages"][1]["content"]) for body in sent]
    assert first["groups"]["purpose"] == [2] and first["groups"]["change"] == [4]
    assert [r["id"] for r in first["records"]] == [1, 2, 3, 4]
    assert [r["id"] for r in second] == [2, 4]
    schemas = [r["response_format"]["json_schema"]["schema"] for r in sent]
    assert "next_step" not in schemas[0]["properties"]
    assert "choice" not in schemas[1]["properties"]
    assert schemas[1]["properties"]["evidence"]["items"]["enum"] == [2, 4]


@pytest.mark.parametrize("indexes", [[1, 2], [3, 4], [2, 5]])
def test_no_observation_or_no_same_topic_goal_needs_no_model(indexes, monkeypatch):
    monkeypatch.setattr(stream_model, "_request", lambda *a, **k: pytest.fail("unexpected call"))
    assert stream_model.infer([sample()[i - 1] for i in indexes], "fixture", 13579, "zh") is None


@pytest.mark.parametrize(
    "output",
    [
        analysis(scope="unknown"),
        analysis(scope="settled"),
        analysis(scope="separate"),
        analysis(evidence=[1, 4]),
        analysis(evidence=[2, 3]),
        analysis(evidence=[2]),
    ],
)
def test_unsupported_scope_never_requests_an_action(output, monkeypatch):
    def request(*args, plan=None):
        assert plan is not None, "writer should not run"
        return output

    monkeypatch.setattr(stream_model, "_request", request)
    assert stream_model.infer(sample(), "fixture", 13579, "zh") is None


@pytest.mark.parametrize(
    "first, second",
    [
        (analysis(evidence=[2, 5]), None),
        (analysis(evidence=[True, 4]), None),
        (analysis(next_step="approve"), None),
        (analysis(choice=42), None),
        (analysis(), answer(evidence=[1, 2, 4])),
        (analysis(), answer(evidence=[2, False])),
        (analysis(), answer(decision="execute")),
    ],
)
def test_each_answer_restricted_to_its_own_contract(monkeypatch, first, second):
    values = iter([first, second])
    monkeypatch.setattr(stream_model, "_request", lambda *a, **k: next(values))
    with pytest.raises(ValueError, match="model|evidence"):
        stream_model.infer(sample(), "fixture", 13579, "zh")


def test_recheck_receives_counterevidence_and_can_still_abstain(monkeypatch):
    rows = sample() + [
        row(6, "已经收到回信。", "receipt"),
        row(7, "下周看展", "scheduled"),
    ]

    def request(batch, *args, plan=None):
        if plan:
            return analysis()
        assert [r["id"] for r in batch] == [2, 4, 6, 7]
        return answer(scope="settled", decision="quiet", next_step="")

    monkeypatch.setattr(stream_model, "_request", request)
    assert stream_model.infer(rows, "fixture", 13579, "en") is None


def test_baseline_cannot_supply_the_affected_audience():
    batch = [
        row(1, "这份安排仅供夜班护士。", "personal"),
        row(2, "夜班护士在 A 楼签到。"),
        row(3, "实习医生改在 B 楼签到。"),
    ]
    plan, rows = stream_review.prepare(batch)
    assert not stream_review.supported(rows, plan, {1, 2, 3})


def test_old_choice_citation_does_not_override_latest_exception():
    batch = [
        row(1, "我想报长笛。", "personal"),
        row(2, "长笛和小提琴都开课。"),
        row(3, "我改报小提琴。", "personal"),
        row(4, "长笛取消。小提琴照常上课。"),
    ]
    plan, rows = stream_review.prepare(batch)
    assert not stream_review.supported(rows, plan, {1, 3, 4})


def test_verdict_cannot_override_no_action_advice(monkeypatch):
    values = iter([analysis(), answer(reason="订单已通过。无需复核。", next_step="无需操作。")])
    monkeypatch.setattr(stream_model, "_request", lambda *a, **k: next(values))
    assert stream_model.infer(sample(), "fixture", 13579, "zh") is None


def test_when_action_matches_one_deadline_quote_the_original_condition(monkeypatch):
    notice = "超过十人须在周一中午前预约第二间教室，否则将限流。"
    records = [row(2, "我有十一位学生。", "personal"), row(4, notice)]
    values = iter(
        [analysis(), answer(reason="现在已限流。", next_step="请在周一中午前预约第二间教室。")]
    )
    monkeypatch.setattr(stream_model, "_request", lambda *a, **k: next(values))
    card = stream_model.infer(records, "fixture", 13579, "zh")
    assert notice in card["suggestion"] and "十一位学生" in card["reason"]
    assert "现在已限流" not in str(card)


@pytest.mark.parametrize("writer_refs,visible", [([2, 4], True), ([4], False)])
def test_independent_writer_must_cite_the_actual_goal(monkeypatch, writer_refs, visible):
    def request(batch, *args, plan=None):
        if plan:
            return analysis(evidence=[3, 4])
        assert [r["id"] for r in batch] == [2, 3, 4]
        return answer(evidence=writer_refs)

    monkeypatch.setattr(stream_model, "_request", request)
    assert bool(stream_model.infer(sample(), "fixture", 13579, "zh")) == visible


@pytest.mark.parametrize(
    "offer,mandatory,lang",
    [
        ("如需纪念册，请在周二前登记。", "所有人须在周二前签到。", "zh"),
        ("Optional tour for anyone interested.", "Everyone must pick up a pass.", "en"),
    ],
)
def test_voluntary_activities_require_checking_user_dependency(offer, mandatory, lang):
    default = stream_review.analyst_prompt(lang)
    assert stream_review.analyst_prompt(lang, [row(1, offer, "personal")]) == default
    assert stream_review.analyst_prompt(lang, [row(1, offer, "scheduled")]) == default
    voluntary = stream_review.analyst_prompt(lang, [row(2, offer)])
    assert voluntary != default and offer not in voluntary
    assert stream_review.analyst_prompt(lang, [row(2, offer), row(3, mandatory)]) == default


@pytest.mark.parametrize(
    "affected",
    [
        "流程变更，但本人自备材料不受影响",
        "仅影响首次申请者，用户不受影响。",
        "The user is unaffected.",
    ],
)
def test_explicit_exemption_overrides_contradictory_scope(affected, monkeypatch):
    def request(batch, *args, plan=None):
        assert plan is not None, "No advice for an explicitly exempt user"
        return analysis(affected=affected)

    monkeypatch.setattr(stream_model, "_request", request)
    assert stream_model.infer(sample(), "fixture", 13579, "zh") is None


@pytest.mark.parametrize(
    "backup", ["我留了自行车位作为备选。", "I added the parking pass just in case."]
)
def test_secondary_goal_is_reconsidered_after_correction(backup):
    earlier = row(1, backup, "personal")
    change = row(2, "登记时间提前到周五。")
    assert stream_review.optional_offer([earlier, change])
    updated = row(3, "现在我只能骑车来。", "personal")
    assert not stream_review.optional_offer([earlier, change, updated])
    assert not stream_review.optional_offer([earlier, row(2, "所有人必须登记。")])
