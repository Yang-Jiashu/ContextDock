"""CLI for local source consent, review, feedback, and durable actions."""


def register(commands):
    p = commands.add_parser("stream", help="Connect local evidence and review personal insights")
    sub = p.add_subparsers(dest="operation", required=True)
    add = sub.add_parser(
        "connect", allow_abbrev=False, help="Preview a source; confirm ongoing access by digest"
    )
    add.add_argument(
        "kind",
        help="personal, jsonl, docs, calendar, mail, git, github, chat, history, agent, docthinker, workplace, horizon",
    )
    add.add_argument("path", nargs="?")
    add.add_argument("--confirm", help="Bind future reads of this location to the personal space")
    sub.add_parser("disconnect", help="Stop reading a source and erase its cache").add_argument(
        "source_id", type=int
    )
    sub.add_parser("sources", help="List connected local paths and health")
    sub.add_parser("graph", help="Read live topic and semantic links and their evidence")
    relate = sub.add_parser(
        "relate", allow_abbrev=False, help="Review ambiguous pairs with a local model. No actions"
    )
    relate.add_argument("--model", required=True)
    relate.add_argument(
        "--port", required=True, type=int, help="Local JSON Schema server on 127.0.0.1"
    )
    relate.add_argument("--limit", type=int, default=4, help="Pairs per cycle, 1–6")
    relate.add_argument(
        "--discover",
        action="store_true",
        help="Include nearby cross-source pairs without common words",
    )
    relate.add_argument("--force", action="store_true", help="Retry previous abstentions")
    relate.add_argument("--watch", action="store_true", help="Stay running to review new snapshots")
    relate.add_argument("--interval", type=int, default=60, help="Seconds between cycles, 10–3600")
    for mode in ("reject-link", "restore-link"):
        edge = sub.add_parser(mode, help="Dismiss a semantic link or undo a dismissal")
        edge.add_argument("source")
        edge.add_argument("target")
    sub.add_parser("clear-model-links", help="Remove locally inferred model links")
    sub.add_parser("sync", help="Refresh authorized snapshots once")
    sub.add_parser(
        "perspective", help="Inspect recent goals, changes and trend evidence locally"
    ).add_argument("--topic")
    sub.add_parser("list", help="Rank actionable changes with evidence IDs")
    sub.add_parser("show", help="Read an insight and its evidence").add_argument("key")
    sub.add_parser("keep", help="Save a finding as independent private memory").add_argument("key")
    feedback = sub.add_parser("feedback", help="Give feedback or close a suggestion")
    feedback.add_argument("key")
    feedback.add_argument(
        "action", choices=("useful", "dismiss", "snooze", "done", "confirm", "reject")
    )
    config = sub.add_parser(
        "configure",
        allow_abbrev=False,
        help="Manage editable mobile access and optional quiet alerts",
    )
    config.add_argument(
        "--mobile",
        choices=("on", "off"),
        help="Allow ALL editable personal sessions to see evidence and authorize local plans",
    )
    config.add_argument(
        "--alerts",
        choices=("on", "off"),
        help="At most one proactive alert per 24 hours, needs mobile access and push",
    )
    plan = sub.add_parser(
        "plan", allow_abbrev=False, help="Preview a local action plan before approval"
    )
    plan.add_argument("key")
    plan.add_argument("action", choices=("brief", "calendar", "mail", "todo", "prepare"))
    plan.add_argument("--due-at", help="Calendar time with explicit UTC offset")
    plan.add_argument(
        "--confirm", help="Approve a matching preview digest for background execution"
    )
    sub.add_parser("plans", help="Check progress, verification and audit history")
    for op in ("cancel", "forget"):
        sub.add_parser(op, help=f"{op.title()} a local plan").add_argument("plan_id", type=int)
    for op in ("review", "run"):
        action = sub.add_parser(
            op,
            allow_abbrev=False,
            help="Ask a loopback model now"
            if op == "review"
            else "Monitor changes and advance approved plans",
        )
        action.add_argument(
            "--model",
            required=op == "review",
            help="Check applicability, then draft if needed (up to two calls to one local JSON Schema model)",
        )
        action.add_argument("--port", type=int, help="Port on 127.0.0.1 for /v1/chat/completions")
        if op == "run":
            action.add_argument(
                "--once", action="store_true", help="Single poll and one step per plan"
            )
            action.add_argument(
                "--interval", type=int, default=30, help="Seconds between checks (5–3600)"
            )
        else:
            action.add_argument("--force", action="store_true", help="Reconsider the same evidence")


