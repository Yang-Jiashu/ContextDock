"""Accelerate a recurring renewal from 2024 through 2028 in two empty private homes."""

import json
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from contextdock import assistant, backup, reminders, secretary


def at(when):
    return datetime.fromisoformat(when + "+08:00")


def replay(root):
    old, new = root / "original", root / "restored"
    topic = "合作方续约"
    timeline = []

    def check(store, when, decision, reason):
        now = at(when)
        (only,) = secretary.tick(store, now=now)["reviews"]
        assert not secretary.tick(store, now=now)["reviews"]
        assert (only["decision"], only["reason"]) == (decision, reason)
        view = secretary.show(store, 1, now=now)
        assert "不自动签约" in only["summary"]
        timeline.append(
            {
                "when": when,
                "decision": decision,
                "reason": reason,
                "skipped": only["skipped"],
                "summary": only["summary"],
                "next_at": view["intent"]["next_at"],
                "open_todos": sum(not item["done"] for item in reminders.list_items(store)),
            }
        )
        return only

    with closing(assistant.workspace(None, old)) as store:
        secretary.track(
            store,
            title="48 万年约",
            topic=topic,
            why="我担心锁定成本，更看重可退出性",
            next="先比较分期报价",
            constraint="不自动签约，不付款",
            policy="adaptive",
            at="2024-02-29T09:00",
            zone="+08:00",
            every="hour",
            now=at("2024-02-01T08:00"),
        )
        for day in ("05", "12", "26"):
            secretary.choose(
                store, topic, "remind", f"review-{day}", now=at(f"2024-02-{day}T10:00")
            )
        first = check(store, "2024-02-29T09:00", "remind", "inferred")
        second = check(store, "2024-02-29T10:00", "remind", "inferred")
        assert second["todo_id"] == first["todo_id"]
        secretary.acknowledge(store, 1, 1, second["id"], now=at("2024-02-29T10:01"))
        secretary.change(
            store,
            1,
            1,
            changes={"every": "day", "at": "2024-03-01T09:00", "next": "核验退出条款"},
            now=at("2024-02-29T11:00"),
        )
        secretary.choose(store, topic, "brief", "travel", now=at("2024-03-01T08:00"))
        check(store, "2024-03-01T09:00", "brief", "insufficient_or_changing_evidence")
        for day in ("02", "03"):
            secretary.choose(store, topic, "brief", f"travel-{day}", now=at(f"2024-03-{day}T08:00"))
        check(store, "2024-03-03T09:00", "brief", "inferred")
        secretary.change(
            store,
            1,
            2,
            changes={"every": "month", "at": "2024-03-31T09:00", "next": "核验试点使用率"},
            now=at("2024-03-03T09:30"),
        )
        check(store, "2024-03-31T09:00", "brief", "inferred")
        assert check(store, "2024-06-30T09:00", "brief", "inferred")["skipped"] == 2
        secretary.change(
            store,
            1,
            3,
            changes={"every": "year", "at": "2025-02-28T09:00", "next": "续约前查退订窗口"},
            now=at("2024-06-30T12:00"),
        )
        check(store, "2025-02-28T09:00", "brief", "insufficient_or_changing_evidence")
        assert secretary.preference(store, topic, now=at("2025-02-28T10:00"))["preference"]["stale"]
        secretary.choose(
            store, topic, "remind", "standing", explicit=True, now=at("2025-02-28T11:00")
        )
        check(store, "2026-02-28T09:00", "remind", "explicit")

    backup.create(old, root / "private.backup")
    backup.restore(new, root / "private.backup")
    with closing(assistant.workspace(None, new)) as store:
        assert not secretary.tick(store, now=at("2026-02-28T09:00"))["reviews"]
        secretary.change(store, 1, 4, state="paused", now=at("2026-03-01T08:00"))
        assert not secretary.tick(store, now=at("2027-02-28T09:00"))["reviews"]
        secretary.change(
            store,
            1,
            5,
            changes={
                "why": "我改主意了，优先自主迁移",
                "next": "确认数据导出和解约回执",
                "policy": "review",
            },
            now=at("2027-04-02T09:00"),
        )
        secretary.change(store, 1, 6, state="active", now=at("2028-02-28T08:00"))
        last = check(store, "2028-02-28T09:00", "review", "owner_review_required")
        assert last["skipped"] == 1 and "解约回执" in last["summary"]
        secretary.acknowledge(store, 1, 7, last["id"], now=at("2028-02-28T10:00"))
        secretary.change(store, 1, 7, state="done", now=at("2028-02-28T10:01"))
        assert not secretary.tick(store, now=at("2035-02-28T09:00"))["reviews"]
        final = secretary.show(store, 1, now=at("2028-02-28T10:01"))
        assert len(final["history"]) == 8 and len(final["reviews"]) == len(timeline)
        assert all(item["done"] for item in reminders.list_items(store))
        with store._transaction() as db:
            assert not db.execute("SELECT 1 FROM dispatches").fetchone()
        return {
            "clock": "accelerated +08:00",
            "years": "2024–2028",
            "workspace_restore": True,
            "timeline": timeline,
            "intent_versions": len(final["history"]),
            "owner_choices": final["preference"]["evidence_count"],
            "state": final["intent"]["state"],
        }


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print(json.dumps(replay(Path(directory)), ensure_ascii=False, indent=2))
