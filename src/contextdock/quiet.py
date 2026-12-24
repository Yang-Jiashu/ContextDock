"""Attention learned from evidence, with user-controlled, local-only execution."""

import json
from datetime import datetime

from . import matters, personal, quiet_review, secretary, stream, stream_graph
from . import quiet_policy as policy

_NEXT = {
    "conflict": (
        "核对两份记录的适用范围，确认当前有效版本",
        "Compare the two scopes and verify which version applies",
    ),
    "absence": (
        "先查同步记录，再核对缺少的更新",
        "Check the source sync, then verify the missing update",
    ),
    "shift": (
        "核对原计划和近期投入，决定是否调整优先级",
        "Compare the plan with recent activity before changing priorities",
    ),
    "dependency": (
        "核对前置条件和负责人，再继续下一步",
        "Check the prerequisite and its owner before proceeding",
    ),
    "trend": ("对照前后两个时间段，核查变化的原因", "Compare both periods and check what changed"),
    "interest": ("继续观察", "Keep observing"),
}
_REASONS = {
    "scope": ("尚无法确认是你关注的具体事项。", "It may concern a different subject."),
    "pending": ("等待本地模型复核。", "Waiting for local review."),
    "learned": (
        "最近两次不同日期的类似变化，你都选择了少提醒。",
        "You asked for fewer similar notices on two different dates.",
    ),
    "model": (
        "本地模型未确认需要跟进，留在这里供核对。",
        "Local review did not confirm a need to act.",
    ),
    "brief": (
        "按你指定的偏好，仅供阅读。",
        "Your standing instruction is to prepare a brief only.",
    ),
    "budget": ("本轮不再置顶其他事项。", "Another decision has priority in this window."),
    "delegated": (
        "已按授权整理进一条本地待办。",
        "Handled in one private follow-up under your grant.",
    ),
    "stale": ("有来源无法更新，暂停判断。", "A source could not refresh. Decisions are paused."),
}


def _intents(db):
    if not personal._exists(db, "secretary_intents"):
        return []
    return [
        secretary._intent(r) | {"since": r["at"]}
        for r in db.execute("""SELECT i.*, h.at
      FROM secretary_intents i JOIN secretary_history h ON i.id=h.intent_id AND i.revision=h.revision""")
    ]


def _snapshot(db, now, lang):
    from .quiet_mind import discover

    records, votes, _ = stream._snapshot(db)
    items = {r["id"]: r for r in records}
    intents = _intents(db)
    by_id = {i["id"]: i for i in intents}
    edges = [
        {"source": a, "target": b, "relation": data["relation"]}
        for a, b, data, _ in stream_graph._semantic_links(db)
        if a in items and b in items
    ]
    decisions = discover(records, votes, intents, edges, now, lang=lang)
    events = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM quiet_events WHERE at<=? ORDER BY id DESC", (now.isoformat(),)
        )
    ]
    incomplete = bool(db.execute("SELECT 1 FROM stream_sources WHERE error=1 LIMIT 1").fetchone())
    rejected = set()
    if personal._exists(db, "stream_link_feedback"):
        for a, b, av, bv in db.execute("SELECT * FROM stream_link_feedback"):
            if (
                a in items
                and b in items
                and items[a]["version"] == av
                and items[b]["version"] == bv
            ):
                rejected.add((a, b))
    from .semantic import folded

    for c in matters.discover(records, now, rejected):
        topics = {folded(c["topic"])} | {folded(items[i]["topic"]) for i in c["evidence"]}
        targets = [i for i in intents if folded(i["topic"]) in topics]
        if len(targets) > 1 or (targets and targets[0]["state"] != "active"):
            continue
        if targets:
            c.update(intent_id=targets[0]["id"], revision=targets[0]["revision"])
        matters.describe(c, lang)
        decisions.append(c)
    settings = stream._settings(db)
    required = settings.get("quiet_reviewer")
    scope = policy.scope(db)
    cards = []
    for c in decisions:
        refs = c["evidence"]
        if any(a in refs and b in refs for a, b in rejected):
            continue
        intent = by_id.get(c["intent_id"])

        def versions(ids):
            return sorted((idx, items[idx]["version"]) for idx in ids)

        topic = c["topic"]
        epoch = [topic, c["kind"], c["intent_id"], c["revision"]]
        evidence = stream._hash([epoch, versions(refs), versions(c["signal"])])
        if "episode" in c:
            evidence = stream._hash([evidence, c["stage"], c["role"], c["episode"]])
        c["key"] = stream._hash([settings["quiet_session"], scope, evidence])
        # New owner notes can change support, but not revive a closed incident.
        c["signal_key"] = c["kind"] + ":" + stream._hash([epoch, versions(c["signal"] or refs)])
        c["sources"] = "," + ",".join(map(str, sorted({items[i]["source"] for i in refs}))) + ","
        if "episode" in c:
            c["signal_key"] = c["kind"] + ":" + c["episode"]
        else:
            c["next"] = _NEXT[c["kind"]][lang == "en"]
        c["quotes"] = [
            {
                "kind": items[i]["kind"],
                "at": items[i]["at"],
                "text": (items[i]["title"] + " · " + items[i]["text"])[:220],
                "id": i,
            }
            for i in refs
        ]
        c["anchor"] = (
            intent["next"]
            if intent
            else items[c["personal"][0]]["text"].removeprefix("user · ")[:160]
            if c["personal"]
            else None
        )
        c["todo_id"] = None
        check = db.execute(
            "SELECT model,verdict FROM quiet_checks WHERE evidence=?", (evidence,)
        ).fetchone()
        c["fingerprint"] = evidence
        c["verdict"] = check["verdict"] if check else "local"
        c["reviewer"] = check["model"] if check else None
        order = secretary.profile(db, topic, now)["explicit"]
        policy.evaluate(c, events, order["value"] if order else None, now)
        if c["policy"] == "budget":
            if required and c["reviewer"] != required:
                c.update(policy="pending")
            elif c["verdict"] == "local" and not c["aligned"]:
                c.update(policy="scope")
        if incomplete or (
            intent
            and (
                intent["policy"] == "review"
                or secretary._brief(db, intent, now)[1]
                or set(secretary.continuity(db, intent, now)["uncertainties"])
                & {"waiting", "blocked", "year_without_update", "owner_review"}
            )
        ):
            c.update(state="quiet", policy="stale" if incomplete else "owner")
        if "episode" in c:
            matters.prepare(c, lang)
        cards.append(c)
    cards.sort(
        key=lambda c: (
            -c["score"],
            c.get("due") or "~",
            -c["confidence"],
            c.get("observed", ""),
            c.get("episode", c["key"]),
        )
    )
    # Limit presentation after policy and deadline ordering. An off-screen
    # grant must still be reviewed and withdrawn only on real state changes.
    if len(cards) > 40:
        active = policy.active(db)
        cards = [c for c in cards if any(policy.applies(g, c) for g in active)][:40] + [
            c for c in cards if not any(policy.applies(g, c) for g in active)
        ][:40]
    return cards, items, by_id, events


