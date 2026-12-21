"""Bring a reviewed snapshot into the private assistant without a live connector."""

import hashlib
import hmac
import json
import math
import re
from pathlib import Path

from . import attention, memory_lifecycle, personal
from .docthinker_bridge import _hash, _identifier, _text

_LIMIT = 2 * 1024 * 1024
_NAMES = {"workplace": "WorkplaceThinker", "horizon": "LongHorizonOS"}


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Repeated JSON key")
    return obj


def _finite(number):
    value = float(number)
    if not math.isfinite(value):
        raise ValueError("Invalid number")
    return value


def _load(source, path):
    from . import attention_horizon, attention_workplace

    file = Path(path)
    if not file.is_file() or file.stat().st_size > _LIMIT:
        raise ValueError("Choose a local JSON export up to 2 MiB")
    with file.open("rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Export exceeds 2 MiB")
    try:
        data = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=_unique,
            parse_constant=_finite,
            parse_float=_finite,
        )
        if not isinstance(data, dict):
            raise TypeError
        items = (attention_workplace if source == "workplace" else attention_horizon).candidates(
            data
        )
    except (ValueError, RecursionError, TypeError, KeyError, OverflowError) as exc:
        raise ValueError(f"Cannot read this {_NAMES[source]} export. Check its format.") from exc
    return hashlib.sha256(raw).hexdigest(), items


def _candidate(source, item, check_at):
    ident = _identifier(item["source_id"])
    facts = [_text(line, "source evidence", 300) for line in item["evidence"]]
    if not 1 <= len(facts) <= 4:
        raise ValueError("Expected 1 to 4 source references")
    # Never shorten a quotation mid-sentence. Show the exact note and count
    # of omitted sources so a user can decline incomplete provenance.
    note = f"{_NAMES[source]} · Snapshot / 快照 · {ident}"
    included = 0
    for line in facts:
        if len(note) + len(line) + 1 > 500:
            break
        note += "\n" + line
        included += 1
    return {
        "source_id": ident,
        "intent": _text(item["intent"], "intent", 160),
        "expectation": _text(item["expectation"], "expectation", 300),
        "check_at": check_at,
        "memory_note": _text(note, "memory", 500),
        "omitted_references": len(facts) - included,
    }


def intake(store, *, source, path, check_at, source_id=None, confirm=None):
    """Bind approval to this file, item, time, destination and exact visible content."""
    if source not in _NAMES or store.agent != "phone":
        raise ValueError("Choose a supported source and a private assistant")
    check_at = attention._when(check_at)
    file_hash, items = _load(source, path)
    target = {
        "space": store.workspace_id,
        "vault": store.vault is not None,
        "attached": not store.isolated,
    }
    options = []
    seen = set()
    for item in items:
        key = _identifier(item["source_id"])
        if key in seen:
            raise ValueError("Ambiguous duplicate source ID")
        seen.add(key)
        if source_id is not None and key != source_id:
            continue
        fields = _candidate(source, item, check_at)
        options.append({**fields, "digest": _hash(["watch-v1", source, file_hash, target, fields])})
    if source_id is not None and not options:
        raise ValueError("No eligible item with this source ID")
    if confirm is None:
        return {"preview": True, "source": source, "target": target, "items": options}
    choice = next(
        (
            o
            for o in options
            if isinstance(confirm, str)
            and re.fullmatch("[0-9a-f]{64}", confirm)
            and hmac.compare_digest(confirm, o["digest"])
        ),
        None,
    )
    if choice is None:
        raise ValueError("Preview changed or does not match. Review this export again.")
    # Content-based keys make retries independent of unrelated changes in a fresh export.
    body = choice["memory_note"]
    key = "watch-source-" + _hash([source, choice["source_id"], body])
    request = "watch-intake-" + _hash([key, choice["intent"], choice["expectation"], check_at])
    with personal._private(store, write=True) as db:
        saved = personal._remember(db, body=body, request_id=key)
        memory = memory_lifecycle.active(db, [saved["id"]])
        if not memory or memory[0]["body"] != body or memory[0]["revision"] != 1:
            raise ValueError("Source memory changed. Review the saved record instead.")
        reference = {"id": saved["id"], "revision": 1}
        values = attention._values(
            choice["intent"], choice["expectation"], check_at, None, reference
        )
        return attention._create(db, request, values)
