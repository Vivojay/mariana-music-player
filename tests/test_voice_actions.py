"""Offline voice requests with synthetic PCM and no model, device or network."""

import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from mariana.speech_capture import RATE, SpeechCapture
from mariana.voice_actions import LISTEN_SECONDS, PHRASES, Assistant, search_actions


class VoiceActionsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.voice = Assistant()
        self.execute = Mock()
        self.device = Mock()
        self.device.read.side_effect = lambda count: (b"\x00\x00" * count, False)
        self.model = Mock()
        self.model.AcceptWaveform.return_value = False
        self.model.PartialResult.return_value = "{}"
        self.model.FinalResult.return_value = '{"text":"mariana play next song"}'
        self.capture = SpeechCapture(folder.name, input_factory=lambda: self.device, model_factory=lambda _: self.model)
        self.addCleanup(self.capture.close)

    def finish(self):
        self.voice.job.thread.join(3)
        self.assertFalse(self.voice.job.active())

    def test_short_take_stops_and_only_previews(self):
        self.voice.listen(self.capture, "vosk", "first")
        self.finish()
        self.device.close.assert_called_once()
        self.assertEqual(self.capture.take.frames, RATE * LISTEN_SECONDS)
        view = self.voice.view(self.capture.take, "first")
        self.assertFalse(view["recording"])
        self.assertTrue(view["canSuggest"])
        self.assertEqual(view["action"], ".next")
        self.assertRegex(view["timing"], r"Vosk · 7\.0s audio · \d+ ms total · \d+ ms after capture")
        self.assertIn(view["timing"], self.voice.handle("review", None, "first", self.execute))
        self.assertEqual(self.voice.view(None, "other")["timing"], "")
        self.assertNotIn(str(self.capture.folder), str(view))
        self.assertEqual(view["phrases"]["show queue"], "queue list")
        self.assertIsNone(self.voice.view(self.capture.take, "second")["action"])

    def test_stale_studio_confirmation_cannot_run_replacement(self):
        self.voice.preview("Mariana, show queue.", "first")
        old = self.voice.view(None, "first")["previewId"]
        self.voice.preview("pause in fifteen minutes", "first")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.voice.handle("confirm", None, "first", self.execute, preview_id=str(old))
        self.execute.assert_not_called()
        current = self.voice.view(None, "first")["previewId"]
        for _ in range(2):
            self.voice.handle("confirm", None, "first", self.execute, preview_id=str(current))
        self.execute.assert_called_once_with("sleep 15m pause")

    def test_cancel_during_canary_discards_late_result(self):
        entered, release = threading.Event(), threading.Event()

        def delayed(_path, *, cancelled):
            entered.set()
            release.wait(2)
            self.assertTrue(cancelled())
            return "play random song"

        with patch("mariana.voice_actions.canary", delayed):
            self.voice.listen(self.capture, "canary", "first")
            self.assertTrue(entered.wait(2))
            with self.assertRaisesRegex(ValueError, "Still recognizing"):
                self.voice.listen(self.capture, "vosk", "first")
            with self.assertRaisesRegex(ValueError, "Still recognizing"):
                self.voice.preview("first chapter", "first")
            self.voice.handle("cancel", self.capture.take, "first", self.execute)
            release.set()
            self.finish()
        self.assertIsNone(self.voice.view(self.capture.take, "first")["action"])
        self.execute.assert_not_called()

    def test_cancel_during_recording_closes_microphone_and_discards(self):
        entered, release = threading.Event(), threading.Event()

        def delayed(count):
            entered.set()
            release.wait(2)
            return b"\x00\x00" * count, False

        self.device.read.side_effect = delayed
        self.voice.listen(self.capture, "vosk", "first")
        self.assertTrue(entered.wait(2))
        self.voice.handle("cancel", None, "first", self.execute)
        release.set()
        self.finish()
        self.device.close.assert_called_once()
        self.assertEqual(self.capture.take.frames, 1600)
        self.assertIsNone(self.voice.view(self.capture.take, "first")["action"])

    def test_repeated_views_share_only_short_lived_diagnostics(self):
        now = [10.0]
        voice = Assistant(clock=lambda: now[0])
        with patch("mariana.voice_actions.models", return_value={"Vosk": "available"}) as probe:
            voice.view(None, "a")["engines"].clear()
            for index in range(100):
                self.assertEqual(voice.view(None, str(index))["engines"], {"Vosk": "available"})
            self.assertEqual(probe.call_count, 1)
            now[0] += 2
            voice.view(None, "a")
            self.assertEqual(probe.call_count, 2)
            with patch.dict("os.environ", {"MARIANA_VOSK_MODEL": "changed-for-this-test"}):
                voice.view(None, "b")
                self.assertEqual(probe.call_count, 3)
                voice.handle("models", None, "b", self.execute)
                self.assertEqual(probe.call_count, 4)
            self.device.start.assert_not_called()
            self.execute.assert_not_called()

    def test_factory_recipes_are_previews_and_require_one_confirmation(self):
        from mariana.fx_presets import PRESET_GROUPS

        recipes = [name for group in PRESET_GROUPS.values() for name in group]
        self.assertEqual(len(recipes), 89)
        for name in recipes:
            self.voice.preview("Jarvis, add effect " + name.replace("-", " "), "track")
            self.assertEqual(self.voice.view(None, "track")["action"], "fx add " + name)
        for bad in ("add effect tape echo and stop", "add effect private rack", "add effect fx; next"):
            with self.assertRaises(ValueError):
                self.voice.preview(bad, "track")
        self.voice.handle("confirm", None, "track", self.execute)
        self.execute.assert_not_called()
        self.voice.preview("Mariana, add effect tape echo.", "track")
        self.voice.handle("confirm", None, "track", self.execute)
        self.voice.handle("confirm", None, "track", self.execute)
        self.execute.assert_called_once_with("fx add tape-echo")

    def test_rack_replacement_requires_confirmation_and_only_accepts_shipped_names(self):
        from mariana.fx_presets import PRESET_GROUPS

        for group in PRESET_GROUPS.values():
            for name in group:
                self.voice.preview("replace effects with " + name.replace("-", " "), "track")
                self.assertEqual(self.voice.view(None, "track")["action"], "fx preset " + name)
        with self.assertRaises(ValueError):
            self.voice.preview("replace effects with private rack", "track")
        self.execute.assert_not_called()
        self.voice.preview("replace effects with tape echo", "track")
        for _ in range(2):
            self.voice.handle("confirm", None, "track", self.execute)
        self.execute.assert_called_once_with("fx preset tape-echo")

    def test_reject_unknown_actions_and_engines(self):
        for phrase, command in PHRASES.items():
            self.voice.preview(phrase, "first")
            self.assertEqual(self.voice.view(None, "first")["action"], command)
        for phrase in ("speech confirm", "open video and stop playback", "delete files", "play next song; stop"):
            with self.assertRaises(ValueError):
                self.voice.preview(phrase, "first")
            self.assertIsNone(self.voice.view(None, "first")["action"])
        with self.assertRaises(ValueError):
            self.voice.listen(self.capture, "remote", "first")
        self.device.start.assert_not_called()

    def test_pulse_voice_previews_are_bounded_and_one_use(self):
        for n in range(1, 37):
            self.voice.preview(f"Jarvis, trigger pulse pair {n}", "first")
            self.execute.reset_mock()
            self.voice.handle("confirm", None, "first", self.execute)
            self.voice.handle("confirm", None, "first", self.execute)
            self.execute.assert_called_once_with(f"fx pulse pair {n} {n}")
        for phrase, action in (("load pulse bank 15", "fx pulse bank 15"),
                               ("trigger pulse pair thirty-six", "fx pulse pair 36 36"),
                               ("trigger time pad 36", "fx pulse time 36"),
                               ("trigger volume pad five", "fx pulse volume 5"),
                               ("show daily artists", "streams artists 1d"),
                               ("show monthly listening", "streams xp 30d"),
                               ("undo pulse bank", "fx pulse undo-bank"), ("show weekly artists", "streams artists 7d")):
            self.voice.preview(phrase, "first")
            self.assertEqual(self.voice.view(None, "first")["action"], action)
        for phrase in ("load pulse bank 16", "trigger pulse pair 37", "trigger pulse pair 0", "load pulse bank 1 now"):
            with self.assertRaises(ValueError):
                self.voice.preview(phrase, "first")

    def test_all_spoken_bank_names_match_the_factory_and_still_require_confirmation(self):
        from mariana.pulse_rack import library

        for number, name in enumerate(library()["banks"], 1):
            for lane in ("pulse", "volume", "time"):
                phrase = "Jarvis, load " + lane + " bank " + name.replace("&", "and")
                self.voice.preview(phrase, "first")
                suffix = "" if lane == "pulse" else " " + lane
                self.assertEqual(self.voice.view(None, "first")["action"], f"fx pulse bank {number}" + suffix)
        with self.assertRaises(ValueError):
            self.voice.preview("load time bank momentary and open video", "first")
        self.assertIsNone(self.voice.view(None, "first")["action"])
        self.execute.assert_not_called()

    def test_spoken_pairs_are_bounded_and_never_apply_during_preview(self):
        for time in range(1, 16):
            for volume in range(1, 16):
                self.voice.preview(f"combine time bank {time} and volume bank {volume}", "same")
                self.assertEqual(self.voice.view(None, "same")["action"], f"fx pulse combine {time} {volume}")
        for phrase in ("combine time bank 0 and volume bank 15", "combine time bank 1 and volume bank 16",
                       "combine time bank four and volume bank eight then play"):
            with self.assertRaises(ValueError):
                self.voice.preview(phrase, "same")
            self.assertIsNone(self.voice.view(None, "same")["action"])
        self.execute.assert_not_called()

    def test_single_lane_banks_require_explicit_confirmation(self):
        for lane in ("time", "volume"):
            for n in range(1, 16):
                self.execute.reset_mock()
                self.voice.preview(f"load {lane} bank {n}", "first")
                self.execute.assert_not_called()
                self.voice.handle("confirm", None, "first", self.execute)
                self.execute.assert_called_once_with(f"fx pulse bank {n} {lane}")
        for phrase in ("load time bank 16", "load volume bank 0", "load both bank three"):
            with self.assertRaises(ValueError):
                self.voice.preview(phrase, "first")

    def test_numeric_transcription_variants_still_need_confirmation(self):
        for spoken, expected in (("Mariana, volume 25%.", "volume 25"), ("Volume seventy-five percent", "volume 75"),
                                 ("go back 15 seconds", "seek -15s"), ("skip 1 minute", "seek +60s"),
                                 ("pause in 45 minutes", "sleep 45m pause"), ("check youtube sign in", "youtube auth status")):
            with self.subTest(spoken=spoken):
                self.execute.reset_mock()
                self.voice.preview(spoken, "first")
                self.assertEqual(self.voice.view(None, "first")["action"], expected)
                self.execute.assert_not_called()
                self.voice.handle("confirm", None, "first", self.execute)
                self.execute.assert_called_once_with(expected)
        for spoken in ("volume 100%", "volume -20%", "volume 25% and stop", "pause in -5 minutes",
                       "youtube auth set firefox", "youtube auth signin edge", "forget browser"):
            with self.assertRaisesRegex(ValueError, "No matching"):
                self.voice.preview(spoken, "first")
            self.assertIsNone(self.voice.view(None, "first")["action"])

    def test_failed_worker_start_leaves_microphone_available_for_retry(self):
        with patch("threading.Thread.start", side_effect=RuntimeError("unavailable")), self.assertRaises(RuntimeError):
            self.voice.listen(self.capture, "vosk", "first")
        self.device.start.assert_not_called()
        self.assertIn("speech review", self.voice.listen(self.capture, "vosk", "first"))
        self.finish()
        self.assertEqual(self.voice.view(None, "first")["action"], ".next")
        with self.assertRaisesRegex(ValueError, "Unknown voice"):
            self.voice.handle("unrecognized", self.capture.take, "first", self.execute)
        self.execute.assert_not_called()

    def test_microphone_overrun_cannot_extend_a_bounded_take(self):
        self.device.read.side_effect = lambda count: (b"\x00\x00" * (count + 1), False)
        self.voice.listen(self.capture, "vosk", "first")
        self.finish()
        self.device.close.assert_called_once()
        self.assertEqual(self.capture.take.frames, 0)
        self.assertIn("more samples", self.capture.take.error)
        self.assertIsNone(self.voice.view(self.capture.take, "first")["action"])
        self.execute.assert_not_called()

    def test_chapter_requests_stay_bounded_and_are_occurrence_specific(self):
        for chapter in range(1, 21):
            self.voice.preview(f"Mariana, go to chapter {chapter}!", "first")
            self.assertEqual(self.voice.view(None, "first")["action"], f"chapters goto {chapter}")
        self.assertIn("chapters goto 20", self.voice.handle("review", None, "first", self.execute))
        with self.assertRaisesRegex(ValueError, "playback changed"):
            self.voice.handle("confirm", None, "second", self.execute)
        for bad in ("0", "21", "-1", "4.5", "five and pause", "2; close video", "10%", "first"):
            with self.assertRaisesRegex(ValueError, "No matching"):
                self.voice.preview(f"go to chapter {bad}", "first")
        self.execute.assert_not_called()

    def test_housekeeping_commands_use_fixed_arguments_and_confirmation(self):
        for phrase, expected in [
            ("auto advance off", "autonext off"), ("repeat queue", "queue repeat all"),
            ("show queue groups", "queue tree"), ("show video timing", "avsync status"),
            ("one and a half speed", "speed 1.5"), ("resume station", "station resume"),
            ("show pulse meters", "fx pulse meters"), ("show liked chapters", "chapters liked"),
        ]:
            self.execute.reset_mock()
            self.voice.preview(phrase, "first")
            self.assertIn(expected, self.voice.handle("review", None, "first", self.execute))
            self.execute.assert_not_called()
            self.voice.handle("confirm", None, "first", self.execute)
            self.voice.handle("confirm", None, "first", self.execute)
            self.execute.assert_called_once_with(expected)

    def test_temporary_vosk_request_has_no_disk_audio_and_restores_prior_take(self):
        self.capture.start(max_frames=RATE)
        previous = self.capture.take
        self.assertTrue(previous.done.wait(2))
        original = previous.path.read_bytes()
        self.voice.listen(self.capture, "vosk", "first", temporary=True)
        self.finish()
        self.assertEqual(self.voice.view(previous, "first")["action"], ".next")
        self.assertIs(self.capture.take, previous)
        self.assertEqual(previous.path.read_bytes(), original)
        self.assertEqual(list(self.capture.folder.iterdir()), [previous.path])
        self.execute.assert_not_called()

    def test_temporary_capture_restricts_access_while_listening_and_cancels(self):
        entered, leave = threading.Event(), threading.Event()

        def delayed(count):
            entered.set()
            leave.wait(2)
            return b"xx" * count, False

        self.device.read.side_effect = delayed
        self.voice.listen(self.capture, "vosk", "first", temporary=True)
        try:
            self.assertTrue(entered.wait(2))
            self.assertIn("temporary", self.capture.command(["status"]))
            take = self.capture.take
            self.assertFalse(take.path.exists())
            for arguments in (["share"], ["text"], ["export", "sample.wav"]):
                with self.assertRaisesRegex(ValueError, "Temporary"):
                    self.capture.command(arguments)
            with self.assertRaisesRegex(ValueError, "Temporary"):
                self.capture.export(take, "sample.wav")
            self.voice.handle("cancel", take, "first", self.execute)
        finally:
            leave.set()
            self.finish()
        self.assertIsNone(self.capture.take)
        self.assertTrue(take.buffer.closed)
        self.assertEqual(list(self.capture.folder.iterdir()), [])
        self.assertIsNone(self.voice.view(None, "first")["action"])

    def test_filter_and_optional_address_are_limited_to_known_actions(self):
        self.assertIn("go to chapter two → chapters goto 2", search_actions(" GOTO 2 "))
        self.assertNotIn("volume", search_actions("chapter"))
        self.assertIn("No matching", search_actions("clear; exit"))
        self.voice.preview("Jarvis, go to chapter 2!", "first")
        self.assertEqual(self.voice.view(None, "first")["action"], "chapters goto 2")
        for phrase in ("Jarvis, Mariana, pause", "Jarvis, cancel", "hey jarvis delete", "Jarvis next and pause"):
            with self.assertRaisesRegex(ValueError, "No matching"):
                self.voice.preview(phrase, "first")
        self.execute.assert_not_called()
