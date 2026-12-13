"""Opt-in encrypted personal SQLite images. No plaintext vault files or journals."""

import errno
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from . import backup as snapshots
from .store import Store

# Distinct from portable backup envelopes. V1 authenticates version, salt and
# nonce as AAD. The key is session-local. Every changed image has a new nonce.
_MAGIC = b"CDVAULT\x01"
_SALT = 16
_PREFIX = len(_MAGIC) + _SALT
_HEADER = _PREFIX + 12
_LIMIT = 128 * 1024 * 1024
_INVALID = "Incorrect passphrase or damaged personal vault."


def _path(home):
    return snapshots._personal(home).with_suffix(".cdvault")


def exists(home):
    return os.path.lexists(_path(home))


def _require_support():
    if not all(hasattr(sqlite3.Connection, fn) for fn in ("serialize", "deserialize")):
        raise ValueError("This SQLite build lacks the serialization support required for a vault.")
    # SQLITE_TEMP_STORE=0 would silently ignore PRAGMA temp_store=MEMORY.
    with closing(sqlite3.connect(":memory:")) as db:
        if ("TEMP_STORE=0",) in db.execute("PRAGMA compile_options"):
            raise ValueError("This SQLite build forces temporary tables onto disk.")


def _derive(passphrase, salt):
    if not isinstance(passphrase, str) or not passphrase.strip():
        raise ValueError("A vault passphrase is required.")
    key = Scrypt(salt=salt, length=32, n=2**17, r=8, p=1).derive(passphrase.encode("utf-8"))
    return AESGCM(key)


