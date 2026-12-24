"""Read-only Actions snapshots and incident replay, without a network or account."""

import json
import secrets
from datetime import datetime, timedelta

import httpx
import pytest

from contextdock import collector, operations, stream_sources
from contextdock.store import CredentialError

_REPO = "demo/project"
_BASE = "https://github.com/demo/project/actions/runs/19"
_T0 = "2026-03-26T04:05:00Z"
_T1 = "2026-03-26T04:08:00Z"
_NOW = datetime.fromisoformat(_T1)
_TITLE = "[demo/project] PR run failed: Check - Update widget (#42) (388beef)"


def run(**changes):
    return {
        "id": 19,
        "run_attempt": 1,
        "name": "Check",
        "status": "completed",
        "conclusion": "failure",
        "head_branch": "feature/one",
        "head_sha": "388beef" + "0" * 33,
        "created_at": "2026-03-26T04:00:00Z",
        "run_started_at": "2026-03-26T04:01:00Z",
        "updated_at": _T0,
        "pull_requests": [{"number": 42}],
        **changes,
    }


def native(idx=1, repo=_REPO, **changes):
    row = operations.record(repo, run(**changes))
    return dict(row, kind="github", source=1, version=1, id=idx)


def mail(idx=2, title=_TITLE, text=_BASE, source=2):
    return {
        "id": idx,
        "kind": "mail",
        "source": source,
        "version": 1,
        **stream_sources._record(str(idx), _T1, title, text),
    }


def test_run_projection_and_job_minimization():
    jobs = [
        {
            "id": 10,
            "run_id": 19,
            "name": "smoke",
            "run_attempt": 2,
            "conclusion": "failure",
            "steps": ["omitted"],
        },
        {"id": 11, "name": "omitted", "conclusion": "success"},
    ]
    data = run(
        run_attempt=2, jobs=jobs, head_commit={"message": "omitted"}, actor={"id": "omitted"}
    )
    row = operations.record("Demo/Project", data)
    assert row["at"] == _T0
    assert row == operations.record(_REPO, data, jobs[::-1])
    assert "omitted" not in str(row)
    for field in (
        "Job 10",
        "smoke",
        "attempt 2",
        "PR #42",
        "feature/one",
        data["head_sha"],
        data["created_at"],
        data["run_started_at"],
        _BASE + "/attempts/2",
    ):
        assert field in row["text"]
    assert row["key"] != native()["key"]
    assert row["key"] == native(run_attempt=2, conclusion="success")["key"]
    assert (
        len(
            operations.record(
                _REPO, data, [dict(jobs[0], id=i, name="文" * 200) for i in range(1, 101)]
            )["text"]
        )
        <= 1800
    )
    with pytest.raises(CredentialError):
        operations.record(_REPO, data, [dict(jobs[0], name="x" * 200 + " password=hidden")])
    with pytest.raises(ValueError, match="job attempt"):
        operations.record(_REPO, data, [dict(jobs[0], run_attempt=1)])


@pytest.mark.parametrize(
    "changes",
    [
        {"id": True},
        {"run_attempt": -1},
        {"status": "queued"},
        {"conclusion": None},
        {"updated_at": "2026-03-26"},
        {"head_sha": "not a hash"},
        {"repository": {"full_name": "demo/other"}},
    ],
)
def test_bad_run_rejected(changes):
    with pytest.raises(ValueError):
        operations.record(_REPO, run(**changes))


def test_attempt_timeout_recovery_and_fresh_failure():
    failed = native()
    retry = native(3, run_attempt=2, status="in_progress", conclusion=None, updated_at=_T1)
    records = [retry, mail(), failed]
    (pending,) = operations.incidents(records, _NOW + timedelta(minutes=9, seconds=59))
    assert pending["state"] == "pending" and pending["evidence"] == [3, 1, 2]
    assert pending["pr"] == 42 and pending["count"] == 3
    (stale,) = operations.incidents(records[::-1], _NOW + timedelta(minutes=10))
    assert stale["state"] == "open" and stale["reason"] == "retry_timeout"
    success = native(3, run_attempt=2, conclusion="success", updated_at=_T1)
    success["version"] = 2
    (recovered,) = operations.incidents([success, *records], _NOW)
    assert recovered["state"] == "resolved" and recovered["count"] == 3
    again = native(4, run_attempt=3, conclusion="timed_out", updated_at=_T1)
    (reopened,) = operations.incidents([success, again, *records], _NOW)
    assert reopened["state"] == "open" and reopened["reason"] == "timed_out"
    assert pending["key"] == stale["key"] == recovered["key"] == reopened["key"]


