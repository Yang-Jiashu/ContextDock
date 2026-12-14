"""Generate synthetic project data on Linux, then verify it on each desktop OS."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import (
    assistant,
    attached_backup,
    personal,
    project_backup,
    project_memory,
    reminders,
    transfer,
)
from contextdock.store import Store

# Public test data. This passphrase protects no private information.
_FIXTURE = "contextdock public CI fixture"
_CURRENT = "支付失败最多重试两次"


def checkout(base, name):
    root = base / name
    root.mkdir()
    return Store(root, "qa", home=base / (name + ".data"))


def generate(base, folder):
    folder.mkdir()
    store = checkout(base, "来源")
    note = store.write("Sample policy", files=["src/支付.py"], request_id="source")
    project_memory.publish(store, "最多一次", kind="decision", source_note=note["id"])
    project_memory.change(store, "correct", 1, 1, body=_CURRENT)
    store.create_task("Verify policy", files=["src/支付.py"])
    store.change_task(1, "claim", expected_task_version=1)
    phone = assistant.workspace(store.root, store.path.parent)
    personal.remember(phone, body="Private assistant preference", request_id="preference")
    reminders.add(phone, title="核对迁移结果", request_id="check")
    project_backup.save(store, folder / "project.enc", _FIXTURE)
    attached_backup.save(phone, folder / "assistant.cdenc", _FIXTURE)
    transfer.export_bundle(store, folder / "project.json")


def verify(base, folder):
    migrated = checkout(base, "New checkout")
    stats = project_backup.restore(migrated, folder / "project.enc", _FIXTURE)
    assert stats["revisions"] == 2 and stats["reopened"] == 1
    task = migrated.get("task", 1)["task"]
    assert task["status"] == "open" and task["task_version"] == 3
    assert task["files"] == ["src/支付.py"]
    assert migrated.origin_project == "来源"
    phone = assistant.workspace(migrated.root, migrated.path.parent)
    assert not personal.memories(phone) and not reminders.list_items(phone)
    # The matching private archive must survive both the change of operating
    # system and automatic reopening of a previously claimed project task.
    attached_backup.restore(phone, folder / "assistant.cdenc", _FIXTURE, dry_run=True)
    assert not personal.memories(phone) and not reminders.list_items(phone)
    attached_backup.restore(phone, folder / "assistant.cdenc", _FIXTURE)
    assert [m["body"] for m in personal.memories(phone)] == ["Private assistant preference"]
    assert [t["title"] for t in reminders.list_items(phone)] == ["核对迁移结果"]
    assert transfer.import_bundle(migrated, folder / "project.json")["revisions_imported"] == 0
    merged = checkout(base, "合并")
    merged.write("Unrelated note")
    stats = transfer.import_bundle(merged, folder / "project.json")
    assert stats["revisions_imported"] == 2
    assert not merged.list_tasks()["tasks"]
    for store in (migrated, merged):
        versions = project_memory.page(store, memory_id=1)["memories"]
        assert [v["body"] for v in versions] == [_CURRENT, "最多一次"]
        source = store.get("note", versions[0]["source_note"])["note"]
        assert source["files"] == ["src/支付.py"] and source["body"] == "Sample policy"
        assert project_memory.recall(store, "付款失败")["memories"][0]["matched_terms"]
    print("Verified encrypted restore, safe task reopening, JSON merge and memory provenance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["generate", "verify"])
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as scratch:
        operation = generate if args.action == "generate" else verify
        operation(Path(scratch), args.folder)
