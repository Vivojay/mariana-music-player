"""Device-free transaction tests for Studio playback, seeking and library repair."""

import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from mariana import library, playback
from mariana.database import MarianaDatabase
from mariana.models import MediaRef, MediaSource, PlaybackState, PlayRegion
from mariana.playback import SAMPLE_RATE, PlaybackController, PlaybackError, UnsupportedAction
from mariana.sources import ResolvedMedia


def track(name="track"):
    return MediaRef(MediaSource.LOCAL, name + ".wav", duration=8)


def resolve(media):
    return ResolvedMedia(media, media.original_uri, media.original_uri, media.capabilities)


class TransportTests(TestCase):
    def setUp(self):
        self.ctl = PlaybackController(output_factory=Mock(), resolvers=SimpleNamespace(resolve=resolve))
        self.media = track()
        self.active = self.decoder(self.media)
        self.ctl._active = self.active
        self.ctl._prepared = self.media
        self.ctl._resolved = self.active.resolved
        self.ctl._state = PlaybackState.PLAYING
        self.ctl._playback_session_id = "initial"

    def decoder(self, media):
        with patch.object(playback, "find_executable", return_value="unused"):
            decoder = playback.DecoderSession(media, resolved=resolve(media))
        decoder._buffer.extend(np.full((256, 2), .25, dtype=np.float32).tobytes())
        return decoder

    def test_capture_and_stem_guards_release_unaccepted_leases(self):
        self.active.rate = 1.5
        sink = Mock()
        ctl = self.ctl
        with self.assertRaisesRegex(UnsupportedAction, "speed 1"):
            ctl.identification_capture_context()
        with self.assertRaisesRegex(UnsupportedAction, "speed 1"):
            ctl.begin_recipe_capture(sink, sink)
        lease = SimpleNamespace(paths=(Path(__file__),), release=Mock())
        with self.assertRaisesRegex(UnsupportedAction, "does not match"):
            ctl.configure_stem_monitor(self.media.stable_id, [], lease=lease)
        lease.release.assert_called_once_with()
        with self.assertRaisesRegex(UnsupportedAction, "speed 1"):
            ctl.configure_stem_monitor(self.media.stable_id, lease.paths)
        self.active.rate = 1
        ctl._fade = playback._OutgoingFade(self.decoder(track("old")), 10)
        ctl._fade.session.rate = 1.5
        with self.assertRaisesRegex(UnsupportedAction, "mix"):
            ctl.begin_recipe_capture(sink, sink)
        sink.assert_not_called()
        ctl.set_crossfade_seconds(0)
        ctl.begin_recipe_capture(sink, sink)
        ctl.end_recipe_capture(Mock())
        self.assertIs(ctl._recipe_capture_sink, sink)
        ctl.end_recipe_capture(sink)
        self.media.source = MediaSource.CATALOG
        with self.assertRaisesRegex(UnsupportedAction, "grant"):
            ctl.stem_analysis_source(self.media.stable_id)

    def test_fade_validation_and_reentrant_progress(self):
        ctl = self.ctl
        for duration, level in ((-1, None), (float("nan"), None), (0, 1.1)):
            with self.assertRaises(ValueError):
                ctl.fade_pause(True, seconds=duration, session_id="initial", start_volume=level)

        def nested(_progress):
            with self.assertRaisesRegex(UnsupportedAction, "already"):
                ctl.fade_pause(True, seconds=0, session_id="initial")
            ctl._state = PlaybackState.IDLE

        with (
            patch.object(playback, "time", SimpleNamespace(monotonic=lambda: 0, sleep=Mock())),
            self.assertRaisesRegex(UnsupportedAction, "stopped"),
        ):
            ctl.fade_pause(True, seconds=1, session_id="initial", progress=nested)
        self.assertIsNone(ctl._pause_fade)
        ctl._state = PlaybackState.PLAYING
        ctl.fade_pause(True, seconds=0, session_id="initial")
        self.assertEqual(ctl._state, PlaybackState.PAUSED)

    def test_rate_synchronization_never_drops_the_original_on_failure(self):
        ctl = self.ctl
        ctl.set_playback_rate(1)
        self.assertIs(ctl._active, self.active)
        self.media.capabilities.live = True
        with self.assertRaisesRegex(UnsupportedAction, "finite"):
            ctl.set_playback_rate(1.5)
        self.media.capabilities.live = False
        candidate = Mock(position=0, buffered_seconds=0, eof=False)
        with (
            patch.object(playback, "DecoderSession", return_value=candidate),
            patch.object(playback, "time", SimpleNamespace(
                monotonic=lambda: 0, sleep=lambda _: setattr(candidate, "eof", True),
            )),
            self.assertRaisesRegex(PlaybackError, "synchronize"),
        ):
            ctl.set_playback_rate(1.5)
        candidate.stop.assert_called_once_with()
        self.assertIs(ctl._active, self.active)
        self.assertFalse(self.active._stop.is_set())
        ctl._state = PlaybackState.IDLE
        with self.assertRaisesRegex(UnsupportedAction, "playing"):
            ctl.set_playback_rate(1.5)

    def test_selection_superseded_at_probe_or_commit(self):
        ctl = self.ctl
        media = track("candidate")
        with self.assertRaisesRegex(PlaybackError, "replaced"):
            ctl._prepare_media(media, probe=False, resolved=None, generation=-1)

        def stale_probe(*_args, **_kwargs):
            ctl.reserve_media_request()
            raise PlaybackError("stale probe")

        with (
            patch.object(playback, "probe_media", side_effect=stale_probe),
            self.assertRaisesRegex(PlaybackError, "stale probe"),
        ):
            ctl.prepare(media)
        self.assertIsNone(ctl.last_failed_stream_url())

        def stale_commit(*_args):
            ctl.reserve_media_request()
            return media, resolve(media)

        for seconds in (0, 1):
            ctl.set_crossfade_seconds(seconds)
            with (
                patch.object(ctl, "_resolve_for_play", side_effect=stale_commit),
                self.assertRaisesRegex(PlaybackError, "replaced"),
            ):
                ctl.prepare(media, resolved=resolve(media))
            self.assertIs(ctl._active, self.active)
            self.assertIsNone(ctl._staged_selection)

    def test_superseded_preroll_drops_candidate_and_preserves_newer_selection(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(1)
        for success in (True, False):
            candidate = self.decoder(track("candidate"))

            def newer(*_args, success=success, **_kwargs):
                ctl._pending_selection = ctl.reserve_media_request()
                return success

            with (
                patch.object(playback, "DecoderSession", return_value=candidate),
                patch.object(candidate, "start"),
                patch.object(candidate, "wait_for_buffer", side_effect=newer),
                self.assertRaises(PlaybackError),
            ):
                ctl.play(candidate.media, probe=False)
            self.assertTrue(candidate._stop.is_set())
            self.assertIs(ctl._active, self.active)
            self.assertEqual(ctl._pending_selection, ctl._request_generation)

    def test_cancel_prefetch_with_no_active_decoder(self):
        ctl = self.ctl
        ctl._active = None
        candidate = self.decoder(track("prefetch"))

        def cancel(**_kwargs):
            ctl.clear_prefetch()
            return True

        with (
            patch.object(playback, "DecoderSession", return_value=candidate),
            patch.object(candidate, "start"),
            patch.object(candidate, "wait_for_buffer", side_effect=cancel),
        ):
            ctl.prefetch(candidate.media, probe=False)
        self.assertIsNone(ctl._next)
        self.assertTrue(candidate._stop.is_set())

    def test_manual_selection_respects_saved_bounds_after_pause_during_preroll(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(1)
        ctl._fade = playback._OutgoingFade(self.decoder(track("old")), 20)
        for end in (None, 4):
            ctl._state = PlaybackState.PLAYING
            candidate = self.decoder(track("candidate"))
            ctl.play_region_provider = lambda media, end=end: PlayRegion(media.stable_id, 2, end)

            def pause(**_kwargs):
                ctl.pause()
                return True

            with (
                patch.object(playback, "DecoderSession", return_value=candidate) as constructor,
                patch.object(candidate, "start"),
                patch.object(candidate, "wait_for_buffer", side_effect=pause),
            ):
                ctl.play(candidate.media, start_at=6 if end else 0, probe=False)
            self.assertEqual(constructor.call_args.kwargs["start_at"], end or 2)
            self.assertEqual(ctl._state, PlaybackState.PAUSED)
            self.assertIsNone(ctl._fade)
            self.assertIs(ctl._active, candidate)

    def test_diagnostic_urls_preserve_last_public_value(self):
        ctl = self.ctl
        url = "https://example.test/stream"
        media = MediaRef(MediaSource.URL, url)
        stream = resolve(media)
        ctl._remember_failed_stream(stream)
        for invalid in ("bad url", "http://[", "file:///tmp/local", "http://name@example.test/x"):
            stream.playback_uri = invalid
            ctl._remember_failed_stream(stream)
        stream.playback_uri = "https://private.example.test/stream"
        stream.metadata["credential_ref"] = "private"
        ctl._remember_failed_stream(stream)
        self.assertEqual(ctl.last_failed_stream_url(), url)
        self.active.eof = True
        self.media.duration = float("nan")
        self.assertFalse(ctl._seek_reached_clean_end(self.active, 7))
        self.assertIsNone(ctl._stem_samples(None, 10))

    def test_region_handoff_at_callback_start_does_not_credit_finished_item(self):
        ctl = self.ctl
        self.active.frames_emitted = SAMPLE_RATE
        ctl._active_region = PlayRegion(self.media.stable_id, end_seconds=1)
        ctl._next = upcoming = self.decoder(track("next"))
        ctl.engagement_sink = Mock()
        output = np.zeros((8, 2), dtype=np.float32)
        ctl._audio_callback(output, 8, None, None)
        self.assertIs(ctl._active, upcoming)
        self.assertTrue(output.any())
        ctl.engagement_sink.assert_called_once_with(upcoming.media.stable_id, ctl._playback_session_id, 8)

    def test_unknown_duration_eof_transition_clears_monitor_and_counts_real_samples(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(1)
        self.active.eof = True
        self.media.duration = None
        ctl._next = upcoming = self.decoder(track("queued"))
        ctl._queued_stream = (id(upcoming), "queued")
        ctl._stem_session = self.decoder(track("stem"))
        ctl.engagement_sink = Mock()
        output = np.zeros((300, 2), dtype=np.float32)
        ctl._audio_callback(output, 300, None, None)
        self.assertIsNone(ctl._stem_session)
        self.assertIs(ctl._active, upcoming)
        self.assertEqual(ctl.engagement_sink.call_count, 2)
        ctl.engagement_sink.assert_any_call(self.media.stable_id, "initial", 256)
        ctl.engagement_sink.assert_any_call(upcoming.media.stable_id, "queued", 256)
        self.assertFalse(output[256:].any())

    def test_failed_seek_proxy_start_closes_handle_and_hides_origin_headers(self):
        media = MediaRef(MediaSource.YOUTUBE, "https://example.test/watch")
        stream = resolve(media)
        stream.headers["Authorization"] = "private-placeholder"
        proxy = SimpleNamespace(url="http://127.0.0.1:4321/track", close=Mock())
        with (
            patch.object(playback, "find_executable", return_value="unused"),
            patch("mariana.video_cache.AudioSeekCache.open_proxy", return_value=proxy),
            patch.object(playback, "_ffmpeg_http_options", return_value=frozenset()),
            patch.object(playback.subprocess, "Popen", side_effect=OSError("unavailable")) as popen,
            self.assertRaisesRegex(PlaybackError, "could not start"),
        ):
            decoder = playback.DecoderSession(media, resolved=stream, start_at=2)
            decoder.start()
        decoder.stop()
        proxy.close.assert_called_once_with()
        command = popen.call_args.args[0]
        self.assertIn(proxy.url, command)
        self.assertNotIn(stream.playback_uri, command)
        self.assertNotIn("-headers", command)
        self.assertEqual(popen.call_args.kwargs["env"]["NO_PROXY"], "127.0.0.1")

    def test_single_stem_decoder_and_legacy_http_capability_negotiation(self):
        media = MediaRef(MediaSource.YOUTUBE, "https://cdn.googlevideo.com/videoplayback?id=1234")
        stream = resolve(media)
        stream.headers["accept-encoding"] = "identity"
        with (
            patch.object(playback, "find_executable", return_value="unused"),
            patch.object(playback, "_ffmpeg_http_options", return_value={"request_size"}),
            patch.object(playback.subprocess, "Popen", side_effect=OSError("unavailable")) as popen,
        ):
            with self.assertRaises(PlaybackError):
                playback.DecoderSession(media, resolved=stream).start()
            command = popen.call_args.args[0]
            self.assertNotIn("-initial_request_size", command)
            self.assertNotIn("-short_seek_size", command)
            self.assertIn("-request_size", command)
            self.assertEqual(command[command.index("-headers") + 1].casefold().count("accept-encoding"), 1)
            with self.assertRaises(PlaybackError):
                playback.DecoderSession(self.media, input_sources=[__file__], start_at=2).start()
            command = popen.call_args.args[0]
            self.assertIn("0:a:0", command)
            self.assertNotIn("-filter_complex", command)

    def test_forward_budget_is_restored_on_progress_timeout_stop_and_overtake(self):
        decoder = self.active
        self.assertFalse(decoder.wait_for_forward_audio(61))
        self.assertFalse(decoder.wait_for_forward_audio(1, timeout=0))
        self.assertEqual(decoder._seek_ahead_bytes, 0)

        def progress(_seconds):
            self.assertGreater(decoder._seek_ahead_bytes, 0)
            self.assertFalse(decoder.wait_for_forward_audio(1))
            decoder._buffer.extend(bytes(4 * playback.BYTES_PER_FRAME))
            if len(decoder._buffer) > 260 * playback.BYTES_PER_FRAME:
                decoder.frames_emitted = SAMPLE_RATE + 1

        with patch.object(decoder._condition, "wait", side_effect=progress):
            self.assertFalse(decoder.wait_for_forward_audio(1))
        self.assertFalse(decoder.skip_buffered_audio(.5))
        self.assertEqual(decoder._seek_ahead_bytes, 0)
        decoder.stop()
        self.assertFalse(decoder.wait_for_forward_audio(2))
        self.assertEqual(decoder._seek_ahead_bytes, 0)

    def test_nearby_seek_extends_wait_only_when_close_and_still_current(self):
        ctl = self.ctl
        self.media.source = MediaSource.URL
        self.active.resolved.playback_uri = "https://example.test/audio"
        self.active.process = Mock()
        identity = self.active.clock_id

        def refill(_target, timeout=None):
            if timeout is None:
                return False
            self.active._buffer.extend(bytes(SAMPLE_RATE * playback.BYTES_PER_FRAME))
            return True

        with (
            patch.object(self.active, "wait_for_forward_audio", side_effect=refill) as wait,
            patch.object(ctl, "_new_session", side_effect=AssertionError("unexpected new decoder")),
        ):
            ctl.seek(1.001)
        wait.assert_called_with(1.001, timeout=4.0)
        self.assertIs(ctl._active, self.active)
        self.assertNotEqual(identity, self.active.clock_id)
        self.assertAlmostEqual(self.active.position, 1.001)
        with (
            patch.object(self.active, "wait_for_forward_audio", side_effect=lambda _: ctl.reserve_media_request()),
            self.assertRaisesRegex(PlaybackError, "replaced"),
        ):
            ctl.seek(2)
        self.assertAlmostEqual(self.active.position, 1.001)

    def test_expired_alternate_is_discarded_and_new_transport_keeps_speed(self):
        ctl = self.ctl
        self.media.source = MediaSource.YOUTUBE
        old = self.active.resolved
        old.playback_uri = "https://example.test/old"
        old.expires_at = 1
        old.seek_audio = resolve(self.media)
        old.seek_audio.expires_at = 1
        self.active.rate = 1.25
        fresh = resolve(self.media)
        fresh.playback_uri = "https://example.test/new"
        first = Mock(eof=False, error=None)
        first.wait_for_buffer.return_value = False
        second = Mock(buffered_seconds=1)
        with (
            patch.object(ctl, "_new_session", side_effect=[first, second]) as create,
            patch.object(ctl.resolvers, "resolve", return_value=fresh) as resolver,
        ):
            ctl.seek(3)
        first.stop.assert_called_once_with()
        resolver.assert_called_once_with(self.media, force=True)
        self.assertIs(create.call_args.kwargs["resolved"], fresh)
        self.assertEqual(ctl.resolved_uri, fresh.playback_uri)
        self.assertIs(ctl._active, second)
        self.assertEqual(second.rate, 1.25)

    def test_staged_selection_rechecks_expiry_and_repeat_uses_current_transport(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(1)
        media = track("other")
        staged = resolve(media)
        ctl.prepare(media, resolved=staged, probe=False)
        staged.expires_at = 1
        with patch.object(ctl, "_replace_audible") as switch:
            ctl.play()
            self.assertIs(switch.call_args.args[0], media)
            self.assertIsNone(switch.call_args.args[1])
            ctl.play()
            self.assertIs(switch.call_args.args[0], self.media)
            self.assertIs(switch.call_args.args[1], self.active.resolved)

    def test_manual_handoff_after_auto_fade_uses_queued_source(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(1)
        for previous in (None, playback._OutgoingFade(self.decoder(track("old")), 8)):
            ctl._fade = previous
            ctl._auto_fade = (10, 10)
            ctl._next = queued = self.decoder(track("queued"))
            incoming = self.decoder(track("incoming"))
            with (
                patch.object(playback, "DecoderSession", return_value=incoming),
                patch.object(incoming, "start"),
                patch.object(incoming, "wait_for_buffer", return_value=True),
            ):
                ctl.play(incoming.media, probe=False)
            self.assertIs(ctl._fade.session, queued)
            self.assertIsNone(ctl._fade.previous)
            self.assertIs(ctl._active, incoming)

    def test_monitor_seek_at_eof_releases_retained_lease_and_fade(self):
        ctl = self.ctl
        ctl._fade = playback._OutgoingFade(self.decoder(track("old")), 20)
        held = Mock()
        ctl._stem_session = self.decoder(track("stem"))
        ctl._stem_session.resource_lease = held
        ctl._stem_media_id = self.media.stable_id
        ctl._stem_sources = ("stem.wav",)
        replacement = self.decoder(self.media)
        replacement.eof = True
        replacement._buffer.clear()
        with (
            patch.object(ctl, "_new_session", return_value=replacement),
            patch.object(replacement, "start"),
        ):
            ctl.seek(self.media.duration)
        self.assertIsNone(ctl._active)
        self.assertIsNone(ctl._fade)
        held.retain.assert_called_once_with()
        held.retain.return_value.release.assert_called_once_with()
        ctl._completed_region = PlayRegion(self.media.stable_id, end_seconds=4)
        ctl.seek(6)
        self.assertEqual(ctl._completed_position, 4)

    def test_unknown_output_warning_does_not_interrupt_a_running_stream(self):
        self.ctl._stream = SimpleNamespace(active=True)
        self.ctl.report_output_error("temporary warning")
        self.assertFalse(self.ctl._output_interrupted)

    def test_automatic_capture_splits_the_exact_first_mixed_frame(self):
        ctl = self.ctl
        ctl.set_crossfade_seconds(16 / SAMPLE_RATE)
        self.media.duration = 24 / SAMPLE_RATE
        ctl._next = self.decoder(track("incoming"))
        captured = []
        ctl.begin_recipe_capture(captured.append, captured.append)
        output = np.zeros((12, 2), dtype=np.float32)
        ctl._audio_callback(output, len(output), None, None)
        self.assertEqual([event.action for event in captured], ["snapshot", "transition"])
        self.assertEqual(ctl._next.frames_emitted, 4)
        self.assertEqual(self.active.frames_emitted, 12)
        ctl.clear_prefetch()
        ctl._audio_callback(output, len(output), None, None)
        self.assertEqual(ctl._state, PlaybackState.PLAYING)

    def test_superseded_nearby_seek_does_not_claim_a_second_read_ahead_window(self):
        self.media.source = MediaSource.URL
        self.active.resolved.playback_uri = "https://example.test/audio"
        self.active.process = Mock()

        def supersede(_target):
            self.ctl.reserve_media_request()
            return False

        with (
            patch.object(self.active, "wait_for_forward_audio", side_effect=supersede) as wait,
            self.assertRaisesRegex(PlaybackError, "replaced"),
        ):
            self.ctl.seek(1)
        wait.assert_called_once_with(1)
        self.assertEqual(self.active.position, 0)

    def test_recipe_monitor_only_processes_local_output_and_counts_decoded_frames(self):
        ctl = self.ctl
        frames = 8

        def render(count, _rate, _channels):
            samples = self.active.read(count)
            return np.frombuffer(samples, dtype=np.float32).reshape(count, 2)

        ctl._recipe_mix = SimpleNamespace(
            outgoing=self.active, incoming=None, session_id="initial", incoming_session_id=None,
            render=render, failed=False, buffering=False,
        )
        ctl.monitor_effect = SimpleNamespace(render=Mock(side_effect=lambda samples, _key: samples * 2))
        ctl.engagement_sink = Mock()
        program = []
        ctl.add_program_sink(lambda data, _count: program.append(data.copy()))
        output = np.zeros((frames, 2), dtype=np.float32)
        ctl._audio_callback(output, frames, None, None)
        np.testing.assert_allclose(program[0], .25)
        np.testing.assert_allclose(output, .5)
        ctl._state = PlaybackState.PAUSED
        ctl._audio_callback(output, frames, None, None)
        self.assertFalse(output.any())
        ctl.monitor_effect.render.assert_called_once()
        ctl.engagement_sink.assert_called_once_with(self.media.stable_id, "initial", frames)

    def test_retired_monitor_cannot_consume_frames_of_its_replacement_transition(self):
        ctl = self.ctl
        ctl._stem_session = self.decoder(track("new"))
        ctl._stem_transition_frames = 24
        stale = self.decoder(track("old"))
        output = np.zeros((4, 2), dtype=np.float32)
        ctl._apply_stem_monitor(output, len(output), stale, None, 8)
        self.assertEqual(ctl._stem_transition_frames, 24)
        self.assertEqual(ctl._stem_session.frames_emitted, 0)

    def test_end_watch_retires_unfinished_fade_without_waiting_for_another_callback(self):
        ctl = self.ctl
        ctl._fade = playback._OutgoingFade(self.decoder(track("old")), 8)
        self.active._buffer.clear()
        self.active.eof = True
        with patch.object(ctl._watch_stop, "wait", side_effect=[False, True]):
            ctl._watch_completion()
        self.assertIsNone(ctl._fade)
        self.assertEqual(ctl._state, PlaybackState.IDLE)

    def test_decoder_stop_after_windows_terminate_timeout_escalates_and_closes_once(self):
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = [playback.subprocess.TimeoutExpired("unused", 2), 0]
        self.active.process = process
        with patch.object(playback, "os", SimpleNamespace(name="nt")):
            self.active.stop()
            self.active.stop()
        process.terminate.assert_called_once_with()
        process.kill.assert_called_once_with()
        self.assertIsNone(self.active.process)


class IndexRecoveryTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.db = MarianaDatabase(self.root / "library.db")
        self.addCleanup(self.db.close)
        self.files = self.root / "music"
        self.files.mkdir()
        self.config = self.root / "lib.lib"
        self.config.write_text(str(self.files), encoding="utf-8")
        self.catalog = library.LibraryCatalog(self.db, library_file=self.config, supported_extensions=["wav"])
        self.song = self.files / "song.wav"
        self.song.write_bytes(b"song")

    def test_rebind_root_and_requeue_only_obsolete_probes(self):
        with patch.object(library, "_SCAN_BATCH_SIZE", 1):
            self.assertEqual(self.catalog.scan().discovered, 1)
        row = self.db.fetchone("SELECT * FROM library_files")
        self.config.write_text(str(self.root), encoding="utf-8")
        root = next(item for item in self.catalog.sync_roots() if item["available"])
        for version in (0, library.PROBE_VERSION):
            with self.db.transaction() as conn:
                conn.execute("DELETE FROM library_jobs")
                conn.execute("UPDATE library_files SET probe_version=?", (version,))
            changed, key = self.catalog._discover_file(root["root_id"], self.song, self.song.stat(), "again", False)
            self.assertFalse(changed)
            self.assertEqual(key, row["library_id"])
            self.assertEqual(self.db.fetchone("SELECT root_id FROM library_files")[0], root["root_id"])
            self.assertEqual(len(self.catalog.jobs_for(key)), int(version == 0))

    def test_corrupt_download_id_and_replaced_file_never_supply_trusted_metadata(self):
        data = {"metadata_source": "youtube-download", "metadata_confidence": "trusted",
                "title": "Stale", "video_id": "invalid"}
        row = {"metadata_json": json.dumps(data), "output_path": str(self.song)}
        with patch.object(self.db, "fetchall", return_value=[row]):
            self.assertEqual(self.catalog._trusted_download_metadata(self.song, None), {})
            data.update(output_stat=[1, 2], video_id="abcdefghijk")
            row["metadata_json"] = json.dumps(data)
            self.song.unlink()
            self.assertEqual(self.catalog._trusted_download_metadata(self.song, None), {})

    def test_rename_rejects_directory_substitution_and_failed_move(self):
        self.catalog.scan()
        key = self.db.fetchone("SELECT library_id FROM library_files")[0]
        target = self.catalog.bind_rename(key)
        with (
            patch.object(Path, "replace", side_effect=OSError("busy")),
            self.assertRaisesRegex(library.LibraryError, "Could not rename"),
        ):
            self.catalog.rename_bound(target, "other.wav")
        self.assertEqual(self.song.read_bytes(), b"song")
        self.song.unlink()
        self.song.mkdir()
        with self.assertRaisesRegex(library.LibraryError, "non-symlink"):
            self.catalog.bind_rename(key)

    def test_trusted_tag_gain_is_saved_and_untagged_single_is_analyzed_independently(self):
        self.catalog.analyze_loudness = True
        self.catalog.scan()
        key = self.db.fetchone("SELECT library_id FROM library_files")[0]
        job = library.LibraryJob(1, key, "probe", self.song, 0, full_scan=True)
        tags = {"replaygain_track_gain": "-2.25 dB", "title": "One"}
        with (
            patch.object(library, "MutagenFile", return_value=None),
            patch.object(self.catalog, "_ffprobe_payload", return_value={"format": {"tags": tags}}),
        ):
            self.catalog._probe(job)
            self.assertEqual(self.catalog.loudness.get(key).track_gain_db, -2.25)
            self.assertNotIn("loudness", [item["stage"] for item in self.catalog.jobs_for(key)])
            with self.db.transaction() as conn:
                conn.execute("DELETE FROM loudness_profiles")
            tags.clear()
            self.catalog._probe(job)
            self.assertIn("loudness", [item["stage"] for item in self.catalog.jobs_for(key)])
        measured = {str(self.song): {"track_gain_db": -4.0, "album_gain_db": 5.0}}
        with patch.object(self.catalog.rsgain, "analyze", return_value=measured) as analyze:
            self.catalog._loudness(job)
        analyze.assert_called_once_with([self.song], album=False)
        result = self.catalog.loudness.get(key)
        self.assertEqual(result.track_gain_db, -4)
        self.assertIsNone(result.album_gain_db)

    def test_failed_root_walk_preserves_prior_songs_and_partial_discoveries(self):
        self.catalog.scan()
        added = self.files / "later.wav"
        added.write_bytes(b"two")

        def partial(_root):
            yield added, added.stat()
            raise library.LibraryError("unmounted")

        with patch.object(self.catalog, "_walk", side_effect=partial):
            self.assertEqual(self.catalog.scan().errors, 1)
        self.assertEqual(set(self.catalog.paths()), {str(self.song), str(added)})

    def test_fixed_windows_drive_and_non_media_entries(self):
        kernel = SimpleNamespace(GetDriveTypeW=Mock(return_value=3))
        with (
            patch.object(library.sys, "platform", "win32"),
            patch("ctypes.windll", SimpleNamespace(kernel32=kernel), create=True),
        ):
            self.assertEqual(library.root_kind(self.root), "local")
        entry = Mock(path=str(self.song))
        entry.is_symlink.return_value = False
        entry.is_dir.return_value = False
        entry.is_file.return_value = False
        with patch.object(library.os, "scandir", return_value=[entry]):
            self.assertEqual(list(self.catalog._walk(self.root)), [])
