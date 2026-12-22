"""Test a ContextDock 0.2.0 through 2.4.0 to 3.0.0 upgrade on Linux x86_64.

Run both builds in a temporary project, replacing the executable at the original path.
Supply trusted local builds only. The checksum in the old archive checks integrity
but cannot authenticate its source. No existing journal or client settings are needed.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

BINARY = "contextdock-linux-x86_64"
CLIENTS = ("codex", "claude", "cursor", "vscode", "gemini", "opencode")


def check(ok, detail):
    if not ok:
        raise AssertionError(detail)


def install_old(archive_path, binary):
    # Extract only the expected executable as a regular file, without trusting archive paths.
    with tarfile.open(archive_path, "r:gz") as archive:
        for name in (BINARY, BINARY + ".sha256"):
            check(archive.getmember(name).isfile(), f"Not a regular file in the archive: {name}")
        payload = archive.extractfile(BINARY).read()
        expected = archive.extractfile(BINARY + ".sha256").read().split()[0].decode("ascii")
    check(hashlib.sha256(payload).hexdigest() == expected, "Old executable checksum mismatch")
    binary.write_bytes(payload)
    binary.chmod(0o700)


def ensure_retained(before, after, key):
    current = {row["id"]: row for row in after[key]}
    for old in before[key]:
        new = current.get(old["id"])
        check(new and all(new.get(k) == v for k, v in old.items()), ("changed", key, old, new))


def exercise(root, archive, candidate, check_show):
    executable = root / "ContextDock CLI"
    source = root / "工程 Alpha"
    target = root / "工程 Beta"
    home = root / "私有数据"
    source.mkdir()
    target.mkdir()
    install_old(archive, executable)
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("CONTEXTDOCK_", "GIT_", "_PYI_"))
    }
    env.update(HOME=str(root), CONTEXTDOCK_HOME=str(home), PYTHONUTF8="1", TMPDIR=str(root))

    def invoke(agent, *args, where=source, reject=False):
        cmd = [str(executable), "--project", str(where), "--agent", agent, *map(str, args)]
        result = subprocess.run(
            cmd, check=False, capture_output=True, encoding="utf-8", timeout=40, env=env, cwd=where
        )
        if reject:
            check(result.returncode == 1, (cmd, result.stdout, result.stderr))
            return None
        check(result.returncode == 0, (cmd, result.returncode, result.stdout, result.stderr))
        if args == ("--version",):
            return result.stdout.strip()
        return json.loads(result.stdout)

    old_version = invoke("human", "--version").removeprefix("ContextDock ")
    check(
        old_version
        in {
            "0.2.0",
            "0.3.0",
            "0.4.0",
            "0.5.0",
            "0.6.0",
            "0.7.0",
            "1.0.0",
            "1.1.0",
            "1.1.1",
            "1.2.0",
            "1.3.0",
            "1.4.0",
            "1.4.1",
            "1.5.0",
            "2.0.0",
            "2.1.0",
            "2.2.0",
            "2.3.0",
            "2.4.0",
        },
        "Unexpected old build",
    )
    (source / "AGENTS.md").write_text("# Keep my custom rules\n", encoding="utf-8")
    (source / ".codex").mkdir()
    (source / ".codex/config.toml").write_text("# Keep existing settings\n", encoding="utf-8")
    ignore = source / ".gitignore"
    ignore.write_bytes(b"# Keep existing exclusions\n/build/\n")
    init = ("init", *CLIENTS, "--instructions")
    pinned = ("--absolute-paths",) if old_version in ("2.2.0", "2.3.0", "2.4.0") else ()
    plan = invoke("human", *init, *pinned)
    check(plan["changed"], "Old CLI did not initialize clients")
    old_paths = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    old_doctor = invoke("human", "doctor")
    check(old_doctor["database_ok"], old_doctor)
    check(all(old_doctor["client_configs"][k] == "configured" for k in CLIENTS), old_doctor)

    handoff = (
        "write",
        "迁移前交接。\nVerify naïve résumé / 再開待ち 🧪",
        "--kind",
        "handoff",
        "--file",
        "src/分词 模块.py",
        "--to",
        "claude",
        "--request-id",
        "retry-pre-upgrade",
    )
    first = invoke("codex", *handoff)
    invoke("claude", "write", "قرار • conserver le schéma SQLite", "--kind", "decision")
    task = invoke("codex", "task", "create", "校验迁移与兼容性")
    claimed = invoke("claude", "task", "claim", task["id"])
    open_task = invoke("cursor", "task", "create", "Keep this task open")
    previous = invoke("claude", "read")
    old_export = root / "old.json"
    scope = ("--full",) if old_version in ("2.2.0", "2.3.0", "2.4.0") else ()
    previous_count = invoke("human", "export", old_export, *scope)["notes"]
    check(previous_count == len(previous["notes"]) >= 5, previous)
    print(
        f"v{old_version} fixture ready. {previous_count} records, 2 tasks, 6 clients.", flush=True
    )

    # Replace only the executable. No edits to the database, client config or user files.
    replacement = root / "staging"
    shutil.copyfile(candidate, replacement)
    replacement.chmod(0o700)
    replacement.replace(executable)
    check(invoke("human", "--version") == "ContextDock 3.0.0", "Expected a v3.0.0 build")
    restored = invoke("claude", "read")
    check(previous["revision"] == restored["revision"], restored)
    ensure_retained(previous, restored, "notes")
    ensure_retained(previous, restored, "tasks")
    check(invoke("codex", *handoff)["id"] == first["id"], "Old request ID was not preserved")
    check(invoke("claude", "search", "NAÏVE")["notes"][0]["id"] == first["id"], "Unicode lookup")
    preview = invoke("human", *init, "--dry-run")
    check(("AGENTS.md" in preview["changed"]) == (old_version == "0.2.0"), preview)
    check(
        (".gitignore" in preview["changed"]) == (old_version not in ("2.2.0", "2.3.0", "2.4.0")),
        preview,
    )
    check(all(preview["launch_modes"][c] == "absolute" for c in CLIENTS), preview)
    check(
        all((source / p).read_bytes() == data for p, data in old_paths.items()),
        "Dry run modified client settings",
    )
    check(invoke("human", *init)["changed"] == preview["changed"], "Upgrade differs from preview")
    check(not invoke("human", *init)["changed"], "Client reinitialization is not idempotent")
    for path, original_bytes in old_paths.items():
        check((source / path).is_file(), f"Lost client file {path}")
        if path.suffix in {".toml", ".json"}:
            check((source / path).read_bytes() == original_bytes, f"Rewritten config {path}")
    updated = ignore.read_bytes()
    check(updated.startswith(old_paths[Path(".gitignore")]), "Overwrote prior .gitignore")
    check(b"/.contextdock-id" in updated.splitlines(), "Local project marker not ignored")
    rules = (source / "AGENTS.md").read_text(encoding="utf-8")
    check(
        "# Keep my custom rules" in rules and rules.count("<!-- contextdock:start -->") == 1, rules
    )
    doctor = invoke("human", "doctor")
    check(doctor["database_ok"] and doctor["database"] == old_doctor["database"], doctor)
    check(all(doctor["client_configs"][k] == "configured" for k in CLIENTS), doctor)
    check(all(doctor["client_instructions"][k] == "current" for k in CLIENTS), doctor)
    if check_show:
        detail = invoke("claude", "show", "task", task["id"])
        check(detail["note"] is None and detail["conflicts"] == [], detail)
        check(detail["task"]["files"] == [] and detail["task"]["handoff_id"] is None, detail)
        ensure_retained({"tasks": [claimed]}, {"tasks": [detail["task"]]}, "tasks")
    print(
        "v3.0.0 preserved the journal, request IDs, six MCP clients and custom rules.", flush=True
    )

    invoke("codex", "task", "finish", task["id"], "Non-owner", reject=True)
    summary = "验证成功 • migration OK"
    finished = invoke("claude", "task", "finish", task["id"], summary)
    check(
        finished["status"] == "done"
        and finished["owner"] == claimed["owner"]
        and finished["summary"] == summary,
        finished,
    )
    fresh = invoke("cursor", "write", "新版继续写入 ✅", "--kind", "progress")
    delta = invoke("codex", "read", "--after", previous["revision"])
    check(delta["notes"][-1]["id"] == fresh["id"] and len(delta["notes"]) >= 2, delta)
    current = invoke("codex", "read")
    ensure_retained(previous, current, "notes")
    tasks = {item["id"]: item for item in current["tasks"]}
    check(
        tasks[task["id"]]["status"] == "done" and tasks[open_task["id"]]["status"] == "open", tasks
    )
    # New configurations are portable, while upgraded clients keep their pinned paths.
    plan = invoke("human", "init", *CLIENTS, "--dry-run", where=target)
    check(all(plan["launch_modes"][c] == "portable" for c in CLIENTS), plan)
    check(not list(target.iterdir()), "Dry run modified the second checkout")

    new_export = root / "new.json"
    invoke("human", "export", new_export, reject=True)
    check(not new_export.exists(), "Plaintext exported without an explicit scope")
    count = invoke("human", "export", new_export, "--full")["notes"]
    check(count == len(current["notes"]) > previous_count, current)

    def transfer(bundle, expected, total, *, preview=False, where=target):
        flags = ["--dry-run"] if preview else []
        report = invoke("human", "import", bundle, *flags, where=where)
        check(report["imported"] == expected and report["skipped"] == total - expected, report)

    transfer(old_export, previous_count, previous_count, preview=True)
    check(not invoke("human", "read", where=target)["notes"], "Import preview modified destination")
    transfer(old_export, previous_count, previous_count)
    transfer(old_export, 0, previous_count)
    transfer(new_export, count - previous_count, count)
    transfer(new_export, 0, count)
    copy = invoke("human", "read", where=target)
    check(len(copy["notes"]) == count and not copy["tasks"], "Transfers should only copy notes")
    original = {n["id"]: n for n in current["notes"]}
    for note in copy["notes"]:
        origin = note["origin"]
        check(origin["project"] == source.name, origin)
        record = original[origin["id"]]
        for field in ("agent", "body", "files", "kind", "created_at", "to_agent"):
            check(record[field] == note[field], (field, record, note))
    returned = root / "roundtrip.json"
    invoke("human", "export", returned, "--full", where=target)
    transfer(returned, 0, count, where=source)
    final = invoke("codex", "read")
    ensure_retained(current, final, "notes")
    ensure_retained(current, final, "tasks")
    check(final["revision"] == current["revision"] and len(final["notes"]) == count, final)
    print(
        f"PASS v{old_version} -> v3.0.0. {previous_count} original records, {count} final records, "
        "ownership enforced, old and new bundles deduplicated and round-trip verified."
    )


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "Run python examples/check_upgrade.py "
            "ContextDock-2.2.0-linux-x86_64.tar.gz dist/contextdock-linux-x86_64 --check-show"
        ),
    )
    parser.add_argument(
        "archive", type=Path, help="Original v0.2.0 through v2.4.0 Linux x86_64 .tar.gz"
    )
    parser.add_argument("binary", type=Path, help="New v3.0.0 Linux x86_64 executable")
    parser.add_argument(
        "--check-show", action="store_true", help="Inspect a migrated task with show task ID"
    )
    args = parser.parse_args()
    for path in (args.archive, args.binary):
        if not path.is_file():
            parser.error(f"Expected a regular file at {path}")
    with tempfile.TemporaryDirectory(prefix="ctx-upgrade-") as work:
        exercise(Path(work), args.archive.resolve(), args.binary.resolve(), args.check_show)


if __name__ == "__main__":
    main()
