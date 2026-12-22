"""Consent, refresh, evidence expiry, mobile access and real CLI persistence."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from test_remote import Browser, remote

from contextdock import (
    assistant,
    backup,
    cli,
    goals,
    personal,
    stream,
    stream_actions,
    stream_model,
)


def rows(path, title="真机测试"):
    now = datetime.now(UTC)
    data = [
        {
            "key": str(i),
            "at": (now - timedelta(days=3 - i)).isoformat(),
            "title": title,
            "text": text,
            "topic": "澄海",
        }
        for i, text in enumerate(
            [
                "我想周五发布澄海版本，担心锁屏推送验收延误。",
                "旧标准：允许模拟推送。",
                "新标准：必须真机验收，禁止模拟推送。",
            ]
        )
    ]
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def app(tmp_path):
    with closing(assistant.workspace(None, tmp_path / "local")) as store:
        yield store


@pytest.fixture
def source(tmp_path, app):
    path = tmp_path / "case.json"
    rows(path)
    digest = stream.connect(app, "jsonl", path)["digest"]
    return path, stream.connect(app, "jsonl", path, digest)["id"]


def test_change_between_preview_and_approval_and_same_path_in_other_space(tmp_path, app):
    path = tmp_path / "case.json"
    rows(path)
    check = stream.connect(app, "jsonl", path)
    assert not stream.sources(app)
    with closing(assistant.workspace(None, tmp_path / "other")) as alt, pytest.raises(ValueError):
        stream.connect(alt, "jsonl", path, check["digest"])
    rows(path, "modified")
    with pytest.raises(ValueError):
        stream.connect(app, "jsonl", path, check["digest"])
    with pytest.raises(ValueError):
        stream.connect(app, "docs", app.path.parent)


def test_source_failure_exclusion_and_approved_revision(tmp_path, app, source):
    file, ident = source
    lead = stream.insights(app)[0]
    assert lead["kind"] == "conflict"
    assert stream.sync(app)[0]["changed"] == 0
    request = stream.plan(app, lead["key"], "brief", None, "zh")
    contents = file.read_bytes()
    file.write_text("[")
    assert stream.sync(app)[0]["error"]
    assert not stream.insights(app)
    file.write_bytes(contents)
    assert stream.sync(app)[0]["changed"] == 0
    assert stream.insights(app)[0]["key"] == lead["key"]
    rows(file, "new version")
    with pytest.raises(ValueError):
        stream.keep(app, lead["key"])
    with pytest.raises(ValueError):
        stream.plan(app, lead["key"], "brief", None, "zh", request["digest"])
    card = stream.insights(app)[0]
    assert all(e["version"] == 2 for e in stream.detail(app, card["key"])["records"])
    stream.keep(app, card["key"])
    stream.feedback(app, card["key"], "reject")
    assert card["key"] not in {x["key"] for x in stream.insights(app)}
    stream.disconnect(app, ident)
    assert not stream.sources(app)
    assert not stream.insights(app)
    assert len(personal.memories(app)) == 1
    with stream.transaction(app) as db:
        assert not db.execute("SELECT * FROM stream_feedback").fetchall()
        assert not db.execute("SELECT * FROM stream_records").fetchall()


def test_journal_immediate_revocation(app):
    m = personal.remember(app, body="我担心周六的澄海验收会失败。", request_id="r")
    goals.create(app, title="test goal", steps=[{"title": "one", "due_at": None}], request_id="s")
    p = stream.connect(app, "personal")
    assert p["records"] == 2
    stream.connect(app, "personal", confirm=p["digest"])
    lead = stream.insights(app)[0]
    assert lead["kind"] == "concern"
    personal.forget(app, memory_id=m["id"], expected_revision=1)
    assert [x["kind"] for x in stream.insights(app)] == ["goal"]
    assert stream.sync(app)[0]["removed"] == 1


def test_phone_off_by_default_and_local_only_source_management(app, source):
    with remote(app, personal=True, edit=True) as session:
        phone = Browser(session).pair(session.codes[0])
        assert "stream" not in phone.api("personal")
        phone.api("personal/stream_list", {"lang": "zh"}, expect=409)
        stream.configure(app, mobile="on")
        assert phone.api("personal")["stream"]["count"] == 1
        lst = phone.api("personal/stream_list", {"lang": "zh"})
        assert "path" not in lst["sources"][0]
        for route, data in (
            ("journal", {"digest": None}),
            ("disconnect", {"source_id": 1}),
            ("configure", {"alerts": "on", "mobile": "off"}),
        ):
            phone.api("personal/stream_" + route, data, expect=409)
        args = {"lang": "zh", "key": lst["insights"][0]["key"], "action": "brief", "due_at": None}
        preview = phone.api("personal/stream_preview", args)
        assert not stream_actions.plans(app)
        payload = dict(args, digest=preview["digest"])
        stream.configure(app, mobile="off")
        phone.api("personal/stream_approve", payload, expect=403)
        assert not stream_actions.plans(app)
        stream.configure(app, mobile="on")
        phone.api("personal/stream_approve", payload)
        assert stream.cycle(app)["steps"][0]["status"] == "done"


def test_backup_does_not_transfer_file_grants(tmp_path, app, source):
    stream.configure(app, mobile="on", alerts="on")
    lead = stream.insights(app)[0]
    stream.keep(app, lead["key"])
    plan = stream.plan(app, lead["key"], "brief", None, "zh")
    stream.plan(app, lead["key"], "brief", None, "zh", plan["digest"])
    dest = tmp_path / "copy.contextdock"
    backup.create(tmp_path / "local", dest)
    backup.restore(tmp_path / "second", dest)
    with closing(assistant.workspace(None, tmp_path / "second")) as restored:
        assert len(personal.memories(restored)) == 1
        assert not stream.sources(restored)
        assert not stream_actions.plans(restored)
        assert not stream.allowed(restored, False)


def reply(batch, model, port, lang, before_answer=None):
    return {
        "decision": "review",
        "scope": "linked",
        "evidence": [batch[0]["id"], batch[-1]["id"]],
        "intent": "准备验收",
        "reason": "条件有变化",
        "next_step": "核查",
    }


def test_model_window_and_feedback(app, source, monkeypatch):
    monkeypatch.setattr(stream_model, "_ask", reply)

    def ask(**kw):
        return stream.review(app, model="fixture", port=13579, **kw)

    suggestion = ask()["insight"]
    assert len(suggestion["evidence"]) == 3
    assert ask() == {"unchanged": True}
    stream.feedback(app, suggestion["key"], "reject")
    monkeypatch.setattr(stream_model, "_ask", lambda *args: {**reply(*args), "intent": "rephrased"})
    new = ask(force=True)["insight"]
    assert new["key"] != suggestion["key"]
    assert all(c["kind"] != "reflection" for c in stream.insights(app))
    stream.disconnect(app, source[1])
    assert not stream.insights(app)


def test_model_rejects_invalid_references_and_stale_inference(app, source, monkeypatch):
    def withdrawn(*args):
        stream.disconnect(app, source[1])
        return reply(*args)

    monkeypatch.setattr(stream_model, "_ask", lambda *args: {**reply(*args), "evidence": [999]})
    with pytest.raises(ValueError, match="evidence"):
        stream.review(app, model="fixture", port=13579)
    monkeypatch.setattr(stream_model, "_ask", withdrawn)
    with pytest.raises(ValueError, match="changed"):
        stream.review(app, model="fixture", port=13579)
    assert (
        stream_model.selection(
            [{"at": (datetime.now(UTC) + timedelta(days=n)).isoformat()} for n in (3, -200)]
        )
        == []
    )


def test_cli_session(tmp_path, capsys):
    file = tmp_path / "case.json"
    rows(file)

    def call(*args):
        assert cli.main(["--home", str(tmp_path / "cli"), "--lang", "zh", "stream", *args]) == 0
        return json.loads(capsys.readouterr().out)

    args = ("connect", "jsonl", str(file))
    checked = call(*args)
    call(*args, "--confirm", checked["digest"])
    assert call("run", "--once")["sync"][0]["changed"] == 0
    key = call("list")["insights"][0]["key"]
    assert call("show", key)["records"]
    call("feedback", key, "done")
    assert key not in [i["key"] for i in call("list")["insights"]]


def test_review_uses_localized_instructions_and_separate_evidence(monkeypatch):
    import httpx

    requests = []
    client = httpx.Client

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            stream=httpx.ByteStream(
                json.dumps(
                    {
                        "model": "fixture",
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {"content": '{"decision":"quiet"}'},
                            }
                        ],
                    }
                ).encode()
            ),
        )

    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(handle), **kw)
    )
    batch = [{"id": 27, "text": "验收资料已归档"}]
    for lang in ("zh", "en"):
        assert stream_model._request(batch, "fixture", 13579, lang) == {"decision": "quiet"}
    for request, expected in zip(requests, ("简体中文", "English"), strict=True):
        system, user = request["messages"]
        assert system["role"] == "system" and expected in system["content"]
        assert "验收资料" not in system["content"]
        assert user["role"] == "user" and json.loads(user["content"]) == batch
        assert all(word in system["content"] for word in ("quiet", "review", "evidence"))


def test_model_selects_recent_records_then_presents_in_time_order():
    now = datetime.now(UTC)
    records = [
        {
            "id": 70 - i,
            "source": 2 if i == 7 else 1,
            "version": 1,
            "kind": "jsonl",
            "title": "launch",
            "text": str(i),
            "topic": "policy",
            "at": (now - timedelta(days=i)).isoformat(),
        }
        for i in range(8)
    ]
    batch = stream_model.selection(records)
    assert [r["id"] for r in batch] == [63, 66, 67, 68, 69, 70]
    assert "source" not in batch[0]


def test_consent_revoked_between_specialists(app, source, monkeypatch):
    calls = []

    def request(batch, *args, plan=None):
        calls.append(plan)
        assert plan, "disconnected evidence must not be sent a second time"
        stream.disconnect(app, source[1])
        return {
            "choice": "验收",
            "affected": "真机",
            "exception": "",
            "scope": "linked",
            "evidence": plan["purpose"] + plan["change"],
        }

    monkeypatch.setattr(stream_model, "_request", request)
    with pytest.raises(ValueError, match="changed"):
        stream.review(app, model="fixture", port=13579)
    assert len(calls) == 1
    assert not stream.insights(app)
