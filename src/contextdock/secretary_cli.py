"""Small CLI surface for private recurring commitments."""


def _entry(command, required):
    if required:
        command.add_argument("title")
        command.add_argument("--request-id", help="Stable retry ID")
    else:
        command.add_argument("--title")
    command.add_argument("--why", required=required, help="What outcome matters and why")
    command.add_argument(
        "--next", required=required, help="Next step to carry forward until changed"
    )
    command.add_argument("--constraint", help="Boundaries that must survive handoffs")
    command.add_argument("--topic", help="Preference scope, defaults to title")
    command.add_argument("--goal-id", type=int, help="Link an active personal goal")
    if not required:
        command.add_argument("--unlink-goal", action="store_true")
    command.add_argument(
        "--at", required=required, help="First local appointment, YYYY-MM-DDTHH:MM"
    )
    command.add_argument("--zone", required=required, help="UTC, +08:00 or IANA zone")
    command.add_argument(
        "--every", required=required, choices=("hour", "day", "week", "month", "year")
    )
    command.add_argument(
        "--policy",
        choices=("brief", "remind", "adaptive", "review"),
        help="Private digest, local reminder, learned delivery or explicit owner review",
    )


def register(commands):
    p = commands.add_parser(
        "secretary", help="Keep long-running intentions, preferences and private reviews"
    )
    subs = p.add_subparsers(dest="operation", required=True)
    from . import quiet_cli

    quiet_cli.register(subs)
    _entry(
        subs.add_parser("track", allow_abbrev=False, help="Authorize a recurring private review"),
        True,
    )
    subs.add_parser("list", help="Current intentions and recent reviews")
    subs.add_parser("focus", help="Pick one decision for the owner, or stay quiet")
    view = subs.add_parser("show", help="Review the timeline, constraints and evidence")
    view.add_argument("id", type=int)
    view.add_argument("--before", type=int, help="Older reviews below this cursor")
    from .secretary_recall import STATUSES

    subs.add_parser(
        "recap", help="Recover the current mandate and distinguish superseded decisions"
    ).add_argument("id", type=int)
    mark = subs.add_parser(
        "checkpoint", allow_abbrev=False, help="Record a milestone, outcome and the next step"
    )
    mark.add_argument("id", type=int)
    mark.add_argument("--revision", type=int, required=True)
    mark.add_argument("--status", choices=STATUSES, required=True)
    mark.add_argument("--outcome", required=True)
    mark.add_argument("--evidence", help="Private reference for this observation")
    mark.add_argument("--next", help="Required except when completed")
    mark.add_argument("--why", help="New reason, required only for changed")
    for op in ("revise", "pause", "resume", "finish", "stop", "ack"):
        cmd = subs.add_parser(
            op,
            allow_abbrev=False,
            help="Acknowledge a private review" if op == "ack" else f"{op.title()} an intent",
        )
        cmd.add_argument("id", type=int)
        cmd.add_argument("--revision", type=int, required=True)
        if op == "revise":
            _entry(cmd, False)
        if op == "ack":
            cmd.add_argument("--review-id", type=int, required=True)
    cmd = subs.add_parser(
        "choose", allow_abbrev=False, help="Record one owner choice with an evidence ID"
    )
    cmd.add_argument("topic")
    cmd.add_argument("value", help="remind, brief or another owner preference")
    cmd.add_argument("--source", required=True, help="Distinct evidence ID within this topic")
    cmd.add_argument(
        "--explicit", action="store_true", help="Owner's standing preference until changed"
    )
    subs.add_parser("preference", help="View support, agreement and reversals").add_argument(
        "topic"
    )
    cmd = subs.add_parser(
        "forget-preference", help="Remove this topic's choice history or one vote"
    )
    cmd.add_argument("topic")
    cmd.add_argument("--source")
    subs.add_parser("tick", help="Review due intentions once and advance their schedules")
    subs.add_parser("run", help="Check continuously while the process is running").add_argument(
        "--interval", type=int, default=30, help="Seconds between checks (5–3600)"
    )


def run(args):
    import json
    import time
    from contextlib import closing

    from . import assistant, secretary, vault

    if getattr(args, "explicit_project", False) or vault.exists(args.home):
        raise ValueError("Use the standalone personal workspace without an encrypted vault.")
    with closing(assistant.workspace(None, args.home)) as store:
        op = args.operation
        if op == "quiet":
            from . import quiet_cli

            return quiet_cli.run(store, args)
        if op == "tick":
            return secretary.tick(store)
        if op == "run":
            if not 5 <= args.interval <= 3600:
                raise ValueError("Use an interval of 5 to 3600 seconds")
            while True:
                result = secretary.tick(store)
                if result["reviews"]:
                    print(json.dumps(result, ensure_ascii=False), flush=True)
                time.sleep(args.interval)
        if op == "focus":
            return {"focus": secretary.overview(store, prioritize=True).get("focus")}
        if op == "recap":
            return secretary.recap(store, args.id)
        if op == "preference":
            return secretary.preference(store, args.topic)
        if op == "forget-preference":
            return secretary.forget_preference(store, args.topic, source=args.source)
        states = {"pause": "paused", "resume": "active", "finish": "done", "stop": "stopped"}
        if op in states:
            return secretary.change(store, args.id, args.revision, state=states[op])
        key = f"secretary_{op}"
        data = {k: v for k, v in vars(args).items() if k in secretary.FIELDS[key] and v is not None}
        if getattr(args, "unlink_goal", False):
            if "goal_id" in data:
                raise ValueError("Choose --unlink-goal or --goal-id")
            data["goal_id"] = None
        return secretary.web(store, key, data)
