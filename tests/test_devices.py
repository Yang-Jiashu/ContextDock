"""Owner-side device controls over a real loopback server with a simulated HTTPS proxy."""

import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from test_remote import Browser, remote, subscription
from test_schedule_api import dispatch, scheduled

from contextdock import assistant, notifications
from contextdock.store import Store
from contextdock.worker import _lease


@pytest.mark.parametrize("edit", [False, True])
def test_device_labels_are_session_local_and_non_authorizing(tmp_path, edit):
    store = assistant.workspace(None, tmp_path)
    with remote(store, personal=True, edit=edit) as server:
        assert server.device_list() == []
        first, second = [Browser(server).pair(code) for code in server.codes.copy()]
        devices = server.device_list()
        assert len(devices) == server.device_limit == 2
        (a, paired), (b, _) = devices
        assert a != b and re.fullmatch(r"D-[0-9A-F]{6}", a)
        assert re.fullmatch(r"\d\d-\d\d \d\d:\d\d:\d\d", paired)
        assert a not in server.sessions.values() and a not in first.cookie
        mine = first.api("personal")
        assert mine["phone"]["device_label"] == a and b not in str(mine)
        peer = second.api("personal")
        assert peer["phone"]["device_label"] == b and a not in str(peer)
        Browser(server).api("pair", {"code": a}, expect=401)
        for path in ("devices", "revoke", "new_code"):
            first.api(path, {"device": b}, expect=404)
        with pytest.raises(ValueError):
            server.new_code()
        with pytest.raises(ValueError):
            server.revoke_device(first.cookie)
        assert server.revoke_device(a)
        first.api("personal", expect=401)
        first.api("push/test", {}, expect=401)
        assert server.device_list() == devices[1:]
        assert second.api("personal") == peer
        replacement = Browser(server).pair(server.new_code())
        assert replacement.api("personal")["phone"]["device_label"] not in {a, b}
        with pytest.raises(ValueError):
            server.revoke_device(a)
        replacement.api("personal")
        second.api("disconnect", {})
        assert len(server.device_list()) == 1


def test_rotate_retires_all_unused_codes_and_preserves_throttle_and_deadline(tmp_path, monkeypatch):
    store = assistant.workspace(None, tmp_path)
    with remote(store, devices=3, hours=1, personal=True) as server:
        first = Browser(server).pair(server.codes[0])
        unused = server.codes.copy()
        guest = Browser(server)
        deadline = server.deadline
        now = time.monotonic()
        code = server.new_code()
        assert server.codes == [code] and re.fullmatch(r"[0-9]{10}", code)
        for old in unused:
            guest.api("pair", {"code": old}, expect=401)
        for _ in range(6):
            guest.api("pair", {"code": "invalid"}, expect=401)
        code = server.new_code()
        guest.api("pair", {"code": code}, expect=429)
        monkeypatch.setattr(time, "monotonic", lambda: now + 601)
        guest.api("pair", {"code": code}, expect=410)
        first.api("personal")
        monkeypatch.setattr(time, "monotonic", lambda: deadline - 5)
        guest.pair(server.new_code())
        assert server.pair_until == server.deadline == deadline
        a = server.device_list()[0][0]
        monkeypatch.setattr(time, "monotonic", lambda: deadline)
        assert server.finished() and server.device_list() == []
        with pytest.raises(ValueError):
            server.new_code()
        with pytest.raises(ValueError):
            server.revoke_device(a)
        guest.api("personal", expect=401)


def test_last_revocation_allows_repairing_without_exposing_a_new_code(tmp_path, monkeypatch):
    store = assistant.workspace(None, tmp_path)
    with remote(store, devices=1, personal=True) as server:
        first = Browser(server).pair(server.codes[0])
        now = time.monotonic()
        monkeypatch.setattr(time, "monotonic", lambda: now)
        server.revoke_device(server.device_list()[0][0])
        assert not server.finished() and not server.codes and not server.device_list()
        first.api("personal", expect=401)
        monkeypatch.setattr(time, "monotonic", lambda: now + 500)
        code = server.new_code()
        monkeypatch.setattr(time, "monotonic", lambda: now + 650)
        assert not server.finished()
        Browser(server).pair(code)
        server.revoke_device(server.device_list()[0][0])
        monkeypatch.setattr(time, "monotonic", lambda: now + 1251)
        assert server.finished()


