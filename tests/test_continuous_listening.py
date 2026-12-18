"""Regression tests for open lyrics and cross-session provider caching. No network needed."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

import requests

from mariana.database import MarianaDatabase
from mariana.identity import AcoustIDClient, IdentificationService, LRCLIBClient, MusicBrainzClient
from mariana.listening_cache import MISS, lookup_scope
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.models import IdentityStatus, LyricsResult, MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


def track(name):
    media = MediaRef(MediaSource.LOCAL, name + ".mp3", title=name, duration=235)
    return PlaybackSnapshot(PlaybackState.PLAYING, media=media, duration=235, position=4, session_id=name)


class ContinuousLyricsTests(unittest.TestCase):
    def setUp(self):
        self.provider = Mock()
        self.player = LyricsPresentationService(self.provider)
        self.addCleanup(self.player.close)

    def start(self):
        initial = track("First")
        self.player.update_playback(initial)
        self.provider.lyrics.assert_not_called()
        self.player.request(media_id=initial.media.stable_id)

    def test_open_across_plain_idle_and_missing(self):
        self.provider.lyrics.side_effect = [
            LyricsResult(IdentityStatus.IDENTIFIED, plain="One", provider="LRCLIB"),
            LyricsResult(IdentityStatus.NO_MATCH),
            LyricsResult(IdentityStatus.IDENTIFIED, plain="Three", provider="LRCLIB"),
        ]
        self.start()
        self.assertTrue(self.player.wait_for_idle(2))
        self.assertEqual(self.player.projection()["plain"], "One")
        self.player.update_playback(replace(track("First"), position=18, state=PlaybackState.PAUSED))
        self.assertEqual(self.provider.lyrics.call_count, 1)
        state = self.player.update_playback(PlaybackSnapshot(PlaybackState.IDLE))
        self.assertTrue(state["visible"])
        self.assertFalse(state.get("plain"))
        self.player.update_playback(track("Second"))
        self.assertTrue(self.player.wait_for_idle(2))
        self.assertEqual(self.player.projection()["state"], "unavailable")
        self.player.update_playback(track("Third"))
        self.assertTrue(self.player.wait_for_idle(2))
        self.assertEqual(self.player.projection()["plain"], "Three")
        self.player.hide()
        self.player.update_playback(track("Fourth"))
        self.assertTrue(self.player.wait_for_idle(2))
        self.assertEqual(self.provider.lyrics.call_count, 3)
        self.assertFalse(self.player.projection()["visible"])

    def test_closing_blocks_queued_and_followup_requests(self):
        started, release = Event(), Event()
        client = LRCLIBClient(session=Mock())
        client._get_one = Mock()
        def slow(*args, **kwargs):
            started.set()
            release.wait(2)
            client._get("search", {"q":"follow up"})
            return LyricsResult(IdentityStatus.IDENTIFIED, plain="Old response")
        self.provider.lyrics.side_effect = slow
        self.start()
        self.assertTrue(started.wait(2))
        self.player.update_playback(track("Second"))
        self.player.hide()
        release.set()
        self.assertTrue(self.player.wait_for_idle(2))
        self.assertEqual(self.provider.lyrics.call_count, 1)
        client._get_one.assert_not_called()
        self.assertFalse(self.player.projection()["visible"])
        self.assertNotIn("Old response", str(self.player.projection()))


class ListeningCacheTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "music.sqlite"
        self.lrc = Mock(return_value=[{"trackName":"Fixture","plainLyrics":"Example"}])
        self.brainz, self.acoustic = Mock(), Mock()
        self.brainz.get.return_value.json.return_value = {"recordings":[]}
        self.acoustic.get.return_value.json.return_value = {"status":"ok", "results":[]}

    def service(self):
        db = MarianaDatabase(self.path)
        lrc = LRCLIBClient(session=Mock())
        lrc._get_one = self.lrc
        return IdentificationService(db, lrclib=lrc, musicbrainz=MusicBrainzClient(
            session=self.brainz, minimum_interval=0), acoustid=AcoustIDClient(
                api_key="private-key-sample", session=self.acoustic))

    def test_restart_negative_results_and_explicit_refresh(self):
        for _ in range(2):
            s = self.service()
            try:
                self.assertEqual(s.lrclib._get("search", {"q":"Fixture"})[0]["trackName"], "Fixture")
                self.assertEqual(s.musicbrainz.lyric_recordings("Fixture"), [])
                self.assertEqual(s.acoustid.identify(125, "private-fp-sample").status, IdentityStatus.NO_MATCH)
            finally:
                s.database.close()
        self.assertEqual((self.lrc.call_count,self.brainz.get.call_count,self.acoustic.get.call_count),(1,1,1))
        self.assertNotIn(b"private-key-sample", self.path.read_bytes())
        self.assertNotIn(b"private-fp-sample", self.path.read_bytes())
        s = self.service()
        self.addCleanup(s.database.close)
        with lookup_scope(lambda: True, refresh=True):
            s.lrclib._get("search", {"q":"Fixture"})
            s.musicbrainz.lyric_recordings("Fixture")
        self.assertEqual((self.lrc.call_count, self.brainz.get.call_count), (2, 2))

    def test_transient_failure_and_expiry(self):
        s = self.service()
        self.addCleanup(s.database.close)
        s.listening_cache.put("test", ["key"], [], -1)
        self.assertIs(s.listening_cache.get("test", ["key"]), MISS)
        self.lrc.side_effect = [requests.Timeout(), [], RuntimeError("uncached miss")]
        with self.assertRaises(requests.Timeout):
            s.lrclib._get("search", {"q":"Example"})
        for _ in range(2):
            self.assertEqual(s.lrclib._get("search", {"q":"Example"}), [])
        self.assertEqual(self.lrc.call_count, 2)
