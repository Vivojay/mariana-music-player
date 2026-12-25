"""Offline coverage of the dock lyrics command, metadata and presentation lifecycle."""
import ast
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mariana import paired_picture
from mariana.lyrics_display import lookup_title, show_terminal_lyrics
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.models import IdentityStatus, LyricsResult, MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


class DockLyrics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        main = Path(__file__).resolve().parents[1] / "main.py"
        tree = ast.parse(main.read_bytes())
        command = next(n for n in tree.body if getattr(n, "name", None) == "timed_lyrics_command")
        dispatch = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                        and ast.unparse(n.test) in {"commandslist[0] in {'lyr', 'lyrics'}", "commandslist[0] in {'lyrics', 'lyr'}"})
        block = ast.Module(body=[command, ast.If(test=dispatch.test, body=dispatch.body, orelse=[])], type_ignores=[])
        view = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "shared_lyrics")
        cls.view = compile(ast.Module(body=[view], type_ignores=[]), str(main), "exec")
        cls.handler = compile(ast.fix_missing_locations(block), str(main), "exec")

    def setUp(self):
        self.resolver = Mock()
        self.resolver.lyrics.return_value = LyricsResult(IdentityStatus.IDENTIFIED,
            synced="[00:00]First cue\n[00:10]Second cue\n[00:20]Last cue", provider="local-sidecar")
        self.received = []
        self.service = LyricsPresentationService(self.resolver, on_change=self.received.append)
        self.addCleanup(self.service.close)
        self.media = MediaRef(MediaSource.LOCAL, "sample.mp3", artist="Lolo Zouaï",
                              title="Lolo Zouai\u0308 - Angel, Give Them Hell (Official Visualizer)", duration=205)
        self.controller = Mock()
        self.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media,
                                                                  position=12, session_id="a")
        self.output = []
        self.desktop = Mock(enabled=True)

    def run_command(self, line):
        env = {"visible": True, "raw_command": line, "re": re, "commandslist": line.split(), "TIMED_LYRICS": self.service,
                   "paired_picture": paired_picture,
                   "_ensure_media_playable": lambda media: None, "vas": SimpleNamespace(controller=self.controller),
                   "IPrint": lambda msg, **kw: self.output.append(msg), "DESKTOP_CONTROL": self.desktop,
                   "PlaybackBlockedError": ValueError, "_command_rejection": lambda raw, msg: msg}
        exec(self.handler, env)
        self.assertTrue(self.service.wait_for_idle(1))
        return self.service.projection()

    def test_listener_delay_selects_the_earlier_cue_without_changing_host_or_recording(self):
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=11, session_id="a")
        host = self.run_command("lyrics")
        self.assertEqual(host["active"]["text"], "Second cue")
        before = len(self.received)
        delayed = self.service.projection(delay_seconds=1.8)
        self.assertEqual(delayed["position_ms"], 9200)
        self.assertEqual(delayed["active"]["text"], "First cue")
        self.assertEqual(delayed["offset_ms"], host["offset_ms"])
        self.assertEqual(self.service.projection(), host)
        self.assertEqual(self.service.projection(delay_seconds=20)["position_ms"], 0)
        self.assertEqual(len(self.received), before)

    def test_device_clock_applies_delay_once_and_preserves_recording_offset(self):
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=14, session_id="first")
        self.run_command("lyrics")
        self.service.set_offset(self.media.stable_id, 150)
        room = Mock()
        room.listener_target.return_value = {"age": 12, "delay": 1.8}
        env = {"LIVE_ROOMS": room, "TIMED_LYRICS": self.service, "vas": SimpleNamespace(controller=self.controller),
               "_is_media_blocked": Mock(return_value=False)}
        exec(self.view, env)
        read = env["shared_lyrics"]
        delay = {"lagMs": 5800, "trimMs": 200}
        linked = read(follow_listener=True, device_timing=delay)
        self.assertEqual(linked["position_ms"], 8000)
        self.assertEqual(linked["active"]["text"], "First cue")
        self.assertEqual(linked["offset_ms"], 150)
        self.assertEqual(read(follow_listener=True)["position_ms"], 12200)
        self.assertEqual(read()["position_ms"], 14000)
        self.assertEqual(read()["active"]["text"], "Second cue")
        self.assertEqual(read(device_timing={"trimMs": -200})["position_ms"], 14200)
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=14, playback_rate=2, session_id="first")
        self.assertEqual(read(follow_listener=True, device_timing=delay, transit_ms=100)["position_ms"], 2400)
        room.listener_target.return_value = {"age": 2, "delay": 1.8}
        self.assertEqual(read(follow_listener=True, device_timing=delay)["state"], "syncing")
        self.assertEqual(read()["offset_ms"], 150)

    def test_fresh_phone_clock_preserves_desktop_position_and_rejects_a_replayed_session(self):
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=14, session_id="one")
        host = self.run_command("lyrics")
        room = Mock()
        room.listener_target.return_value = {"age": 12, "delay": 1.8, "headMs": 48000, "timingRoom": "r" * 22}
        env = {"LIVE_ROOMS": room, "TIMED_LYRICS": self.service, "vas": SimpleNamespace(controller=self.controller),
               "_is_media_blocked": Mock(return_value=False)}
        exec(self.view, env)
        read = env["shared_lyrics"]
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=15.75, session_id="one")
        timing = {"lagMs": 5800, "trimMs": 100, "precise": True}
        result = read(follow_listener=True, device_timing=timing, transit_ms=50)
        self.assertEqual(result["position_ms"], 9900)
        self.assertEqual(result["frameClock"], {"positionMs": 15750, "rate": 1., "room": "r" * 22,
                                               "headMs": 48000, "delayMs": 5800, "trimMs": 100})
        self.assertEqual([cue["start_ms"] for cue in result["cueWindow"]], [0, 10000, 20000])
        self.assertEqual(self.service.projection(), host)
        self.assertNotIn("cueWindow", read())
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PAUSED, media=self.media, position=16, session_id="one")
        self.assertEqual(read(follow_listener=True, device_timing=timing)["frameClock"]["rate"], 0.)
        self.controller.snapshot.return_value = PlaybackSnapshot(
            PlaybackState.PLAYING, media=self.media, position=1, session_id="two")
        self.assertIsNone(read(follow_listener=True, device_timing=timing))

    def test_immediate_feedback_and_timing(self):
        result = self.run_command("lyrics")
        self.assertTrue(any("loading" in s.lower() for s in self.output))
        self.assertTrue(self.desktop.emit.called)
        self.assertEqual(result["active"]["text"], "Second cue")
        self.assertEqual(result["previous"]["text"], "First cue")
        self.assertEqual(result["following"]["text"], "Last cue")
        self.assertEqual(self.resolver.lyrics.call_args.args[1].title, "Angel, Give Them Hell")
        self.assertTrue(self.media.title.endswith("(Official Visualizer)"))
        self.assertFalse(self.run_command("lyrics hide")["visible"])
        self.assertTrue(self.run_command("lyr")["visible"])
        self.assertEqual(self.resolver.lyrics.call_count, 1)
        self.run_command("lyrics current --refresh")
        self.assertTrue(self.resolver.lyrics.call_args.kwargs["refresh"])

    def test_stale_controller_cannot_request_lyrics_for_the_next_track(self):
        with paired_picture.from_controller(SimpleNamespace(lyrics_target="previous")):
            self.run_command("lyrics current")
        self.assertIn("The recording changed. Open Lyrics again.", self.output)
        self.resolver.lyrics.assert_not_called()
        self.desktop.emit.assert_not_called()
        self.assertEqual(self.run_command("lyrics")["active"]["text"], "Second cue")
        self.resolver.lyrics.assert_called_once()

    def test_no_active_media(self):
        self.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
        self.run_command("lyrics")
        self.assertIn("No media is active", self.output)
        self.resolver.lyrics.assert_not_called()

    def test_missing_artist(self):
        self.media.artist = None
        self.resolver.lyrics.return_value = LyricsResult(IdentityStatus.NO_LYRICS)
        self.assertIn("artist", self.run_command("lyrics")["unavailable_reason"])

    def test_failure_states(self):
        self.resolver.lyrics.return_value = LyricsResult(IdentityStatus.OFFLINE)
        self.assertIn("offline", self.run_command("lyrics")["unavailable_reason"])
        self.resolver.lyrics.side_effect = ValueError("internal detail")
        failure = self.run_command("lyrics")
        self.assertEqual(failure["state"], "error")
        self.assertNotIn("internal detail", str(failure))

    def test_plain_cli(self):
        self.desktop.enabled = False
        self.resolver.lyrics.return_value = LyricsResult(IdentityStatus.IDENTIFIED, plain="Plain text sample")
        with patch.dict(sys.modules, {"mariana.terminal_io": SimpleNamespace(current_session=lambda: None)}):
            self.run_command("lyrics")
        self.assertIn("Plain text sample", self.output)

    def test_tui_and_new_track(self):
        state = self.run_command("lyrics")
        host = Mock()
        def view(container, *, focus, bindings, refresh_interval):
            self.assertIn("Second cue", str(focus.text()))
            self.service.update_playback(PlaybackSnapshot(PlaybackState.PAUSED, media=self.media, position=22, session_id="a"))
            self.assertIn("Last cue", str(focus.text()))
            self.service.update_playback(PlaybackSnapshot(PlaybackState.PLAYING, media=self.media, session_id="b"))
            self.assertNotIn("Last cue", str(focus.text()))
        host.run_view.side_effect = view
        show_terminal_lyrics(self.service, host, state, self.output.append)
        host.run_view.assert_called_once()

    def test_clean_only_known_suffixes(self):
        self.assertEqual(lookup_title("Example — Song (Live) [Official Video]", "Example"), "Song (Live)")
        self.assertEqual(lookup_title("One - Two", "Three"), "One - Two")
        self.assertIsNone(lookup_title(None, "Example"))
