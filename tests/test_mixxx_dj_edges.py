"""Keep local DJ playback, recording and deck handoff independent from setup."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from mariana import dj


class LocalDeckTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = self.root / "Example track.wav"
        self.source.touch()
        self.stream = Mock()
        self.session = dj.DJSession(self.root, output_factory=lambda _: self.stream)
        self.addCleanup(self.session.close)

    def load(self):
        storage = TemporaryDirectory()
        samples = np.full((dj.SAMPLE_RATE, 2), 0.5, dtype=np.float32)
        deck = dj.Deck(self.source, storage, samples)
        self.session.decks["A"] = deck
        return deck

    def test_no_decode_when_file_or_executable_is_missing(self):
        with patch.object(dj, "find_tool_executable", return_value=None) as find:
            with self.assertRaisesRegex(ValueError, "missing"):
                dj.Deck.load(self.root / "missing.wav", None)
            find.assert_not_called()
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                dj.Deck.load(self.source, None)
        with self.assertRaisesRegex(ValueError, ".wav"):
            dj.wav_path(str(self.source.with_suffix(".mp3")))

    def test_invalid_frame_size_and_decode_failure_both_clean_temporary_audio(self):
        def truncated(args, **kwargs):
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            Path(args[-1]).write_bytes(b"partial")

        with (
            patch.object(dj, "find_tool_executable", return_value="ffmpeg"),
            patch.object(subprocess, "run", side_effect=truncated) as run,
        ):
            with self.assertRaisesRegex(ValueError, "decodable"):
                dj.Deck.load(self.source, None)
            self.assertFalse(Path(run.call_args.args[0][-1]).exists())
            run.side_effect = OSError("device missing")
            with self.assertRaisesRegex(ValueError, "Could not decode"):
                dj.Deck.load(self.source, None)
            self.assertFalse(Path(run.call_args.args[0][-1]).exists())

    def test_output_failure_leaves_deck_ready_for_retry(self):
        deck = self.load()
        self.session.output_factory = Mock(side_effect=OSError("offline"))
        with self.assertRaisesRegex(ValueError, "offline"):
            self.session.command(["play", "A"])
        self.assertFalse(deck.playing)
        self.assertIsNone(self.session.output)
        self.session.output_factory = lambda _: self.stream
        self.session.command(["play", "A"])
        self.assertTrue(deck.playing)
        self.session.command(["close"])
        self.stream.close.assert_called_once()

    def test_zero_frame_callbacks_during_a_fade_preserve_timing_and_warning_count(self):
        self.session.command(["crossfade", "50", "1"])
        self.session.callback(np.zeros((0, 2)), 0, None, True)
        self.assertEqual(self.session.remaining, dj.SAMPLE_RATE)
        self.assertEqual(self.session.crossfader, 0)
        self.assertIn("Output timing warnings: 1", self.session.status())
        out = np.full((4, 2), 2.0)
        self.session.callback(out, 4, None, False)
        self.assertEqual(self.session.remaining, dj.SAMPLE_RATE - 4)
        self.assertFalse(out.any())

    def test_loop_wrap_and_end_of_track_restart(self):
        deck = self.load()
        deck.loop = (3, 10)
        deck.position = len(deck.samples)
        self.session.command(["play", "A"])
        self.assertEqual(deck.position, 3)
        self.assertEqual(deck.render(4).shape, (4, 2))
        self.assertEqual(deck.position, 7)
        deck.render(8)
        self.assertEqual(deck.position, 8)
        self.session.command(["loop", "A", "off"])
        self.assertIsNone(deck.loop)
        self.session.command(["stop", "A"])
        self.assertEqual(deck.position, 0)

    def test_empty_and_invalid_session_operations_preserve_available_commands(self):
        self.assertEqual(self.session.command([]), self.session.status())
        self.assertIn("dj mixxx jobs", self.session.command(["help"]))
        for text, message in (("load C nowhere", "Choose deck"), ("play all", "Load a deck"),
                              ("pause D", "Choose deck"), ("pause A", "empty"),
                              ("record stop", "No DJ recording"), ("export", "Make a recording"),
                              ("share", "Make a recording"), ("mixxx other", "DJ studio"),
                              ("record delete", "DJ studio"), ("invalid", "DJ studio")):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, message):
                self.session.command(text.split())
        self.load()
        for text in ("cue A set 9", "cue A delete 1", "cue A go 9", "rate A 1 2", "loop A 1 0"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.session.command(text.split())

    def test_recording_state_protects_live_output_and_reports_writer_errors(self):
        recording = Mock(path=self.root / "record.wav", error="disk full")
        self.session.recording = recording
        self.assertIn("failed (disk full)", self.session.status())
        try:
            for text in ("record start", "export", "share", "mixxx", "mixxx external"):
                with self.subTest(text=text), self.assertRaisesRegex(ValueError, "recording"):
                    self.session.command(text.split())
        finally:
            self.session.recording = None
        self.session.last_file = self.source
        self.assertIn(f"Last recording: {self.source}", self.session.status())
        with self.assertRaisesRegex(ValueError, "DJ studio"):
            self.session.command(["share", "extra"])

    def test_wav_size_limit_marks_partial_capture_and_rejects_later_blocks(self):
        block = MagicMock()
        block.__len__.return_value = 1 << 30
        recording = dj.MasterRecording(self.root / "capture.wav")
        recording.append(block)
        recording.thread.join(2)
        with self.assertRaisesRegex(ValueError, "WAV size limit"):
            recording.finish()
        recording.append(np.zeros((1, 2)))
        self.assertTrue(recording.path.is_file())
        self.assertFalse(recording.thread.is_alive())
        self.assertTrue(recording.blocks.empty())
