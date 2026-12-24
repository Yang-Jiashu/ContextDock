"""Read-only Actions snapshots and local, evidence-backed run incidents."""

import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import stream_sources as sources

_REPO = r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}"
_NUMBER = r"[1-9][0-9]{0,18}"
_FAILURE = {"failure", "timed_out", "action_required", "startup_failure", "stale"}
_TERMINAL = _FAILURE | {"success", "neutral", "cancelled", "skipped"}
_RUNNING = {"in_progress", "queued", "waiting", "pending", "requested"}
_RETRY = timedelta(minutes=10)


def _repo(value):
    if (
        not isinstance(value, str)
        or not re.fullmatch(_REPO, value)
        or not value.split("/")[1].strip(".")
    ):
        raise ValueError("Choose an owner/repository on github.com.")
    return value.lower()


def _number(value):
    if type(value) is not int or not 1 <= value < 2**63:
        raise ValueError("Invalid Actions identifier.")
    return value


def _result(run):
    status = run.get("status")
    result = run.get("conclusion")
    if status == "completed" and result in _TERMINAL:
        return result
    if status in _RUNNING and result is None:
        return status
    raise ValueError("Invalid Actions status or conclusion.")


def _job_lines(jobs, run_id, attempt):
    # The per-attempt endpoint prevents failures on an older try from being
    # attributed to the latest one. Ignore steps, logs, actor and runner data.
    failed = {}
    if isinstance(jobs, dict):
        jobs = jobs.get("jobs")
    if not isinstance(jobs, list):
        raise TypeError("Invalid jobs list.")
    for job in jobs:
        if (
            _number(job.get("run_id", run_id)) != run_id
            or _number(job.get("run_attempt", attempt)) != attempt
        ):
            raise ValueError("Mismatched job attempt.")
        if job.get("conclusion") in _FAILURE:
            ident = _number(job["id"])
            name = sources._line(job["name"])
            failed[ident] = f"Job {ident} · {job['conclusion']} · {name[:160]}"
    return [failed[k] for k in sorted(failed)]


def record(repo, run, jobs=None):
    """Project a GitHub REST workflow run and optional jobs into one stream row."""
    repo = _repo(repo)
    if "repository" in run and _repo(run["repository"]["full_name"]) != repo:
        raise ValueError("Mismatched Actions repository.")
    ident = _number(run["id"])
    attempt = _number(run.get("run_attempt", 1))
    outcome = _result(run)
    at = run.get("updated_at") or run.get("run_started_at") or run.get("created_at")
    name = sources._line(run.get("name") or "Workflow")[:160]
    pulls = run.get("pull_requests") or []
    pr = f" · PR #{_number(pulls[0]['number'])}" if len(pulls) == 1 else ""
    parts = [
        f"GitHub Actions · {repo} · run {ident} · attempt {attempt} · {outcome}{pr}",
        f"https://github.com/{repo}/actions/runs/{ident}/attempts/{attempt}",
        name,
    ]
    if run.get("workflow_id") is not None:
        parts.append(f"Workflow ID · {_number(run['workflow_id'])}")
    if run.get("head_branch"):
        parts.append("Branch · " + sources._line(run["head_branch"])[:160])
    if run.get("head_sha"):
        sha = run["head_sha"]
        if not re.fullmatch(r"[a-fA-F0-9]{7,64}", sha):
            raise ValueError("Invalid commit ID.")
        parts.append("Commit · " + sha)
    for field in ("created_at", "run_started_at"):
        if run.get(field):
            parts.append(f"{field} · {sources._stamp(run[field])}")
    if jobs is None:
        jobs = run.get("jobs", [])
    failures = _job_lines(jobs, ident, attempt)
    if failures:
        parts.append(f"Failed jobs in sample · {len(failures)}")
        for line in failures:
            if len("\n".join(parts)) + len(line) + 1 > 1800:
                break
            parts.append(line)
    return sources._record(
        sources._id("github-actions", repo, ident, attempt),
        at,
        f"{repo} · {name} · run {ident}{pr}",
        "\n".join(parts),
        f"Run {ident} · {repo}",
    )


