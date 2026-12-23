"""Command line access to the same journal as the MCP servers."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__, attention_cli, context_cli, docthinker_bridge
from .setup_clients import CLIENTS
from .store import KINDS, Store


class _Project(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        setattr(namespace, self.dest, values)
        namespace.explicit_project = True


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="contextdock",
        description="Shared project memory for CLI clients, Python and MCP agents.",
    )
    root.add_argument("--version", action="version", version=f"ContextDock {__version__}")
    root.add_argument(
        "--lang", choices=["en", "zh"], help="Language for demo, brief, phone, remote and personal"
    )
    root.add_argument(
        "--project",
        type=Path,
        action=_Project,
        default=Path.cwd(),
        help="Project or checkout directory",
    )
    root.add_argument(
        "--agent", default=os.getenv("CONTEXTDOCK_AGENT", "human"), help="Writer / task owner"
    )
    root.add_argument("--home", type=Path, help="Override the local ContextDock data directory")
    root.add_argument(
        "--local-time", action="store_true", help="Add local time fields beside UTC in JSON"
    )
    root.add_argument(
        "--envelope", action="store_true", help="Wrap supported JSON as {ok, result} or {ok, error}"
    )
    commands = root.add_subparsers(dest="command", required=True)
    project = commands.add_parser("project", help="Move, recover or back up a project journal")
    modes = project.add_subparsers(dest="operation", required=True)
    link = modes.add_parser("link", help="Share the original project journal with this local copy")
    link.add_argument(
        "--from", dest="link_from", type=Path, required=True, help="Original project root"
    )
    detach = modes.add_parser("unlink", help="Disconnect a linked local copy without removing data")
    detach.add_argument(
        "--from",
        dest="original",
        type=Path,
        required=True,
        help="Still-connected original project root",
    )
    detach.add_argument(
        "--dry-run", action="store_true", help="Check the link without disconnecting"
    )
    modes.add_parser("separate", help="Register the copy as an independent project")
    recover = modes.add_parser("recover", help="Preview recovery of a moved pre-2.1 project")
    recover.add_argument(
        "--from", dest="link_from", type=Path, required=True, help="Former root path"
    )
    recover.add_argument("--confirm", help="Apply the preview identified by this digest")
    save = modes.add_parser("backup", help="Save an encrypted project migration archive")
    save.add_argument("path", type=Path)
    load = modes.add_parser("restore", help="Restore an encrypted archive into an empty project")
    load.add_argument("path", type=Path)
    load.add_argument("--dry-run", action="store_true", help="Verify without restoring records")
    for command in (save, load):
        command.add_argument(
            "--passphrase-stdin",
            action="store_true",
            help="Read one UTF-8 line from a protected pipe, without prompting",
        )
    context_cli.register(commands)
    docthinker_bridge.register(commands)
    from . import autonomy_cli, case_cli, secretary_cli, stream_cli

    commands.add_parser(
        "collect",
        help="Read a selected Gmail, Google Calendar, IMAP, ICS or GitHub source. See contextdock collect --help",
    )
    autonomy_cli.register(commands)
    case_cli.register(commands)
    secretary_cli.register(commands)
    stream_cli.register(commands)
    attention_cli.register(commands)
    setup = commands.add_parser("init", help="Configure selected MCP clients in this project")
    setup.add_argument("clients", nargs="+", choices=CLIENTS)
    setup.add_argument("--instructions", action="store_true", help="Append agent handoff rules")
    setup.add_argument("--dry-run", action="store_true")
    demo = commands.add_parser("demo", help="Run a temporary two-client MCP demonstration")
    scenario = demo.add_mutually_exclusive_group()
    scenario.add_argument("--board", action="store_true", help="Show the demo journal on localhost")
    scenario.add_argument(
        "--regression", action="store_true", help="Verify a search fix with two offline MCP clients"
    )
    commands.add_parser("phone-check", help="Check private phone access without opening a route")
    commands.add_parser("stage-update", help="Download and verify a newer standalone build")
    commands.add_parser("check-update", help="Check GitHub for a stable release without installing")
    server = commands.add_parser("serve", help="Run the MCP server over standard input/output")
    server.add_argument(
        "--require-home-env",
        action="store_true",
        help="Require an explicit absolute CONTEXTDOCK_HOME",
    )
    config = commands.add_parser("config", help="Print a portable MCP client configuration")
    for cmd in (setup, config):
        cmd.add_argument(
            "--absolute-paths",
            action="store_true",
            help="Include machine-specific interpreter, project and home paths",
        )
    maintain = commands.add_parser(
        "maintain", help="Check project database integrity and reclaim free space"
    )
    maintain.add_argument(
        "--reindex",
        action="store_true",
        help="Rebuild project memory term postings from the latest revisions",
    )
    maintain.add_argument(
        "--vacuum",
        action="store_true",
        help="Rebuild the database in place after stopping all clients",
    )
    find = commands.add_parser(
        "find", help="Find active project memories and journal notes in one search"
    )
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=10, help="Result count (1..20, default 10)")
    find.add_argument("--min-score", type=float, help="Inclusive minimum score (default 1.5)")
    commands.add_parser("doctor", help="Check local data and project client configurations")
    export = commands.add_parser(
        "export", help="Export notes and project memory history to plaintext JSON"
    )
    export.add_argument("path", type=Path)
    selection = export.add_mutually_exclusive_group()
    selection.add_argument(
        "--full",
        action="store_true",
        help="Include notes and all project memory history in plaintext",
    )
    selection.add_argument(
        "--notes-only", action="store_true", help="Use v1 notes without memory history"
    )
    export.add_argument(
        "--dry-run", action="store_true", help="Review counts and flagged records without writing"
    )
    export.add_argument(
        "--skip-unsafe", action="store_true", help="Omit unsafe records from the export"
    )
    restore = commands.add_parser("import", help="Import a reviewed v1 notes or v2 project bundle")
    restore.add_argument("path", type=Path)
    restore.add_argument("--confirm", metavar="SHA256", help="Require the exact reviewed bundle")
    restore.add_argument(
        "--dry-run", action="store_true", help="Validate and count, without appending"
    )
    commands.add_parser("info", help="Print resolved project and SQLite location")
    brief = commands.add_parser("brief", help="Print a Markdown summary for handoff")
    brief.add_argument(
        "--limit",
        type=int,
        help="Restrict to a window of 1..50 (default 20 plus up to 3 current decisions)",
    )
    brief.add_argument("--max-chars", type=int, default=4000, help="Character budget (500..32000)")
    board = commands.add_parser("board", help="Serve a read-only local dashboard")
    board.add_argument("--port", type=int, default=8765, help="Use 0 for an available port")
    for action, help_text in (
        ("backup", "Save a personal snapshot to a new file"),
        ("restore", "Restore a trusted personal snapshot into an empty home"),
    ):
        command = commands.add_parser(action, help=help_text)
        command.add_argument("path", type=Path)
        protection = command.add_mutually_exclusive_group()
        protection.add_argument(
            "--vault", action="store_true", help="Copy or restore an encrypted personal vault"
        )
        protection.add_argument(
            "--attached",
            action="store_true",
            help="Encrypted private assistant records for an explicit --project",
        )
        command.add_argument(
            "--passphrase-stdin",
            action="store_true",
            help="With --attached, read a passphrase from a protected pipe",
        )
        if action == "restore":
            command.add_argument(
                "--dry-run", action="store_true", help="With --attached, verify without restoring"
            )
        protection.add_argument(
            "--encrypt",
            action="store_true",
            help="Prompt privately for a passphrase for an encrypted file (default: plaintext)",
        )
    commands.add_parser("desktop", help="Start the desktop control window")
    personal = commands.add_parser(
        "personal", help="Personal assistant with private memory, reminders and optional AI chat"
    )
    space = personal.add_mutually_exclusive_group()
    space.add_argument("--vault", action="store_true", help="Unlock your encrypted personal space")
    space.add_argument(
        "--create-vault", action="store_true", help="Create a new encrypted personal space"
    )
    personal.add_argument(
        "--import-existing",
        action="store_true",
        help="With --create-vault, copy a stopped plaintext space and keep the original",
    )
    personal.add_argument("--remote", action="store_true", help="Connect over private HTTPS")
    personal.add_argument(
        "--read-only",
        action="store_true",
        help="With --remote, share only recent personal conversations and completion alerts",
    )
    personal.add_argument(
        "--open", action="store_true", help="Open the local one-use link in a browser"
    )
    personal.add_argument(
        "--worker",
        action="append",
        dest="workers",
        metavar="ENGINE[:PROFILE][=NAME]",
        help="Start a text worker, e.g. codex, claude=reviewer, dsh, deepseek, api:work or ollama (repeatable)",
    )
    personal.add_argument("--hours", type=int, default=24, help="Session duration (1..168 hours)")
    personal.add_argument(
        "--devices", type=int, help="Pairing codes (default 1 locally, 3 remotely)"
    )
    personal.add_argument("--port", type=int, help="Loopback backend port")
    personal.add_argument(
        "--https-port", type=int, default=8443, help="Private Tailscale Serve port"
    )
    personal.add_argument("--origin", help="With --remote, use an existing private HTTPS proxy")
    remote = commands.add_parser(
        "remote", help="Pair phones over private HTTPS with optional Web Push"
    )
    remote.add_argument(
        "--edit",
        action="store_true",
        help="Allow handoffs, changes and explicit dispatch to live workers",
    )
    remote.add_argument(
        "--worker",
        action="append",
        dest="workers",
        metavar="ENGINE[:PROFILE][=NAME]",
        help="Start a text worker alongside the private server, e.g. codex, claude, dsh, deepseek, api:work or ollama (repeatable)",
    )
    remote.add_argument("--hours", type=int, default=24, help="Foreground duration (1..168 hours)")
    remote.add_argument("--devices", type=int, default=2, help="One-use pairing codes (1..5)")
    remote.add_argument("--https-port", type=int, default=8443, help="Private Tailscale Serve port")
    remote.add_argument(
        "--origin",
        help="Dedicated trusted HTTPS reverse proxy instead of automatic Tailscale Serve",
    )
    remote.add_argument(
        "--port", type=int, help="Loopback backend port (automatic, or 8766 for --origin)"
    )
    for command in (personal, remote):
        command.add_argument(
            "--adapter",
            action="append",
            dest="adapters",
            metavar="NAME=PATH",
            help="Run a trusted external text adapter by absolute path (repeatable, not sandboxed)",
        )
    provider = commands.add_parser(
        "provider", help="Manage API profiles on this computer without storing API keys"
    )
    profiles = provider.add_subparsers(dest="operation", required=True)
    profiles.add_parser("list", help="Show API profiles and local configuration status (offline)")
    save = profiles.add_parser("set", help="Create or replace an API profile", allow_abbrev=False)
    save.add_argument("name", help="Lowercase profile name, e.g. work")
    save.add_argument("--protocol", required=True, choices=["chat", "responses", "messages"])
    save.add_argument("--base-url", required=True, help="API base including any required /v1")
    save.add_argument("--model", required=True, help="Exact provider model ID")
    save.add_argument(
        "--key-env",
        default="",
        metavar="NAME",
        help="Environment variable name ending in _KEY or _TOKEN, never the key itself (optional for loopback)",
    )
    check = profiles.add_parser("check", help="Check GET /models without sending a prompt")
    check.add_argument("name")
    remove = profiles.add_parser("remove", help="Remove a saved profile from this computer")
    remove.add_argument("name")
    worker = commands.add_parser(
        "worker", help="Wait for explicitly dispatched text tasks on this computer"
    )
    worker.add_argument(
        "engine", choices=["codex", "claude", "dsh", "deepseek", "api", "ollama", "stdio"]
    )
    worker.add_argument(
        "--profile",
        metavar="NAME",
        help="API profile for api, codex (responses), claude (messages) or dsh/deepseek (chat)",
    )
    worker.add_argument(
        "--adapter",
        metavar="PATH",
        help="For stdio, absolute path to a trusted external text adapter (not sandboxed)",
    )
    worker.add_argument("--name", help="Unique worker name, defaults to profile or engine")
    worker.add_argument("--interval", type=float, default=4, help="Seconds between checks (1..60)")
    worker.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Time limit for one CLI invocation (1..86400 seconds)",
    )
    worker.add_argument("--once", action="store_true", help="Stop after one dispatched task")
    phone = commands.add_parser("phone", help="Pair a phone on a trusted private Wi-Fi network")
    phone.add_argument(
        "--edit", action="store_true", help="Allow handoffs and task actions as phone"
    )
    phone.add_argument(
        "--minutes", type=int, default=30, help="Session duration from launch (5..240)"
    )
    phone.add_argument("--host", help="Computer's private LAN IPv4 address (default auto)")
    phone.add_argument("--port", type=int, default=0, help="Listen on this port (default auto)")
    phone.add_argument("--cert", type=Path, help="TLS certificate chain trusted by the phone")
    phone.add_argument("--key", type=Path, help="TLS private key for --cert")
    read = commands.add_parser("read", help="Read recent state or updates since a revision")
    read.add_argument("--after", type=int)
    read.add_argument("--limit", type=int, default=20)
    show = commands.add_parser(
        "show", help="Get a note or task by ID, including its linked handoff"
    )
    show.add_argument("record_type", choices=["note", "task"])
    show.add_argument("record_id", type=int)
    write = commands.add_parser("write", help="Record a project note or handoff")
    write.add_argument("body", help="Text, or - for stdin")
    write.add_argument("--kind", choices=KINDS, default="note")
    write.add_argument("--to", help="Intended recipient, visible to all")
    write.add_argument(
        "--file", action="append", dest="files", help="Relative file path, repeatable"
    )
    write.add_argument("--request-id", help="Stable key for safe retries")
    handoff = commands.add_parser(
        "handoff", help="Share a handoff and optionally open a linked task"
    )
    handoff.add_argument("body", help="Text, or - for stdin")
    handoff.add_argument("--task", help="Title of an optional follow-up task")
    checkpoint = commands.add_parser(
        "checkpoint", help="Record a Git status change, without file contents"
    )
    checkpoint.add_argument(
        "--dry-run", action="store_true", help="Preview metadata without recording it"
    )
    watch = commands.add_parser("watch", help="Record tracked Git changes until Ctrl+C")
    watch.add_argument(
        "--interval", type=float, default=5, help="Poll every 1..3600 seconds (default 5)"
    )
    conflicts = commands.add_parser(
        "conflicts", help="Check claimed tasks for overlapping file paths"
    )
    conflicts.add_argument(
        "files",
        nargs="*",
        help="Check candidate paths, or omit to inspect overlaps among all claimed tasks",
    )
    search = commands.add_parser("search", help="Search the journal by literal substring")
    search.add_argument("query")
    search.add_argument("--before", type=int)
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--from", dest="author", help="Exact writer name")
    search.add_argument("--to", help="Exact recipient name")
    search.add_argument("--kind", choices=KINDS)
    search.add_argument("--file", help="Exact relative file path")
    search.add_argument(
        "--all-words", action="store_true", help="Require every whitespace-separated term"
    )
    task = commands.add_parser("task", help="Manage project work")
    ops = task.add_subparsers(dest="operation", required=True)
    listing = ops.add_parser("list")
    listing.add_argument("--status", choices=["open", "claimed", "done"])
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--before", type=int)
    listing.add_argument("--owner")
    listing.add_argument("--to")
    create = ops.add_parser("create")
    create.add_argument("title")
    for action in (handoff, create):
        action.add_argument("--to", help="Suggested recipient, visible to all")
        action.add_argument(
            "--file", action="append", dest="files", help="Relative file path, repeatable"
        )
        action.add_argument("--request-id", help="Stable key for safe retries")
    for action in ("claim", "release", "finish"):
        op = ops.add_parser(action)
        op.add_argument("task_id", type=int)
        op.add_argument(
            "--revision",
            type=int,
            help="Legacy journal revision from the task. Prefer --task-version for new clients.",
        )
        op.add_argument(
            "--task-version",
            type=int,
            help="Task-local counter. For finish/release use the claim result.",
        )
        if action == "claim":
            op.add_argument(
                "--allow-overlap",
                action="store_true",
                help="Allow already claimed paths after coordination",
            )
        if action == "finish":
            op.add_argument("summary")
    return root


def _passphrase(lang, *, confirm, vault=False, require_tty=False):
    import getpass
    import warnings

    from .language import language

    zh = language(lang) == "zh"
    if require_tty and not (sys.stdin and sys.stdin.isatty()):
        raise ValueError(
            "请在终端输入口令，或用 --passphrase-stdin 从安全管道读取。"
            if zh
            else "A terminal is required. Use --passphrase-stdin with a protected pipe for automation."
        )
    try:
        with warnings.catch_warnings():
            # Never fall back to an echoed prompt, even for redirected input.
            warnings.simplefilter("error", getpass.GetPassWarning)
            message = "备份口令" if zh else "Backup passphrase"
            if vault:
                message = "加密空间口令" if zh else "Vault passphrase"
            if confirm:
                message += (
                    "（至少 12 个字符，遗失无法找回）" if zh else " (12+ characters, no recovery)"
                )
            value = getpass.getpass(message + ": ")
            if confirm and value != getpass.getpass(
                "再次输入口令: " if zh else "Repeat passphrase: "
            ):
                raise ValueError("两次口令不一致。" if zh else "Passphrases do not match.")
            return value
    except (EOFError, OSError, getpass.GetPassWarning):
        raise ValueError(
            "请在支持隐藏输入的终端里输入口令。" if zh else "Use a terminal with hidden input."
        ) from None


def _project_password(args):
    if not args.passphrase_stdin:
        action = args.operation if args.command == "project" else args.command
        return _passphrase(args.lang, confirm=action == "backup", require_tty=True)
    if sys.stdin is None or sys.stdin.isatty():
        raise ValueError("Use --passphrase-stdin only with a protected pipe or redirected file.")
    data = getattr(sys.stdin, "buffer", sys.stdin).readline(4099)
    try:
        line = data.decode("utf-8") if isinstance(data, bytes) else data
    except UnicodeDecodeError:
        raise ValueError("Passphrase input must be UTF-8.") from None
    value = line.removesuffix("\n").removesuffix("\r")
    if len(value.strip()) < 12 or len(value.encode("utf-8")) > 4096 or "\x00" in value:
        raise ValueError(
            "Provide one passphrase of at least 12 characters and at most 4096 UTF-8 bytes."
        )
    return value


def run(args) -> dict | None:
    if (
        args.command == "serve"
        and args.require_home_env
        and not Path(os.environ.get("CONTEXTDOCK_HOME", "")).expanduser().is_absolute()
    ):
        raise ValueError(
            "Set CONTEXTDOCK_HOME in your client environment to an absolute data directory or use init --absolute-paths."
        )
    if args.command == "export" and not (args.full or args.notes_only or args.dry_run):
        raise ValueError(
            "Plaintext export requires --full (including all memory history) or --notes-only. Review with --dry-run first."
        )
    if args.command == "project" and args.operation in ("recover", "unlink"):
        from .project_identity import recover, unlink
        from .store import project_paths

        _, root = project_paths(args.project)
        home = args.home or Path(os.environ.get("CONTEXTDOCK_HOME") or Path.home() / ".contextdock")
        if args.operation == "unlink":
            return unlink(root, home.expanduser().resolve(), args.original, dry_run=args.dry_run)
        return recover(root, home.expanduser().resolve(), args.link_from, confirm=args.confirm)
    if args.command == "docthinker":
        return docthinker_bridge.run(args)
    if args.command == "case":
        from . import case_cli

        return case_cli.run(args)
    if args.command == "autonomy":
        from . import autonomy_cli

        return autonomy_cli.run(args)
    if args.command == "secretary":
        from . import secretary_cli

        return secretary_cli.run(args)
    if args.command == "stream":
        from . import stream_cli

        return stream_cli.run(args)
    if args.command == "attention":
        return attention_cli.run(args)
    if args.command == "phone-check":
        from .phone_setup import inspect

        return inspect(args.lang)
    if args.command == "stage-update":
        from .updates import stage

        return stage(args.home)
    if args.command == "check-update":
        from .updates import check

        return check()
    if args.command == "demo":
        if args.regression:
            from . import regression_demo

            regression_demo.run_demo(args.lang)
            return None
        from .demo import run_demo

        run_demo(args.board, args.lang)
        return None
    if args.command == "config":
        from .setup_clients import stdio_launch
        from .store import name

        launch = stdio_launch(
            args.project, name(args.agent), args.home, absolute_paths=args.absolute_paths
        )
        return {"mcpServers": {"contextdock": launch}}
    if args.command == "init":
        from .doctor import scope
        from .setup_clients import setup_clients

        resolved = scope(args.project)
        result = setup_clients(
            args.project,
            args.clients,
            instructions=args.instructions,
            absolute_paths=args.absolute_paths,
            dry_run=args.dry_run,
            home=args.home,
        )
        return {**result, **resolved}
    if args.command in ("backup", "restore"):
        from . import backup

        if args.attached:
            from . import attached_backup

            if not getattr(args, "explicit_project", False):
                raise ValueError("Use --project DIR before backup or restore with --attached.")
            return attached_backup.command(args, _project_password(args))
        if args.passphrase_stdin or getattr(args, "dry_run", False):
            raise ValueError("Use --passphrase-stdin or --dry-run only with --attached.")
        if getattr(args, "explicit_project", False):
            raise ValueError("Personal backup and restore require --attached with --project")
        if args.vault:
            from . import vault

            if args.command == "backup":
                return vault.backup(args.home, args.path)
            return vault.restore(
                args.home, args.path, _passphrase(args.lang, confirm=False, vault=True)
            )
        operation = backup.create if args.command == "backup" else backup.restore
        if args.encrypt:
            password = _passphrase(args.lang, confirm=args.command == "backup")
            return operation(args.home, args.path, passphrase=password)
        return operation(args.home, args.path)
    if args.command == "desktop":
        from .desktop import run_desktop

        if getattr(args, "explicit_project", False):
            raise ValueError("Desktop uses a private space. Use personal for a project.")
        run_desktop(lang=args.lang, home=args.home)
        return None
    if args.command == "personal":
        from .assistant import workspace
        from .remote import serve_remote

        if not args.remote and (args.origin is not None or args.https_port != 8443):
            raise ValueError("Use --remote with --origin or --https-port")
        if args.remote and args.open:
            raise ValueError("--open is for the local assistant only")
        explicit = getattr(args, "explicit_project", False)
        if args.read_only:
            if not args.remote or explicit:
                raise ValueError("Use personal --remote --read-only without --project")
            if args.workers or args.adapters:
                raise ValueError(
                    "Run workers in the local personal session, not the read-only viewer"
                )
        encrypted = args.vault or args.create_vault
        if args.import_existing and not args.create_vault:
            raise ValueError("--import-existing requires --create-vault")
        if encrypted and explicit:
            raise ValueError("An encrypted personal space cannot use --project")
        if encrypted:
            from . import vault

            store = vault.open_workspace(
                args.home,
                _passphrase(args.lang, confirm=args.create_vault, vault=True),
                create=args.create_vault,
                import_existing=args.import_existing,
            )
        else:
            store = workspace(args.project if explicit else None, args.home)
        try:
            serve_remote(
                store,
                origin=args.origin,
                port=args.port,
                https_port=args.https_port,
                edit=not args.read_only,
                hours=args.hours,
                lang=args.lang,
                workers=args.workers,
                adapters=args.adapters,
                devices=args.devices if args.devices is not None else (3 if args.remote else 1),
                personal=True,
                local=not args.remote,
                launch=args.open,
            )
        finally:
            if encrypted:
                store.close()
        return None
    if args.command == "remote":
        from .remote import serve_remote

        serve_remote(
            Store(args.project, "phone", home=args.home),
            origin=args.origin,
            port=args.port,
            https_port=args.https_port,
            edit=args.edit,
            hours=args.hours,
            devices=args.devices,
            workers=args.workers,
            adapters=args.adapters,
            lang=args.lang,
        )
        return None
    if args.command == "provider":
        from . import api_provider, providers

        if args.operation == "list":
            return {"profiles": providers.list_profiles(args.home)}
        if args.operation == "set":
            return providers.save(
                args.home,
                args.name,
                protocol=args.protocol,
                base_url=args.base_url,
                model=args.model,
                key_env=args.key_env,
            )
        if args.operation == "remove":
            providers.remove(args.home, args.name)
            return {"removed": args.name}
        connection = providers.resolve(args.home, args.name)
        api_provider.check(connection)
        return {"name": args.name, "model": connection.model, "listed": True}
    if args.command == "worker":
        from .language import language
        from .worker import run_worker

        options = {}
        if args.profile is not None:
            from .providers import profile_name

            if args.engine not in ("api", "codex", "claude", "dsh", "deepseek"):
                raise ValueError("Use --profile with api, codex, claude, dsh or deepseek.")
            options["profile"] = profile_name(args.profile)
        worker = Store(args.project, args.name or args.profile or args.engine, home=args.home)
        print(
            f"{worker.agent} · {args.engine} · "
            + (
                "等待已确认的文本任务。模型调用可能计费，按 Ctrl+C 停止。"
                if language(args.lang) == "zh"
                else "Waiting for confirmed text tasks. Model usage may be billed. Ctrl+C to stop."
            ),
            flush=True,
        )
        run_worker(
            worker,
            args.engine,
            adapter=args.adapter,
            interval=args.interval,
            timeout=args.timeout,
            once=args.once,
            **options,
        )
        return None
    if args.command == "phone":
        from .phone import serve_phone

        serve_phone(
            Store(args.project, "phone", home=args.home),
            host=args.host,
            port=args.port,
            edit=args.edit,
            minutes=args.minutes,
            cert=args.cert,
            key=args.key,
            lang=args.lang,
        )
        return None
    if getattr(args, "dry_run", False):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as scratch:
            return _project_command(args, Path(scratch))
    return _project_command(args)


def _project_command(args, preview=None):
    def open_store():
        return Store(
            args.project,
            args.agent,
            home=args.home,
            project_preview=preview,
            link_from=getattr(args, "link_from", None),
            separate=args.command == "project" and args.operation == "separate",
        )

    if args.command == "project" and args.operation in ("backup", "restore"):
        from . import project_backup

        password = _project_password(args)
        path = args.path.expanduser()
        if args.operation == "backup":
            return project_backup.save(open_store(), path, password)
        return project_backup.restore_into(
            open_store, path, password, dry_run=args.dry_run, staging=preview
        )

    store = open_store()
    if args.command == "maintain":
        from .journal_maintenance import maintain

        return maintain(store, vacuum=args.vacuum, reindex=args.reindex)
    if args.command == "find":
        from .find import find

        options = {} if args.min_score is None else {"min_score": args.min_score}
        return find(store, args.query, limit=args.limit, **options)
    if args.command == "doctor":
        from .doctor import diagnose

        return diagnose(args.project, store, args.home)
    if args.command == "export":
        from .transfer import export_bundle

        return export_bundle(
            store,
            args.path.expanduser(),
            dry_run=args.dry_run,
            skip_unsafe=args.skip_unsafe,
            notes_only=args.notes_only,
        )
    if args.command == "import":
        from .transfer import import_bundle

        return import_bundle(
            store,
            args.path.expanduser(),
            dry_run=args.dry_run,
            confirm=args.confirm,
            include_digest=args.dry_run,
        )
    if args.command == "serve":
        from .server import build_server

        build_server(store).run(transport="stdio")
    elif args.command == "brief":
        from .brief import brief
        from .project_memory import brief_state

        state = brief_state(store, limit=args.limit)
        print(brief(state, args.lang, args.max_chars))
    elif args.command == "board":
        from .board import serve

        serve(store, args.port)
    elif args.command in ("info", "project"):
        return {
            "project": store.project,
            "root": str(store.root),
            "database": str(store.path),
            "agent": store.agent,
            "revision": store.read(limit=1)["revision"],
        }
    elif args.command == "checkpoint":
        from .checkpoint import checkpoint

        return checkpoint(store, dry_run=args.dry_run)
    elif args.command == "watch":
        from .checkpoint import watch

        watch(store, args.interval)
    elif args.command == "conflicts":
        return store.conflicts(args.files) if args.files else store.claimed_overlaps()
    elif args.command in ("write", "handoff"):
        body = sys.stdin.read() if args.body == "-" else args.body
        if args.command == "handoff":
            return store.handoff(
                body,
                files=args.files,
                to_agent=args.to,
                task_title=args.task,
                request_id=args.request_id,
            )
        return store.write(body, args.kind, args.files, args.to, args.request_id)
    elif args.command == "read":
        return store.read(args.after, args.limit)
    elif args.command == "show":
        return store.get(args.record_type, args.record_id)
    elif args.command == "search":
        return store.search(
            args.query,
            args.limit,
            args.before,
            agent=args.author,
            to_agent=args.to,
            kind=args.kind,
            file=args.file,
            match_all=args.all_words,
        )
    elif args.command == "task":
        if args.operation == "list":
            return store.list_tasks(
                args.status, args.limit, args.before, owner=args.owner, to_agent=args.to
            )
        if args.operation == "create":
            return store.create_task(args.title, args.files, args.to, args.request_id)
        return store.change_task(
            args.task_id,
            args.operation,
            getattr(args, "summary", None),
            allow_overlap=getattr(args, "allow_overlap", False),
            expected_revision=args.revision,
            expected_task_version=args.task_version,
        )
    return None


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "collect":
        from . import collector

        try:
            return collector.main(argv[1:])
        except KeyboardInterrupt:
            return 130
    args = parser().parse_args(argv)
    try:
        if args.command == "collect":
            raise ValueError(
                "Put collect first and choose a source. See contextdock collect --help."
            )
        if args.envelope and args.command not in (
            "init",
            "config",
            "doctor",
            "project",
            "provider",
            "attention",
            "stream",
            "case",
            "secretary",
            "autonomy",
            "export",
            "import",
            "info",
            "task",
            "read",
            "find",
            "show",
            "search",
            "write",
            "handoff",
            "checkpoint",
            "conflicts",
            "maintain",
            "memory",
            "context",
        ):
            raise ValueError("Use --envelope with a project JSON command.")
        if args.command in ("context", "memory"):
            return context_cli.run(args)
        result = run(args)
        if result is not None:
            if args.local_time:
                from .cli_output import local_times

                result = local_times(result)
            if args.envelope:
                result = {"ok": True, "result": result}
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error) as error:
        from .cli_output import failure
        from .language import language

        response = failure(error, language(args.lang) == "zh")
        if args.envelope:
            print(json.dumps(response, ensure_ascii=False))
        else:
            print(f"contextdock: {response['error']['message']}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
