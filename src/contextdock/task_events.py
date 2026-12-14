"""Identify automatic status changes in journals without a task ID column on notes."""

import re


def task_for_event(note, tasks_by_id):
    """Recognize local status notes by their complete template, ID, title and files."""
    if note["kind"] != "progress" or note.get("origin"):
        return None
    match = re.fullmatch(
        r"Task #([1-9][0-9]{0,18}) (?:opened|open|claimed|done|"
        r"(?:assigned|dispatched) to [\w.@-]{1,64}) · (.+)",
        note["body"],
        re.DOTALL,
    )
    task = match and tasks_by_id.get(int(match[1]))
    if not task or note["id"] > task["revision"] or note["files"] != task["files"]:
        return None
    title = task["title"]
    if task["summary"] and note["id"] == task["revision"]:
        title += "\n" + task["summary"]
    return task if match[2] == title else None