def _ready(db, now, lang, *, write=False):
    if lang not in ("zh", "en"):
        raise ValueError("Choose zh or en")
    if not policy.enabled(db):
        return {
            "enabled": False,
            "paused": stream._settings(db).get("quiet") == "off",
            "rhythms": [],
            "cards": [],
            "focus": None,
            "grants": [],
            "history": [],
        }
    cards, _, intents, _ = _snapshot(db, now, lang)
    seen = matters.remember(db, cards, now, write)
    grants = []
    scope = policy.scope(db)
    for grant in policy.active(db):
        c = next((candidate for candidate in cards if policy.applies(grant, candidate)), None)
        stale = (
            not grant["since"] <= now.isoformat() < grant["until"]
            or grant["sources"] != scope
            or (grant.get("episode") and not c)
            or (
                grant["intent_id"] is not None
                and (
                    grant["intent_id"] not in intents
                    or intents[grant["intent_id"]]["revision"] != grant["revision"]
                )
            )
            or (c and (c["intent_id"], c["revision"]) != (grant["intent_id"], grant["revision"]))
        )
        if write and (stale or not c or c["policy"] != "budget" or not policy.grantable(c)):
            policy.withdraw(db, grant, now, revoke=bool(stale))
        if stale:
            continue
        grants.append({k: grant[k] for k in ("topic", "id", "until")})
        if c and c["policy"] == "budget" and policy.grantable(c):
            tid = (
                policy.follow_up(db, grant, c, now, lang)
                if write
                else (grant["todo_id"] if grant["signal"] == c["signal_key"] else None)
            )
            if tid:
                c.update(state="handled", todo_id=tid, policy="delegated")
    # Scheduled decisions and owner approvals remain above newly inferred interests.
    booked = False
    if intents:
        open_rows = [dict(r) for r in db.execute("SELECT * FROM secretary_reviews WHERE open=1")]
        booked = bool(secretary._focus(db, list(intents.values()), open_rows, now))
    previous = json.loads(stream._settings(db).get("quiet_last", "null"))
    focus = None
    current = next(
        (
            c
            for c in cards
            if previous and c["signal_key"] == previous[0] and c["policy"] == "budget"
        ),
        None,
    )
    within = previous and now - datetime.fromisoformat(previous[1]) < policy.DAY
    # Keep one stable lead for the day. At the next window, let the next
    # unseen question surface before repeating an unchanged one.
    candidates = [c for c in cards if c is not current] + ([current] if current else [])
    for c in candidates:
        if c["policy"] != "budget" or booked:
            continue
        if c is not current:
            if c.get("episode") in seen or c.get("attention") in seen:
                continue
            if within and c["kind"] != "conflict":
                if (
                    not c.get("due")
                    or c["score"] < 95
                    or not now < datetime.fromisoformat(c["due"]) <= now + policy.DAY
                ):
                    continue
                if current and current.get("due") and current["due"] <= c["due"]:
                    continue
            if (
                within
                and current
                and c["kind"] == "conflict"
                and current["kind"] == "conflict"
                and current["score"] >= c["score"]
            ):
                continue
        focus = c
        if c.get("due"):
            c["coinciding"] = [
                {"key": peer["key"], "topic": peer["topic"]}
                for peer in cards
                if peer is not c
                and peer.get("due") == c["due"]
                and peer["policy"] == "budget"
                and not (c.get("attention") and peer.get("attention") == c["attention"])
            ]
        c.update(state="focus", policy="decision")
        if write and (not previous or previous[0] != c["signal_key"]):
            if "episode" in c:
                matters.record(db, c, "shown", now)
            stream._set(db, "quiet_last", json.dumps([c["signal_key"], now.isoformat()]))
            policy.changed(db)
        break
    for card in cards:
        card["can_grant"] = policy.grantable(card) and not any(
            g["topic"] == card["topic"] for g in grants
        )
        if reason := _REASONS.get(card["policy"]):
            card["reason"] += " " + reason[lang == "en"]
        for key in ("sources", "signal_key", "fingerprint", "attention"):
            card.pop(key, None)
    history = [
        dict(r)
        for r in db.execute("SELECT topic,action,at FROM quiet_events ORDER BY id DESC LIMIT 20")
    ]
    return {
        "enabled": True,
        "paused": False,
        "rhythms": policy.rhythms(db, now),
        "cards": cards,
        "focus": focus,
        "grants": grants,
        "history": history,
    }


