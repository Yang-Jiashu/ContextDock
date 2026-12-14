"""Opt-in Git checkpoints. The only input from Git is its status metadata."""

import hashlib
import json
import math
import os
import re
import subprocess
import time

from .store import Store, clean

# Exclusions apply before counting changes or computing the fingerprint.
_PRIVATE = re.compile(
    r"credential|password|passwd|secret|private|api[_-]?key|token|keychain|"
    r"conversation|transcript|chat[_-]?history|"
    r"(?:^|[/._-])(?:env|keys?|chats?|sessions?|id_rsa|id_ed25519|vault|"
    r"pem|p12|pfx|crt|cer|keystore|jks|log|sqlite3?|db)(?:$|[/._-])|"
    r"(?:^|/)(?:agents\.md|claude\.md|gemini\.md|opencode\.jsonc?)$",
    re.IGNORECASE,
)


def _visible(label: str) -> bool:
    if (
        not label.isprintable()
        or any(not part or part.startswith(".") for part in label.split("/"))
        or any(char in label for char in "\\:~")
        or _PRIVATE.search(label)
    ):
        return False
    try:
        return clean(label, "metadata", 300) == label
    except ValueError:
        return False


def _snapshot(store: Store):
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(store.root),
                # Don't walk up to a parent checkout from a standalone project.
                # Git accepts either its directory or a linked worktree's file.
                "--git-dir=.git",
                "--work-tree=.",
                "--no-optional-locks",
                "-c",
                "core.fsmonitor=false",
                "status",
                "--porcelain=v2",
                "-z",
                "--branch",
                "--no-ahead-behind",
                "--no-renames",
                "--untracked-files=no",
                "--ignore-submodules=all",
            ],
            env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            check=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Checkpoints require Git and a readable working tree.") from None
    if len(result.stdout) > 10 * 1024 * 1024:
        raise ValueError("Git status exceeds the 10 MiB metadata limit.")

    branch = head = None
    changes = []
    for record in result.stdout.split(b"\0"):
        if record.startswith(b"# branch.head "):
            label = os.fsdecode(record.removeprefix(b"# branch.head "))
            branch = label if _visible(label) else "(hidden)"
        elif record.startswith(b"# branch.oid "):
            head = record.removeprefix(b"# branch.oid ").decode("ascii")
        elif record.startswith((b"1 ", b"u ")):
            # Porcelain v2 puts the entire unquoted path last, even if it contains spaces.
            fields = record.split(b" ", 8 if record.startswith(b"1 ") else 10)
            path = os.fsdecode(fields[-1])
            if _visible(path) and store.root / path != store.path:
                changes.append((path, fields[1].decode("ascii")))
    if not branch or not head:
        raise ValueError("Git status did not include branch and HEAD metadata.")
    return branch, head, sorted(changes)


def _baseline(db, tree: bytes) -> tuple[bytes | None, int]:
    if not db.execute("PRAGMA table_info(git_checkpoints)").fetchone():
        return None, 0
    row = db.execute("SELECT * FROM git_checkpoints WHERE tree=?", (tree,)).fetchone()
    if row is None:
        return None, 0
    return row["fingerprint"], dict(row).get("generation", 0)


def _save(db, tree: bytes, fingerprint: bytes, generation: int):
    db.execute(
        "CREATE TABLE IF NOT EXISTS git_checkpoints(tree BLOB PRIMARY KEY, "
        "fingerprint BLOB NOT NULL, generation INTEGER NOT NULL DEFAULT 0)"
    )
    if generation == 0:
        columns = {r["name"] for r in db.execute("PRAGMA table_info(git_checkpoints)")}
        if "generation" not in columns:
            db.execute(
                "ALTER TABLE git_checkpoints ADD COLUMN generation INTEGER NOT NULL DEFAULT 0"
            )
    db.execute(
        "INSERT OR REPLACE INTO git_checkpoints(tree, fingerprint, generation) VALUES(?,?,?)",
        (tree, fingerprint, generation + 1),
    )


def checkpoint(store: Store, *, dry_run: bool = False) -> dict:
    """Record a tracked status transition, including a return to the clean state."""
    tree = hashlib.sha256(os.fsencode(os.path.normcase(str(store.root)))).digest()
    for _ in range(3):
        with store._transaction() as db:
            previous, generation = _baseline(db, tree)

        # A Git scan can be slow. Hold no SQLite locks until the scan finishes.
        branch, head, changes = _snapshot(store)
        fingerprint = hashlib.sha256(json.dumps([branch, head, changes]).encode()).digest()
        files = [path for path, _ in changes[:20]]
        changed = previous != fingerprint if previous is not None else bool(changes)
        persist = not dry_run and (previous is None or changed)

        with store._transaction(write=persist) as db:
            # Even a transition back to the original fingerprint invalidates this scan.
            if _baseline(db, tree) != (previous, generation):
                continue
            note_id = None
            if persist:
                _save(db, tree, fingerprint, generation)
                if changed:
                    summary = (
                        f"Git · {branch} @ {head[:12]} · {len(changes)} tracked path(s) changed"
                    )
                    if changes:
                        staged = sum(status[0] != "." for _, status in changes)
                        summary += f" ({staged} staged or conflicted)"
                    if len(changes) > len(files):
                        summary += f" · showing first {len(files)}"
                    note_id = store._add(db, summary, "progress", files)["id"]
            break
    else:
        raise ValueError("This worktree changed during repeated checkpoint scans. Try again.")
    return {
        "branch": branch,
        "head": head,
        "files": files,
        "count": len(changes),
        "changed": changed,
        "written": note_id is not None,
        "dry_run": dry_run,
        "note_id": note_id,
    }


def watch(store: Store, interval: float) -> None:
    """Poll in the foreground until interrupted. Print only published transitions."""
    if not math.isfinite(interval) or not 1 <= interval <= 3600:
        raise ValueError("Watch interval must be between 1 and 3600 seconds.")
    while True:
        result = checkpoint(store)
        if result["written"]:
            print(json.dumps(result, ensure_ascii=False), flush=True)
        time.sleep(interval)
