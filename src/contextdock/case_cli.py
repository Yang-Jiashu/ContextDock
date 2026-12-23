"""Local case files are managed by the user, separate from project contents."""

from pathlib import Path


def register(commands):
    root = commands.add_parser(
        "case", help="Review a budget, reconcile a quote or protect a personal commitment"
    )
    root.add_argument("directory", type=Path, help="Private case directory with config.json")
    root.add_argument("--at", help="ISO replay clock (reserved for loopback test transport)")
    actions = root.add_subparsers(dest="operation", required=True)
    for key, help in (
        ("propose", "Propose a revised budget"),
        ("suggest", "Draft a private question about the conflict"),
    ):
        cmd = actions.add_parser(key, help=help + " with a local model")
        cmd.add_argument("--model", required=True)
        cmd.add_argument("--port", type=int, required=True)
    actions.add_parser(
        "apply", help="Publish only the reviewed budget to the project"
    ).add_argument("--confirm", required=True)
    actions.add_parser("graph", help="Read live case links from the private journal").add_argument(
        "--clear",
        action="store_true",
        help="Erase this case’s graph only. Active inputs may repopulate it.",
    )
    actions.add_parser("check", help="Check current evidence, emitting each new alert once")
    actions.add_parser(
        "watch", help="Check repeatedly; emit new alerts as JSON lines"
    ).add_argument("--interval", type=int, default=60)
    actions.add_parser("receipts", help="Read delivery receipts without sending")
    for action, help in (
        ("followup", "Ask the supplier"),
        ("client", "Submit the verified plan and quote"),
        ("weekly", "Ask the group to accept a written update"),
        ("sync", "Publish the local change to a private WebDAV calendar"),
        ("cancel", "Cancel in the local ICS after unanimous agreement"),
    ):
        actions.add_parser(action, help=help + " (preview first)").add_argument(
            "--confirm", help="Digest of a current preview"
        )


def run(args):
    import json
    import time

    from .case_flow import step

    try:
        if args.operation != "watch":
            return step(args)
        if args.at or not 1 <= args.interval <= 86400:
            raise ValueError("Use the live clock and an interval of 1–86400 seconds")
        while True:
            for alert in step(args)["alerts"]:
                print(json.dumps(alert, ensure_ascii=False), flush=True)
            time.sleep(args.interval)
    except (IndexError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError(
            "Invalid case input. Check config.json and the connected local files."
        ) from exc
