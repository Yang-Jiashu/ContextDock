"""One private workspace by default, optionally attached to an existing project."""

import hashlib
import json
import os
import time
from pathlib import Path

from . import autonomy, secretary, stream
from .store import Store

_ASK = {"agent", "text", "thread_id", "memory_ids", "lang"}
_RELAY = {"text", "agent", "reviewer", "lang"}
_WATCH = {"intent", "expectation", "check_at", "step", "memory"}
_REF = {"watch_id", "expected_revision"}
_FIELDS = {
    "document_evidence": {"items", "action", "query"},
    **stream.FIELDS,
    **secretary.FIELDS,
    **autonomy.FIELDS,
    "watch_create": _WATCH | {"request_id"},
    "watch_edit": _WATCH | _REF,
    "watch_act": _REF | {"action", "until"},
    "watch_detail": {"watch_id"},
    "watch_suggest": {"query"},
    "relay_preview": _RELAY,
    "relay": _RELAY | {"digest", "request_id"},
    "relay_cancel": {"relay_id"},
    "goal": {"title", "steps", "request_id"},
    "archive": {"goal_id"},
    "import": {"text", "kind"},
    "recall": {"query"},
    "graph": {"query", "focus"},
    "graph_sources": {"ids"},
    "step_runs": {"goal_id", "item_id"},
    "parse": {"text", "now"},
    "memory_library": set(),
    "memory_history": {"memory_id"},
    "memory_suggest": {"query"},
    "memory_revise": {"memory_id", "expected_revision", "body", "kind", "valid_until"},
    "memory_archive": {"memory_id", "expected_revision", "archived"},
    "memory_restore": {"memory_id", "expected_revision", "revision"},
    "memory_link": {"source", "target", "kind", "source_revision", "target_revision"},
    "memory_unlink": {"source", "target", "kind", "source_revision", "target_revision"},
    "remember": {"body", "request_id"},
    "memory_source": {"memory_id"},
    "forget": {"memory_id", "expected_revision"},
    "add": {"title", "due_at", "request_id"},
    "set_done": {"item_id", "done"},
    "remove": {"item_id"},
    "preview": _ASK,
    "send": _ASK | {"digest", "request_id"},
    "schedule": _ASK | {"digest", "request_id", "run_at"},
    "cancel": {"plan_id"},
    "extract": {"name", "content"},
}
ROUTES = {"/api/personal/" + action for action in _FIELDS}


