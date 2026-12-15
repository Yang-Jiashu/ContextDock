"""Run one text turn with the official DeepSeek Harness headless runner."""

import json
from dataclasses import dataclass
from pathlib import Path

from .api_provider import Connection

_KEY = "DEEPSEEK_API_KEY"
_INVALID = "DeepSeek Harness did not return a completed text answer."


def _profile(connection: Connection) -> str:
    # Start from an empty composition. The stock headless bundle inherits tools,
    # instructions, uploads and local integrations from dsh-base. The core loop
    # needs an empty native registry even when no tool implementations are loaded.
    route = {
        "api": "openai-completions",
        "apiKeyEnv": _KEY,
        "baseURL": connection.base_url,
        "compat": {
            "maxTokensField": "max_tokens",
            "supportsStore": False,
            "supportsUsageInStreaming": False,
        },
        "models": [{"id": connection.model, "contextWindow": 32768, "maxTokens": 4096}],
        "retryPolicy": {"mode": "normal", "maxRetries": 0},
    }
    selection = {"provider": "contextdock", "model": connection.model}
    plugins = (
        "agent",
        "llm",
        "session-store",
        "session-data-persisted",
        "session-projection",
        "tools",
        "tool-registry-native",
        "agent-loop",
    )
    core = "\n".join(f"    - id: {name}\n      name: '@deepseek-ai/dsh-{name}'" for name in plugins)
    # Only JSON-encoded public settings enter this YAML. The !!js expressions
    # are fixed DSH bindings. The request itself arrives on stdin.
    return f"""- insert:
{core}
    - id: sessions
      name: '@deepseek-ai/dsh-session-persistence-jsonl'
      config:
        root: !!js dshHomePath('sessions')
        compression: none
    - id: agent-default-model
      name: '@deepseek-ai/dsh-agent-default-model'
      config: {json.dumps(selection)}
    - id: system-prompt
      name: '@deepseek-ai/dsh-system-prompt'
      config:
        includeHarnessIdentity: false
        includeRuntimeContext: false
        personaPrefix: 'Answer using only the supplied text. No tools are available.'
    - id: llm-pi-ai
      name: '@deepseek-ai/dsh-llm-pi-ai'
      config:
        providers:
          contextdock: {json.dumps(route)}
    - id: headless-startup
      name: '@deepseek-ai/dsh-headless/startup'
    - id: headless-runner
      name: '@deepseek-ai/dsh-headless'
      inject: [headlessStartup]
      config:
        task: !!js ctx.headlessStartup.task
        json: !!js ctx.headlessStartup.json
"""


@dataclass(frozen=True, repr=False)
class Harness:
    executable: str
    connection: Connection

    @property
    def name(self):
        return self.connection.name

    @property
    def key(self):
        return self.connection.key

    @property
    def digest(self):
        return self.connection.digest

    def prepare(self, directory, env):
        home = Path(directory) / "dsh-home"
        profile = home / "profiles" / "contextdock"
        home.mkdir(mode=0o700)
        profile.mkdir(parents=True, mode=0o700)
        manifest = {"name": "contextdock", "private": True, "dsh": {"profile": {"bundles": []}}}
        (profile / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
        (profile / "cordis.patch.yml").write_text(_profile(self.connection), encoding="utf-8")
        # No inherited profile, Node hooks, proxy credentials or unrelated keys.
        keep = {"PATH", "LANG", "LC_ALL", "WINDIR", "SYSTEMROOT", "PATHEXT", "COMSPEC"}
        for name in list(env):
            if name.upper() not in keep:
                del env[name]
        for name in (
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "XDG_CONFIG_HOME",
            "DSH_HOME",
        ):
            env[name] = str(home)
        env.update(DEEPSEEK_API_KEY=self.key, DSH_TELEMETRY_DISABLED="1")
        return (self.executable, "--profile", "contextdock", "--json", "-")


def summary(output: bytes) -> str:
    """Accept only a completed, single-session, tool-free headless event stream."""
    try:
        events = [json.loads(line) for line in output.decode("utf-8").split("\n") if line.strip()]
    except (ValueError, RecursionError):
        raise ValueError(_INVALID) from None
    if len(events) < 2 or not all(isinstance(event, dict) for event in events):
        raise ValueError(_INVALID)
    opening, final = events[0], events[-1]
    session = opening.get("sessionId")
    reason = final.get("reason")
    text = final.get("text")
    if (
        opening.get("type") != "session"
        or not isinstance(session, str)
        or not session
        or any(event.get("type") not in ("status", "thinking", "text") for event in events[1:-1])
        or final.get("type") != "final"
        or final.get("sessionId") != session
        or not isinstance(reason, dict)
        or reason.get("kind") != "completed"
        or final.get("truncated")
        or not isinstance(text, str)
        or not text.strip()
    ):
        raise ValueError(_INVALID)
    return text
