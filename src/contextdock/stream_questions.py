"""Plan one decision review locally from the chronological stream_focus window."""

from datetime import datetime


def _topic(row):
    # select() has already resolved unambiguous links and normalized topic names.
    return (row.get("topic") or "").strip().casefold()


def _role(row):
    # A bare record is evidence only. Never infer an owner from quoted text.
    return row.get("role", "observation")


def _focus(batch):
    """Prefer a cue with same-topic evidence. With facts alone use the latest topic."""
    facts = [r for r in batch if _role(r) in {"observation", "receipt"}]
    topics = {_topic(r) for r in facts}
    topics.update(_topic(r) for r in batch if _role(r) == "scheduled")
    for role in ("personal", "reported"):
        for row in reversed(batch):
            topic = _topic(row)
            if _role(row) == role and topic and (not topics or topic in topics):
                return topic, row
    return _topic((facts or batch)[-1]), None


def decompose(batch):
    """Return chronological ID lists, never text, instructions or private lineage.

    Purpose is the latest direct statement or, failing that, an unverified cue.
    Older statements of that authority and previous observations form a baseline.
    The latest observation(s) and a measured gap are candidates for change, not
    claims of impact. Plans and explicit receipts have separate questions.
    Input is the bounded, oldest-first wire batch produced by stream_focus.select.
    """
    plan = {k: [] for k in ("purpose", "baseline", "change", "schedule", "resolution")}
    if not batch:
        return plan
    ids = [row["id"] for row in batch]
    if any(type(i) is not int for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Expected distinct integer evidence IDs")

    topic, cue = _focus(batch)
    rows = [r for r in batch if _topic(r) == topic]
    latest = next((r for r in reversed(rows) if _role(r) == "observation"), None)
    for row in rows:
        role = _role(row)
        if cue and role == _role(cue):
            key = "purpose" if row is cue else "baseline"
        elif role == "observation":
            # Simultaneous imports can be written with different timezone offsets.
            current = (
                row is latest
                or "cadence" in row
                or (
                    row.get("at")
                    and latest.get("at")
                    and datetime.fromisoformat(row["at"]) == datetime.fromisoformat(latest["at"])
                )
            )
            key = "change" if current else "baseline"
        elif role == "scheduled":
            key = "schedule"
        elif role == "receipt":
            key = "resolution"
        else:
            continue
        plan[key].append(row["id"])
    return plan
