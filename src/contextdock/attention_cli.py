"""Personal attention CLI. The existing Git watcher is a separate command."""


def register(commands):
    from . import __attention_version__

    command = commands.add_parser(
        "attention",
        help="Track expectations in the private personal assistant",
        description=(
            "Manage private watches. Uses your personal space unless --project DIR precedes "
            "attention. Use personal to receive alerts. Commands print private JSON to stdout."
        ),
        epilog=(
            'Example: contextdock attention create "Launch demo" --expect "Phone test recorded" '
            "--at 2030-09-01T09:00+08:00"
        ),
        allow_abbrev=False,
    )
    command.add_argument(
        "--vault", action="store_true", help="Unlock the existing personal vault in a terminal"
    )
    command.add_argument(
        "--version", action="version", version=f"ContextDock Attention {__attention_version__}"
    )
    actions = command.add_subparsers(dest="operation", required=True)
    actions.add_parser("list", help="List watches and current alert states")
    suggest = actions.add_parser("suggest", help="Find possible connections locally without saving")
    suggest.add_argument(
        "query", nargs="?", default="", help="Optional focus (up to 500 characters)"
    )
    intake = actions.add_parser(
        "intake",
        help="Review an exported WorkplaceThinker case or LongHorizonOS status",
        description="Preview proposed watches and private evidence notes. Re-run with one "
        "item's --confirm digest to save that watch and note together. No file monitoring.",
        allow_abbrev=False,
    )
    intake.add_argument("source", choices=["workplace", "horizon"])
    intake.add_argument("file", help="Local JSON export, up to 2 MiB")
    intake.add_argument("--at", required=True, help="Check time with UTC offset")
    intake.add_argument("--id", help="Show only a specific source ID")
    intake.add_argument("--confirm", metavar="DIGEST", help="Approve exactly one previewed item")
    create = actions.add_parser("create", help="Save a new watch", allow_abbrev=False)
    create.add_argument("intent", help="Your goal (up to 160 characters)")
    create.add_argument("--request-id", help="Stable key for safe retries, generated if omitted")
    update = actions.add_parser(
        "update",
        help="Replace a watch and its links",
        description="Replace the full watch. Omitted --step and --memory links are removed.",
        allow_abbrev=False,
    )
    update.add_argument("--intent", required=True, help="Your goal (up to 160 characters)")
    for op in (create, update):
        op.add_argument("--expect", required=True, help="Expected evidence (up to 300 characters)")
        op.add_argument(
            "--at", required=True, help="Check time with UTC offset, e.g. 2030-09-01T09:00+08:00"
        )
        op.add_argument(
            "--step",
            nargs=2,
            type=int,
            metavar=("GOAL_ID", "ITEM_ID"),
            help="Link an open goal step",
        )
        op.add_argument(
            "--memory",
            nargs=2,
            type=int,
            metavar=("ID", "REVISION"),
            help="Link the reviewed revision of an active personal memory",
        )
    show = actions.add_parser("show", help="Review a watch, its revision and evidence")
    show.add_argument("watch_id", type=int)
    operations = {
        "pause": "Pause checks",
        "resume": "Resume a paused watch",
        "snooze": "Check again later",
        "resolve": "Mark the expectation as met",
        "dismiss": "Stop tracking an expectation that no longer matters",
        "delete": "Remove a watch",
    }
    for name in ("update", *operations):
        op = (
            update
            if name == "update"
            else actions.add_parser(name, help=operations[name], allow_abbrev=False)
        )
        op.add_argument("watch_id", type=int)
        op.add_argument(
            "--revision", type=int, required=True, help="Current watch revision from attention show"
        )
        if name == "snooze":
            op.add_argument("--until", required=True, help="Future ISO time including UTC offset")


def _workspace(args):
    from . import assistant, vault

    explicit = getattr(args, "explicit_project", False)
    if args.vault:
        import sys

        from .cli import _passphrase

        if explicit:
            raise ValueError("An encrypted personal space cannot use --project")
        if not sys.stdin or not sys.stdin.isatty():
            raise ValueError("Open a terminal to unlock your personal vault.")
        return vault.open_workspace(args.home, _passphrase(args.lang, confirm=False, vault=True))
    if not explicit and vault.exists(args.home):
        raise ValueError("An encrypted space exists. Use attention --vault to unlock it.")
    return assistant.workspace(args.project if explicit else None, args.home)


def run(args):
    from contextlib import closing
    from uuid import uuid4

    from . import attention

    with closing(_workspace(args)) as store:
        if args.operation == "intake":
            from .attention_intake import intake

            return intake(
                store,
                source=args.source,
                path=args.file,
                check_at=args.at,
                source_id=args.id,
                confirm=args.confirm,
            )
        if args.operation == "list":
            return {"watches": attention.list_watches(store)}
        if args.operation == "show":
            return attention.detail(store, watch_id=args.watch_id)
        if args.operation == "suggest":
            from .attention_links import suggest

            return {"suggestions": suggest(store, query=args.query)}
        if args.operation in ("create", "update"):
            fields = {
                "intent": args.intent,
                "expectation": args.expect,
                "check_at": args.at,
                "step": {"goal_id": args.step[0], "item_id": args.step[1]} if args.step else None,
                "memory": {"id": args.memory[0], "revision": args.memory[1]}
                if args.memory
                else None,
            }
            if args.operation == "create":
                key = uuid4().hex if args.request_id is None else args.request_id
                return attention.create(store, request_id=key, **fields)
            return attention.edit(
                store, watch_id=args.watch_id, expected_revision=args.revision, **fields
            )
        return attention.act(
            store,
            watch_id=args.watch_id,
            expected_revision=args.revision,
            action=args.operation,
            until=getattr(args, "until", None),
        )
