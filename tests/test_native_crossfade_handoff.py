"""Measure native transitions at the actual decoder output, without a sound card."""

import shutil
import tempfile
import threading
import unittest
import wave
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np
import requests

from mariana.models import MediaCapabilities, MediaRef, MediaSource
from mariana.playback import SAMPLE_RATE, PlaybackController, PlaybackError


class Output:
    def __init__(self, **options):
        self.callback = options["callback"]

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg and FFprobe")
class CrossfadeAudioTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for channel, name in enumerate(("left.wav", "right.wav")):
            data = np.zeros((12 * SAMPLE_RATE, 2), dtype="<i2")
            data[:, channel] = 8192
            with wave.open(str(self.root / name), "wb") as wav:
                wav.setparams((2, 2, SAMPLE_RATE, 0, "NONE", ""))
                wav.writeframes(data.tobytes())
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=folder.name))
        self.addCleanup(server.server_close)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        self.origin = f"http://127.0.0.1:{server.server_port}/"
        # Our WAVs are direct streams. First-use extractor discovery is tested
        # in the resolver suite and is unrelated to the crossfade clock.
        self.enterContext(patch("mariana.sources.is_extractor_page_url", return_value=False))

    def controller(self, seconds):
        controller = PlaybackController(ffmpeg_bin=shutil.which("ffmpeg"), ffprobe_bin=shutil.which("ffprobe"),
                                        output_factory=Output, crossfade_seconds=seconds)
        self.addCleanup(controller.close)
        return controller

    def media(self, name, online):
        if online:
            return MediaRef(MediaSource.URL, self.origin + name)
        return MediaRef(MediaSource.LOCAL, str(self.root / name))

    def block(self, ctl, frames):
        out = np.empty((frames, 2), dtype=np.float32)
        ctl._audio_callback(out, frames, None, None)
        return out

    def test_manual_source_combinations(self):
        total = 5003
        for first_online in (False, True):
            for second_online in (False, True):
                with self.subTest(first_online=first_online, second_online=second_online):
                    ctl = self.controller(total / SAMPLE_RATE)
                    ctl.play(self.media("left.wav", first_online))
                    self.assertAlmostEqual(self.block(ctl, 1)[0, 0], 0.25)
                    ctl.play(self.media("right.wav", second_online))
                    first = self.block(ctl, 137)
                    ctl.pause()
                    np.testing.assert_array_equal(self.block(ctl, 333), 0)
                    ctl.resume()
                    samples = np.concatenate([first, self.block(ctl, 4096), self.block(ctl, 1024)])
                    angle = np.minimum(np.arange(len(samples)) / total, 1) * np.pi / 2
                    np.testing.assert_allclose(samples, np.column_stack((np.cos(angle), np.sin(angle))) / 4, atol=1e-6)
                    ctl.close()

    def test_auto_fade_crosses_both_boundaries_inside_one_callback(self):
        total = 301
        ctl = self.controller(total / SAMPLE_RATE)
        ctl.play(self.media("left.wav", False), start_at=12 - 480 / SAMPLE_RATE)
        ctl.prefetch(self.media("right.wav", False))
        samples = self.block(ctl, 600)
        phase = np.clip((np.arange(600) - (480 - total)) / total, 0, 1) * np.pi / 2
        np.testing.assert_allclose(samples, np.column_stack((np.cos(phase), np.sin(phase))) / 4, atol=1e-6)
        self.assertAlmostEqual(ctl.snapshot().position, (600 - (480 - total)) / SAMPLE_RATE)

    def test_ten_seconds_measured_in_output_frames(self):
        ctl = self.controller(10)
        ctl.play(self.media("left.wav", False))
        ctl.play(self.media("right.wav", True))
        total = 10 * SAMPLE_RATE
        cursor = 0
        while cursor <= total:
            count = 1531
            # The fake output pulls faster than a sound card. Let the real
            # producer threads refill before advancing this controlled clock.
            for session in (ctl._active, ctl._fade.session):
                self.assertTrue(session.wait_for_buffer(minimum_seconds=count / SAMPLE_RATE))
            result = self.block(ctl, count)
            phase = np.minimum(np.arange(cursor, cursor + count) / total, 1) * np.pi / 2
            np.testing.assert_allclose(result, np.column_stack((np.cos(phase), np.sin(phase))) / 4, atol=1e-6)
            cursor += count
        self.assertIsNone(ctl._fade)

    def test_reselection_continues_the_audible_mix(self):
        ctl = self.controller(2048 / SAMPLE_RATE)
        left, right = self.media("left.wav", False), self.media("right.wav", False)
        ctl.play(left)
        ctl.play(right)
        self.block(ctl, 512)
        ctl.play(left)
        samples = self.block(ctl, 2300)
        x = np.arange(len(samples))
        previous = np.minimum((x + 512) / 2048, 1) * np.pi / 2
        current = np.minimum(x / 2048, 1) * np.pi / 2
        np.testing.assert_allclose(samples[:, 0], (np.cos(previous) * np.cos(current) + np.sin(current)) / 4, atol=1e-6)
        np.testing.assert_allclose(samples[:, 1], np.sin(previous) * np.cos(current) / 4, atol=1e-6)
        self.assertIsNone(ctl._fade)

    def test_manual_switch_during_automatic_overlap(self):
        ctl = self.controller(2048 / SAMPLE_RATE)
        left, right = self.media("left.wav", False), self.media("right.wav", False)
        ctl.play(left, start_at=12 - 2048 / SAMPLE_RATE)
        ctl.prefetch(right)
        self.block(ctl, 1024)
        ctl.play(left)
        samples = self.block(ctl, 2049)
        x = np.arange(len(samples))
        previous = np.minimum((x + 1024) / 2048, 1) * np.pi / 2
        current = np.minimum(x / 2048, 1) * np.pi / 2
        np.testing.assert_allclose(samples[:, 0], (np.cos(previous) * np.cos(current) + np.sin(current)) / 4, atol=1e-6)
        np.testing.assert_allclose(samples[:, 1], np.sin(previous) * np.cos(current) / 4, atol=1e-6)

    def test_delayed_online_selection_keeps_audio_and_respects_stop(self):
        ctl = self.controller(1)
        ctl.play(self.media("left.wav", False))
        entered, release = threading.Event(), threading.Event()
        failures = []
        http = ctl.resolvers.for_source(MediaSource.URL)
        incoming = self.media("right.wav", True)
        response = requests.Response()
        response.status_code = 200
        response.url = incoming.original_uri
        response.headers.update({"Content-Type": "audio/wav", "Accept-Ranges": "bytes"})

        def delayed(url, **_options):
            # Hold an in-flight response. Starting a new HTTP request after Stop
            # would put the network's own timeout inside the worker join.
            self.assertEqual(url, incoming.original_uri)
            entered.set()
            if not release.wait(10):
                raise TimeoutError("test synchronization")
            return response

        def select():
            try:
                ctl.play(incoming)
            except PlaybackError as exc:
                failures.append(str(exc))

        with (
            patch.object(http.session, "head", side_effect=delayed) as request,
            patch("mariana.playback.probe_media") as probe,
        ):
            selecting = threading.Thread(target=select)
            selecting.start()
            try:
                self.assertTrue(entered.wait(5))
                np.testing.assert_allclose(self.block(ctl, 4800), np.tile([0.25, 0], (4800, 1)))
                ctl.stop()
            finally:
                release.set()
                selecting.join(10)
        self.assertFalse(selecting.is_alive())
        request.assert_called_once()
        probe.assert_not_called()
        self.assertEqual(failures, ["Playback attempt was replaced"])
        self.assertIsNone(ctl._pending_selection)
        np.testing.assert_array_equal(self.block(ctl, 256), 0)

    def test_short_outgoing_track_uses_remaining_frames(self):
        ctl = self.controller(10)
        ctl.play(self.media("left.wav", False), start_at=12 - 1200 / SAMPLE_RATE)
        ctl.play(self.media("right.wav", False))
        samples = self.block(ctl, 1600)
        phase = np.minimum(np.arange(len(samples)) / 1200, 1) * np.pi / 2
        np.testing.assert_allclose(samples, np.column_stack((np.cos(phase), np.sin(phase))) / 4, atol=1e-6)

    def test_resolved_youtube_and_live_radio_can_replace_each_other(self):
        from mariana.sources import ResolvedMedia

        length = 1200
        ctl = self.controller(length / SAMPLE_RATE)
        song = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk", duration=12)
        station = MediaRef(MediaSource.RADIO, "https://radio.example/live",
                           capabilities=MediaCapabilities(finite=False, live=True, seekable=False))
        # Provider identities and capabilities stay intact. Only their transport
        # URLs point to the controlled HTTP fixtures.
        youtube = ResolvedMedia(song, self.origin + "left.wav", song.original_uri, song.capabilities)
        radio = ResolvedMedia(station, self.origin + "right.wav", station.original_uri, station.capabilities)
        phase = np.minimum(np.arange(length + 256) / length, 1) * np.pi / 2
        expected = np.column_stack((np.cos(phase), np.sin(phase))) / 4
        ctl.play(song, resolved=youtube)
        ctl.play(station, resolved=radio, probe=False)
        np.testing.assert_allclose(self.block(ctl, len(phase)), expected, atol=1e-6)
        ctl.play(song, resolved=youtube)
        np.testing.assert_allclose(self.block(ctl, len(phase)), expected[:, ::-1], atol=1e-6)

    def test_legacy_play_command_uses_the_same_mixer(self):
        from beta import ffmpeg_player as player
        from mariana.supervisor import PlaybackSupervisor

        total = 960
        ctl = self.controller(total / SAMPLE_RATE)
        supervisor = PlaybackSupervisor(ctl)
        self.addCleanup(supervisor.close)
        with (
            patch.object(player, "supervisor", supervisor),
            patch.object(player, "current_media", None),
        ):
            player.set_media(_type="local", localpath=str(self.root / "left.wav"))
            player.media_player(action="play")
            player.set_media(_type="audio", audurl=self.origin + "right.wav")
            player.media_player(action="play")
            samples = self.block(ctl, 1300)
        phase = np.minimum(np.arange(len(samples)) / total, 1) * np.pi / 2
        np.testing.assert_allclose(samples, np.column_stack((np.cos(phase), np.sin(phase))) / 4, atol=1e-6)

    def test_manual_recipe_capture_records_both_sources_and_clock(self):
        ctl = self.controller(1024 / SAMPLE_RATE)
        left, right = self.media("left.wav", False), self.media("right.wav", False)
        ctl.play(left)
        captured = []
        ctl.begin_recipe_capture(captured.append, captured.append)
        ctl.play(right)
        self.block(ctl, 512)
        ctl.pause()
        ctl.resume()
        self.block(ctl, 512)
        self.assertEqual([event.action for event in captured], ["snapshot", "transition", "pause", "play", "play"])
        self.assertEqual(captured[1].stable_id, left.stable_id)
        self.assertEqual(captured[1].overlap.incoming_id, right.stable_id)
        self.assertEqual(captured[2].overlap.elapsed_frames, 512)
        self.assertEqual(captured[-1].stable_id, right.stable_id)
        self.assertIsNone(captured[-1].overlap)

    def test_failed_selection_preserves_playing_source(self):
        from mariana.sources import MediaFailure

        ctl = self.controller(10)
        old = self.media("left.wav", False)
        ctl.play(old)
        with self.assertRaises(MediaFailure):
            ctl.play(self.media("missing.wav", False))
        self.assertEqual(ctl.snapshot().media.stable_id, old.stable_id)
        np.testing.assert_allclose(self.block(ctl, 512), np.tile([0.25, 0], (512, 1)))

    def test_preparing_then_playing_an_online_item_keeps_the_outgoing_source(self):
        ctl = self.controller(1000 / SAMPLE_RATE)
        left = self.media("left.wav", False)
        ctl.play(left)
        ctl.prepare(self.media("right.wav", True))
        self.assertEqual(ctl.snapshot().media.stable_id, left.stable_id)
        np.testing.assert_allclose(self.block(ctl, 512), np.tile([0.25, 0], (512, 1)))
        ctl.play()
        samples = self.block(ctl, 1200)
        phase = np.minimum(np.arange(len(samples)) / 1000, 1) * np.pi / 2
        np.testing.assert_allclose(samples, np.column_stack((np.cos(phase), np.sin(phase))) / 4, atol=1e-6)

    def test_zero_seconds_replaces_immediately(self):
        ctl = self.controller(0)
        ctl.play(self.media("left.wav", False))
        ctl.play(self.media("right.wav", False))
        np.testing.assert_allclose(self.block(ctl, 512), np.tile([0, 0.25], (512, 1)))