def workspace(project, home):
    if project is not None:
        return Store(project, "phone", home=home)
    root = Path(home or os.getenv("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
    private = root.expanduser().resolve() / "personal"
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Never let a Git repository containing the home directory select the workspace.
    return Store(private, "phone", home=private, isolated=True)


def snapshot(store, phone, *, plans=None, relays=None, tasks_only=False):
    from . import conversations, goals, personal
    from .worker import active_workers

    with store._transaction() as db:
        active = active_workers(db)
        workers = (
            [
                {"name": row[0], "engine": row[1]}
                for row in db.execute(
                    "SELECT agent,engine FROM worker_leases WHERE expires>? ORDER BY agent",
                    (time.time(),),
                )
            ]
            if active
            else []
        )
        if workers and not tasks_only:
            from .worker import worker_details

            for item in workers:
                if item["engine"] != "stdio":
                    try:
                        binding = worker_details(db, item["name"], item["engine"])
                    except ValueError:
                        # An older worker may not have a binding. A preview
                        # still requires a valid, live model before dispatch.
                        continue
                    if "model" in binding:
                        item["model"] = binding["model"]
    # Don't even read the library in observer mode. Its contents and revisions
    # must not influence the response body or conditional request tag.
    todos, active_goals = ([], []) if tasks_only else goals.snapshot(store)
    state = {
        "project": store.project,
        "workspace_id": store.workspace_id,
        "isolated": store.isolated,
        "phone": phone,
        "workers": workers,
        "threads": conversations.history(store, include_stale_flags=not tasks_only),
        "todos": todos,
        "goals": active_goals,
        "runs": [] if tasks_only else conversations.latest_runs(store),
        "plans": [] if tasks_only else plans or [],
        "relays": [] if tasks_only else relays or [],
        "memories": [] if tasks_only else personal.memories(store),
    }
    if not tasks_only:
        from . import attention

        state["watches"], state["watch_links"] = attention.snapshot(store)
        state["attention_version"] = attention.VERSION
        badge = stream.badge(store, isinstance(phone, dict) and phone.get("local") is True)
        if badge is not None:
            state["stream"] = badge
    # The task revision alone excludes memories, reminders and worker expiry.
    body = json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()
    return body, '"' + hashlib.sha256(body).hexdigest() + '"'


def mutate(store, path, data, device, *, planner=None, local=False):
    from . import conversations, goals, personal, reminders

    key = path.removeprefix("/api/personal/")
    if key not in _FIELDS:
        raise ValueError("Unexpected or missing fields")
    if key == "document_evidence":
        if not local:
            raise ValueError("Open document references on the local computer")
        from . import document_evidence

        return document_evidence.run(data)
    if key.startswith("autonomy_"):
        if not local or not stream.eligible(store):
            raise ValueError("Manage delegation on your computer")
        return autonomy.web(store, key, data)
    if key.startswith("secretary_"):
        if not local and key not in {"secretary_list", "secretary_show"}:
            raise ValueError("Manage long-term commitments on the computer")
        if not stream.allowed(store, local):
            raise ValueError("Enable private stream access on this computer first")
        return secretary.web(store, key, data, local=local)
    expected = _FIELDS[key]
    if key in {"preview", "send", "schedule"}:
        expected = expected | ({"step", "use_tools"} & data.keys())
    if key in {"relay_preview", "relay"} and "memory_ids" in data:
        expected = expected | {"memory_ids"}
    if key == "remember":
        expected = expected | ({"source_task_id", "kind", "valid_until"} & data.keys())
    if key == "forget" and type(data.get("expected_revision")) is not int:
        raise ValueError("Refresh and confirm the current memory revision before deleting")
    if set(data) != expected:
        raise ValueError("Unexpected or missing fields")
    if key.startswith("stream_"):
        return stream.web(store, key, data, local)
    if key.startswith("watch_"):
        from . import attention, attention_links

        if key == "watch_suggest":
            return {"suggestions": attention_links.suggest(store, **data)}
        return {
            "watch_create": attention.create,
            "watch_edit": attention.edit,
            "watch_act": attention.act,
            "watch_detail": attention.detail,
        }[key](store, **data)
    if key == "memory_suggest":
        from .memory_rank import suggest

        return suggest(store, **data)
    if key in {"memory_link", "memory_unlink"}:
        from . import memory_links

        return (memory_links.link if key == "memory_link" else memory_links.unlink)(store, **data)
    if key.startswith("memory_") and key != "memory_source":
        from . import memory_lifecycle as life

        if key == "memory_library":
            return {"memories": life.library(store)}
        if key == "memory_history":
            return {"revisions": life.history(store, **data)}
        return {
            "memory_revise": life.revise,
            "memory_archive": life.archive,
            "memory_restore": life.restore,
        }[key](store, **data)
    if key == "import":
        from .bridges import parse_import

        return parse_import(**data)
    if key == "recall":
        from .recall import search

        return search(store, **data)
    if key in {"graph", "graph_sources"}:
        from .context_graph import graph, graph_sources

        return (graph if key == "graph" else graph_sources)(store, local=local, **data)
    if key == "extract":
        from .extract import extract

        return extract(**data)
    if key in ("relay_preview", "relay", "relay_cancel"):
        if planner is None:
            raise ValueError("Review unavailable")
        return {
            "relay_preview": planner.relay_preview,
            "relay": planner.start_relay,
            "relay_cancel": planner.cancel_relay,
        }[key](device=device, **data)
    if key in ("schedule", "cancel"):
        if planner is None:
            raise ValueError("Scheduling unavailable")
        if key == "cancel":
            return planner.cancel(device=device, **data)
        return planner.schedule(device=device, **data)
    if key == "parse":
        return personal.parse(**data, include_local=True)
    if key == "send":
        if planner is not None:
            return planner.send(device=device, **data)
        return conversations.send(store, device=device, **data)
    operations = {
        "goal": goals.create,
        "archive": goals.archive,
        "step_runs": conversations.step_runs,
        "preview": conversations.preview,
        "remember": personal.remember,
        "memory_source": personal.memory_source,
        "forget": personal.forget,
        "add": reminders.add,
        "set_done": reminders.set_done,
        "remove": reminders.remove,
    }
    return operations[key](store, **data)
