import pytest

from contextdock import regression_demo as demo


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_regression_demo_round_trip(lang, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CONTEXTDOCK_HOME", str(tmp_path / "real-home"))
    demo.run_demo(lang)
    output = capsys.readouterr().out
    assert "editor -> qa  #1" in output
    assert ("全部 3 条笔记" if lang == "zh" else "all 3 notes") in output
    assert '""  3 -> 0' in output
    assert '"cam"  1 -> 1' in output
    assert '"xyz"  0 -> 0' in output
    receipt = output.splitlines()[-1]
    assert "editor" in receipt and "#1" in receipt and "2/3" in receipt and "3/3" in receipt
    assert not list(tmp_path.iterdir())


def test_demo_rejects_a_broken_fix_even_when_hit_counts_match(monkeypatch):
    monkeypatch.setattr(demo, "_fixed_search", lambda query: ("trip",) if query == "cam" else ())
    with pytest.raises(ValueError, match="fix failed"):
        demo._verify(False)


def test_changed_handoff_stops_before_claim(monkeypatch, capsys):
    original = demo.call
    calls = []

    async def changed(client, name, **args):
        calls.append(name)
        result = await original(client, name, **args)
        if name == "context_get":
            result["note"]["body"] = "UNEXPECTED_SHARED_CONTENT"
        return result

    monkeypatch.setattr(demo, "call", changed)
    with pytest.raises(ValueError, match="verify"):
        demo.run_demo("en")
    assert calls == ["context_handoff", "task_list", "context_get"]
    assert "UNEXPECTED_SHARED_CONTENT" not in capsys.readouterr().out


def test_regression_cli_routing_and_mutual_exclusion(monkeypatch):
    from contextdock import cli

    calls = []
    monkeypatch.setattr(demo, "run_demo", calls.append)
    assert cli.main(["--lang", "zh", "demo", "--regression"]) == 0
    with pytest.raises(SystemExit):
        cli.main(["demo", "--regression", "--board"])
    assert calls == ["zh"]
