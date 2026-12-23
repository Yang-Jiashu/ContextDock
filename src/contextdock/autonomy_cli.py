"""One-off, revocable delegation of a local work block."""


def register(commands):
    parser = commands.add_parser(
        "autonomy", help="Delegate a private focus block within explicit limits"
    )
    sub = parser.add_subparsers(dest="operation", required=True)
    grant = sub.add_parser(
        "grant", help="Plan and maintain one private to-do for an intent revision"
    )
    grant.add_argument("id", type=int, help="Active commitment ID")
    grant.add_argument("--revision", type=int, required=True)
    grant.add_argument(
        "--deadline", required=True, help="ISO timestamp with UTC offset, within 31 days"
    )
    grant.add_argument("--not-before", help="Optional ISO timestamp with UTC offset")
    grant.add_argument("--minutes", required=True, type=int, help="15–180 minutes")
    grant.add_argument("--window-start", default="09:00", help="Local HH:MM, default 09:00")
    grant.add_argument("--window-end", default="18:00", help="Local HH:MM, default 18:00")
    grant.add_argument("--priority", default=3, type=int, help="5 first, 1 last")
    grant.add_argument(
        "--calendar-free", action="store_true", help="Allow even without a connected calendar"
    )
    for op in ("revoke", "done"):
        sub.add_parser(
            op, help="Revoke the block" if op == "revoke" else "Mark the block done"
        ).add_argument("grant_id", type=int)
    sub.add_parser("tick", help="Sync sources and reconcile open delegations")
    sub.add_parser("list", help="Review private plans, limits and decision history")


def run(args):
    from contextlib import closing

    from . import assistant, autonomy, stream, vault

    if getattr(args, "explicit_project", False) or vault.exists(args.home):
        raise ValueError("Use a standalone personal workspace without an encrypted vault")
    with closing(assistant.workspace(None, args.home)) as app:
        if args.operation == "tick":
            stream.sync(app)
            return autonomy.tick(app)
        op = "autonomy_" + args.operation
        return autonomy.web(
            app,
            op,
            {
                name: getattr(args, name)
                for name in autonomy.FIELDS[op]
                if getattr(args, name) is not None
            },
        )
