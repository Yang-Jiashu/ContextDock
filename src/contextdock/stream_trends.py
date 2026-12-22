"""Local, paired comparisons on one authorized topic, before excerpt selection.

Categorical observations use {"entity":"…","fields":{"name":"value"}} and
measurements use {"metric":"…","value":123,"unit":"…"}. These are objects
inside the connected record's text. Keep identity, dates and version lineage
local. Only short descriptive statistics are suitable for a model request.
"""

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal

_LABEL = re.compile(r"[\w][\w ./+%()-]{0,27}")
_POINT = re.compile(r"([\w][\w /()-]{1,27}?)\s+(-?\d{1,12}(?:\.\d{1,6})?)\s+([\w%‰/]{1,10})[。.]?")
_NUMBER = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,6})?")
_FORWARDED = re.compile(r"转发|转载|二次引用|\b(?:fwd?|forwarded|reposted)\b", re.IGNORECASE)


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Conflicting field names")
    return result


def _parse(text):
    # Older exports used "name ｜ note.{'field': 'choice'}". Only accept an
    # unambiguous flat string map. Never evaluate Python expressions or escapes.
    try:
        if text.startswith("{"):
            result = json.loads(text, object_pairs_hook=_object)
            if "entity" in result and "fields" in result and "metric" not in result:
                return result["entity"], result["fields"], None
            if "metric" in result and "value" in result and "entity" not in result:
                return None, None, (result["metric"], str(result["value"]), result.get("unit", ""))
        else:
            name, sep, rest = text.partition("｜")
            if sep and "{" in rest:
                fields = rest[rest.index("{") :]
                if "'" in fields and '"' not in fields and "\\" not in fields:
                    fields = fields.replace("'", '"')
                return name.strip(), json.loads(fields, object_pairs_hook=_object), None
            if point := _POINT.fullmatch(text):
                return None, None, point.groups()
    except (ValueError, RecursionError):
        pass
    return None, None, None


def _label(s):
    return isinstance(s, str) and s == s.strip() and _LABEL.fullmatch(s)


def _cohort(field, entities):
    # Compare first and last independent observation dates for the *same*
    # subjects. Discard a whole field if any same-day reports conflict.
    pairs = [sorted(series.items()) for series in entities.values() if len(series) >= 2]
    if len(pairs) < 3 or max(p[0][0] for p in pairs) >= min(p[-1][0] for p in pairs):
        return None
    transitions = Counter((p[0][1][0], p[-1][1][0]) for p in pairs)
    before = Counter(p[0][1][0] for p in pairs)
    after = Counter(p[-1][1][0] for p in pairs)
    labels = sorted(before.keys() | after.keys(), key=lambda k: (-before[k], -after[k], k))
    if before == after or len(labels) > 4:
        return None
    src, dst = min(
        ((a, b) for a, b in transitions if a != b),
        key=lambda move: (-transitions[move], move),
    )
    moved = transitions[src, dst]
    counts = "，".join(f"{k} {before[k]}→{after[k]}" for k in labels)
    return {
        "kind": "cohort",
        "field": field,
        "count": len(pairs),
        "before": dict(before),
        "after": dict(after),
        "summary": f"{field}（{len(pairs)} 个配对对象，首次→末次）{counts}。其中 {moved} 个由{src}转为{dst}。",
        "_support": sorted(ref for p in pairs for _, (_, ref) in p),
    }


def _metric(field, dates):
    if len(dates) < 3:
        return None
    points = [dates[d] for d in sorted(dates)]
    if len({unit for (_, unit), _ in points}) != 1:
        return None
    first, unit = points[0][0]
    last = points[-1][0][0]
    if first == last:
        return None
    suffix = ""
    if first > 0 and last >= 0 and unit not in {"%", "‰"}:
        percent = (last - first) * 100 / first
        rounded = round(percent, 2)
        if rounded:
            qualifier = "" if rounded == percent else "约"
            suffix = f"，{qualifier}{rounded:+f}".rstrip("0").rstrip(".") + "%"
    return {
        "kind": "metric",
        "field": field,
        "unit": unit,
        "count": len(points),
        "first": str(first),
        "last": str(last),
        "summary": f"{field}（{len(points)} 次，首末比较）{first:f}→{last:f} {unit}{suffix}。",
        "_support": sorted(ref for _, ref in points),
    }


def summarize(rows):
    """Compute changes, never predictions. Caller supplies current, in-scope versions."""
    cohorts = defaultdict(lambda: defaultdict(dict))
    measurements = defaultdict(dict)
    conflicts = set()
    topics = set()
    # Use the same representative for duplicate same-day values regardless
    # of connection order or the caller's chronology.
    for row in sorted(rows, key=lambda r: r["id"]):
        if row["role"] != "observation":
            continue
        topics.add(row["topic"].strip().casefold())
        if len(topics) > 1:
            return []
        text = row["text"].strip()
        if _FORWARDED.search(row["title"]) or _FORWARDED.match(text):
            continue
        name, fields, point = _parse(text)
        if not point and not (_label(name) and isinstance(fields, dict) and len(fields) <= 12):
            continue
        dt = row.get("dt") or datetime.fromisoformat(row["at"])
        if dt.utcoffset() is None:
            continue
        day = dt.astimezone(UTC).date()
        ref = (row["id"], row["version"])
        if point:
            title, number, unit = point
            if (
                not _label(title)
                or not _NUMBER.fullmatch(number)
                or not (isinstance(unit, str) and re.fullmatch(r"[\w%‰/]{0,10}", unit))
            ):
                continue
            key = (row["source"], title)
            value = (Decimal(number), unit)
            if measurements[key].setdefault(day, (value, ref))[0] != value:
                conflicts.add(key)
        else:
            for field, value in fields.items():
                if _label(field) and _label(value):
                    dates = cohorts[field][name]
                    if dates.setdefault(day, (value, ref))[0] != value:
                        conflicts.add(field)

    categories = []
    metrics = []
    for field in sorted(cohorts):
        if field not in conflicts and (trend := _cohort(field, cohorts[field])):
            categories.append(trend)
    # Avoid combining distinct reporters' measurements or emitting two
    # indistinguishable labels. Missing data is never taken as a zero.
    reporters = Counter(field for _, field in measurements)
    for key in sorted(measurements):
        if key in conflicts or reporters[key[1]] != 1:
            continue
        if trend := _metric(key[1], measurements[key]):
            metrics.append(trend)

    # Reserve a slot for each type before extra series. Bound the entire
    # contribution even when every connected record contains a new field.
    for group in (categories, metrics):
        group.sort(key=lambda trend: -trend["count"])
    result = []
    remaining = 440
    for trend in categories[:1] + metrics[:1] + categories[1:] + metrics[1:]:
        if len(trend["summary"]) <= remaining:
            result.append(trend)
            remaining -= len(trend["summary"])
        if len(result) == 3:
            break
    return result
