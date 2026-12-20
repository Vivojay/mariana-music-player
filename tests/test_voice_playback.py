"""Deterministic history, stream gain and recording boundaries for hands-free playback."""

import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np

from mariana import listening_history as history
from mariana import online_loudness as loudness
from mariana import playback
from mariana import session_service as recipes
from mariana.models import MediaRef, MediaSource, PlaybackState, PlayRegion
from mariana.recipe_mix import CommittedProgramEvent
from mariana.session_recipes import RecipeError, ReplayBlocked
from mariana.sources import ResolvedMedia

AUDIO = "https://audio.example/track.wav"


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.log = self.root / "plays.log"
        self.db = Mock()
        self.extensions = {".wav"}
        self.addCleanup(history._archive.cache_clear)

    def page(self, mode, offset=0):
        return history.page(self.db, self.log, mode, offset, self.extensions)

    def resolve(self, key):
        return history.target(self.db, self.log, key, self.db, self.extensions)

    def test_archived_starts_hide_sensitive_paths_and_require_an_available_file(self):
        song = self.root / "Track.WAV"
        song.touch()
        self.assertEqual(self.page("archive"), {"rows": [], "more": False})
        self.log.write_text(f"(Day 1) => {song}\n\n{AUDIO}?token=PRIVATE\nplain text\n", encoding="utf-8")
        page = self.page("archive")
        self.assertNotIn(str(self.root), str(page))
        self.assertNotIn("PRIVATE", str(page))
        self.assertEqual([r["title"] for r in page["rows"]], ["plain text", "audio.example", "Track"])
        text, _online, item = page["rows"]
        self.assertIn("Day 1", item["detail"])
        self.assertEqual(self.resolve(item["key"]), (None, str(song)))
        song.unlink()
        for key in (text["key"], item["key"], "log-" + "a" * 32):
            with self.assertRaises(ValueError):
                self.resolve(key)
        self.log.write_text("one\ntwo\nthree", encoding="utf-8")
        self.assertEqual(self.page("archive", 1)["rows"][0]["title"], "two")
        self.db.fetchone.assert_not_called()

    def test_profile_history_pages_bind_numeric_keys_to_catalog_media(self):
        for mode, offset in (("invalid", 0), ("history", True), ("archive", -1)):
            with self.assertRaises(ValueError):
                self.page(mode, offset)
        rows = [{"id": 42, "source": "local", "created_at": 5, "artist": " Artist\nOne ",
                 "title": "", "original_uri": "C:\\Private\\Rehearsal.wav"}]
        self.db.fetchall.return_value = rows * (history.SIZE + 1)
        page = self.page("history")
        self.assertTrue(page["more"])
        self.assertEqual(len(page["rows"]), history.SIZE)
        self.assertEqual(page["rows"][0]["title"], "Rehearsal")
        self.assertIn("Artist One", page["rows"][0]["detail"])
        self.db.fetchone.return_value = {"stable_id": "first"}
        self.assertEqual(self.resolve("42"), (self.db.media.return_value, None))
        self.db.media.assert_called_once_with("first")
        self.db.fetchone.return_value = None
        for key in ("42", "0", "../../foo", 10**20):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                self.resolve(key)


