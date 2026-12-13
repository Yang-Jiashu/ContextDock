"""Desktop maintenance uses explicit clicks. No display or network is required."""

import sys
from threading import current_thread, main_thread
from unittest.mock import Mock

import pytest

from contextdock import maintenance

_SECRET = "  quiet river stones  "


@pytest.fixture
def ui(tmp_path, monkeypatch):
    tk = Mock()
    tk.ttk.Button.side_effect = [Mock(), Mock(), Mock(), Mock()]
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    create, check, browse = Mock(), Mock(), Mock()
    monkeypatch.setattr(maintenance.backup, "create", create)
    monkeypatch.setattr(maintenance.updates, "check", check)
    monkeypatch.setattr(maintenance.webbrowser, "open", browse)
    path = tmp_path / "personal.cdenc"
    tk.filedialog.asksaveasfilename.return_value = str(path)
    tk.simpledialog.askstring.side_effect = [_SECRET, _SECRET]
    controls = maintenance.Controls(Mock(), tmp_path, lambda zh, en: en)
    assert not create.called and not check.called and not browse.called
    return controls, tk, path


def complete(controls):
    # Wait for a real worker, then perform the registered Tk callback on this thread.
    result = controls.results.get(timeout=3)
    controls.results.put(result)
    controls.parent.after.call_args.args[1]()
    controls.save.state.assert_called_with(["!disabled"])
    return controls.status.configure.call_args.kwargs["text"]


@pytest.mark.parametrize(
    "replies", [[None], [""], ["  abcd1234567  "], [_SECRET, None], [_SECRET, _SECRET.strip()]]
)
def test_cancel_or_mismatch_never_creates_plaintext(ui, replies):
    controls, tk, path = ui
    tk.simpledialog.askstring.side_effect = replies
    controls._backup()
    assert not path.exists()
    maintenance.backup.create.assert_not_called()
    controls.parent.after.assert_not_called()


def test_refuse_existing_or_cancelled_path_before_prompts(ui):
    controls, tk, path = ui
    path.write_text("old")
    controls._backup()
    tk.filedialog.asksaveasfilename.return_value = ""
    controls._backup()
    tk.simpledialog.askstring.assert_not_called()
    maintenance.backup.create.assert_not_called()
    assert path.read_text() == "old"


@pytest.mark.parametrize("fails", [True, False])
def test_masked_prompts_worker_threads_and_private_errors(ui, fails, capsys):
    controls, tk, path = ui

    def run(*args, **kwargs):
        assert current_thread() is not main_thread()
        if fails:
            raise ValueError(_SECRET)
        return {"path": str(path)}

    maintenance.backup.create.side_effect = run
    controls._backup()
    prompts = tk.simpledialog.askstring.call_args_list
    assert len(prompts) == 2 and all(prompt.kwargs["show"] == "*" for prompt in prompts)
    assert "cannot be recovered" in prompts[0].args[1]
    controls.check.state.assert_called_with(["disabled"])
    text = complete(controls)
    maintenance.backup.create.assert_called_once_with(path.parent, str(path), passphrase=_SECRET)
    assert ("failed" if fails else "saved") in text
    assert _SECRET not in text and str(path) not in text
    assert capsys.readouterr() == ("", "")


def test_only_explicit_click_opens_checked_release_and_failures_clear_link(ui):
    controls, _, _ = ui
    url = "https://github.com/Yang-Jiashu/ContextDock/releases/tag/v1.9.0"
    maintenance.updates.check.side_effect = [
        {"latest": "1.9.0", "update_available": True, "url": url},
        ValueError("private"),
    ]
    controls._open()
    controls._check()
    assert "v1.9.0" in complete(controls)
    maintenance.webbrowser.open.assert_not_called()
    controls._open()
    complete(controls)
    maintenance.webbrowser.open.assert_called_once_with(url)
    controls._check()
    assert "private" not in complete(controls)
    assert controls.url is None
    controls._open()
    maintenance.webbrowser.open.assert_called_once()


def test_vault_backup_uses_ciphertext_copy_and_never_prompts_for_new_password(ui, monkeypatch):
    controls, tk, _ = ui
    controls.vault_enabled = lambda: True
    controls.refresh_vault()
    controls.save.configure.assert_called_with(text="Back up vault")
    create = Mock()
    monkeypatch.setattr(maintenance.vault, "backup", create)
    controls._backup()
    tk.filedialog.asksaveasfilename.assert_not_called()
    assert "Create a vault" in controls.status.configure.call_args.kwargs["text"]
    monkeypatch.setattr(maintenance.vault, "exists", lambda home: True)
    path = str(controls.home / "personal.cdvault")
    tk.filedialog.asksaveasfilename.return_value = path
    controls._backup()
    assert tk.filedialog.asksaveasfilename.call_args.kwargs["defaultextension"] == ".cdvault"
    assert "saved" in complete(controls)
    tk.simpledialog.askstring.assert_not_called()
    maintenance.backup.create.assert_not_called()
    create.assert_called_once_with(controls.home, path)


@pytest.mark.parametrize("mode", ["check", "prepare"])
def test_startup_opt_in_never_launches_without_explicit_confirmation(ui, monkeypatch, mode):
    old, tk, _ = ui
    tk.ttk.Button.side_effect = [Mock(), Mock(), Mock(), Mock()]
    maintenance.updater.set_mode(old.home, mode)
    monkeypatch.setattr(maintenance.updater, "platform_name", lambda: "linux-x86_64")
    maintenance.updates.check.return_value = {
        "latest": "2.0.0",
        "url": "https://github.com/Yang-Jiashu/ContextDock/releases/tag/v2.0.0",
        "update_available": True,
    }
    stage, launch, alert = Mock(return_value={"version": "2.0.0"}), Mock(), Mock()
    monkeypatch.setattr(maintenance.updates, "stage", stage)
    monkeypatch.setattr(maintenance.updater, "launch_verified", launch)
    controls = maintenance.Controls(Mock(), old.home, lambda zh, en: en, notify=alert)
    event = controls.results.get(timeout=3)
    controls.results.put(event)
    controls.parent.after.call_args.args[1]()
    alert.assert_called_once()
    if mode == "prepare":
        assert "ready" in complete(controls)
        stage.assert_called_once_with(old.home, "2.0.0")
    else:
        stage.assert_not_called()
    launch.assert_not_called()
    tk.messagebox.askyesno.return_value = False
    controls._install()
    launch.assert_not_called()
    tk.messagebox.askyesno.return_value = True
    controls._install()
    assert "Opening" in complete(controls)
    launch.assert_called_once_with(old.home, stage.return_value)
    assert stage.call_count == (2 if mode == "prepare" else 1)


def test_service_started_while_staging_prevents_launch(ui, monkeypatch):
    controls, tk, _ = ui
    controls.latest = "1.6.0"
    controls.idle = Mock(side_effect=[True, False])
    tk.messagebox.askyesno.return_value = True
    monkeypatch.setattr(maintenance.updates, "stage", Mock(return_value={"version": "1.6.0"}))
    launch = Mock()
    monkeypatch.setattr(maintenance.updater, "launch_verified", launch)
    controls._install()
    assert "Stop the service" in complete(controls)
    launch.assert_not_called()