def fetch(args, deadline):
    """Read one bounded page. Build every URL locally, even for job details."""
    from . import collector

    repo = _repo(args.repo)
    if not 1 <= args.limit <= 100 or args.token_env and args.public_proxy:
        raise ValueError("Invalid run selection or proxy.")
    base = f"https://api.github.com/repos/{repo}/actions/runs"
    headers = {"Accept": "application/vnd.github+json"}
    if args.token_env:
        headers["Authorization"] = "Bearer " + collector._env(args.token_env)

    def read(suffix):
        if time.monotonic() >= deadline:
            raise ValueError("Actions collection timed out.")
        raw = collector._get(base + suffix, headers, deadline, public_proxy=args.public_proxy)
        return sources._load(raw)

    def page(suffix, field, limit):
        data = read(suffix + f"?per_page={limit}")
        rows = data[field]
        total = data["total_count"]
        if type(total) is not int or not isinstance(rows, list) or len(rows) != min(total, limit):
            raise ValueError("Incomplete Actions page.")
        return rows

    for run in page("", "workflow_runs", args.limit):
        ident = _number(run["id"])
        attempt = _number(run.get("run_attempt", 1))
        outcome = _result(run)
        path = f"/{ident}/attempts/"
        jobs = []
        if outcome in _FAILURE:
            jobs = page(f"{path}{attempt}/jobs", "jobs", 100)
        elif attempt > 1 and outcome != "success":
            # A fresh snapshot replaces old rows. Carry the preceding attempt
            # to distinguish an actual unresolved failure from a routine rerun.
            previous = read(f"{path}{attempt - 1}")
            if previous["id"] != ident or previous["run_attempt"] != attempt - 1:
                raise ValueError("Mismatched previous attempt.")
            yield record(repo, previous)
        yield record(repo, run, jobs)


_NATIVE = re.compile(
    rf"GitHub Actions · ({_REPO}) · run ({_NUMBER}) · attempt ({_NUMBER}) · ([a-z_]+)(?: · PR #({_NUMBER}))?"
)
_URL = (
    rf"https://github\.com/({_REPO})/actions/runs/({_NUMBER})"
    rf"(?:/attempts/({_NUMBER}))?(?:/job/{_NUMBER})?/?"
)
_LINK = re.compile(
    r"""(?:^|[\s<("'\[])""" + _URL + r"""(?=$|[\s>"')\]?#,]|\.(?:\s|$))""",
    re.IGNORECASE | re.ASCII,
)


def run_refs(text):
    """Return exact repository, run and optional attempt references, never query text."""
    return {
        (m[1].lower(), int(m[2]), int(m[3]) if m[3] else None)
        for m in _LINK.finditer(text)
        if m[1].split("/")[1].strip(".")
    }


def run_link(value):
    """Retain only a canonical run or attempt reference in a redacted mail body."""
    path = value.partition("?")[0].partition("#")[0]
    match = re.fullmatch(_URL, path, re.IGNORECASE | re.ASCII)
    if not match or not match[1].split("/")[1].strip("."):
        return ""
    run = f"https://github.com/{match[1].lower()}/actions/runs/{match[2]}"
    return run + (f"/attempts/{match[3]}" if match[3] else "")


_MAIL = re.compile(
    rf"^(?:\[({_REPO})\]\s*)?(?:(?:workflow|PR)\s+)?(?:run|build|job|ci)\s+"
    r"(failed|timed out|succeeded|passed|cancelled|canceled|queued|in progress|restarted|retried)"
    r"(?=$|[:\s])",
    re.IGNORECASE | re.ASCII,
)
_PR = re.compile(rf"\(#({_NUMBER})\)")
_ATTEMPT = re.compile(rf"\battempt\s*#?({_NUMBER})\b", re.IGNORECASE)
_FALLBACK = re.compile(
    rf":\s*(.+?)(?:,\s*Attempt\s*#?{_NUMBER})? - (.+) \(([a-f0-9]{{7,64}})\)$", re.IGNORECASE
)
_OUTCOME = {
    "failed": "failure",
    "timed out": "timed_out",
    "succeeded": "success",
    "passed": "success",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}


@dataclass(frozen=True)
class _Event:
    row: dict
    repo: str
    run: int | None
    attempt: int
    outcome: str
    key: str
    pr: int | None


