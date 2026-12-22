"""Offline project migration check. Run with trusted local wheels only.

    python examples/check_project_migration.py contextdock-2.2.0-py3-none-any.whl

Install 3.0.0 in this interpreter, or supply --new-wheel PATH with dependencies
already installed. The test executes both packages, using synthetic data only.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

_CHILD = """
import runpy, sys
package = sys.argv.pop(1)
if package:
    sys.path.insert(0, package)
runpy.run_module("contextdock", run_name="__main__", alter_sys=True)
"""


def same(actual, expected):
    if actual != expected:
        raise AssertionError(f"Expected {expected!r}, got {actual!r}")


def unpack(wheel, target, versions):
    with ZipFile(wheel) as archive:
        found = [v for v in versions if f"contextdock-{v}.dist-info/METADATA" in archive.namelist()]
        if len(found) != 1:
            raise ValueError(f"Expected a ContextDock wheel for one of {versions}")
        archive.getinfo("contextdock/__main__.py")
        archive.extractall(target)
    return found[0]


def client(root, package, home, project):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CONTEXTDOCK_", "GIT_"))}
    env.update(HOME=str(root), USERPROFILE=str(root), GIT_CEILING_DIRECTORIES=str(root))
    project.mkdir(exist_ok=True)

    def call(*args):
        cmd = [sys.executable, "-I", "-X", "utf8", "-c", _CHILD, str(package)]
        cmd.extend(
            ["--lang", "en", "--home", str(home), "--project", str(project), "--agent", "alice"]
        )
        transferring = args[:2] in (("project", "backup"), ("project", "restore"))
        if transferring:
            args = (*args, "--passphrase-stdin")
        result = subprocess.run(
            [*cmd, *map(str, args)],
            check=False,
            cwd=root,
            env=env,
            capture_output=True,
            encoding="utf-8",
            input="synthetic migration fixture only\n" if transferring else "",
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError((args, result.stderr, result.stdout))
        if args[0] in ("--version", "brief"):
            return result.stdout.strip()
        return json.loads(result.stdout)

    return call


def exercise(root, old, new, old_version):
    project, home = root / "工程 Alpha", root / "home A"
    legacy = client(root, old, home, project)
    same(legacy("--version"), f"ContextDock {old_version}")
    source = legacy("write", "Review of payment retry limits")
    for title in ("重试策略", "保留审计记录", "启用幂等检查"):
        legacy("memory", "publish", title, "--kind", "decision", "--source-note", source["id"])
    for revision in range(1, 6):
        latest = f"支付失败最多重试 {revision} 次"
        legacy("memory", "correct", 1, latest, "--revision", revision)
    history = legacy("memory", "history", 1)
    versions = history["result"]["memories"]
    same([v["revision"] for v in versions], [6, 5, 4, 3, 2, 1])
    heads = legacy("memory", "list")["result"]
    same(len(heads["memories"]), 3)
    legacy("task", "create", "Review retries")
    pending = legacy("task", "create", "Verify audit log")
    claimed = legacy("task", "claim", 1)
    original = legacy("info")
    # v2.0 exports notes, v2.1 adds history, v2.2 requires an explicit scope.
    old_bundle = root / "legacy.json"
    scope = ("--full",) if old_version in ("2.2.0", "2.3.0", "2.4.0") else ()
    legacy("export", old_bundle, *scope)
    claimed_version = 1 if old_version == "2.0.0" else 2

    current = client(root, new, home, project)
    same(current("--version"), "ContextDock 3.0.0")
    same(current("info"), original)  # Register at the old location before moving.
    moved = client(root, new, home, project.rename(root / "工程 Beta"))
    same(moved("info")["database"], original["database"])
    same(moved("memory", "history", 1), history)
    same(moved("show", "task", 1)["task"], {**claimed, "task_version": claimed_version})
    glance = moved("brief").split("## At a glance")[1].split("##")[0]
    for text in (latest, "保留审计记录", "启用幂等检查"):
        same(text in glance, True)
    print(f"PASS  {old_version} to 3.0.0, rename, three decisions in brief, active claim retained")

    archive = root / "project.enc"
    saved = moved("project", "backup", archive)
    same([saved[k] for k in ("memories", "revisions", "tasks")], [3, 8, 2])
    same(latest.encode() in archive.read_bytes(), False)
    restored = client(root, new, root / "home B", root / "Other checkout")
    same(restored("project", "restore", archive, "--dry-run")["reopened"], 1)
    same(restored("project", "restore", archive)["reopened"], 1)
    same(restored("memory", "history", 1)["result"], history["result"])
    same(restored("memory", "list")["result"], heads)
    same(restored("show", "note", source["id"])["note"], source)
    same(restored("show", "task", 2)["task"], {**pending, "task_version": 1})
    task = restored("show", "task", 1)["task"]
    reopened = claimed_version + 1
    same((task["status"], task["owner"], task["task_version"]), ("open", None, reopened))
    same(restored("task", "claim", 1, "--task-version", reopened)["task_version"], reopened + 1)
    same(restored("task", "finish", 1, "Checked", "--task-version", reopened + 1)["status"], "done")
    # The original bundle still deduplicates after moving the checkout and its data.
    report = restored("import", old_bundle, "--dry-run")
    same(report["imported"], 0)
    if old_version != "2.0.0":
        same((report["revisions_imported"], report["conflicts"]), (0, 0))
    print("PASS  Encrypted restore to fresh home, source note, history, safe reclaim")

    bundle = root / "migration.json"
    exported = restored("export", bundle, "--full")
    same(exported["format"], "contextdock.project.v2")
    third = client(root, new, root / "home C", root / "Shared project")
    third("write", "Keep this project-local note")  # Force source note ID remapping.
    preview = third("import", bundle, "--dry-run")
    same(preview["sha256"], exported["sha256"])
    imported = third("import", bundle, "--confirm", preview["sha256"])
    same((imported["memories_imported"], imported["revisions_imported"]), (3, 8))
    same(
        third("memory", "history", 1)["result"]["memories"],
        [{**v, "source_note": 2} for v in versions],
    )
    same(
        third("show", "note", 2)["note"],
        {**source, "id": 2, "origin": {"project": project.name, "id": 1}},
    )
    same(third("task", "list")["tasks"], [])
    repeat = third("import", bundle)
    same((repeat["imported"], repeat["revisions_imported"], repeat["conflicts"]), (0, 0, 0))
    print("PASS  JSON v2, 3 decisions, 8 revisions, remapped provenance, idempotent import")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "old_wheel", type=Path, help="Trusted official 2.0.0, 2.1.0, 2.2.0, 2.3.0 or 2.4.0 wheel"
    )
    parser.add_argument(
        "--new-wheel", type=Path, help="Trusted 3.0.0 wheel instead of installed CLI"
    )
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        old, new = root / "old", root / "new"
        old_version = unpack(args.old_wheel, old, ("2.0.0", "2.1.0", "2.2.0", "2.3.0", "2.4.0"))
        if args.new_wheel:
            unpack(args.new_wheel, new, ("3.0.0",))
        exercise(root, old, new if args.new_wheel else "", old_version)
