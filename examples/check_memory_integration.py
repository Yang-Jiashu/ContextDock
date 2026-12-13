"""Reproduce the v2 round trip with real DocThinker, isolated data and no model calls.

Run with Python after installing both projects into one trusted environment.
Only the example's own fixture is approved. Never automate approval of user data.
"""

import asyncio
import gc
import json
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from docthinker.memory_core import SQLiteLongHorizonBackend

from contextdock import assistant, conversations, memory_rank
from contextdock.docthinker_backend import project_memory_core
from contextdock.store import Store
from contextdock.worker import _lease


async def run(root):
    home = root / "data"
    project = root / "work"
    project.mkdir()
    source = root / "long_horizon_memory.db"
    db = SQLiteLongHorizonBackend(source)
    preference = "I prefer reading the checklist on my phone before each release."
    db.consolidate(
        "demo",
        "Remember this preference",
        preference,
        concepts=["preference"],
        scope="session",
        timestamp=time.time(),
    )
    gc.collect()
    before = source.read_bytes()

    def cli(*args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-m", "contextdock", "--home", str(home), *args],
                encoding="utf-8",
                cwd=project,
            )
        )

    selection = (str(source), "--scope", "session", "--session", "demo", "--query", "checklist")
    review = cli("docthinker", "preview", *selection)
    assert len(review["items"]) == 1 and "checklist on my phone" in review["items"][0]["body"]
    cli("docthinker", "import", *selection, "--confirm", review["digest"])
    assert before == source.read_bytes()
    print("1. Imported one reviewed DocThinker preference. The source database was unchanged.")

    space = assistant.workspace(None, home)
    (record,) = memory_rank.suggest(space, query="release checklist")["memories"]
    worker = Store(space.root, "reviewer", home=space.path.parent, isolated=True)
    with _lease(worker, "stdio"):
        request = {
            "text": "Prepare the release checklist",
            "agent": "reviewer",
            "lang": "en",
            "thread_id": None,
            "memory_ids": [],
        }
        assert "on my phone" not in conversations.preview(space, **request)["body"]
        request["memory_ids"] = [record["id"]]
        assert "on my phone" in conversations.preview(space, **request)["body"]
    print("2. A local test worker preview includes the preference only after selection.")

    core = project_memory_core(project, home=home)

    async def lookup(session):
        return (
            await core.recall(session_id=session, query="release checklist")
        ).retrieval_instruction

    assert "on my phone" not in await lookup("private")
    cli(
        "--project",
        str(project),
        "--agent",
        "author",
        "memory",
        "publish",
        "Release checklist requires two reviewers",
        "--kind",
        "decision",
    )
    assert "two reviewers" in await lookup("first")
    cli(
        "--project",
        str(project),
        "--agent",
        "qa",
        "memory",
        "correct",
        "1",
        "Release checklist requires three reviewers",
        "--revision",
        "1",
    )
    current = await lookup("second")
    assert "three reviewers" in current and "two reviewers" not in current
    assert "on my phone" not in current
    print(
        "3. A second agent corrected the shared decision. DocThinker now recalls three reviewers."
    )
    print("PASS. The private preference remained outside the shared project.")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(run(Path(directory)))
        gc.collect()
