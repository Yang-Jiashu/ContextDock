"""Claude Code with a dedicated Messages endpoint and no ambient authentication."""

from dataclasses import dataclass
from pathlib import Path

from .api_provider import Connection


@dataclass(frozen=True, repr=False)
class Gateway:
    argv: tuple[str, ...]
    connection: Connection

    @property
    def key(self):
        return self.connection.key

    @property
    def name(self):
        return self.connection.name

    @property
    def digest(self):
        return self.connection.digest

    def prepare(self, directory, env):
        # Claude Code adds /v1/messages. A profile's base includes /v1 so the
        # very same connection can also be used by the direct Messages client.
        home = Path(directory) / "claude-home"
        home.mkdir(mode=0o700)
        env.update(
            CLAUDE_CONFIG_DIR=str(home),
            ANTHROPIC_BASE_URL=self.connection.base_url.removesuffix("/v1"),
            ANTHROPIC_API_KEY=self.key,
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            DISABLE_AUTOUPDATER="1",
        )
        return (*self.argv, "--bare", "--model", self.connection.model)