def run(args):
    import json
    import time
    from contextlib import closing

    from . import assistant, stream, stream_actions, vault
    from .language import language

    if getattr(args, "explicit_project", False) or vault.exists(args.home):
        raise ValueError(
            "Use a standalone personal space. Streams cannot run inside a project or encrypted vault."
        )
    lang = language(args.lang)
    op = args.operation
    with closing(assistant.workspace(None, args.home)) as store:
        if op == "connect":
            return stream.connect(store, args.kind, args.path, args.confirm)
        if op == "disconnect":
            return stream.disconnect(store, args.source_id)
        if op == "sources":
            return {"sources": stream.sources(store, paths=True)}
        if op == "configure":
            return stream.configure(store, mobile=args.mobile, alerts=args.alerts)
        if op in ("reject-link", "restore-link", "clear-model-links"):
            from . import stream_graph

            if op == "clear-model-links":
                return stream_graph.clear_model(store)
            action = stream_graph.reject if op == "reject-link" else stream_graph.restore
            return action(store, args.source, args.target)
        if op == "relate":
            from . import link_review

            if not 10 <= args.interval <= 3600 or (args.watch and args.force):
                raise ValueError(
                    "Use an interval of 10–3600 seconds. Use --force only for one pass"
                )
            if not 1 <= args.limit <= 6 or not 1024 <= args.port <= 65535:
                raise ValueError("Use 1–6 pairs and a loopback port of 1024–65535")
            while True:
                stream.sync(store)
                try:
                    result = link_review.review(
                        store,
                        model=args.model,
                        port=args.port,
                        limit=args.limit,
                        force=args.force,
                        discover=args.discover,
                    )
                except (ValueError, OSError):
                    if not args.watch:
                        raise
                    result = {"error": "Review deferred. Check the local model and retry."}
                if not args.watch:
                    return result
                print(json.dumps(result), flush=True)
                time.sleep(args.interval)
        if op == "graph":
            from . import stream_graph

            return stream_graph.snapshot(store)
        if op == "sync":
            return {"sources": stream.sync(store)}
        if op == "perspective":
            from datetime import UTC, datetime

            from . import stream_perspective

            with stream.transaction(store) as db:
                records, _, _ = stream._snapshot(db)
            return {
                "perspectives": stream_perspective.explain(
                    records, datetime.now(UTC), topic=args.topic
                )
            }
        if op == "list":
            return {"insights": stream.insights(store, lang)}
        if op == "show":
            return stream.detail(store, args.key, lang)
        if op == "feedback":
            return stream.feedback(store, args.key, args.action)
        if op == "keep":
            return stream.keep(store, args.key, lang)
        if op == "plan":
            return stream.plan(store, args.key, args.action, args.due_at, lang, args.confirm)
        if op == "plans":
            return {"plans": stream_actions.plans(store)}
        if op in ("cancel", "forget"):
            return getattr(stream_actions, op)(store, args.plan_id)
        if (args.model is None) != (args.port is None):
            raise ValueError("Specify both --model and --port")
        if op == "review":
            stream.sync(store)
            return stream.review(
                store, model=args.model, port=args.port, lang=lang, force=args.force
            )
        if not 5 <= args.interval <= 3600:
            raise ValueError("Choose an interval between 5 and 3600 seconds")
        while True:
            try:
                result = stream.cycle(store, model=args.model, port=args.port, lang=lang)
                if args.once:
                    return result
                print(
                    json.dumps(
                        {
                            "sources": len(result["sync"]),
                            "errors": sum("error" in x for x in result["sync"]),
                            "steps": len(result["steps"]),
                            "reviewed": "review" in result,
                        }
                    ),
                    flush=True,
                )
            except (ValueError, OSError):
                if args.once:
                    raise
                print(json.dumps({"error": "Check local sources and model. Retrying."}), flush=True)
            time.sleep(args.interval)
