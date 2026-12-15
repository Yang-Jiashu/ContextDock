"""Temporary workers owned by a single authenticated local Personal tab."""

from contextlib import ExitStack, suppress
from threading import BoundedSemaphore, Lock

from . import api_provider, ollama, worker
from .store import name

ROUTES = {"/api/engines/" + action for action in ("list", "test", "start", "stop")}
_CLI = ("codex", "claude", "dsh")
_FIELDS = {"engine", "agent"}
_CONNECTION = _FIELDS | {"protocol", "base_url", "model", "key"}


class EngineManager:
    """Never read an ambient API key for a destination supplied by the UI."""

    def __init__(self, store):
        self.store = store
        self._lock = Lock()
        self._checks = BoundedSemaphore(2)
        self._running = {}
        self._closed = False

    def close(self):
        with self._lock, ExitStack() as stack:
            self._closed = True
            for resources, _ in self._running.values():
                stack.callback(resources.close)
            self._running.clear()

    def _stop(self, agent):
        resources, _ = self._running.pop(agent)
        resources.close()

    def _list(self):
        for agent, (_, alive) in list(self._running.items()):
            if not alive():
                self._stop(agent)
        engines = []
        for engine in worker.BUILTINS:
            available = engine not in _CLI
            if not available:
                with suppress(ValueError):
                    worker.executable(engine, self.store.root)
                    available = True
            engines.append({"engine": engine, "available": available})
        return {"engines": engines, "running": sorted(self._running)}

    def handle(self, action, data):
        with self._lock:
            if self._closed:
                raise ValueError("This session has ended.")
            if action == "list" and not data:
                return self._list()
            agent = name(data.get("agent"))
            if agent == "phone" or agent != data["agent"]:
                raise ValueError("Choose a worker name other than phone.")
            if action == "stop" and set(data) == {"agent"}:
                if agent not in self._running:
                    raise ValueError("Only stop workers started in this session.")
                self._stop(agent)
                return {"ok": True, "agent": agent}
        engine = data.get("engine")
        if action not in ("start", "test") or engine not in worker.BUILTINS:
            raise ValueError("Choose an available engine.")
        connection = None
        model = None
        result = {"ok": True, "agent": agent, "engine": engine}
        if set(data) == _CONNECTION and engine != "ollama":
            connection = api_provider.Connection(
                data["protocol"], data["base_url"], data["model"], data["key"]
            )
            worker.validate_connection(engine, connection)
            if connection.key and connection.key in agent:
                raise ValueError("Keep the API key out of the worker name.")
            result["model"] = connection.name
        elif set(data) == _FIELDS | {"model"} and engine == "ollama":
            model = data["model"]
            if not isinstance(model, str) or not model.strip():
                raise ValueError("Choose an installed Ollama model.")
        elif set(data) != _FIELDS or engine not in ("codex", "claude"):
            raise ValueError("Check the connection settings for this worker.")
        if engine in _CLI:
            worker.executable(engine, self.store.root)
        if action == "test":
            if not self._checks.acquire(blocking=False):
                raise ValueError("Another check is running. Please retry shortly.")
            try:
                if connection is not None:
                    api_provider.check(connection)
                elif model is not None:
                    result["model"] = ollama.connect(model).name
                return result
            finally:
                self._checks.release()
        with self._lock:
            if self._closed:
                raise ValueError("This session has ended.")
            if agent in self._running:
                raise ValueError("This worker is already running.")
            if len(self._running) >= 8:
                raise ValueError("Stop a worker before adding another one.")
            context = worker.worker_group(
                self.store,
                [f"{engine}={agent}"],
                provider_connections={engine: connection} if connection else None,
                ollama_model=model,
            )
            with ExitStack() as resources:
                alive = resources.enter_context(context)
                self._running[agent] = resources.pop_all(), alive
            return result
