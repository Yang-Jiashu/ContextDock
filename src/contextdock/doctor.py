"""Inspect configuration locally, without running any client-supplied commands."""

from pathlib import Path

from . import __version__
from .setup_clients import CLIENTS, DisabledServerError, instruction_status, setup_clients
from .store import Store, project_paths


def scope(project: Path) -> dict:
    root, shared = project_paths(project)
    return {
        "checkout": str(root),
        "shared_root": str(shared),
        "includes_parent": root != project.resolve(),
        "linked_worktree": shared != root,
    }


def diagnose(project: Path, store: Store, home: Path | None) -> dict:
    with store._transaction() as db:
        integrity = db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
    clients = {}
    instructions = {}
    for client in CLIENTS:
        try:
            plan = setup_clients(project, [client], dry_run=True, home=home)
            clients[client] = "configured" if plan["unchanged"] else "not configured"
        except DisabledServerError:
            clients[client] = "disabled"
        except (ValueError, OSError):
            clients[client] = "review config"
        try:
            instructions[client] = instruction_status(project, client)
        except (ValueError, OSError):
            instructions[client] = "review instructions"
    return {
        "version": __version__,
        "config_directory": str(project.resolve()),
        **scope(project),
        "database": str(store.path),
        "database_ok": integrity,
        "revision": store.read(limit=1)["revision"],
        "client_configs": clients,
        "client_instructions": instructions,
        "note": "Configuration check only. Run contextdock demo to test the MCP transport.",
    }