class OnlineLoudnessTests(unittest.TestCase):
    def setUp(self):
        self.repo = Mock()
        self.repo.get.return_value = None
        self.media = MediaRef(MediaSource.URL, AUDIO, duration=10)
        self.scanner = Mock()
        self.resolvers = Mock()
        self.control = Mock()
        self.control.snapshot.return_value = SimpleNamespace(media=self.media, position=1)
        self.service = loudness.OnlineLoudnessAnalyzer(
            self.repo, controller_provider=lambda: self.control, analyzer_provider=lambda: self.scanner,
            resolvers_provider=lambda: self.resolvers,
        )
        self.addCleanup(self.service.close)
        self.open = self.enterContext(patch.object(loudness, "urlopen"))

    def test_signature_fallback_and_worker_deduplication(self):
        signature = loudness._online_content_signature
        self.assertEqual(signature(self.media), "url:" + self.media.stable_id)
        youtube = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/abcdefghijk", duration=10)
        for uri in ("not-a-video", "https://www.youtube.com/watch?v="):
            with patch("mariana.models.canonical_uri", return_value=uri):
                self.assertIsNone(signature(youtube))
        with patch("mariana.models.canonical_uri", return_value=""):
            self.assertIsNone(signature(self.media))
        self.assertFalse(self.service.observe(SimpleNamespace(source=MediaSource.URL, capabilities=None, stable_id="")))
        live = SimpleNamespace(source=MediaSource.URL, capabilities=SimpleNamespace(live=True))
        self.assertFalse(self.service.ensure_for(live))
        with patch.object(self.service._executor, "submit") as submit:
            self.assertTrue(self.service.ensure_for(self.media))
            self.assertFalse(self.service.ensure_for(self.media))
            self.assertTrue(self.service.pending_for(self.media.stable_id))
            submit.assert_called_once()

    def test_failed_scans_cannot_save_an_empty_profile_or_refresh_an_unrelated_player(self):
        with patch.object(self.service, "_resolvers_provider", return_value=object()), \
                self.assertRaisesRegex(RuntimeError, "cannot resolve"):
            self.service._run(self.media)
        self.resolvers.resolve.return_value = SimpleNamespace(playback_uri=None)
        with self.assertRaisesRegex(RuntimeError, "URL"):
            self.service._run(self.media)
        self.resolvers.resolve.return_value = SimpleNamespace(playback_uri=AUDIO)
        self.open.return_value = io.BytesIO(b"fragment")
        self.scanner.analyze.return_value = {}
        with self.assertRaisesRegex(RuntimeError, "no usable gain"):
            self.service._run(self.media)
        self.repo.save.assert_not_called()
        self.control.configure_replaygain.assert_not_called()
        self.assertFalse(self.scanner.analyze.call_args.args[0][0].exists())

    def test_background_scan_is_bounded_removes_temporary_audio_and_refreshes_early(self):
        def inspect(paths):
            (path,) = paths
            self.assertEqual(path.read_bytes(), b"abc")
            return {str(path.resolve()): {"track_gain_db": -2.5, "track_peak": .5}}

        self.scanner.analyze.side_effect = inspect
        self.resolvers.resolve.return_value = SimpleNamespace(playback_uri=AUDIO, headers={"X-Fixture": "1"})
        with patch.object(loudness, "_MAX_DOWNLOAD_BYTES", 3), patch.object(loudness, "_CHUNK_BYTES", 2), \
                patch("tempfile.NamedTemporaryFile", wraps=tempfile.NamedTemporaryFile) as temporary:
            self.open.return_value = io.BytesIO(b"")
            with self.assertRaisesRegex(RuntimeError, "empty"):
                self.service._run(self.media)
            self.open.return_value = io.BytesIO(b"abcd")
            with self.assertRaisesRegex(RuntimeError, "cap"):
                self.service._run(self.media)
            self.scanner.analyze.assert_not_called()
            self.open.return_value = io.BytesIO(b"abc")
            self.service._run(self.media)
            self.assertEqual(temporary.call_count, 3)
        self.assertEqual(self.repo.save.call_args.args[0].track_gain_db, -2.5)
        self.assertFalse(self.scanner.analyze.call_args.args[0][0].exists())
        self.control.configure_replaygain.assert_called_once_with()

    def test_live_refresh_handles_detached_or_replaced_output(self):
        test = self.service._hot_apply
        with patch.object(self.service, "_controller_provider", None):
            test(self.media)
        for controller in (None, object(), SimpleNamespace(snapshot=self.control.snapshot)):
            with patch.object(self.service, "_controller_provider", return_value=controller):
                test(self.media)
        self.control.snapshot.return_value = SimpleNamespace(media=None, position=0)
        test(self.media)
        self.control.configure_replaygain.assert_not_called()


