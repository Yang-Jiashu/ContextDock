"""Observe the installed foreground assistant without manual sync or tick commands.

This is a real-time test, typically just over a minute. It uses a temporary
personal space, a loopback-only random port and synthetic calendar data.
"""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .secretary_field import schedule
else:
    from secretary_field import schedule


def exercise(root):
    calendar = root / "day.ics"
    when = (datetime.now(UTC) + timedelta(days=2)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    prefix = [sys.executable, "-m", "contextdock", "--home", str(root / "assistant")]
    env = {**os.environ, "PYTHONUTF8": "1"}

    def cli(*args):
        return json.loads(subprocess.check_output([*prefix, *map(str, args)], timeout=60, env=env))

    @contextmanager
    def host():
        # Discard one-use links and keep this isolated from all user accounts.
        with subprocess.Popen(
            [*prefix, "personal", "--port", "0"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            env=env,
        ) as process:
            try:
                yield process
            finally:
                process.terminate()
                try:
                    process.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

    def observe(process, state, hour=None):
        started = time.monotonic()
        while time.monotonic() - started < 90:
            if process.poll() is not None:
                raise RuntimeError("The personal assistant exited unexpectedly")
            item = cli("autonomy", "list")["grants"][0]
            if item["todo_id"] != grant["todo_id"]:
                raise AssertionError("The service duplicated a reminder")
            if item["state"] == state and (
                hour is None
                or (item["start"] and datetime.fromisoformat(item["start"]).hour == hour)
            ):
                print(state, item["start"], round(time.monotonic() - started, 1), flush=True)
                return
            time.sleep(2)
        raise AssertionError(f"Timed out waiting for {state} at {hour}")

    schedule(calendar, when, 10)
    attach = ["stream", "connect", "calendar", calendar]
    cli(*attach, "--confirm", cli(*attach)["digest"])
    cli(
        "secretary",
        "track",
        "Rehearsal",
        "--at",
        when.strftime("%Y-%m-%dT18:00"),
        "--zone",
        "UTC",
        "--every",
        "week",
        "--next",
        "Check stage access",
        "--why",
        "Backup date missing",
    )
    grant = cli(
        "autonomy",
        "grant",
        1,
        "--revision",
        1,
        "--minutes",
        40,
        "--not-before",
        when.isoformat(),
        "--deadline",
        when.replace(hour=17).isoformat(),
    )["grant"]
    if datetime.fromisoformat(grant["start"]).hour != 10:
        raise AssertionError("Did not avoid the original event")
    with host() as running:
        time.sleep(6)
        schedule(calendar, when, 11)
        observe(running, "planned", 11)
        schedule(calendar, when, 18)
        observe(running, "review")
        if cli("secretary", "focus")["focus"]["reason"] != "schedule":
            raise AssertionError("Missing scheduling decision")
    schedule(calendar, when, 10)
    with host() as running:
        observe(running, "planned", 10)
    cli("autonomy", "revoke", 1)
    with host() as running:
        time.sleep(5)
        observe(running, "revoked")
    print("Live rescheduling, escalation, restart and revocation passed")


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        exercise(Path(temp))
