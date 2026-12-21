"""Review a LongHorizonOS 0.1 status snapshot without opening the run or artifacts."""

import re

from .docthinker_bridge import _identifier, _text

_INVALID = "Expected LongHorizonOS 0.1 status or graph JSON with goal and task IDs."
_ZH_STATUS = {"stale": "待重新验证", "invalid": "未通过验证", "unverified": "尚未验证"}
_QUESTIONS = {
    "stale": (
        "「{}」是否已根据最新输入重新验证？",
        "Has “{}” been rechecked against the latest inputs?",
    ),
    "invalid": ("「{}」是否已修正并通过验证？", "Has “{}” been corrected and verified?"),
    "unverified": ("「{}」的完成证据在哪里？", "Where is the evidence that “{}” is complete?"),
}


def _status(data):
    if not isinstance(data, dict) or not data:
        raise ValueError(_INVALID)
    if "view" in data:  # lhos graph --json wraps the same StatusView as lhos status.
        view = data["view"]
        if (
            data.keys() != {"goal", "view"}
            or not isinstance(view, dict)
            or data["goal"] != view.get("goal")
        ):
            raise ValueError(_INVALID)
        data = view
    version, goal = data.get("graph_version"), data.get("goal")
    if (
        data.get("schema_version") != "0.1"
        or type(version) is not int
        or not 0 <= version < 2**63
        or data.get("goal_state") not in ("OPEN", "PROPOSED", "ADMITTED", "ACTIVE", "CLOSED")
        or data.get("run_id") != goal
        or _text(goal, "goal", 160) != goal
        or not goal.isprintable()
        or not isinstance(data.get("tasks"), dict)
        or not isinstance(data.get("ready"), list)
        or not isinstance(data.get("blocked"), dict)
        or not isinstance(data.get("leases", {}), dict)
    ):
        raise ValueError(_INVALID)
    tasks = data["tasks"]
    for name, task in tasks.items():
        if (
            not isinstance(task, dict)
            or _identifier(name) != task.get("task_id")
            or task.get("lifecycle") not in ("proposed", "admitted", "active", "closed")
            or task.get("validity") not in ("unverified", "verified", "stale", "invalid")
            or type(task.get("in_repair_frontier")) is not bool
            or type(task.get("lease_active", False)) is not bool
        ):
            raise ValueError(_INVALID)
    if any(not isinstance(key, str) or key not in tasks for key in data["ready"]):
        raise ValueError(_INVALID)
    if any(k not in tasks or type(v) is not bool for k, v in data.get("leases", {}).items()):
        raise ValueError(_INVALID)
    return data


def _dependents(tasks, blocked):
    downstream = {}
    for child, edges in blocked.items():
        if child not in tasks or not isinstance(edges, list):
            raise ValueError(_INVALID)
        for edge in edges:
            dep = edge.get("dep") if isinstance(edge, dict) else None
            if not isinstance(dep, str) or dep not in tasks or dep == child:
                raise ValueError(_INVALID)
            downstream.setdefault(dep, set()).add(child)
    return downstream


def candidates(data: dict) -> list[dict]:
    """Follow up on a repair once, instead of also chasing its blocked descendants."""
    view = _status(data)
    goal, tasks = view["goal"], view["tasks"]
    downstream = _dependents(tasks, view["blocked"])
    if view["goal_state"] == "CLOSED":
        return []
    ready = set(view["ready"])
    repairs, pending = [], []
    for name, task in sorted(tasks.items()):
        validity = task["validity"]
        if (
            task["lifecycle"] != "admitted"
            or task.get("lease_active")
            or view.get("leases", {}).get(name)
            or validity == "verified"
            or view["blocked"].get(name)
            or (validity == "stale" and not task["in_repair_frontier"])
            or (validity == "unverified" and name not in ready)
        ):
            continue
        zh = bool(re.search("[\u3400-\u9fff]", goal + name))
        question = _QUESTIONS[validity][0 if zh else 1].format(name)
        if zh:
            evidence = [
                f"目标 · {goal} · v{view['graph_version']}",
                f"任务 · {name} · {_ZH_STATUS[validity]}",
            ]
        else:
            evidence = [
                f"Goal · {goal} · v{view['graph_version']}",
                f"Task · {name} · {task['lifecycle']} / {validity}",
            ]
        if name in downstream:
            label = "受阻任务" if zh else "Blocked downstream"
            evidence.append(f"{label} · {min(downstream[name])}")
        target = pending if validity == "unverified" else repairs
        target.append(
            {"source_id": name, "intent": goal, "expectation": question, "evidence": evidence}
        )
    return repairs + pending