def overview(store, *, now=None, lang="zh"):
    with stream.transaction(store) as db:
        return _ready(db, secretary._time(now), lang)


def configure(store, *, enabled, now=None, forget=False):
    if type(enabled) is not bool or type(forget) is not bool or (forget and enabled):
        raise ValueError("Choose whether to learn from connected records.")
    now = secretary._time(now)
    with stream.transaction(store, True) as db:
        for stmt in policy.SCHEMA:
            db.execute(stmt)
        if not enabled:
            policy.reset(db, now, erase=forget)
        if enabled and not policy.enabled(db):
            import secrets

            stream._set(db, "quiet_session", secrets.token_hex(12))
        stream._set(db, "quiet", "on" if enabled else ("forgotten" if forget else "off"))
        policy.changed(db)
    return {"enabled": enabled}


def _pick(db, key, now):
    if policy.enabled(db) and isinstance(key, str):
        for card in _snapshot(db, now, "zh")[0]:
            if card["key"] == key:
                return card
    raise ValueError("Evidence changed or learning paused. Refresh before continuing.")


def grant(store, key, *, now=None):
    stream.sync(store)
    now = secretary._time(now)
    with stream.transaction(store, True) as db:
        c = _pick(db, key, now)
        if not policy.grantable(c):
            raise ValueError("Refresh the sources or review the commitment first.")
        for g in policy.active(db):
            if g["topic"] == c["topic"] or policy.applies(g, c):
                if g["until"] > now.isoformat():
                    raise ValueError("Revoke the current permission before granting another.")
                policy.withdraw(db, g, now, revoke=True)
        if len(policy.active(db)) >= 40:
            raise ValueError("At most 40 active permissions")
        until = (now + 30 * policy.DAY).isoformat()
        gid = db.execute(
            """INSERT INTO quiet_grants(topic,since,until,intent_id,revision,sources)
          VALUES(?,?,?,?,?,?)""",
            (c["topic"], now.isoformat(), until, c["intent_id"], c["revision"], policy.scope(db)),
        ).lastrowid
        if c.get("episode"):
            db.execute(policy.BINDINGS)
            db.execute("INSERT INTO quiet_bindings VALUES(?,?)", (gid, c["episode"]))
        policy.log(db, now, c, "grant")
        return {"id": gid, "topic": c["topic"], "until": until}


def revoke(store, grant_id, *, now=None):
    now = secretary._time(now)
    secretary._id(grant_id)
    with stream.transaction(store, True) as db:
        if policy.enabled(db):
            for g in policy.active(db):
                if g["id"] == grant_id:
                    policy.withdraw(db, g, now, revoke=True)
                    return {"revoked": grant_id}
        raise ValueError("No current permission")


