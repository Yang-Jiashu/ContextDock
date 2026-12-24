"""Private secretary controls on the host. A model is opt-in per check."""


def register(subs):
    q = subs.add_parser("quiet", help="Learn from connected records and manage private follow-ups")
    actions = q.add_subparsers(dest="action", required=True)
    for op, desc in [
        ("on", "Read authorized sources and learn from your responses"),
        ("off", "Pause learning and withdraw pending follow-ups"),
        ("forget", "Clear learning, feedback and grants, keeping original sources"),
        ("show", "See evidence, inferred interests, permissions and current decision"),
    ]:
        actions.add_parser(op, help=desc)
    for op in ("tick", "run"):
        cmd = actions.add_parser(
            op, help="Sync sources, check evidence and maintain approved follow-ups"
        )
        cmd.add_argument("--model", help="Optional model name on this computer only")
        cmd.add_argument("--port", type=int, default=18876)
        cmd.add_argument(
            "--limit", type=int, default=1, help="Max new model reviews per check (1–10)"
        )
        if op == "run":
            cmd.add_argument("--interval", type=int, default=60)
    fb = actions.add_parser("feedback", help="Correct a suggestion by its current evidence key")
    fb.add_argument("key")
    fb.add_argument("response", choices=("less", "useful", "snooze", "done"))
    actions.add_parser(
        "grant",
        help="Allow one undated local follow-up for 30 days. Devices with to-do access can see its topic and next step",
    ).add_argument("key")
    actions.add_parser("revoke", help="Withdraw permission and pending follow-up").add_argument(
        "id", type=int
    )


def run(store, args):
    import time

    from . import quiet, stream
    from .language import language

    op, lang = args.action, language(args.lang)
    if op in ("on", "off", "forget"):
        return quiet.configure(store, enabled=op == "on", forget=op == "forget")
    if op == "show":
        return quiet.overview(store, lang=lang)
    if op == "revoke":
        return quiet.revoke(store, args.id)
    if op == "feedback":
        return quiet.feedback(store, args.key, args.response)
    if op == "grant":
        return quiet.grant(store, args.key)
    if op == "run" and not 5 <= args.interval <= 3600:
        raise ValueError("Choose 5–3600 seconds")
    runner = quiet.review_mode(store, args.model, args.port) if op == "run" else None
    while True:
        stream.sync(store)
        result = quiet.tick(
            store, lang=lang, model=args.model, port=args.port, limit=args.limit, runner=runner
        )
        if op == "tick" or not result["enabled"]:
            return result
        time.sleep(args.interval)
