"""ContextDock v1. A provider-independent, project-scoped request/reply interface.

Contexts are bound at construction. An untrusted request cannot select a project, change
the writer, open a file, dispatch a model or run a command. Only shared journal and project memory data
is accessible. The stdio framing in context_cli uses this same interface.
"""

import sqlite3
from pathlib import Path

from . import project_memory
from .brief import brief
from .errors import MemoryVersionConflict
from .store import KINDS, Store, TaskVersionConflict, clean

VERSION = 1
MAX_LINE = 65536

# Keep discovery and the field allowlist in sync. Optional fields must be omitted
# rather than set to null. No implicit string-to-number or boolean-to-int coercion.
_OPERATIONS = {
    # name        required                         optional
    "describe": ((), ()),
    "snapshot": ((), ("limit",)),
    "pull": ((), ("after", "limit")),
    "brief": ((), ("limit", "max_chars", "lang")),
    "get": (("record_type", "record_id"), ()),
    "search": (("query",), ("limit", "before", "kind", "author", "to_agent", "file")),
    "find": (("query",), ("limit", "min_score")),
    "tasks": ((), ("limit", "before", "status", "owner", "to_agent")),
    "publish": (("body",), ("kind", "files", "to_agent", "task_title", "request_id")),
    "claim": (("task_id",), ("task_version", "revision")),
    "release": (("task_id",), ("task_version", "revision")),
    "finish": (("task_id", "summary"), ("task_version", "revision")),
    "memory_publish": (("body",), ("kind", "source_note", "valid_until", "request_id")),
    "memory_recall": (("query",), ("limit", "min_score")),
    "memory_list": ((), ("limit", "before")),
    "memory_get": (("memory_id",), ()),
    "memory_history": (("memory_id",), ("limit", "before")),
    "memory_correct": (("memory_id", "revision", "body"), ("valid_until",)),
    "memory_archive": (("memory_id", "revision"), ()),
    "memory_restore": (("memory_id", "revision"), ("from_revision", "valid_until")),
    "memory_forget": (("memory_id", "revision"), ()),
}
_MEMORY_CHANGES = {"memory_correct", "memory_archive", "memory_restore", "memory_forget"}
_WRITE = {"publish", "claim", "release", "finish", "memory_publish"} | _MEMORY_CHANGES
_NUMBERS = {
    "record_id",
    "task_id",
    "task_version",
    "revision",
    "limit",
    "before",
    "after",
    "max_chars",
    "source_note",
    "memory_id",
    "from_revision",
}


def error(code: str, message: str, request_id=None) -> dict:
    return {
        "v": VERSION,
        "id": request_id,
        "ok": False,
        "error": {"code": code, "message": message},
    }


def _identifier(token):
    if token is None or (type(token) is int and 0 <= token < 2**53):
        return token
    if isinstance(token, str) and token.isprintable() and clean(token, "id", 128) == token:
        return token
    raise ValueError("Use a short string or safe integer id")


def _parameters(op: str, data: dict) -> None:
    required, optional = _OPERATIONS[op]
    if set(data).difference(required, optional):
        raise ValueError(f"Unexpected field for {op}. Check describe.")
    for key in required:
        if key not in data:
            raise ValueError(f"Missing {key}")
    if op in ("claim", "release", "finish") and not {"revision", "task_version"}.intersection(data):
        raise ValueError("Supply task_version or revision from the current task")
    for key, value in data.items():
        if key in _NUMBERS:
            minimum = 0 if key == "after" else 1
            if type(value) is not int or not minimum <= value < 2**63:
                raise ValueError(f"Invalid integer for {key}")
        elif key == "min_score":
            if type(value) not in (int, float):
                raise ValueError("min_score must be a number")
        elif key == "files":
            if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
                raise ValueError("files must be an array of relative path strings")
        elif not isinstance(value, str):
            raise ValueError(f"{key} must be a string")
    if "lang" in data and data["lang"] not in ("en", "zh"):
        raise ValueError("Use lang en or zh")