def test_independent_runs_untrusted_recovery_and_future_events():
    records = [
        native(),
        native(2, repo="other/project"),
        native(3, id=20),
        native(4, id=21, head_sha="ab" * 20, conclusion="success", updated_at=_T1),
        native(5, run_attempt=2, conclusion="success", updated_at="2026-03-26T04:09:00Z"),
        mail(6, title="Run succeeded: Check", text=_BASE + "/attempts/3"),
        dict(native(7, run_attempt=4, conclusion="success"), kind="jsonl"),
    ]
    events = operations.incidents(records, _NOW)
    assert len(events) == len({e["key"] for e in events}) == 3
    assert all(e["state"] == "open" for e in events)
    assert {tuple(e["evidence"]) for e in events} == {(1, 6, 7), (2,), (3,)}
    assert events == operations.incidents(records[::-1], _NOW)


def test_no_incident_from_cancellation_or_routine_traffic():
    cancelled = native(2, run_attempt=2, conclusion="cancelled", updated_at=_T1)
    assert not operations.incidents(
        [
            cancelled,
            mail(3, title="Re: Run failed: Check"),
            mail(4, title="Report on failed work"),
            dict(native(5), kind="docs"),
        ],
        _NOW,
    )
    (event,) = operations.incidents([native(), cancelled], _NOW)
    assert event["reason"] == "retry_cancelled" and event["state"] == "open"


def test_notification_with_exact_link_and_conflicting_links():
    rows = [
        native(),
        mail(2, text=f"See <{_BASE}/job/20?check_suite_focus=true>"),
        mail(3, text=f"See {_BASE}/attempts/2."),
        mail(4, title="Run failed", text=_BASE + "junk"),
        mail(5, title="Run failed", text="https://invalid.example/path?to=" + _BASE),
        mail(6, title="Run failed", text=_BASE + " and " + _BASE + "2"),
        mail(7, title="[other/project] Run failed", text=_BASE),
        mail(8, title="Run failed", text=_BASE.replace(".com/", ".com.example/")),
    ]
    (event,) = operations.incidents(rows, _NOW)
    assert event["evidence"] == [1, 3, 2]


def test_subject_fallback_stays_in_mailbox_workflow_branch_and_commit():
    first = mail(text="See the run")
    second = mail(3, title=_TITLE.replace("Check", "Check, Attempt #2"), text="See the run")
    (event,) = operations.incidents([first, second], _NOW)
    assert event["run"] is None and event["pr"] == 42
    assert event["count"] == event["attempt"] == 2
    alternatives = [
        mail(4, text="See the run", source=3),
        mail(5, text="See the run", title=_TITLE.replace("388beef", "feedfee")),
        mail(6, text="See the run", title=_TITLE.replace("Check", "Test")),
        mail(7, text="See the run", title=_TITLE.replace("Update widget", "Other")),
    ]
    assert len(operations.incidents([first, second, *alternatives], _NOW)) == 5
    later = mail(
        8,
        title=_TITLE.replace("failed", "succeeded").replace("Check", "Check, Attempt #3"),
        text="See the run",
    )
    assert operations.incidents([second, later, first], _NOW)[0]["state"] == "resolved"


@pytest.fixture
def api(monkeypatch, tmp_path):
    requests, replies = [], []
    path = tmp_path / "runs.jsonl"

    def send(self, request):
        assert request.method == "GET" and request.url.host == "api.github.com"
        assert request.url.scheme == "https"
        requests.append(request)
        return httpx.Response(
            200, request=request, stream=httpx.ByteStream(json.dumps(replies.pop(0)).encode())
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)

    def collect(*flags, repo=_REPO):
        return collector.main(
            ["github-actions", "--repo", repo, "--limit", "2", "--out", str(path), *flags]
        )

    return collect, requests, replies, path


def test_live_path_uses_only_fixed_rest_endpoints(api, monkeypatch, capsys):
    collect, requests, replies, path = api
    token = secrets.token_hex(32)
    monkeypatch.setenv("GITHUB_TOKEN", token)
    replies.extend(
        [
            {
                "total_count": 9,
                "workflow_runs": [
                    run(jobs_url="https://other.invalid", run_attempt=2),
                    run(id=20, conclusion="success"),
                ],
            },
            {
                "total_count": 1,
                "jobs": [
                    {
                        "run_id": 19,
                        "id": 80,
                        "run_attempt": 2,
                        "name": "Lint",
                        "conclusion": "failure",
                    }
                ],
            },
        ]
    )
    assert collect() == 0
    assert len(requests) == 2 and all("Authorization" not in r.headers for r in requests)
    assert [r.url.raw_path for r in requests] == [
        b"/repos/demo/project/actions/runs?per_page=2",
        b"/repos/demo/project/actions/runs/19/attempts/2/jobs?per_page=100",
    ]
    assert len(stream_sources.scan("github", path)) == 2 and "Lint" in path.read_text(
        encoding="utf-8"
    )
    replies.extend(
        [
            {
                "total_count": 1,
                "workflow_runs": [
                    run(run_attempt=2, status="queued", conclusion=None, updated_at=_T1)
                ],
            },
            run(),
        ]
    )
    assert collect("--token-env", "GITHUB_TOKEN") == 0
    assert requests[-1].url.path.endswith("/19/attempts/1")
    assert all(r.headers["Authorization"] == "Bearer " + token for r in requests[-2:])
    records = [
        dict(row, id=i, source=1, kind="github")
        for i, row in enumerate(stream_sources.scan("github", path), 1)
    ]
    assert operations.incidents(records, _NOW)[0]["state"] == "pending"
    assert token not in path.read_text(encoding="utf-8") + str(capsys.readouterr())
    replies.append({"total_count": 0, "workflow_runs": []})
    assert collect() == 0 and not stream_sources.scan("github", path)