def _event(row):
    if row["kind"] in {"github", "jsonl"}:
        match = _NATIVE.fullmatch(row["text"].partition("\n")[0])
        if not match:
            return
        repo, run, attempt, outcome, pr = match.groups()
        pr = int(pr) if pr else None
        run, attempt = int(run), int(attempt)
        if outcome not in _TERMINAL | _RUNNING or row.get("key") != sources._id(
            "github-actions", repo, run, attempt
        ):
            return
    elif row["kind"] == "mail":
        if row.get("meta", {}).get("direction") == "sent":
            return
        title = row["title"]
        status = _MAIL.match(title)
        if not status:
            return
        outcome = _OUTCOME.get(status[2].lower(), "in_progress")
        prs = _PR.findall(title)
        pr = int(prs[0]) if len(prs) == 1 else None
        found = _ATTEMPT.search(title)
        attempt = int(found[1]) if found else None
        links = run_refs(row["text"])
        if not links:
            # Gmail snippets can omit the URL. Scope this weaker identity to
            # one mailbox and require the complete subject including the SHA.
            fallback = _FALLBACK.fullmatch(title[status.end() :])
            if not status[1] or not fallback or len(title) >= 160:
                return
            repo = status[1].lower()
            key = sources._id("run-mail", row["source"], repo, *fallback.groups())
            return _Event(row, repo, None, attempt or 1, outcome, key, pr)
        runs = {(repo, run) for repo, run, _ in links}
        attempts = {n for _, _, n in links if n}
        if attempt:
            attempts.add(attempt)
        if len(runs) != 1 or len(attempts) > 1:
            return
        repo, run = runs.pop()
        if status[1] and status[1].lower() != repo:
            return
        attempt = attempts.pop() if attempts else 1
    else:
        return
    return _Event(row, repo, run, attempt, outcome, sources._id("run", repo, run), pr)


def incidents(records, now):
    """Reduce only current, observed evidence. Never start, cancel or retry a run."""
    latest = {}
    for row in records:
        old = latest.get(row["id"])
        if not old or row.get("version", 1) > old.get("version", 1):
            latest[row["id"]] = row
    groups = defaultdict(list)
    for row in latest.values():
        event = _event(row)
        if event and datetime.fromisoformat(row["at"]) <= now:
            groups[event.key].append(event)

    result = []
    for key, events in groups.items():
        # A mail or user-authored JSONL "success" cannot withdraw a failure
        # from a GitHub snapshot. Attempt number beats delayed delivery.
        events.sort(
            key=lambda e: (
                e.row["kind"] == "github",
                e.row["kind"] != "jsonl",
                e.attempt,
                datetime.fromisoformat(e.row["at"]),
                e.outcome in _FAILURE,
                e.row["id"],
            ),
            reverse=True,
        )
        if not any(e.outcome in _FAILURE for e in events):
            continue
        lead = events[0]
        # An unrelated cancellation or another routine run after recovery
        # cannot resurrect the last failure. Require fresh failure evidence.
        decisive = next(e for e in events if e.outcome in _FAILURE or e.outcome == "success")
        if decisive.outcome == "success" and decisive is not lead:
            events.remove(decisive)
            events.insert(0, decisive)
            lead = decisive
        at = datetime.fromisoformat(lead.row["at"])
        reason = lead.outcome
        state = "open"
        if reason == "success":
            state = "resolved"
        elif reason in _RUNNING:
            # Duplicate notices about the same attempt do not renew the wait.
            started = min(
                datetime.fromisoformat(e.row["at"])
                for e in events
                if e.row["kind"] == lead.row["kind"]
                and e.attempt == lead.attempt
                and e.outcome in _RUNNING
            )
            if now - started < _RETRY:
                state, reason = "pending", "retry"
            else:
                reason = "retry_timeout"
        elif reason not in _FAILURE:
            reason = "retry_" + reason
        result.append(
            {
                "key": key,
                "title": lead.row["title"],
                "at": sources._stamp(at),
                "state": state,
                "evidence": [e.row["id"] for e in events],
                "reason": reason,
                "count": len(events),
                "repo": lead.repo,
                "run": lead.run,
                "pr": lead.pr,
                "attempt": lead.attempt,
                "status": lead.outcome,
            }
        )
    return sorted(result, key=lambda x: (x["at"], x["key"]), reverse=True)