def feedback(store, key, action, *, now=None):
    if action not in ("useful", "less", "snooze", "done"):
        raise ValueError("Unknown response")
    now = secretary._time(now)
    with stream.transaction(store, True) as db:
        c = _pick(db, key, now)
        policy.log(db, now, c, action)
        if (
            c.get("episode")
            and action in {"snooze", "useful"}
            and personal._exists(db, "quiet_transitions")
        ):
            db.execute(
                "DELETE FROM quiet_transitions WHERE episode IN (?,?) AND stage IN ('shown','group')",
                (c["episode"], c.get("attention")),
            )
        if action != "useful":
            for g in policy.active(db):
                if policy.applies(g, c):
                    policy.withdraw(db, g, now)
        return {"action": action, "key": key}


def review_mode(store, model, port):
    """Background workers wait for the requested reviewer. No unattended model calls."""
    with stream.transaction(store, True) as db:
        if not policy.enabled(db):
            raise ValueError("Enable discovery first.")
        if model is not None:
            stream._set(db, "quiet_reviewer", stream._hash([quiet_review.VERSION, model, port]))
        else:
            db.execute("DELETE FROM stream_settings WHERE name='quiet_reviewer'")
        policy.changed(db)
        runner = stream._settings(db)["quiet_generation"]
        stream._set(db, "quiet_runner", runner)
        return runner


def tick(store, *, now=None, lang="zh", model=None, port=None, limit=1, runner=None):
    """Refresh outside inference. Authorize and apply only inside a single write transaction."""
    clock = now
    now = secretary._time(now)
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Review 1 to 10 candidates")
    if lang not in ("zh", "en"):
        raise ValueError("Choose zh or en")
    eligible = ("budget", "model", "scope", "pending")
    batch = []
    with stream.transaction(store) as db:
        if not policy.enabled(db):
            return _ready(db, now, lang) | {"calls": 0}
        if runner is not None and runner != stream._settings(db).get("quiet_runner"):
            raise ValueError("The discovery session changed. Start a new foreground check.")
        if model is not None:
            cards, _, _, _ = _snapshot(db, now, lang)
            reviewer = stream._hash([quiet_review.VERSION, model, port])
            generation = stream._settings(db)["quiet_generation"]
            batch = [c for c in cards if c["policy"] in eligible and c["reviewer"] != reviewer][
                :limit
            ]
    answers = {}
    for c in batch:
        if answers:
            stream.sync(store)
        with stream.transaction(store) as db:
            if generation != stream._settings(db).get("quiet_generation") or not policy.enabled(db):
                raise ValueError("Permission changed during review. No action taken.")
            fresh, records, intents, _ = _snapshot(db, secretary._time(clock), lang)
            c = next((x for x in fresh if x["key"] == c["key"] and x["policy"] in eligible), None)
            if not c:
                raise ValueError("Evidence changed during review. No action taken.")
        answers[c["key"]] = quiet_review.review(
            c, records, intents.get(c["intent_id"]), model, port, now
        )
    if batch:
        stream.sync(store)
        now = secretary._time(clock)
    with stream.transaction(store, True) as db:
        if runner is not None and runner != stream._settings(db).get("quiet_runner"):
            raise ValueError("The discovery session changed. Start a new foreground check.")
        if batch:
            if generation != stream._settings(db).get("quiet_generation"):
                raise ValueError("Permission changed during review. No action taken.")
            current = {c["key"] for c in _snapshot(db, now, lang)[0] if c["policy"] in eligible}
            if not answers.keys() <= current:
                raise ValueError("Evidence changed during review. No action taken.")
            db.executemany(
                "INSERT OR REPLACE INTO quiet_checks VALUES(?,?,?,?)",
                [(c["fingerprint"], reviewer, answers[c["key"]], now.isoformat()) for c in batch],
            )
            db.execute(
                "DELETE FROM quiet_checks WHERE rowid NOT IN (SELECT rowid FROM quiet_checks ORDER BY rowid DESC LIMIT 512)"
            )
            policy.changed(db)
        return _ready(db, now, lang, write=True) | {"calls": len(answers)}


def web(store, op, data):
    lang = data.pop("lang")
    if lang not in ("zh", "en"):
        raise ValueError("Choose zh or en")
    if op == "secretary_quiet":
        return overview(store, lang=lang)
    if op == "secretary_quiet_set":
        configure(store, **data)
    elif op == "secretary_quiet_forget":
        configure(store, enabled=False, forget=True)
    elif op == "secretary_quiet_feedback":
        feedback(store, **data)
    elif op == "secretary_quiet_grant":
        grant(store, **data)
    elif op == "secretary_quiet_revoke":
        revoke(store, **data)
    return tick(store, lang=lang)
