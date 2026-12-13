"""Exercise command and desktop boundaries introduced in the 1.5 release."""

from unittest.mock import Mock

import pytest

from contextdock import cli, desktop, phone_setup, updates, vault


def test_stage_cli_and_diagnostics(tmp_path, monkeypatch, capsys):
    stage = Mock(return_value={"ok": True})
    monkeypatch.setattr(updates, "stage", stage)
    assert cli.main(["--home", str(tmp_path), "stage-update"]) == 0
    stage.assert_called_once_with(tmp_path)
    inspect = Mock(return_value={"message": "自检完成"})
    monkeypatch.setattr(phone_setup, "inspect", inspect)
    assert cli.main(["--lang", "zh", "phone-check"]) == 0
    inspect.assert_called_once_with("zh")
    assert "自检完成" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "args",
    [
        ["personal", "--import-existing"],
        ["personal", "--vault", "--import-existing"],
        ["--project", ".", "personal", "--vault"],
        ["--project", ".", "personal", "--create-vault"],
    ],
)
def test_invalid_vault_flags_never_prompt_or_write(args, tmp_path, monkeypatch):
    prompt = Mock()
    monkeypatch.setattr(cli, "_passphrase", prompt)
    assert cli.main(["--home", str(tmp_path), *args]) == 1
    prompt.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_desktop_does_not_fall_back_to_plaintext(tmp_path, monkeypatch):
    serve = Mock()
    monkeypatch.setattr(desktop.remote, "serve_remote", serve)
    monkeypatch.setattr(vault, "open_workspace", Mock(side_effect=ValueError("private info")))
    session = desktop._Session(
        local=True, engines=[], lang="en", home=tmp_path, unlock={"passphrase": "private info"}
    )
    session.thread.start()
    session.thread.join(5)
    assert not session.thread.is_alive() and session.unlock is None
    event, msg = session.events.get(timeout=1)
    assert event == "ended" and "vault" in msg and "private info" not in msg
    serve.assert_not_called()
    assert not list(tmp_path.iterdir())
