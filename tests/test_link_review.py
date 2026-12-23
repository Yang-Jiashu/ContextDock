"""Model boundaries, versioned feedback, and one private decision at a time."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from contextdock import assistant, cli, link_review, secretary, stream, stream_graph

MODEL = {"model": "local-model", "port": 18876, "discover": True}
TOPIC = "出行前核对证件"


@pytest.fixture
def app(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "home")) as store:
        yield store


def record(key, title, body, age=0):
    return {
        "key": key,
        "title": title,
        "text": body,
        "at": (datetime.now(UTC) - timedelta(hours=age)).isoformat(),
    }


def attach(app, root, kind, *rows):
    path = root / (kind + ".json")
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    preview = stream.connect(app, kind, path)
    return stream.connect(app, kind, path, preview["digest"])["id"]


def evidence(app, tmp_path, extra=False):
    a = attach(
        app, tmp_path, "agent", record("a", "MR-83 " + TOPIC, "外地访客需要审查身份文件", 10)
    )
    rows = [record("b", "前台消息", "来访者携带的护照上周过期")]
    if extra:
        rows.append(record("c", "通知", "前台换了咖啡机", 1))
    b = attach(app, tmp_path, "chat", *rows)
    assert not stream_graph.snapshot(app)["edges"]
    return a, b


def track(app, policy="brief"):
    now = datetime.now(UTC) - timedelta(hours=1)
    return secretary.track(
        app,
        title=TOPIC,
        why="确认能入场",
        next="复查有效期",
        zone="UTC",
        every="month",
        at=now.strftime("%Y-%m-%dT%H:%M"),
        now=now - timedelta(hours=1),
        policy=policy,
    )["intent"]


@pytest.mark.parametrize(
    "reply", [None, [], {}, {"relation": "send"}, {"relation": "depends", "id": 9}]
)
def test_bad_second_verdict_never_commits_a_partial_batch(app, tmp_path, monkeypatch, reply):
    evidence(app, tmp_path, True)
    results = iter([{"relation": "depends"}, reply])
    monkeypatch.setattr(link_review.stream_model, "_complete", lambda *a: next(results))
    with pytest.raises(ValueError, match="Malformed"):
        link_review.review(app, **MODEL)
    assert len(stream_graph.candidates(app, discover=True)) == 2
    assert not link_review._cached(app)


def test_separate_inputs_abstention_cache_and_revision(app, tmp_path, monkeypatch):
    _, b = evidence(app, tmp_path, True)
    calls = []

    def complete(model, port, prompt, content, schema, limit):
        assert model == MODEL["model"] and port == MODEL["port"]
        assert set(content) == {"原事项", "新消息"}
        assert "id" not in json.dumps(content)
        assert schema["required"] == ["relation"] and limit <= 40
        calls.append(content["新消息"][1])
        return {"relation": "none"}

    monkeypatch.setattr(link_review.stream_model, "_complete", complete)
    assert link_review.review(app, **MODEL, limit=1)["abstained"] == 1
    assert link_review.review(app, **MODEL, limit=1)["abstained"] == 1
    assert len(set(calls)) == 2
    assert link_review.review(app, **MODEL)["reviewed"] == 0
    assert link_review.review(app, **MODEL, force=True)["reviewed"] == 2
    file = tmp_path / "chat.json"
    file.write_text(file.read_text(encoding="utf8").replace("咖啡机", "饮水机"), encoding="utf8")
    stream.sync(app)
    assert link_review.review(app, **MODEL)["reviewed"] == 1
    assert calls[-1] == "前台换了饮水机"
    stream.disconnect(app, b)
    assert not link_review._cached(app)


def test_slow_model_rechecks_files_before_publishing(app, tmp_path, monkeypatch):
    evidence(app, tmp_path)

    def replace(*_):
        (tmp_path / "chat.json").write_text(
            json.dumps([record("b", "前台消息", "明天去跑步")]), encoding="utf8"
        )
        return {"relation": "depends"}

    monkeypatch.setattr(link_review.stream_model, "_complete", replace)
    assert link_review.review(app, **MODEL)["ignored"] == 1
    assert not stream_graph.snapshot(app)["edges"]


def test_decision_is_live_desktop_only_and_revocable(app, tmp_path, monkeypatch, capsys):
    track(app)
    _, b = evidence(app, tmp_path)
    monkeypatch.setattr(link_review.stream_model, "_complete", lambda *_: {"relation": "depends"})
    home = ["--home", str(tmp_path / "home")]
    cmd = ["stream", "relate", "--model", "local-model", "--port", "18876"]
    assert cli.main(home + cmd + ["--discover"]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] == 1
    assert cli.main(home + ["secretary", "focus"]) == 0
    focus = json.loads(capsys.readouterr().out)["focus"]
    assert focus["id"] == 1 and focus["reason"] == "depends" and focus["next"] == "复查有效期"
    assert secretary.recap(app, 1)["related"][0]["target_quote"] == "来访者携带的护照上周过期"
    stream.configure(app, mobile="on")
    key = "/api/personal/secretary_list"
    assert "focus" not in assistant.mutate(app, key, {}, "phone")
    assert assistant.mutate(app, key, {}, "local", local=True)["focus"] == focus
    secretary.checkpoint(app, 1, 1, status="progress", outcome="已核对", next="办理手续")
    assert secretary.overview(app, prioritize=True)["focus"] is None
    stream.disconnect(app, b)
    assert not secretary.recap(app, 1)["related"]
    assert cli.main(home + cmd + ["--watch", "--force"]) == 1
    assert cli.main(home + cmd + ["--interval", "9"]) == 1


def test_owner_decision_before_evidence_and_stale_leads_stay_quiet(app, tmp_path, monkeypatch):
    track(app, "review")
    evidence(app, tmp_path)
    monkeypatch.setattr(link_review.stream_model, "_complete", lambda *_: {"relation": "conflict"})
    link_review.review(app, **MODEL)
    assert secretary.overview(app, prioritize=True)["focus"]["reason"] == "conflict"
    assert (
        secretary.overview(app, prioritize=True, now=datetime.now(UTC) + timedelta(days=15))[
            "focus"
        ]
        is None
    )
    secretary.tick(app)
    assert secretary.overview(app, prioritize=True)["focus"]["reason"] == "owner"


def test_numbered_cases_with_same_heading_are_not_collapsed(app, tmp_path, monkeypatch):
    attach(
        app,
        tmp_path,
        "agent",
        *(record(k, k + " " + TOPIC, "请确认入场资格", 10) for k in ("MR-83", "MR-84")),
    )
    attach(app, tmp_path, "chat", record("b", "前台消息", "办事大厅换了地点"))
    monkeypatch.setattr(link_review.stream_model, "_complete", lambda *_: {"relation": "change"})
    assert link_review.review(app, **MODEL)["accepted"] == 2
    with stream.transaction(app) as db:
        assert not stream_graph.live_related(db, TOPIC)
        assert len(stream_graph.live_related(db, "MR-83 " + TOPIC)) == 1


def test_disconnect_in_flight_cancels_subsequent_disclosure(app, tmp_path, monkeypatch):
    a, _ = evidence(app, tmp_path, True)
    calls = []

    def revoke(*args):
        calls.append(True)
        stream.disconnect(app, a)
        return {"relation": "depends"}

    monkeypatch.setattr(link_review.stream_model, "_complete", revoke)
    with pytest.raises(ValueError, match="Source changed"):
        link_review.review(app, **MODEL)
    assert len(calls) == 1 and not stream_graph.snapshot(app)["edges"]


def test_new_obstacle_does_not_replace_an_obligation():
    pair = {
        "source": {"id": 1, "version": 1, "title": "场地", "text": "入场必须出示工牌"},
        "target": {"id": 2, "version": 1, "title": "消息", "text": "我的证件找不到了"},
    }
    assert link_review._edge(pair, "change")["relation"] == "depends"
    pair["target"]["text"] = "新规改为刷脸入场"
    assert link_review._edge(pair, "change")["relation"] == "change"
