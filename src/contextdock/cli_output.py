"""Opt-in presentation helpers. Canonical timestamps and wire values stay intact."""

from datetime import datetime

from .errors import MemoryVersionConflict, describe_error
from .store import TaskVersionConflict

_TIMES = {
    "created_at",
    "updated_at",
    "valid_until",
    "due_at",
    "completed_at",
    "sent_at",
    "check_at",
}


def local_times(item):
    if isinstance(item, list):
        return [local_times(value) for value in item]
    if not isinstance(item, dict):
        return item
    result = {k: local_times(v) for k, v in item.items()}
    for key in _TIMES.intersection(item):
        value = item[key]
        if isinstance(value, str):
            try:
                instant = datetime.fromisoformat(value)
                if instant.tzinfo is not None:
                    result.setdefault(key + "_local", instant.astimezone().isoformat())
            except (ValueError, OverflowError, OSError):
                continue
    return result


def failure(error, zh):
    from .attention import WatchVersionConflict

    details = {"message": describe_error(error, zh)}
    if isinstance(error, TaskVersionConflict):
        details.update(
            code="task_changed",
            task_id=error.task_id,
            revision=error.revision,
            task_version=error.task_version,
        )
    elif isinstance(error, MemoryVersionConflict):
        details.update(
            code="memory_changed",
            memory_id=error.memory_id,
            current_revision=error.current_revision,
        )
    elif isinstance(error, WatchVersionConflict):
        details.update(
            code="watch_changed",
            watch_id=error.watch_id,
            current_revision=error.current_revision,
        )
    else:
        details["code"] = "invalid_request" if isinstance(error, ValueError) else "storage_error"
    return {"ok": False, "error": details}
