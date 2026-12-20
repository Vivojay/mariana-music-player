"""Cross-surface preferences and explicit standalone MIDI dispatch."""
from unittest.mock import Mock

import pytest

import main
from mariana import mixxx_control, mixxx_setup


def test_theme_apply_is_validated_and_saved_before_publish(monkeypatch):
    settings = {"appearance": {"terminal theme": "aurora"}}
    monkeypatch.setattr(main, "SETTINGS", settings)
    save = Mock()
    emit = Mock()
    monkeypatch.setattr(main, "save_user_settings", save)
    monkeypatch.setattr(main.DESKTOP_CONTROL, "emit", emit)
    monkeypatch.setattr(main, "FOCUS_MODE", Mock(allows_command=Mock(return_value=True)))
    apply = main._apply_desktop_control_request
    for invalid in ([], ["color", "terminal.background", "bad"], ["reset", "extra"], [["aurora"]]):
        assert not apply("theme.apply", {"args": invalid})["ok"]
    assert not apply("theme.apply", {"args": ["reset"], "path": "other"})["ok"]
    save.assert_not_called()
    emit.assert_not_called()
    args = ["color", "terminal.background", "#654321"]
    main.FOCUS_MODE.allows_command.return_value = False
    assert not apply("theme.apply", {"args": args})["ok"]
    save.assert_not_called()
    main.FOCUS_MODE.allows_command.return_value = True
    save.side_effect = OSError("disk full")
    assert not apply("theme.apply", {"args": args})["ok"]
    assert settings["appearance"] == {"terminal theme": "aurora"}
    emit.assert_not_called()
    save.side_effect = None
    result = apply("theme.apply", {"args": args})
    assert result == {"ok": True, "name": "aurora", "colors": {"terminal.background": "#654321"}}
    emit.assert_called_once_with("theme", {"name": "aurora", "colors": result["colors"]})
    assert main.resolved_theme(settings["appearance"])["terminal"]["background"] == "#654321"
    assert apply("theme.apply", {"args": ["reset"]})["colors"] == {}


def test_standalone_midi_only_on_explicit_native_request(monkeypatch):
    exchange = Mock(return_value={20: 1, 22: 127, 23: 0, 25: 0, 26: 64})
    monkeypatch.setattr(mixxx_control, "_exchange", exchange)
    monkeypatch.setattr(main, "visible", True)
    monkeypatch.setattr(main, "IPrint", Mock())
    with pytest.raises(ValueError, match="native"):
        main.dj_command(["mixxx", "midi", "play", "A"])
    with pytest.raises(ValueError):
        main.dj_command(["mixxx", "midi", "volume", "B", "101"], native_terminal=True)
    exchange.assert_not_called()
    for args, action in ((["status"], None), (["play", "A"], (20, 127)), (["pause", "B"], (23, 0)),
                         (["cue", "B"], (24, 127)), (["volume", "A", "100"], (22, 127)),
                         (["crossfader", "0"], (26, 0))):
        assert "Mixxx A: playing" in main.dj_command(["mixxx", "midi", *args], native_terminal=True)
        exchange.assert_called_with(action)


def test_midi_wizard_requires_confirmation(monkeypatch):
    wizard = Mock(return_value="Ready")
    monkeypatch.setattr(mixxx_setup, "setup", wizard)
    monkeypatch.setattr("mariana.external_app_setup.find_external_app", lambda _name: "mixxx.exe")
    monkeypatch.setattr(main, "visible", True)
    monkeypatch.setattr(main, "IPrint", Mock())
    monkeypatch.setattr("builtins.input", lambda _msg: "n")
    assert "cancelled" in main.dj_command(["mixxx", "midi", "setup"], native_terminal=True)
    wizard.assert_not_called()
    monkeypatch.setattr("builtins.input", lambda _msg: "y")
    assert main.dj_command(["mixxx", "midi", "setup"], native_terminal=True) == "Ready"
    wizard.assert_called_once()


def test_mixxx_decisions_cannot_be_answered_by_paired_or_scripted_commands(monkeypatch):
    reader = Mock(return_value="yes")
    job = Mock()
    monkeypatch.setattr(main.studio_jobs, "mixxx", job)
    monkeypatch.setattr(main, "visible", True)
    monkeypatch.setattr(main, "IPrint", Mock())
    monkeypatch.setattr("builtins.input", reader)
    for action in ("continue", "cancel"):
        with pytest.raises(ValueError, match="native terminal"):
            main.dj_command(["mixxx", action])
        with main.paired_picture.from_controller(object()), pytest.raises(ValueError, match="native terminal"):
            main.dj_command(["mixxx", action], native_terminal=True)
    job.respond.assert_not_called()
    main.dj_command(["mixxx", "continue"], native_terminal=True)
    job.respond.assert_called_once_with(reader)
    main.dj_command(["mixxx", "cancel"], native_terminal=True)
    job.respond.assert_called_with(None)
