"""Resolve a specific wait from the live personal journal. No topic-wide mute."""

import re
import unicodedata


def is_owner(row):
    """Require journal provenance. A connected export cannot set its source kind."""
    key = row.get("key")
    if row.get("kind") != "personal" or not isinstance(key, str):
        return False
    if re.fullmatch(r"(?:turn|goal)-[1-9][0-9]*", key):
        return True
    # Imported DocThinker and reply-derived notes use a distinct key namespace.
    # Confirmed insight cards are findings and intake snapshots retain a prefix.
    return (
        bool(re.fullmatch(r"memory-[1-9][0-9]*", key))
        and row.get("title") in {"note", "decision"}
        and "· Snapshot / 快照" not in row.get("text", "")
    )


def _plain(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


_WAIT = re.compile(
    r"(?:我(?:在|正在|还在|又在|仍在|重新|继续|再次)等待?|"
    r"i(?:'m| am) (?:still |again )?waiting for (?:the )?)([\w -]{2,100})"
)
_RESOLVED = re.compile(
    r"(?:我(?:已经|已)?收到了?|我不再等待?|我(?:已|已经)?取消等待|"
    r"i (?:(?:have )?(?:already )?received|am no longer waiting for)"
    r" (?:the )?)([\w -]{2,100})"
    r"(?:,(?:(?:验收)?材料已归档|改(?:去|到)(?:工作群|项目群|群里)(?:跟进)?(?:,不再等邮件)?|"
    r"这项申请(?:已经|已)撤销))?"
)


def _item(row, pattern):
    """Use an entire first-person statement, including a literal topic and item."""
    match = pattern.fullmatch(_plain(row["text"]).removesuffix("。").removesuffix("."))
    if not match:
        return None
    topic = _plain(row["topic"])
    subject = match[1].strip()
    if not topic or not subject.startswith(topic):
        return None
    if topic == subject:
        return topic
    suffix = subject[len(topic) :]
    if topic.isascii() and not suffix.startswith(" "):
        return None
    item = suffix.strip().removeprefix("项目").removeprefix("的")
    return item if len(item) >= 2 else None


def resolved_waits(rows):
    """Map wait ID to correction ID for one chronological, active topic.

    Deliberately decline to infer a result when several waits overlap, two
    statements tie, a goal looks like a correction, or the user wrote again.
    The caller re-derives this from the current snapshot after every edit.
    """
    own = [r for r in rows if is_owner(r)]
    if len(own) < 2:
        return {}
    starts = [r for r in own if _item(r, _WAIT)]
    if len(starts) != 1:
        return {}
    start, end = starts[0], own[-1]
    if (
        own[-2] is not start
        or start["dt"] >= end["dt"]
        or (len(own) > 2 and start["dt"] <= own[-3]["dt"])
        or end["key"].startswith("goal-")
        or _plain(start["topic"]) != _plain(end["topic"])
        or _item(start, _WAIT) != _item(end, _RESOLVED)
    ):
        return {}
    return {start["id"]: end["id"]}


def resolved_mail_source(rows, resolved):
    """Only retire the gap for mail explicitly about the resolved item.

    The same project may have several inboxes or unrelated recurring updates.
    Require one mailbox and a matching subject or leading item label on every
    message, even when a cadence calculation samples just a few dates.
    """
    if not resolved:
        return None
    mail = [r for r in rows if r["kind"] == "mail"]
    if len({r["source"] for r in mail}) != 1:
        return None
    wait_id, confirmation_id = next(iter(resolved.items()))
    index = {r["id"]: r for r in rows}
    if index[confirmation_id]["dt"] <= mail[-1]["dt"]:
        return None
    item = _item(index[wait_id], _WAIT)
    for entry in mail:
        label = _plain(re.split(r"[:：\n]", entry["text"], 1)[0])
        if item not in {_plain(entry["topic"]), label}:
            return None
    return mail[0]["source"]
