"""Command line access to the same journal as the MCP servers."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .setup_clients import CLIENTS
from .store import KINDS, Store


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="contextdock", description="Shared project memory for MCP agents."
    )
    root.add_argument("--version", action="version", version=f"ContextDock {__version__}")
    root.add_argument("--lang", choices=["en", "zh"], help="Language used for demo and brief")
    root.add_argument(
        "--project", type=Path, default=Path.cwd(), help="Project or checkout directory"
    )
    root.add_argument(
        "--agent", default=os.getenv("CONTEXTDOCK_AGENT", "human"), help="Writer / task owner"
    )
    root.add_argument("--home", type=Path, help="Override the local ContextDock data directory")
    commands = root.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("init", help="Configure selected MCP clients in this project")
    setup.add_argument("clients", nargs="+", choices=CLIENTS)
    setup.add_argument("--instructions", action="store_true", help="Append agent handoff rules")
    setup.add_argument("--dry-run", action="store_true")
    demo = commands.add_parser("demo", help="Run a temporary two-client MCP demonstration")
    demo.add_argument("--board", action="store_true", help="Show the demo journal on localhost")
    commands.add_parser("serve", help="Run the MCP server over standard input/output")
    commands.add_parser(
        "config", help="Print a portable MCP client configuration shape with local paths"
    )
    commands.add_parser("doctor", help="Check local data and project client configurations")
    export = commands.add_parser("export", help="Export notes to a new plaintext JSON file")
    export.add_argument("path", type=Path)
    restore = commands.add_parser("import", help="Import a reviewed notes bundle")
    restore.add_argument("path", type=Path)
    restore.add_argument(
        "--dry-run", action="store_true", help="Validate and count, without appending"
    )
    commands.add_parser("info", help="Print resolved project and SQLite location")
    brief = commands.add_parser("brief", help="Print a Markdown summary for handoff")
    brief.add_argument("--limit", type=int, default=10)
    brief.add_argument("--max-chars", type=int, default=4000, help="Character budget (500..32000)")
    board = commands.add_parser("board", help="Serve a read-only local dashboard")
    board.add_argument("--port", type=int, default=8765, help="Use 0 for an available port")
    read = commands.add_parser("read", help="Read recent state or updates since a revision")
    read.add_argument("--after", type=int)
    read.add_argument("--limit", type=int, default=20)
    write = commands.add_parser("write", help="Record a project note or handoff")
    write.add_argument("body", help="Text, or - for stdin")
    write.add_argument("--kind", choices=KINDS, default="note")
    write.add_argument("--to", help="Intended recipient, visible to all")
    write.add_argument(
        "--file", action="append", dest="files", help="Relative file path, repeatable"
    )
    write.add_argument("--request-id", help="Stable key for safe retries")
    search = commands.add_parser("search", help="Search the journal by literal substring")
    search.add_argument("query")
    search.add_argument("--before", type=int)
    search.add_argument("--limit", type=int, default=20)
    task = commands.add_parser("task", help="Manage project work")
    ops = task.add_subparsers(dest="operation", required=True)
    listing = ops.add_parser("list")
    listing.add_argument("--status", choices=["open", "claimed", "done"])
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--before", type=int)
    ops.add_parser("create").add_argument("title")
    for action in ("claim", "release", "finish"):
        op = ops.add_parser(action)
        op.add_argument("task_id", type=int)
        if action == "finish":
            op.add_argument("summary")
    return root


def run(args) -> dict | None:
    if args.command == "demo":
        from .demo import run_demo

        run_demo(args.board, args.lang)
        return None
    if args.command == "config":
        from .setup_clients import stdio_launch
        from .store import name

        launch = stdio_launch(args.project, name(args.agent), args.home)
        return {"mcpServers": {"contextdock": launch}}
    if args.command == "init":
        from .doctor import scope
        from .setup_clients import setup_clients

        resolved = scope(args.project)
        result = setup_clients(
            args.project,
            args.clients,
            instructions=args.instructions,
            dry_run=args.dry_run,
            home=args.home,
        )
        return {**result, **resolved}
    store = Store(args.project, args.agent, home=args.home)
    if args.command == "doctor":
        from .doctor import diagnose

        return diagnose(args.project, store, args.home)
    if args.command == "export":
        from .transfer import export_bundle

        return export_bundle(store, args.path.expanduser())
    if args.command == "import":
        from .transfer import import_bundle

        return import_bundle(store, args.path.expanduser(), dry_run=args.dry_run)
    if args.command == "serve":
        from .server import build_server

        build_server(store).run(transport="stdio")
    elif args.command == "brief":
        from .brief import brief

        print(brief(store.read(limit=args.limit), args.lang, args.max_chars))
    elif args.command == "board":
        from .board import serve

        serve(store, args.port)
    elif args.command == "info":
        return {
            "project": store.project,
            "root": str(store.root),
            "database": str(store.path),
            "agent": store.agent,
            "revision": store.read(limit=1)["revision"],
        }
    elif args.command == "write":
        body = sys.stdin.read() if args.body == "-" else args.body
        return store.write(body, args.kind, args.files, args.to, args.request_id)
    elif args.command == "read":
        return store.read(args.after, args.limit)
    elif args.command == "search":
        return store.search(args.query, args.limit, args.before)
    elif args.command == "task":
        if args.operation == "list":
            return store.list_tasks(args.status, args.limit, args.before)
        if args.operation == "create":
            return store.create_task(args.title)
        return store.change_task(args.task_id, args.operation, getattr(args, "summary", None))
    return None


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        result = run(args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"contextdock: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
