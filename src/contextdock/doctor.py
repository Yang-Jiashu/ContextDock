"""Inspect configuration locally, without running any client-supplied commands."""

from pathlib import Path

from . import __version__
from .setup_clients import CLIENTS, DisabledServerError, client_mode, instruction_status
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
    modes = {}
    instructions = {}
    for client in CLIENTS:
        try:
            modes[client] = client_mode(project, client, home)
            clients[client] = "configured" if modes[client] else "not configured"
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
        "launch_modes": modes,
        "client_instructions": instructions,
        "note": "Configuration check only. Run contextdock demo to test the MCP transport.",
    }
