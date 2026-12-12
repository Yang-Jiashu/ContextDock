"""One-shot JSON interface to a locally selected, trusted text program."""

import hashlib
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import Thread

PROTOCOL = "contextdock.worker.v1"
MAX_BYTES = 64 * 1024


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def _interpreter(root: Path, search: str) -> str:
    if not getattr(sys, "frozen", False):
        # Preserve the current venv. A packaged app, by contrast, cannot
        # interpret a script by starting another copy of itself.
        return sys.executable
    executable = "python.exe" if os.name == "nt" else "python3"
    found = shutil.which(executable, path=search)
    if found and os.path.isabs(found) and not Path(found).resolve().is_relative_to(root):
        return found
    raise ValueError("Install Python 3 outside this project to use a .py adapter")


@dataclass(frozen=True, repr=False)
class Adapter:
    """Local launch configuration. None of its fields enter the shared journal."""

    path: Path
    digest: bytes
    prefix: tuple[str, ...]

    @classmethod
    def load(cls, path, root: Path, search: str):
        if not path or not Path(path).is_absolute():
            raise ValueError("Use --adapter with an absolute path to a trusted text adapter")
        source = Path(path)
        try:
            target = source.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("Cannot resolve the trusted adapter path") from exc
        if source.is_relative_to(root) or target.is_relative_to(root) or not target.is_file():
            raise ValueError("Choose a trusted adapter file outside this project")
        suffix = target.suffix.lower()
        prefix = ()
        if suffix == ".py":
            prefix = (_interpreter(root, search), "-I", "-X", "utf8")
        elif (
            suffix in (".bat", ".cmd")
            or (os.name == "nt" and suffix != ".exe")
            or not os.access(target, os.X_OK)
        ):
            raise ValueError("Choose an executable (.exe on Windows) or a .py file")
        return cls(target, _digest(target), prefix)

    def command(self) -> list[str]:
        # Reject accidental updates during a live session. Dependencies, the
        # interpreter and the host still belong to the local operator's trust boundary.
        try:
            current = self.path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ValueError("Cannot resolve the trusted adapter path") from exc
        if current != self.path or not current.is_file() or _digest(current) != self.digest:
            raise ValueError("The external program changed. Restart its worker.")
        return [*self.prefix, str(self.path)]


def encode(instructions: str, fields: dict) -> bytes:
    message = {"protocol": PROTOCOL, "instructions": instructions.strip(), **fields}
    body = (json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    if len(body) > MAX_BYTES:
        raise ValueError("Adapter input too large")
    return body


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate adapter response field")
    return data


def decode(body: str) -> str:
    line = body.removesuffix("\n").removesuffix("\r")
    if "\n" in line or "\r" in line:
        raise ValueError("Expected one response line")
    result = json.loads(body, object_pairs_hook=_unique)
    if (
        not isinstance(result, dict)
        or set(result) != {"protocol", "answer"}
        or result["protocol"] != PROTOCOL
        or not isinstance(result["answer"], str)
    ):
        raise ValueError("Invalid adapter response")
    return result["answer"]


class Reply:
    """Drain an unbuffered pipe without unbounded capture, even for a stalled adapter."""

    def __init__(self, stream):
        self.data = bytearray()
        self.complete = False
        self.thread = Thread(target=self._read, args=(stream,), daemon=True)
        self.thread.start()

    def _read(self, stream):
        try:
            while len(self.data) <= MAX_BYTES:
                chunk = stream.read(MAX_BYTES + 1 - len(self.data))
                if not chunk:
                    self.complete = True
                    return
                self.data.extend(chunk)
        except (OSError, ValueError):
            # The worker can close the pipe on timeout or cancellation.
            return

    def check(self):
        if len(self.data) > MAX_BYTES:
            raise ValueError("Adapter response too large")

    def result(self, *, timeout: float) -> bytes:
        # Do not wait indefinitely for a child that inherited the pipe.
        self.thread.join(timeout=min(1, timeout))
        self.check()
        if not self.complete:
            raise ValueError("Incomplete adapter response")
        return bytes(self.data)