class Context:
    """One local project and agent per adapter. request() consumes and returns JSON objects."""

    def __init__(
        self,
        project: str | Path,
        agent: str,
        *,
        home: str | Path | None = None,
        read_only: bool = False,
    ):
        self._store = Store(Path(project), agent, home=Path(home) if home is not None else None)
        self._read_only = read_only
        # A routing check for persisted cursors, not an authentication token.
        self.scope = self._store.workspace_id

    def request(self, message: dict) -> dict:
        """Return a v1 envelope. Clients should check ok before consuming result."""
        ident = None
        try:
            if not isinstance(message, dict):
                return error("invalid_request", "Expected one JSON object")
            data = message.copy()
            ident = _identifier(data.pop("id", None))
            version = data.pop("v", None)
            if type(version) is not int or version != VERSION:
                return error("unsupported_version", "Expected v=1", ident)
            if data.pop("scope", self.scope) != self.scope:
                return error("scope_mismatch", "Cursor belongs to a different project", ident)
            op = data.pop("op", None)
            if not isinstance(op, str) or op not in _OPERATIONS:
                return error("unknown_op", "Use describe for available operations", ident)
            if self._read_only and op in _WRITE:
                return error("read_only", "Writes are disabled for this adapter", ident)
            _parameters(op, data)
            result = self._execute(op, data)
            return {"v": VERSION, "id": ident, "ok": True, "scope": self.scope, "result": result}
        except UnicodeError:
            return error("invalid_request", "Use valid UTF-8 text", ident)
        except MemoryVersionConflict as exc:
            response = error("memory_changed", str(exc), ident)
            response["error"].update(memory_id=exc.memory_id, current_revision=exc.current_revision)
            return response
        except TaskVersionConflict as exc:
            response = error("task_changed", str(exc), ident)
            response["error"].update(
                task_id=exc.task_id, task_version=exc.task_version, revision=exc.revision
            )
            return response
        except ValueError as exc:
            return error("invalid_request", str(exc), ident)
        except (sqlite3.Error, OSError):
            return error("storage_error", "Could not access this project journal", ident)

    def _execute(self, op: str, data: dict) -> dict:
        store = self._store
        if op == "describe":
            return {
                "protocol": "contextdock",
                "project": store.project,
                "agent": store.agent,
                "read_only": self._read_only,
                "max_line_bytes": MAX_LINE,
                "kinds": list(KINDS),
                "memory_kinds": list(project_memory.KINDS),
                "operations": {
                    method: {
                        "required": list(req),
                        "optional": list(opt),
                        "writes": method in _WRITE,
                        **(
                            {"require_one_of": ["task_version", "revision"]}
                            if method in ("claim", "release", "finish")
                            else {}
                        ),
                    }
                    for method, (req, opt) in _OPERATIONS.items()
                    if not (self._read_only and method in _WRITE)
                },
            }
        if op == "snapshot":
            return store.read(**data)
        if op == "pull":
            return store.read(after=data.get("after", 0), limit=data.get("limit", 20))
        if op == "brief":
            state = project_memory.brief_state(store, limit=data.pop("limit", None))
            return {"revision": state["revision"], "markdown": brief(state, **data)}
        if op == "find":
            from .find import find

            return find(store, **data)
        if op == "memory_publish":
            return project_memory.publish(store, **data)
        if op == "memory_recall":
            return project_memory.recall(store, **data)
        if op == "memory_get":
            return project_memory.get(store, **data)
        if op in ("memory_list", "memory_history"):
            return project_memory.page(store, **data)
        if op in _MEMORY_CHANGES:
            return project_memory.change(store, op.removeprefix("memory_"), **data)
        if op == "get":
            return store.get(**data)
        if op == "search":
            return store.search(agent=data.pop("author", None), **data)
        if op == "tasks":
            return store.list_tasks(**data)
        if op == "publish":
            kind = data.pop("kind", "handoff" if "task_title" in data else "note")
            if kind == "handoff":
                return store.handoff(**data)
            if "task_title" in data:
                raise ValueError("task_title requires kind handoff")
            return {"note": store.write(kind=kind, **data), "task": None}
        if op in ("claim", "release", "finish"):
            revision = data.pop("revision", None)
            version = data.pop("task_version", None)
            return {
                "task": store.change_task(
                    action=op, expected_revision=revision, expected_task_version=version, **data
                )
            }
        raise ValueError("Unsupported operation")