class SessionBoundaries(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.player = SimpleNamespace(recipe_capture_snapshot=Mock(return_value=SimpleNamespace(program_gain_db=-3.0)))
        self.guard = Mock()
        self.service = recipes.SessionRecipeService(
            root, playback=self.player, lookup_media=Mock(), restore_queue=Mock(), configure_queue=Mock(),
            set_replay_active=self.guard, capacity=1, clock=lambda: 1,
        )
        self.recorder = Mock()
        self.recorder.status.return_value = {"incomplete_reason": None, "event_count": 0}
        self.recorder.close.return_value = False
        self.event = CommittedProgramEvent("transition", "first", "session", 1, -3, True)

    def test_overflow_preserves_last_accepted_queue_and_marks_recorder(self):
        svc = self.service
        self.assertFalse(svc.capture_program_event(self.event))
        with patch.object(recipes, "MAX_QUEUE", 1), self.assertRaisesRegex(RecipeError, "limit"):
            svc.capture_queue(["first", "second"], None)
        svc._state = "recording"
        svc._recorder = self.recorder
        self.assertTrue(svc.capture_queue(["first"], None))
        self.assertFalse(svc.capture_queue(["second"], None))
        self.recorder.mark_incomplete.assert_called_once_with("overflow")
        self.assertEqual(svc._last_queue["queue"], ["first"])
        self.assertFalse(svc.stop(timeout=0))
        self.recorder.mark_incomplete.assert_called_with("shutdown_timeout")

    def test_authority_race_fails_before_recording(self):
        class NativePlayer:
            def begin_recipe_capture(_player, _callback, initialize):
                initialize(self.event)

        svc = self.service
        with patch.object(svc, "_ensure_worker"), patch.object(svc._host, "_playback", NativePlayer()):
            with self.assertRaisesRegex(RecipeError, "media changed"):
                svc.start("mismatch", initial_media_id="other", initial_playback_session_id="session")
            self.assertEqual(svc.status()["state"], "failed")
            self.assertTrue(svc._queue("busy", None))
            with self.assertRaisesRegex(RecipeError, "queue is full"):
                svc.start("overflow", initial_media_id="first", initial_playback_session_id="session")
        self.assertIsNone(svc._worker)

    def test_transition_in_progress_records_both_sources_even_outside_queue(self):
        svc = self.service
        svc._capture_version = recipes.FROZEN_GAIN_VERSION
        capture = {
            "name": "mix", "settings": recipes.default_settings(), "media": "first", "playback_session_id": "run",
            "position_ms": 0, "playing": True, "queue": [], "current_index": None,
            "queue_tree": recipes.flat_tree([]), "shuffle_seed": None, "program_gain_db": -3,
            "overlap": {"incoming": "second"},
        }
        with (
            patch.object(svc, "_media", side_effect=lambda key: (None, {"stable_id": key})),
            patch.object(recipes, "SessionRecipeRecorder") as recorder,
        ):
            svc._start_recording(capture)
        self.assertEqual(set(recorder.call_args.kwargs["media"]), {"first", "second"})

    def test_gain_capture_and_checkpoint_record_committed_state(self):
        svc = self.service
        svc._state = "recording"
        svc._capture_version = recipes.FROZEN_GAIN_VERSION
        self.assertTrue(svc.capture_settings("gain_settings", {"enabled": True}))
        kind, (_, data, _), _, _ = svc._pending.get_nowait()
        self.assertEqual((kind, data["program_gain_db"]), ("commit", -3))
        svc._recorder = self.recorder
        self.recorder.status.return_value["event_count"] = 64
        svc._commit_recorded("pause", {}, "manual", 900)
        self.recorder.checkpoint.assert_called_once_with(at_ms=900)
        self.recorder.commit.return_value = False
        self.recorder.status.return_value["event_count"] = 65
        svc._commit_recorded("pause", {}, "manual", 1000)
        self.assertEqual(svc.status()["error_code"], "invalid_event")
        svc._handle("program", self.event, 2000)
        self.recorder.mark_incomplete.assert_called_once_with("invalid_event")
        svc._handle("unrecognized", {}, 3000)
        self.assertEqual(self.recorder.commit.call_count, 2)
        svc._release_capture()

    def test_replay_seek_failure_releases_guard_and_handles_late_buffering(self):
        svc = self.service
        svc._handle("replay_buffering", True, 1)
        with self.assertRaisesRegex(RecipeError, "No prepared"):
            svc._handle("seek_replay", 0, 1)
        with patch.object(svc._host, "halt") as halt:
            svc._handle("stop_replay", None, 1)
            halt.assert_called_once()
        replay = Mock(recipe={"duration_ms": 100})
        svc._replay = replay
        svc._handle("replay_buffering", True, 2)
        replay.set_buffering.assert_called_once_with(True)
        self.assertTrue(svc._queue("busy", None))
        with self.assertRaisesRegex(RecipeError, "queue is full"):
            svc.seek_replay(5)
        self.assertEqual(self.guard.call_args_list, [call(True), call(False)])
        self.assertFalse(svc.status()["replay_active"])

    def test_worker_shutdown_marks_lost_capture_and_halts_failed_replay(self):
        svc = self.service
        svc._capture_loss = True
        svc._recorder = self.recorder
        svc._replay_active = True
        self.assertTrue(svc._queue("seek_replay", 5))
        svc._closing.set()
        with patch.object(svc._host, "halt") as halt:
            svc._run()
        self.assertTrue(halt.called)
        self.recorder.mark_incomplete.assert_any_call("overflow")
        self.recorder.mark_incomplete.assert_any_call("shutdown_timeout")
        self.recorder.close.assert_called_once_with(1)
        self.assertIsNone(svc._recorder)
        self.assertEqual(svc.status()["state"], "incomplete")

    def test_replay_cancelled_during_lookup_and_manifest_registration_fail_closed(self):
        svc = self.service
        svc._recorder = self.recorder
        self.recorder.register_media.return_value = False

        def source(_stable_id):
            svc._cancel_replay.set()
            return SimpleNamespace(source=MediaSource.LOCAL), {}

        with patch.object(svc, "_media", source):
            with self.assertRaises(ReplayBlocked):
                svc._resolve({"stable_id": "first"})
            with self.assertRaisesRegex(RecipeError, "registration"):
                svc._register("first")


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.media = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/abcdefghijk", duration=8)
        self.source = ResolvedMedia(self.media, AUDIO, AUDIO, self.media.capabilities)
        self.player = playback.PlaybackController(output_factory=Mock(), resolvers=Mock())
        self.enterContext(patch.object(playback, "find_executable", return_value="unused"))
        self.active = self.decoder()
        self.player._active = self.active
        self.player._prepared = self.media
        self.player._resolved = self.source
        self.player._state = PlaybackState.PLAYING
        self.player._playback_session_id = "session"
        self.output = np.empty((16, 2), dtype=np.float32)

    def decoder(self):
        decoder = playback.DecoderSession(self.media, resolved=self.source)
        decoder._buffer.extend(np.full((256, 2), .25, dtype=np.float32).tobytes())
        return decoder

    def render(self):
        self.player._render_ordinary_audio(self.output, len(self.output), None, None)

    def test_seek_proxy_unavailable_and_reader_already_stopped(self):
        self.active.start_at = 2
        with (
            patch("mariana.video_cache.AudioSeekCache.open_proxy", return_value=None),
            patch.object(playback, "_ffmpeg_http_options", return_value=set()),
            patch.object(playback.subprocess, "Popen", side_effect=OSError("offline")) as start,
            self.assertRaisesRegex(playback.PlaybackError, "offline"),
        ):
            self.active.start()
        args = start.call_args.args[0]
        self.assertEqual(args[args.index("-i") + 1], AUDIO)
        self.active._stop.set()
        self.active.process = Mock()
        self.active._read_loop()
        self.active.process.stdout.read.assert_not_called()
        self.assertTrue(self.active.eof)

    def test_fade_with_no_samples_cannot_credit_outgoing_frames(self):
        self.active._buffer.clear()
        fade = playback._OutgoingFade(self.active, len(self.output))
        self.output.fill(.25)
        retire, credit = Mock(), Mock()
        self.assertIsNone(fade.render(self.output, retire, credit))
        retire.assert_called_once_with(self.active)
        credit.assert_not_called()
        self.assertTrue(np.isfinite(self.output).all())

    def test_late_mix_retirement_does_not_publish_stale_media(self):
        retired = Mock()
        self.player._recipe_mix = SimpleNamespace(promoted=retired, outgoing=self.decoder())
        with (
            patch.object(self.player._recipe_mix_worker_stop, "wait", side_effect=[False, True]),
            patch.object(self.player, "_publish_metadata") as publish,
        ):
            self.player._watch_recipe_mix()
        retired.stop.assert_called_once()
        publish.assert_not_called()

    def test_stem_sync_waits_for_alignment_without_retiring_playback(self):
        pending = Mock(position=0.0, buffered_seconds=0.0)
        clock = SimpleNamespace(monotonic=Mock(return_value=1), sleep=lambda _seconds: setattr(pending, "buffered_seconds", 1))
        with patch.object(playback, "DecoderSession", return_value=pending), patch.object(playback, "time", clock):
            self.player.configure_stem_monitor(self.media.stable_id, [Path(__file__)])
        self.assertIs(self.player._active, self.active)
        self.assertIs(self.player._stem_session, pending)
        self.assertEqual(clock.monotonic.call_count, 2)

    def test_source_retired_during_manual_preroll_still_allows_new_selection(self):
        player = self.player
        player.set_crossfade_seconds(1)
        candidate = self.decoder()
        player.resolvers.resolve.return_value = self.source

        def finish(**_kwargs):
            player._active = None
            return True

        with (
            patch.object(playback, "DecoderSession", return_value=candidate),
            patch.object(candidate, "start"),
            patch.object(candidate, "wait_for_buffer", side_effect=finish),
            patch.object(player, "_stop_stem_sessions_async"),
        ):
            player.play(self.media, probe=False)
        self.assertIs(player._active, candidate)
        self.assertIsNone(player._fade)
        self.assertEqual(player._state, PlaybackState.PLAYING)

    def test_overtaken_selection_and_failed_refresh_cannot_steal_playback(self):
        player = self.player
        with patch.object(player, "_begin_media_request", return_value=-1), self.assertRaisesRegex(
            playback.PlaybackError, "replaced"
        ):
            player.play(self.media)
        self.source.expires_at = 1
        fresh = ResolvedMedia(self.media, AUDIO, AUDIO, self.media.capabilities)

        def refresh(*_args, **_kwargs):
            player.reserve_media_request()
            return fresh

        player.resolvers.resolve.side_effect = refresh
        for replaced_on_stop in (True, False):
            replacement = Mock(eof=False, error=None)
            replacement.wait_for_buffer.return_value = False
            if replaced_on_stop:
                replacement.stop.side_effect = player.reserve_media_request
            with (
                patch.object(player, "_new_session", return_value=replacement) as factory,
                self.assertRaisesRegex(playback.PlaybackError, "replaced"),
            ):
                player.seek(3)
            factory.assert_called_once()
            self.assertIs(player._active, self.active)
            self.assertIn(call(), replacement.stop.call_args_list)
        player.resolvers.resolve.assert_called_once()

    def test_region_end_silences_output_if_queued_decoder_was_replaced(self):
        self.player._active_region = PlayRegion(self.media.stable_id, 0, 1)
        self.active.start_at = 1
        self.player._next = self.decoder()
        with patch.object(self.player, "_finish_active"):
            self.render()
        self.assertFalse(self.output.any())

    def test_pause_or_replacement_during_overlap_preserves_new_state(self):
        player = self.player
        player.set_crossfade_seconds(1)
        self.active.start_at = 7.5

        def pause(count):
            player._state = PlaybackState.PAUSED
            return self.active.read(count)

        def replace(count):
            player._next = None
            return self.active.read(count)

        for read in (pause, replace):
            player._state = PlaybackState.PLAYING
            player._next = self.decoder()
            with patch.object(player._next, "read", side_effect=read):
                self.render()
            self.assertNotEqual(player._state, PlaybackState.CROSSFADING)
        player._state = PlaybackState.CROSSFADING

        def silence(count):
            player._state = PlaybackState.PAUSED
            return bytes(count * playback.BYTES_PER_FRAME)

        with patch.object(self.active, "read", side_effect=silence):
            self.render()
        self.assertEqual(player._state, PlaybackState.PAUSED)

    def test_failure_discovered_after_a_new_selection_cannot_interrupt_the_new_track(self):
        replacement = self.decoder()
        player = self.player
        original = playback.MediaFailure

        def fail_late(*args, **kwargs):
            player._active = replacement
            return original(*args, **kwargs)

        failed = SimpleNamespace(media=self.media, eof=False, failed=True, error="decoder failed")
        player._active = failed
        with patch.object(playback, "MediaFailure", side_effect=fail_late):
            player._finish_active(failed)
        self.assertIs(player._active, replacement)
        self.assertEqual(player._state, PlaybackState.PLAYING)

    def test_overridden_fade_and_incomplete_transition_never_publish_an_invented_overlap(self):
        player = self.player
        old, current = playback._OutgoingFade(self.decoder(), 100), playback._OutgoingFade(self.decoder(), 110)
        player._fade = old

        def replace(*_args):
            player._fade = current
            return None

        with patch.object(old, "render", side_effect=replace):
            self.render()
        self.assertIs(player._fade, current)
        player._fade = None
        player.set_crossfade_seconds(1)
        self.active.start_at = 7.5
        player._next = self.decoder()
        player._recipe_capture_sink = Mock()
        incomplete = CommittedProgramEvent("transition", "first", "session", 1, -3, True)
        with patch.object(player, "_safe_program_snapshot_locked", return_value=incomplete):
            self.render()
        self.assertEqual(player._recipe_capture_sink.call_args.args[0].action, "unsupported")
