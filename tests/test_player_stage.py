from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
import io
import math
import shutil
import struct
import time
import wave

from mariana.database import MarianaDatabase
from mariana.lyric_aliases import aliases
from mariana.lyric_languages import Languages, providers, romanize
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.online_prefetch import OnlinePrefetch
from mariana.playback import PlaybackController
from mariana.player_stage import decode, stage_info


class StageTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.media = MediaRef(MediaSource.LOCAL, str(self.path / "music.wav"), duration=2)
        self.snap = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media, duration=2, position=.6)
        self.db = MarianaDatabase(self.path / "profile.sqlite3")
        self.addCleanup(self.db.close)

    @skipUnless(shutil.which("ffmpeg"), "Requires FFmpeg")
    def test_measured_peaks_silence_then_tone(self):
        with wave.open(self.media.original_uri, "wb") as audio:
            audio.setparams((1, 2, 8000, 0, "NONE", "uncompressed"))
            audio.writeframes(b"\0" * 16000 + b"".join(
                struct.pack("<h", int(22000 * math.sin(i * math.pi / 8))) for i in range(8000)))
        data = decode(self.media.original_uri, 2)
        self.assertEqual(len(data), 8000)
        self.assertEqual(max(data[:3999]), 0)
        self.assertGreater(max(data[4096:]), 245)
        result = self.wait_wave(Mock())
        self.assertEqual(result["stage"]["peaks"], data)
        self.assertNotIn(self.media.original_uri, str(result))

    def wait_wave(self, cache):
        for _ in range(200):
            result = stage_info(self.snap, cache, "off", "wave")
            if result["stage"]["wave"] != "pending":
                return result
            time.sleep(.02)
        self.fail("decoder timeout")

    def test_offset_per_song_across_sessions_and_restart(self):
        other = MediaRef(MediaSource.LOCAL, str(self.path / "two.mp3"))
        def opened():
            service = LyricsPresentationService(Mock(), database=self.db)
            self.addCleanup(service.close)
            return service
        first = opened()
        first.update_playback(self.snap)
        first.set_offset(self.media.stable_id, -750)
        self.assertEqual(first.update_playback(replace(self.snap, media=other))["offset_ms"], 0)
        first.set_offset(other.stable_id, 400)
        self.assertEqual(first.update_playback(self.snap, session_id=2)["offset_ms"], -750)
        second = opened()
        self.assertEqual(second.update_playback(self.snap)["offset_ms"], -750)
        self.assertEqual(second.update_playback(replace(self.snap, media=other))["offset_ms"], 400)
        second.set_offset(other.stable_id, 0)
        self.assertEqual(opened().update_playback(replace(self.snap, media=other))["offset_ms"], 0)

    def test_no_cross_chapter_drift(self):
        player = LyricsPresentationService(Mock(),database=self.db)
        self.addCleanup(player.close)
        with patch("mariana.chapter_lyrics.chapter_track", side_effect=[
                SimpleNamespace(start=t) for t in (0, 1, 0)]):
            player.update_playback(self.snap)
            player.set_offset(self.media.stable_id, 200)
            self.assertEqual(player.update_playback(self.snap)["offset_ms"], 0)
            self.assertEqual(player.update_playback(self.snap)["offset_ms"], 200)

    def test_online_wave_offer_and_repeated_cached_playback(self):
        media = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/12345678901")
        snap = replace(self.snap, media=media)
        resolver = Mock()
        resolver.resolve.return_value = SimpleNamespace(playback_uri="https://example.invalid/test", headers={})
        cache = OnlinePrefetch(self.path, resolvers_provider=lambda:resolver)
        self.addCleanup(cache.close)
        self.assertEqual(stage_info(snap, cache, "off", "wave")["stage"]["wave"], "offer")
        resolver.resolve.assert_not_called()
        with patch("mariana.online_prefetch.urlopen", return_value=io.BytesIO(b"audio fixture")) as fetch:
            stage_info(snap, cache, "once", "prepare")
            for _ in range(200):
                if not cache.pending_for(media.stable_id):
                    break
                time.sleep(.01)
            self.assertIsNotNone(cache.complete_path_for(media))
            controller = SimpleNamespace(offline_provider=cache.complete_path_for,resolvers=resolver)
            for _ in range(10):
                self.assertEqual(cache.warm([media]),0)
                result = PlaybackController._resolve_with_offline(controller,media)
                self.assertEqual(Path(result.playback_uri).read_bytes(), b"audio fixture")
                self.assertTrue(result.capabilities.downloadable)
            fetch.assert_called_once()
            resolver.resolve.assert_called_once()

    def test_live_never_loads(self):
        media = MediaRef(MediaSource.URL,"https://example.invalid/live")
        media.capabilities.live = True
        cache = Mock()
        cache.complete_path_for.return_value=None
        result = stage_info(replace(self.snap,media=media),cache,"off","prepare")
        cache.warm.assert_not_called()
        self.assertFalse(result["stage"]["download"])
        self.assertEqual(result["stage"]["wave"], "unavailable")

    def test_bilingual_search(self):
        self.assertEqual(aliases("Nancy Ajram - Men El Yawm (Official Audio) / نانسي عجرم - من اليوم"),
                         ("Men El Yawm","من اليوم"))
        self.assertTrue(romanize("من اليوم\nदिल").isascii())

    @patch.dict("os.environ",MARIANA_TRANSLATORS="http://example.com;http://127.0.0.1:5000/translate;https://two.invalid/translate")
    def test_cached_translation_falls_back_and_honors_close(self):
        self.assertEqual(len(providers()),2)
        service = Mock()
        service.language_source.return_value="A short test"
        languages = Languages()
        self.addCleanup(languages.pool.shutdown)
        args=service,self.db,self.media.stable_id,4,"fr"
        with patch("mariana.lyric_languages.translate", side_effect=[None,"Un petit test"]) as lookup:
            languages.request(*args,True)
            self.assertEqual(next(iter(languages.jobs.values())).result(2),"Un petit test")
            self.assertEqual(languages.request(*args,True)["languageText"],"Un petit test")
            self.assertEqual(lookup.call_count,2)
            service.language_source.side_effect=ValueError("hidden")
            with self.assertRaises(ValueError):
                languages.request(*args,True)

    def test_inflight_repeat_joins_a_single_download(self):
        import threading
        media = MediaRef(MediaSource.URL, "https://example.invalid/recording")
        resolver = Mock()
        resolver.resolve.return_value = SimpleNamespace(playback_uri=media.original_uri, headers={})
        started, release = threading.Event(), threading.Event()
        def delayed(*args, **kwargs):
            started.set()
            release.wait(2)
            return io.BytesIO(b"complete data")
        service = OnlinePrefetch(self.path, resolvers_provider=lambda:resolver)
        self.addCleanup(service.close)
        with patch("mariana.online_prefetch.urlopen", side_effect=delayed) as fetch:
            service.retain(media)
            self.assertTrue(started.wait(2))
            for _ in range(3):
                service.retain(media)
            self.assertIsNone(service.complete_path_for(media))
            self.assertFalse(service.wait_for_completion(media.stable_id,.01))
            release.set()
            self.assertTrue(service.wait_for_completion(media.stable_id,2))
            self.assertIsNotNone(service.complete_path_for(media))
            fetch.assert_called_once()

    def test_partial_and_manifest_are_not_replay_files(self):
        resolver = Mock()
        resolver.resolve.return_value = SimpleNamespace(playback_uri="https://example.invalid/part", headers={})
        cache = OnlinePrefetch(self.path, resolvers_provider=lambda:resolver)
        self.addCleanup(cache.close)
        for i,raw in enumerate((b"#EXTM3U\n",b"half")):
            media = MediaRef(MediaSource.URL, "https://example.invalid/track"+str(i))
            response=io.BytesIO(raw)
            if i:
                response.headers={"Content-Length":"14"}
            with patch("mariana.online_prefetch.urlopen",return_value=response):
                cache.retain(media)
                self.assertTrue(cache.wait_for_completion(media.stable_id,2))
                self.assertIsNone(cache.complete_path_for(media))
                self.assertEqual(cache.warm([media]),0)

    def test_bilingual_queries_reach_both_scripts(self):
        from mariana.identity import LRCLIBClient
        from mariana.models import TrackIdentity, IdentityStatus
        client = LRCLIBClient()
        client._get = Mock(return_value=[])
        client.find(TrackIdentity(IdentityStatus.NO_MATCH, artist="Nancy Ajram",
            title="Men El Yawm (Official Audio) / نانسي عجرم - من اليوم",duration=222))
        titles = [request.args[1].get("track_name") for request in client._get.call_args_list]
        self.assertIn("Men El Yawm",titles)
        self.assertIn("من اليوم",titles)
        self.assertLessEqual(len(titles),5)