def test_partial_or_mismatched_results_never_replace_snapshot(api, capsys):
    collect, requests, replies, path = api
    replies.append({"total_count": 1, "workflow_runs": [run(conclusion="success")]})
    assert collect() == 0
    before = path.read_bytes()
    assert collect(repo="org/..") == 1
    assert collect("--token-env", "READ", "--public-proxy") == 1
    assert len(requests) == 1
    for failures in [
        [{"total_count": 1, "workflow_runs": []}],
        [{"total_count": 1, "workflow_runs": [run()]}, {"total_count": 2, "jobs": []}],
        [
            {"total_count": 1, "workflow_runs": [run(run_attempt=2, conclusion="neutral")]},
            run(id=20),
        ],
        [{"total_count": 1, "workflow_runs": [run(name="password=private", conclusion="success")]}],
    ]:
        replies.extend(failures)
        assert collect() == 1 and path.read_bytes() == before
    assert "private" not in str(capsys.readouterr())


def test_gmail_context_and_actions_share_only_a_canonical_run_reference():
    from contextdock.google_source import mail_record

    message = {
        "id": "m2",
        "internalDate": str(int(_NOW.timestamp() * 1000)),
        "labelIds": ["INBOX"],
        "payload": {"headers": [{"name": "Subject", "value": _TITLE}]},
        "snippet": f"See <{_BASE.upper()}/job/12?tag=private#hidden> and https://other.example/",
    }
    row = mail_record(message, account="desk@example.org", context=True)
    assert row["text"] == f"See <{_BASE}> and […]"
    received = dict(row, kind="mail", source=2, id=2)
    sent = dict(received, meta={"direction": "sent"}, id=3)
    (event,) = operations.incidents([native(), received, sent], _NOW)
    assert event["evidence"] == [1, 2]
    assert operations.run_refs(f"{_BASE} {_BASE}/attempts/2") == {(_REPO, 19, None), (_REPO, 19, 2)}


@pytest.mark.parametrize(
    "value",
    [
        "https://github.com.evil.example/demo/project/actions/runs/19",
        "https://account@github.com/demo/project/actions/runs/19",
        _BASE.replace("project", ".."),
        _BASE + "garbage",
        _BASE + "/job/1/attempts/3",
        "https://example.org?redirect=" + _BASE,
    ],
)
def test_untrusted_or_malformed_run_links_are_dropped(value):
    assert not operations.run_link(value)
    assert not operations.run_refs(value)


def test_later_routine_rerun_cannot_resurrect_a_recovered_failure():
    recovered = native(2, run_attempt=2, conclusion="success")
    cancelled = native(3, run_attempt=3, conclusion="cancelled", updated_at=_T1)
    (event,) = operations.incidents([native(), recovered, cancelled], _NOW)
    assert event["state"] == "resolved" and event["attempt"] == 2


def test_repeated_waiting_notice_does_not_extend_retry_window():
    failed = mail(1, text=_BASE + "/attempts/1")
    retry = mail(2, title="Run queued", text=_BASE + "/attempts/2")
    update = dict(
        mail(3, title="Run in progress", text=_BASE + "/attempts/2"),
        at=(_NOW + timedelta(minutes=9)).isoformat(),
    )
    (event,) = operations.incidents([failed, retry, update], _NOW + timedelta(minutes=10))
    assert event["state"] == "open" and event["reason"] == "retry_timeout"


def test_replay_accepts_jobs_endpoint_response_and_uses_start_fallback():
    data = run(workflow_id=234, updated_at=None)
    page = {"total_count": 1, "jobs": [{"id": 11, "name": "verify", "conclusion": "timed_out"}]}
    row = operations.record(_REPO, data, page)
    assert row["at"] == data["run_started_at"]
    assert "Workflow ID · 234" in row["text"] and "Job 11 · timed_out · verify" in row["text"]