def test_parallel_new_codes_never_overbook_or_share_credentials(tmp_path):
    store = assistant.workspace(None, tmp_path)
    with remote(store, devices=2, personal=True) as server:
        first = Browser(server).pair(server.codes[0])
        barrier = Barrier(3, timeout=5)

        def rotate(_):
            barrier.wait()
            return server.new_code()

        with ThreadPoolExecutor(3) as pool:
            attempts = list(pool.map(rotate, range(3)))
        assert len(set(attempts)) == 3
        assert len(server.codes) == 1 and server.codes[0] in attempts
        successes = 0
        for candidate in attempts:
            status = Browser(server).request("/api/pair", {"code": candidate})[0]
            successes += status == 200
        assert successes == 1 and len(server.device_list()) == 2
        first.api("personal")


def test_local_owner_cannot_be_replaced(tmp_path):
    store = assistant.workspace(None, tmp_path)
    with remote(store, origin=None, personal=True, local=True, devices=1) as server:
        original = server.codes.copy()
        with pytest.raises(ValueError):
            server.new_code()
        with pytest.raises(ValueError):
            server.revoke_device("D-000000")
        assert not server.device_list() and server.codes == original


def approve(browser, name):
    fields = {"agent": "desk", "text": name, "lang": "en", "thread_id": None, "memory_ids": []}
    digest = browser.api("personal/preview", fields)["digest"]
    return {**fields, "digest": digest, "request_id": name}


def test_revoke_cancels_only_that_device_push_plans_and_pending_dispatch(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, "_INTERVAL", 3600)
    store = assistant.workspace(None, tmp_path)
    worker = Store(store.root, "desk", home=store.root, isolated=True)
    with remote(store, personal=True, edit=True) as server, _lease(worker, "codex") as (_, token):
        first, peer = [Browser(server).pair(code) for code in server.codes.copy()]
        first.api("push/subscribe", subscription("A"))
        peer.api("push/subscribe", subscription("B"))
        first.api("personal/schedule", scheduled(approve(first, "cancel plan")))
        peer.api("personal/schedule", scheduled(approve(peer, "keep plan")))
        first.api("personal/send", approve(first, "cancel queue"))
        assert server.revoke_device(first.api("personal")["phone"]["device_label"])
        assert worker.claim_dispatch(token=token) is None
        dispatch(server, monkeypatch)
        job = worker.claim_dispatch(token=token)
        assert job["task"]["title"] == "keep plan"
        assert worker.claim_dispatch(token=token) is None
        worker.change_task(job["task"]["id"], "finish", "Done")
        server.notifications.poll()
        assert [name for name, _ in server.sender.sent] == ["B"]
        assert peer.api("personal")["plans"][0]["status"] == "dispatched"


def test_desktop_revocation_blocks_access_even_if_cleanup_needs_a_retry(tmp_path, monkeypatch):
    store = assistant.workspace(None, tmp_path)
    with remote(store, personal=True, edit=True, devices=1) as server:
        client = Browser(server).pair(server.codes[0])
        label = client.api("personal")["phone"]["device_label"]
        client.api("push/subscribe", subscription("A"))

        def busy(device):
            raise sqlite3.OperationalError("busy")

        with monkeypatch.context() as patch:
            patch.setattr(store, "revoke_dispatches", busy)
            with pytest.raises(sqlite3.OperationalError):
                server.revoke_device(label)
        client.api("personal", expect=401)
        client.api("push/subscribe", subscription("A"), expect=401)
        assert server.device_list()[0][0] == label
        assert server.revoke_device(label)
        assert not server.device_list()
