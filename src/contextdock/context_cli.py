"""CLI and UTF-8 JSON Lines framing for the local ContextDock v1 interface."""

import json
import sys

from .context import MAX_LINE, VERSION, Context, error
from .store import KINDS


def register(commands):
    parser = commands.add_parser("context", help="Exchange project context with any local client")
    parser.add_argument("--scope", help="Require this project scope from a previous reply")
    actions = parser.add_subparsers(dest="op", required=True)
    actions.add_parser("describe", help="Discover v1 operations and fields")
    snapshot = actions.add_parser("snapshot", help="Get recent notes and current tasks")
    pull = actions.add_parser("pull", help="Get journal entries in ascending order")
    pull.add_argument("--after", type=int, help="Resume at next_after (default 0)")
    summary = actions.add_parser("brief", help="Get a bounded Markdown handoff as JSON")
    summary.add_argument("--max-chars", type=int)
    get = actions.add_parser("get", help="Look up an exact record and its linked handoff or task")
    get.add_argument("record_type", choices=("note", "task"))
    get.add_argument("record_id", type=int)
    search = actions.add_parser("search", help="Find notes by literal substring")
    search.add_argument("query")
    search.add_argument("--from", dest="author")
    search.add_argument("--file")
    tasks = actions.add_parser("tasks", help="Page through tasks in descending ID order")
    tasks.add_argument("--owner")
    tasks.add_argument("--status", choices=("open", "claimed", "done"))
    for action in (snapshot, pull, summary, search, tasks):
        action.add_argument("--limit", type=int, help="Page size (1..50)")
    for action in (search, tasks):
        action.add_argument("--before", type=int, help="Resume at next_before")
    publish = actions.add_parser("publish", help="Share a note or hand off a linked task")
    publish.add_argument("body", help="Text, or - for UTF-8 stdin")
    publish.add_argument("--task", dest="task_title", help="Open this task (implies handoff)")
    publish.add_argument("--file", action="append", dest="files", help="Relative path, repeatable")
    publish.add_argument("--request-id", help="Unique retry key for this publication")
    for action in (publish, search):
        action.add_argument("--kind", choices=KINDS)
    for action in (publish, search, tasks):
        action.add_argument("--to", dest="to_agent", help="Public recipient label")
    for action in ("claim", "release", "finish"):
        change = actions.add_parser(action, help=f"{action.title()} a task at a known revision")
        change.add_argument("task_id", type=int)
        change.add_argument("--revision", type=int, required=True, help="Expected task revision")
        if action == "finish":
            change.add_argument("summary")
    stdio = actions.add_parser("stdio", help="Serve v1 JSON Lines on stdin/stdout until EOF")
    stdio.add_argument("--read-only", action="store_true", help="Disable journal changes")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate key")
        result[key] = value
    return result


def _readline(source):
    line = source.readline(MAX_LINE + 2)
    return line.encode("utf-8") if isinstance(line, str) else line


def _reply(response):
    line = json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(line.encode("utf-8", "backslashreplace"))
    else:
        sys.stdout.write(line)
    sys.stdout.flush()


def _serve(client, source):
    # Read a maximum of one frame plus CRLF. Drain an oversized line as one bad
    # request so a valid-looking tail can never become its own write operation.
    while line := _readline(source):
        if len(line.removesuffix(b"\n").removesuffix(b"\r")) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = _readline(source)
            _reply(error("too_large", "Request exceeds the line limit"))
            continue
        try:
            message = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
        except (ValueError, RecursionError):
            _reply(error("bad_json", "Expected one UTF-8 JSON object with unique keys"))
            continue
        _reply(client.request(message))


def run(args) -> int:
    client = Context(
        args.project, args.agent, home=args.home, read_only=getattr(args, "read_only", False)
    )
    source = getattr(sys.stdin, "buffer", sys.stdin)
    if args.op == "stdio":
        if args.scope is not None and args.scope != client.scope:
            _reply(error("scope_mismatch", "Cursor belongs to a different project"))
            return 1
        _serve(client, source)
        return 0
    # Exclude process configuration. The adapter's writer and project are fixed.
    excluded = {"command", "project", "explicit_project", "agent", "home"}
    if args.op != "brief":
        excluded.add("lang")
    data = {k: v for k, v in vars(args).items() if k not in excluded and v is not None}
    if args.op == "publish" and data["body"] == "-":
        raw = source.read(MAX_LINE + 1)
        if len(raw) > MAX_LINE:
            _reply(error("too_large", "Body exceeds the input limit"))
            return 1
        try:
            data["body"] = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        except UnicodeError:
            _reply(error("invalid_request", "Use valid UTF-8 text"))
            return 1
    response = client.request({"v": VERSION, **data})
    _reply(response)
    return 0 if response["ok"] else 1
