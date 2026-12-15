from array import array
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from mariana import playback
from mariana.models import MediaRef, MediaSource, PlaybackState


class _Decoder:
    buffered_seconds = 1.0
    eof = False
    rate = 1.0

    def __init__(self, media, position=0.0):
        self.media = media
        self.position = position

    def start(self):
        pass

    def stop(self):
        pass

    def wait_for_buffer(self):
        return True

    def read(self, frames):
        self.position += frames / playback.SAMPLE_RATE
        return array("f", [0.5] * frames * playback.CHANNELS).tobytes()


class PauseFadeTests(TestCase):
    def setUp(self):
        self.controller = playback.PlaybackController(
            output_factory=lambda **_: None,
            resolvers=SimpleNamespace(),
        )
        self.media = MediaRef(MediaSource.LOCAL, "test-track.wav", duration=30)
        self.controller._active = _Decoder(self.media)
        self.controller._state = PlaybackState.PLAYING
        self.controller._playback_session_id = "test-session"
        self.controller.set_volume(75, percent=True)

    def sample(self):
        output = bytearray(4 * playback.BYTES_PER_FRAME)
        self.controller._audio_callback(output, 4, None, None)
        return array("f", output)[0]

    def fade(self, paused, **kwargs):
        elapsed = 0.0

        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds

        clock = SimpleNamespace(monotonic=lambda: elapsed, sleep=sleep)
        with patch.object(playback, "time", clock):
            self.controller.fade_pause(paused, seconds=0.03125, session_id="test-session", **kwargs)

    def test_soft_pause_audio_decreases_to_zero_and_restart_keeps_volume(self):
        levels = []
        self.fade(True, progress=lambda _: levels.append(self.sample()))
        self.assertEqual(levels, sorted(levels, reverse=True))
        self.assertAlmostEqual(levels[0], 0.375)
        self.assertEqual(levels[-1], 0)
        self.assertEqual(self.sample(), 0)
        self.assertEqual(self.controller.snapshot().volume, 0.75)
        self.assertEqual(self.controller.snapshot().state, PlaybackState.PAUSED)

        with patch.object(self.controller, "_new_session", side_effect=lambda media, start_at: _Decoder(media, start_at)):
            self.controller.seek(0, start_playing=True)
        self.assertEqual(self.controller.snapshot().state, PlaybackState.PLAYING)
        self.assertAlmostEqual(self.sample(), 0.375)

    def test_resume_starts_silent_and_preserves_sleep_automation(self):
        self.controller.pause()
        self.controller.set_automation_gain(0.5)
        levels = []
        self.fade(False, progress=lambda _: levels.append(self.sample()))
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(levels[0], 0)
        self.assertAlmostEqual(levels[-1], 0.1875)
        self.assertEqual(self.controller.automation_gain, 0.5)
        self.assertEqual(self.controller.snapshot().volume, 0.75)

    def test_explicit_fade_to_zero_uses_temporary_start_volume(self):
        levels = []
        self.fade(True, start_volume=0.25, progress=lambda _: levels.append(self.sample()))
        self.assertAlmostEqual(levels[0], 0.125)
        self.assertEqual(levels[-1], 0)
        self.controller.resume()
        self.assertAlmostEqual(self.sample(), 0.375)

    def test_hard_pause_interrupts_fade_without_leaving_gain_behind(self):
        with self.assertRaisesRegex(playback.UnsupportedAction, "changed during"):
            self.fade(True, progress=lambda _: self.controller.pause())
        self.controller.resume()
        self.assertAlmostEqual(self.sample(), 0.375)

    def test_restart_during_pause_fade_cancels_the_old_fade(self):
        def restart(_fraction):
            with patch.object(
                self.controller, "_new_session", side_effect=lambda media, start_at: _Decoder(media, start_at)
            ):
                self.controller.seek(0, start_playing=True)

        with self.assertRaisesRegex(playback.UnsupportedAction, "changed during"):
            self.fade(True, progress=restart)
        self.assertEqual(self.controller.snapshot().state, PlaybackState.PLAYING)
        self.assertAlmostEqual(self.sample(), 0.375)

    def test_one_percent_is_not_full_volume(self):
        self.controller.set_volume(1, percent=True)
        self.assertEqual(self.controller.snapshot().volume, 0.01)
        self.assertAlmostEqual(self.sample(), 0.005)
        self.controller.set_volume(1)
        self.assertEqual(self.controller.snapshot().volume, 1)
