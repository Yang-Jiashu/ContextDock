"""Evidence for low-risk attention preferences. No model output is treated as a vote."""

from collections import Counter
from datetime import datetime, timedelta

from . import personal
from .stream_perspective import facets


def _patterns(votes, grouped):
    """Compare independent dates between years, with pointers to source records."""
    by_year = {}
    evidence = {}
    for vote in votes:
        day = vote["at"][:10]
        if day in evidence:
            continue
        evidence[day] = vote["source"]
        by_year.setdefault(day[:4], []).append(day)
    previous = None
    patterns = []
    for year in sorted(by_year):
        days = by_year[year]
        unique = {day: next(iter(grouped[day])) for day in days if len(grouped[day]) == 1}
        counts = Counter(unique.values())
        leading, support = counts.most_common(1)[0] if counts else (None, 0)
        enough = support >= 3 and support * 4 >= len(days) * 3
        signal = "insufficient"
        if enough:
            if previous is None:
                signal = "first"
            else:
                signal = "consistent" if previous == leading else "shift"
            previous = leading
        examples = [evidence[day] for day, value in unique.items() if value == leading][:3]
        patterns.append(
            {
                "year": year,
                "leading": leading if enough else None,
                "days": len(days),
                "support": support,
                "conflicted": len(days) - len(unique),
                "signal": signal,
                "evidence": examples if enough else [],
            }
        )
    return patterns


def profile(db, topic, now):
    # ID order protects the latest instruction across clock changes. A
    # future-dated replacement suspends automatic alerts until the clock
    # catches up, rather than silently reverting to an old instruction.
    votes = []
    explicit = None
    active = {}
    latest_at = None
    if personal._exists(db, "secretary_choices"):
        floor = 0
        if personal._exists(db, "secretary_choice_floor"):
            row = db.execute(
                "SELECT through_id FROM secretary_choice_floor WHERE topic=?", (topic,)
            ).fetchone()
            floor = row[0] if row else 0
        order = db.execute(
            "SELECT id,at FROM secretary_choices WHERE topic=? AND explicit=1 AND id>? ORDER BY id DESC LIMIT 1",
            (topic, floor),
        ).fetchone()
        stamp = now.isoformat()
        eligible = not order or order["at"] <= stamp
        for row in db.execute(
            "SELECT id,value,source,at,explicit FROM secretary_choices WHERE topic=? AND at<=? ORDER BY at DESC,id DESC",
            (topic, stamp),
        ):
            vote = dict(row)
            ident = vote.pop("id")
            votes.append(vote)
            if eligible and ident > floor:
                latest_at = latest_at or vote["at"]
                active.setdefault(vote["at"][:10], set()).add(vote["value"])
                if order and ident == order["id"]:
                    explicit = vote
    # Stream feedback is revocable. Read it in place, don't cache private rows
    # or re-interpret 'useful' as permission to interrupt someone.
    feedback = []
    if personal._exists(db, "stream_feedback"):
        feedback = [
            dict(v)
            for v in db.execute(
                "SELECT action,at FROM stream_feedback WHERE topic=? ORDER BY id DESC LIMIT 100",
                (topic,),
            )
            if datetime.fromisoformat(v["at"]) <= now
        ]
    grouped = {}
    years = {}
    for v in votes:
        grouped.setdefault(v["at"][:10], set()).add(v["value"])
        years.setdefault(v["at"][:4], Counter())[v["value"]] += 1
    daily = [next(iter(s)) if len(s) == 1 else None for s in active.values()]
    recent = daily[:5]
    observed = Counter(v["value"] for v in votes)
    origin = "unknown"
    confidence = 0.0
    value = None
    if explicit:
        origin = "explicit"
        confidence = 1.0
        value = explicit["value"]
    elif daily:
        candidate = recent[0]
        if len(recent) >= 3 and candidate is not None and all(s == candidate for s in recent[:3]):
            origin = "inferred"
            value = candidate
            # Confidence is agreement over recent distinct dates, not a
            # probability of the user's mental state.
            confidence = round(recent.count(candidate) / max(len(recent), 4), 2)
        elif len(set(recent)) > 1 or candidate is None:
            origin = "changing"
    stale = bool(
        latest_at and not explicit and now - datetime.fromisoformat(latest_at) > timedelta(days=180)
    )
    recent_votes = [
        f["action"] for f in feedback if now - datetime.fromisoformat(f["at"]) <= timedelta(days=30)
    ][:3]
    quiet = len(recent_votes) >= 2 and all(
        v in ("snooze", "dismiss", "reject") for v in recent_votes[:2]
    )
    return {
        "topic": topic,
        "origin": origin,
        "value": value,
        "confidence": confidence,
        "evidence_count": len(votes),
        "distinct_days": len(grouped),
        "patterns": _patterns(votes, grouped),
        "years": {year: dict(counts) for year, counts in years.items()},
        "observed": dict(observed),
        "stale": stale,
        "feedback": dict(Counter(recent_votes)),
        "prefer_quiet": quiet,
        "evidence": votes[:12],
        "explicit": explicit,
        "possible_change": bool(
            value
            and len(recent) >= 3
            and recent[0]
            and all(v == recent[0] for v in recent[:3])
            and recent[0] != value
        ),
    }


def perspective(intent):
    """Return source-labelled cues, not diagnoses or instructions."""
    return [{"field": k, "cue": cue} for k in ("why", "constraint") for cue in facets(intent[k])]


def decide(intent, preference):
    policy = intent["policy"]
    if policy == "review":
        return "review", "owner_review_required"
    if policy != "adaptive":
        return policy, "standing_instruction"
    if preference["origin"] != "explicit":
        if preference["prefer_quiet"]:
            return "brief", "recent_dismissals"
        if preference["stale"] or preference["origin"] != "inferred":
            return "brief", "insufficient_or_changing_evidence"
    value = preference["value"]
    if value in ("remind", "brief"):
        return value, preference["origin"]
    return "brief", "unknown_delivery_preference"
