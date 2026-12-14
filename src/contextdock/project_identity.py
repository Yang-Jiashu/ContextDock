"""Keep local project journals stable across renames, without trusting repository paths.

The marker is random, never a filename or a database key. A local registry pins it
to a directory's file identity. Copies need an explicit decision. Keep the original
database name so pre-existing cursors, workers and client scopes stay valid.
"""

import errno
import hashlib
import json
import os
import re
import secrets
import sqlite3
import stat
import time
import warnings
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bindings(
    token TEXT NOT NULL, directory TEXT NOT NULL, location TEXT NOT NULL,
    journal TEXT NOT NULL, origin TEXT NOT NULL,
    PRIMARY KEY(token, directory)
)
"""
_COPY = (
    "Copied project marker or cross-volume move. No records were opened. "
    "Use 'project link --from ORIGINAL_ROOT' to share the original journal "
    "or 'project separate' for an independent journal."
)


def _location(root: Path) -> str:
    # The exact filename used until v2.0.0.
    return hashlib.sha256(os.fsencode(os.path.normcase(str(root)))).hexdigest()


def _directory(root: Path) -> str:
    meta = root.stat()
    return f"{meta.st_dev}:{meta.st_ino}" if meta.st_ino else _location(root)


def _reparse(meta) -> bool:
    # Windows junctions and other reparse points must not redirect metadata.
    return bool(getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _regular(meta) -> bool:
    return stat.S_ISREG(meta.st_mode) and not _reparse(meta)


def _marker_path(root: Path) -> Path:
    # Keep markers out of Git status and independent clones. A directory
    # registered before git init retains its original marker.
    plain = root / ".contextdock-id"
    git = root / ".git"
    if (
        git.is_dir()
        and not git.is_symlink()
        and not _reparse(git.lstat())
        and not os.path.lexists(plain)
    ):
        return git / "contextdock-id"
    return plain


def _read_marker(path: Path) -> str | None:
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return None
    if not _regular(meta) or meta.st_nlink > 1 or meta.st_size != 33:
        raise ValueError("Invalid ContextDock project marker. Restore the original marker.")
    fd = os.open(
        path,
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0),
    )
    with os.fdopen(fd, "rb") as stream:
        if not os.path.samestat(meta, os.fstat(fd)):
            raise ValueError("Project marker changed while opening it.")
        value = stream.read(34)
    if not re.fullmatch(rb"[0-9a-f]{32}\n", value):
        raise ValueError("Invalid ContextDock project marker. Restore the original marker.")
    return hashlib.sha256(value).hexdigest()


def _new_marker(path: Path) -> str:
    value = secrets.token_hex(16).encode("ascii") + b"\n"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except FileExistsError as exc:
        raise ValueError("Project marker changed. Retry after checking the project.") from exc
    with os.fdopen(fd, "wb") as stream:
        stream.write(value)
    return hashlib.sha256(value).hexdigest()


def _journal(home, stem, *, create=False):
    if not re.fullmatch(r"[0-9a-f]{64}", stem):
        raise ValueError("Invalid project journal binding.")
    path = home / f"{stem}.sqlite3"
    if create:
        path.touch(mode=0o600, exist_ok=False)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Missing or invalid project journal. Restore it before continuing.")
    return path


def _bind(db, root, home, *, link_from, separate, preview):
    marker = _marker_path(root)
    token = _read_marker(marker)
    location = _location(root)
    directory = _directory(root)
    label = root.name or str(root)
    row = db.execute(
        "SELECT * FROM bindings WHERE token=? AND directory=?", (token, directory)
    ).fetchone()
    if row:
        if separate or link_from is not None:
            raise ValueError(
                "The project already has a journal. Existing bindings cannot be replaced."
            )
        if row["location"] != location and not preview:
            db.execute(
                "UPDATE bindings SET location=? WHERE token=? AND directory=?",
                (location, token, directory),
            )
        return _journal(home, row["journal"]), row["origin"]

    # Check the physical directory even if it has moved. Recycled inode
    # numbers are ambiguous too. Only an explicit separate command may
    # initialize that directory with an unrelated journal.
    mismatch = db.execute("SELECT 1 FROM bindings WHERE directory=?", (directory,)).fetchone()
    if mismatch and not separate:
        raise ValueError(
            "Project marker changed or missing. Restore the original marker "
            "or use 'project separate' for a new, independent project."
        )

    # An old filename remains reserved after a rename. A new checkout at that
    # path must never silently open the journal of the moved project.
    reserved = db.execute("SELECT 1 FROM bindings WHERE journal=?", (location,)).fetchone()
    stem = secrets.token_hex(32) if reserved else location
    legacy = home / f"{stem}.sqlite3"
    if (separate or link_from is not None) and os.path.lexists(legacy):
        raise ValueError("Destination already has local data. Cannot replace it.")
    if link_from is not None:
        old = _location(link_from.expanduser().resolve())
        sources = db.execute(
            "SELECT DISTINCT journal,origin FROM bindings WHERE location=? AND token=?",
            (old, token),
        ).fetchall()
        if len(sources) != 1:
            raise ValueError("No matching registered original root and marker in this data home.")
        stem, label = sources[0]
        path = _journal(home, stem)
    else:
        known = db.execute("SELECT 1 FROM bindings WHERE token=?", (token,)).fetchone()
        if known and not separate:
            raise ValueError(_COPY)
        if separate and not (known or mismatch):
            raise ValueError("Expected a copy of a registered project marker.")
        new = not os.path.lexists(legacy)
        if preview is not None:
            if new:
                return _journal(preview, stem, create=True), label
            return _journal(home, stem), label
        if token is None:
            try:
                token = _new_marker(marker)
            except OSError as exc:
                if (
                    reserved
                    or separate
                    or exc.errno not in (errno.EACCES, errno.EPERM, errno.EROFS)
                ):
                    raise
                # Preserve access to pre-existing read-only checkouts.
                warnings.warn(
                    "Cannot create a project marker. Using path-based storage. "
                    "Register this directory before moving it.",
                    RuntimeWarning,
                    stacklevel=3,
                )
                return _journal(home, stem, create=new), label
        path = _journal(home, stem, create=new)
    db.execute("INSERT INTO bindings VALUES(?,?,?,?,?)", (token, directory, location, stem, label))
    return path, label


def resolve_journal(
    root: Path, home: Path, *, link_from=None, separate=False, preview: Path | None = None
):
    """Serialize registration across processes, including first open by multiple agents."""
    if preview is None and link_from is None and not separate:
        # The usual path never takes a writer lock. Look up a committed
        # registration before opening the marker: a concurrent first open
        # might have created the file without finishing its contents yet.
        with _registry(home, read_only=True) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='bindings'").fetchone():
                rows = db.execute(
                    "SELECT token,journal,origin FROM bindings WHERE directory=? AND location=?",
                    (_directory(root), _location(root)),
                ).fetchall()
                if rows:
                    token = _read_marker(_marker_path(root))
                    for row in rows:
                        if token == row["token"]:
                            return _journal(home, row["journal"]), row["origin"]
    with _registry(home, read_only=preview is not None) as db:
        return _bind(db, root, home, link_from=link_from, separate=separate, preview=preview)


@contextmanager
def _registry(home, *, read_only=False):
    index = home / "project-bindings.db"
    if not read_only:
        try:
            index.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
    create_temp = read_only and not os.path.lexists(index)
    if not create_temp:
        meta = index.lstat()
        if not _regular(meta) or meta.st_nlink > 1:
            raise ValueError("Invalid local project registry.")
        # A failed first registration can leave a zero-byte SQLite file.
        create_temp = read_only and meta.st_size == 0
    uri = ":memory:" if create_temp else index.as_uri() + ("?mode=ro" if read_only else "?mode=rw")
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
        if not read_only or create_temp:
            db.execute(_SCHEMA)
        if read_only:
            db.execute("PRAGMA query_only=ON")
        yield db


# Reject unexpected tables, including personal-only data, and never accept a
# journal filename from command input. Recovery operates only on local storage.
_CORE = {"notes", "tasks", "dispatches", "sqlite_sequence"}
_OPTIONAL = {
    "task_requests",
    "task_claims",
    "git_checkpoints",
    "transfer_origins",
    "worker_leases",
    "worker_ollama",
    "project_memories",
    "project_memory_ids",
    "project_memory_versions",
    "project_memory_events",
    "project_memory_requests",
    "project_journal_origin",
    "project_search_heads",
    "project_search_terms",
}


def _inspect_journal(stack, path, *, empty=False, confirming=False):
    """Check the closed file, locking out other writers during confirmation."""
    from .project_search import _TRIGGERS
    from .store import _VERSION_TRIGGER

    meta = path.lstat()
    if not _regular(meta) or meta.st_nlink > 1:
        raise ValueError("Project recovery requires a regular, unlinked local journal.")
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Close all project clients and finish SQLite recovery first.")
    # Keep the descriptor open until SQLite closes. On POSIX, closing even a
    # second descriptor to the file releases the process's SQLite byte locks.
    stream = stack.enter_context(path.open("rb"))
    if not os.path.samestat(meta, os.fstat(stream.fileno())):
        raise ValueError("Project journal changed while opening it.")
    header = stream.read(20)[18:]
    if header not in (b"\x01\x01", b"\x02\x02"):
        raise ValueError("Expected a closed local ContextDock project database.")
    wal = header == b"\x02\x02"
    # A read-only WAL connection can create -wal and -shm files. Only preview
    # a closed, checkpointed file as immutable. Confirmation checks its digest
    # again under the writer lock, since a WAL reader cannot exclude writers.
    mode = "?mode=ro"
    if wal:
        mode = "?mode=rw" if confirming else "?mode=ro&immutable=1"
    conn = stack.enter_context(closing(sqlite3.connect(path.as_uri() + mode, uri=True, timeout=5)))
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("BEGIN IMMEDIATE" if wal and confirming else "BEGIN")
    if (
        conn.execute("PRAGMA application_id").fetchone()[0] != 0
        or conn.execute("PRAGMA user_version").fetchone()[0] != 1
    ):
        raise ValueError("Not a supported ContextDock project database.")
    tables = set()
    for kind, name, sql in conn.execute("SELECT type,name,sql FROM sqlite_master"):
        if kind == "index":
            continue
        if (
            kind == "trigger"
            and name in (*_TRIGGERS, "task_version_changed")
            and sql == _TRIGGERS.get(name, _VERSION_TRIGGER).strip().replace(" IF NOT EXISTS", "")
        ):
            continue
        if kind != "table" or not sql or not sql.upper().startswith("CREATE TABLE "):
            raise ValueError("Unexpected object in project database.")
        tables.add(name)
    if not _CORE <= tables <= _CORE | _OPTIONAL:
        raise ValueError("Expected a project journal without personal or unknown tables.")
    if ("project_memories" in tables) != ("project_memory_versions" in tables):
        raise ValueError("Incomplete project memory history.")
    if (
        conn.execute("PRAGMA quick_check(1)").fetchone() != ("ok",)
        or conn.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Project journal failed SQLite integrity checks.")
    # Use known columns, not just a table count, to identify legacy journals.
    conn.execute(
        "SELECT id,agent,kind,body,files,to_agent,created_at,request_id FROM notes LIMIT 0"
    )
    conn.execute("SELECT id,revision,created_by,title,status,owner,handoff_id FROM tasks LIMIT 0")
    for table in ("dispatches", "worker_leases"):
        if (
            table in tables
            and conn.execute(
                f"SELECT 1 FROM {table} WHERE expires>? LIMIT 1", (time.time(),)
            ).fetchone()
        ):
            raise ValueError("The project has active workers or dispatches. Stop clients first.")
    if (
        "project_memories" in tables
        and conn.execute(
            "SELECT 1 FROM project_memories m LEFT JOIN project_memory_versions v "
            "ON m.id=v.memory_id GROUP BY m.id HAVING count(v.revision)<>m.revision "
            "OR min(v.revision)<>1 OR max(v.revision)<>m.revision LIMIT 1"
        ).fetchone()
    ):
        raise ValueError("Incomplete project memory history.")
    if empty and any(conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in tables):
        raise ValueError("Destination has local data. Recovery cannot replace it.")
    counts = {}
    for label, table in (
        ("notes", "notes"),
        ("tasks", "tasks"),
        ("memories", "project_memories"),
        ("revisions", "project_memory_versions"),
    ):
        counts[label] = (
            conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0
        )
    stream.seek(0)
    fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
    if not os.path.samestat(meta, path.lstat()):
        raise ValueError("Project journal changed while opening it.")
    return counts, fingerprint


def recover(root: Path, home: Path, original: Path, *, confirm=None):
    """Bind an unregistered pre-marker journal after a move, without moving its bytes."""
    root, home = root.resolve(strict=True), home.expanduser().resolve(strict=True)
    original = original.expanduser()
    if os.path.lexists(original):
        raise ValueError("The previous project path still exists. Use that project directly.")
    original = original.resolve()
    if (
        not root.is_dir()
        or root == home
        or root.is_relative_to(home / "personal")
        or original.is_relative_to(home / "personal")
    ):
        raise ValueError("Project recovery cannot target a private data directory.")
    old, new = _location(original), _location(root)
    source = _journal(home, old)
    dest = home / f"{new}.sqlite3"
    marker = _marker_path(root)
    directory = _directory(root)
    token = _read_marker(marker)
    # Preview never creates a journal, registry or marker. Even an incorrect
    # confirmation must not leave a new empty registry in a legacy home.
    if confirm is not None and not os.path.lexists(home / "project-bindings.db"):
        _confirm(confirm, recover(root, home, original)["digest"])
    with ExitStack() as stack, _registry(home, read_only=confirm is None) as db:
        bindings = db.execute(
            "SELECT * FROM bindings WHERE journal IN (?,?) OR location IN (?,?) "
            "OR directory=? OR token=?",
            (old, new, old, new, directory, token),
        ).fetchall()
        expected = (token, directory, new, new, root.name or str(root))
        if bindings and (len(bindings) != 1 or tuple(bindings[0]) != expected):
            raise ValueError(
                "Already registered project or copied marker. Use project link for a copy."
            )
        counts, src_hash = _inspect_journal(stack, source, confirming=confirm is not None)
        dest_hash = None
        if bindings or os.path.lexists(dest):
            _, dest_hash = _inspect_journal(
                stack, _journal(home, new), empty=True, confirming=confirm is not None
            )
        binding = [
            str(home),
            str(original),
            str(root),
            directory,
            token,
            bool(bindings),
            src_hash,
            dest_hash,
        ]
        digest = hashlib.sha256(json.dumps(binding).encode()).hexdigest()
        if confirm is not None:
            _confirm(confirm, digest)
            if (
                os.path.lexists(original)
                or os.path.lexists(dest) != (dest_hash is not None)
                or _directory(root) != directory
                or _marker_path(root) != marker
                or _read_marker(marker) != token
            ):
                raise ValueError("Project changed. Preview recovery again.")
            token = token or _new_marker(marker)
            if bindings:
                db.execute(
                    "UPDATE bindings SET journal=?,origin=? WHERE token=? AND directory=?",
                    (old, original.name, token, directory),
                )
            else:
                db.execute(
                    "INSERT INTO bindings VALUES(?,?,?,?,?)",
                    (token, directory, new, old, original.name),
                )
        return {
            "dry_run": confirm is None,
            "digest": digest,
            "database": str(source),
            "replaced_empty_binding": bool(bindings),
            **counts,
        }


def _confirm(supplied, expected):
    if (
        not isinstance(supplied, str)
        or not supplied.isascii()
        or not secrets.compare_digest(supplied, expected)
    ):
        raise ValueError("Invalid or outdated confirmation. Preview recovery again.")


def unlink(root: Path, home: Path, original: Path, *, dry_run=False):
    """Remove only the copy's registration. The marker and shared journal stay intact."""
    from .store import project_paths

    _, other = project_paths(original)
    token = _read_marker(_marker_path(root))
    if not token or _read_marker(_marker_path(other)) != token:
        raise ValueError("The copy and the original must have matching project markers.")
    copy_id, original_id = _directory(root), _directory(other)
    if copy_id == original_id:
        raise ValueError("Choose a linked copy distinct from the original checkout.")
    if not os.path.lexists(home / "project-bindings.db"):
        raise ValueError("No registered link in this data home.")
    with _registry(home, read_only=dry_run) as db:
        rows = db.execute(
            "SELECT directory,journal FROM bindings WHERE token=? ORDER BY rowid", (token,)
        ).fetchall()
        journals = {r["directory"]: r["journal"] for r in rows}
        stem = journals.get(copy_id)
        if not stem or journals.get(original_id) != stem:
            raise ValueError("The two directories do not share a registered journal.")
        # In a v2.1 registry, link always appended a new row after its source.
        # Protect the initial registration even if its path has since changed.
        first = next(r["directory"] for r in rows if r["journal"] == stem)
        if copy_id == first:
            raise ValueError("Cannot unlink the original registration. Run unlink on its copy.")
        _journal(home, stem)
        if not dry_run:
            db.execute(
                "DELETE FROM bindings WHERE token=? AND directory=? AND journal=?",
                (token, copy_id, stem),
            )
    return {
        "dry_run": dry_run,
        "unlinked": not dry_run,
        "journal_preserved": True,
        "next": "Use project separate for an empty journal or project link --from ORIGINAL to reconnect.",
    }