@contextmanager
def _locked(path):
    # Keep the lock on a separate, stable inode across atomic vault replacements.
    # Its existence is not a lock. The OS releases the lock even on process death.
    lock = path.with_suffix(".cdvault.lock")
    if lock.is_symlink() or (lock.exists() and not lock.is_file()):
        raise ValueError("Invalid vault lock file.")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except ImportError:
                raise ValueError("File locking is unavailable on this platform.") from None
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise ValueError("Cannot acquire the personal vault lock.") from None
                if time.monotonic() >= deadline:
                    raise ValueError("The personal vault is busy. Try again.") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("No regular vault file found. Create it explicitly before unlocking.")
    with path.open("rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        if size > _LIMIT + _HEADER + 16:
            raise ValueError("Vault exceeds the 128 MiB limit.")
        data = handle.read(size + 1)
        if len(data) != size:
            raise ValueError("Vault changed while reading.")
    if not data.startswith(_MAGIC) or not _HEADER + 16 < len(data) <= _LIMIT + _HEADER + 16:
        raise ValueError("Invalid or unsupported vault.")
    return data


def _decrypt(data, cipher, salt):
    if data[len(_MAGIC) : _PREFIX] != salt:
        raise ValueError("Vault changed. Unlock it again.")
    try:
        return cipher.decrypt(data[_PREFIX:_HEADER], data[_HEADER:], data[:_HEADER])
    except InvalidTag:
        raise ValueError(_INVALID) from None


def _publish(path, data, *, create):
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if create:
            # Initial creation must never overwrite another process's file.
            os.link(temp, path)
        else:
            os.replace(temp, path)
    except FileExistsError:
        raise ValueError("Destination already exists.") from None
    except OSError:
        raise ValueError(
            "Cannot save the vault. Check disk space, permissions and filesystem."
        ) from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


@contextmanager
def _memory(image=None):
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        if image:
            db.deserialize(image)
        db.execute("PRAGMA temp_store=MEMORY")
        if db.execute("PRAGMA temp_store").fetchone()[0] != 2:
            raise ValueError("SQLite did not enable in-memory temporary storage.")
        db.execute("PRAGMA journal_mode=MEMORY")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        yield db


class _Vault:
    def __init__(self, path, salt, passphrase, *, create):
        self.path = path
        self._salt = salt
        self._cipher = _derive(passphrase, salt)
        self._guard = Lock()
        # Stage initial schema and optional import privately until both succeed.
        self._pending = b"" if create else None

    def close(self):
        with self._guard:
            self._cipher = None
            self._pending = None

    def _save(self, image, *, create):
        if len(image) > _LIMIT:
            raise ValueError("Vault exceeds the 128 MiB limit.")
        nonce = os.urandom(12)
        header = _MAGIC + self._salt + nonce
        sealed = self._cipher.encrypt(nonce, image, header)
        _publish(self.path, header + sealed, create=create)

    def publish_new(self):
        with _locked(self.path):
            self._save(self._pending, create=True)
            self._pending = None

    @contextmanager
    def transaction(self, *, write):
        # Never reuse a previous image after a failed write or another process's commit.
        with self._guard, _locked(self.path):
            if self._cipher is None:
                raise ValueError("Personal vault is locked.")
            image = self._pending
            if image is None:
                image = _decrypt(_read(self.path), self._cipher, self._salt)
            with _memory(image) as db:
                db.row_factory = sqlite3.Row
                if not write:
                    db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
                db.commit()
                if write:
                    updated = db.serialize()
                    if self._pending is not None:
                        self._pending = updated
                    elif updated != image:
                        self._save(updated, create=False)


def _create(home, passphrase, source=None):
    path = _path(home)
    if os.path.lexists(path):
        raise ValueError("Vault already exists. Unlock the existing vault.")
    if not isinstance(passphrase, str) or len(passphrase.strip()) < 12:
        raise ValueError("Use a vault passphrase of at least 12 characters.")
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    vault = _Vault(path, os.urandom(_SALT), passphrase, create=True)
    store = Store(path.parent, "phone", home=path.parent, isolated=True, vault=vault)
    if source is not None:
        tables = snapshots._identity(source, restoring=False)
        # Copy only the personal allowlist. Never replay leases, grants or dispatches.
        snapshots._copy_rows(source, tables, store, restoring=True)
    vault.publish_new()
    return store


def open_workspace(home, passphrase, *, create=False, import_existing=False) -> Store:
    """Open only the vault. Creating and copying plaintext both require explicit choices."""
    _require_support()
    path = _path(home)
    if import_existing:
        if not create:
            raise ValueError("Import is only available when creating a new vault.")
        original = snapshots._personal(home)
        if original.is_symlink() or not original.is_file():
            raise ValueError("No regular plaintext personal database found.")
        if original.stat().st_size > _LIMIT:
            raise ValueError("Plaintext database exceeds the 128 MiB vault import limit.")
        with _memory() as db:
            snapshots._snapshot(original, db, restoring=False)
            return _create(home, passphrase, db)
    if create:
        return _create(home, passphrase)
    if not path.parent.is_dir():
        raise ValueError("No personal vault found.")
    with _locked(path):
        salt = _read(path)[len(_MAGIC) : _PREFIX]
    vault = _Vault(path, salt, passphrase, create=False)
    return Store(path.parent, "phone", home=path.parent, isolated=True, vault=vault)


def backup(home, path) -> dict:
    """Copy ciphertext without unlocking. Authentication is checked during restore."""
    source = _path(home)
    target = Path(path).expanduser().absolute()
    if target.suffix.lower() != ".cdvault":
        raise ValueError("Use the .cdvault extension for encrypted vault copies.")
    if not source.parent.is_dir():
        raise ValueError("No personal vault found.")
    with _locked(source):
        data = _read(source)
    _publish(target, data, create=True)
    return {"path": str(target)}


def restore(home, path, passphrase) -> dict:
    """Restore a trusted vault copy to a new vault, without active authorizations."""
    _require_support()
    if exists(home):
        raise ValueError("Vault already exists. Choose a fresh home.")
    data = _read(Path(path).expanduser())
    salt = data[len(_MAGIC) : _PREFIX]
    image = _decrypt(data, _derive(passphrase, salt), salt)
    with _memory(image) as db:
        store = _create(home, passphrase, db)
        store.close()
        return {"path": str(store.path)}
