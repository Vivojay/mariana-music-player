"""Offline tests for the lyrics resolver and the playback-bound picker."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import requests
from mariana.database import MarianaDatabase
from mariana.identity import IdentificationService, LRCLIBClient
from mariana.lyric_lookup import clean_text
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.models import IdentityStatus, MediaRef, MediaSource, PlaybackSnapshot, PlaybackState, TrackIdentity


def record(title="Aiyo Ji", artist="Artist A", length=235, synced=False):
    return {"trackName": title, "artistName": artist, "albumName": "Fixture", "duration": length,
            "plainLyrics": "Test verse", "syncedLyrics": "[00:01.00]Test verse" if synced else None}


class LookupTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = MarianaDatabase(Path(temp.name) / "cache.db")
        self.addCleanup(self.db.close)
        self.path = Path(temp.name) / "private.mp3"
        self.path.touch()
        self.tags = {}
        tagger = patch("mariana.identity.MutagenFile", return_value=SimpleNamespace(tags=self.tags))
        tagger.start()
        self.addCleanup(tagger.stop)
        self.client = LRCLIBClient(session=Mock())
        self.get = Mock(return_value=[])
        self.client._get = self.get
        self.resolver = IdentificationService(self.db, lrclib=self.client)
        self.svc = LyricsPresentationService(self.resolver)
        self.addCleanup(self.svc.close)
        self.media = MediaRef(MediaSource.LOCAL, str(self.path), title="Aiyo Ji")
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media, position=35, duration=235,
                                         session_id="fixture")

    def ask(self, **kwargs):
        self.svc.update_playback(self.snapshot)
        self.svc.request(media_id=self.media.stable_id, **kwargs)
        self.assertTrue(self.svc.wait_for_idle(2))
        state = self.svc.projection()
        self.assertNotEqual(state["state"], "error", state)
        return state

    def test_downloader_tag_falls_through_and_caches_real_match(self):
        self.tags["USLT::eng"] = "Downloaded From iSongsPK.in"
        self.get.return_value = [record(synced=True)]
        state = self.ask()
        self.get.assert_called_once_with("search", {"track_name": "Aiyo Ji"})
        self.assertEqual(state["state"], "timed", state)
        self.assertEqual(state["active"]["text"], "Test verse")
        self.assertEqual(state["provider"], "LRCLIB")
        self.assertNotIn("iSongsPK", str(state))
        self.svc.hide()
        self.svc.update_playback(replace(self.snapshot, session_id="new"))
        self.svc.request(media_id=self.media.stable_id)
        self.svc.wait_for_idle(2)
        self.assertEqual(self.svc.projection()["state"], "timed")
        self.assertEqual(self.get.call_count, 1)

    def test_local_content_stays_local(self):
        self.path.with_suffix(".lrc").write_text("[00:00]Downloaded from iSongsPK.in", encoding="utf8")
        self.tags["UNSYNCEDLYRICS"] = ["Downloaded From iSongsPK.in", "आओ\nVisit www.example.com\n♪"]
        result = self.ask()
        self.assertEqual(result["plain"], "आओ\n♪")
        self.assertEqual(result["provider"], "embedded")
        self.assertEqual(clean_text("Love"), "Love")
        self.get.assert_not_called()
        self.path.with_suffix(".lrc").write_text("[00:01.00]Local test", encoding="utf8")
        self.assertEqual(self.ask(refresh=True)["state"], "timed")
        self.get.assert_not_called()

    def test_missing_artist_is_not_a_dead_end(self):
        self.media.title = "AKHIYAAN MILAOON KABHI"
        self.snapshot = replace(self.snapshot, duration=376)
        self.get.return_value = [record(self.media.title, length=327), record(self.media.title, length=377, synced=True)]
        state = self.ask()
        self.assertEqual(state["state"], "timed", state)
        self.get.assert_called_once_with("search", {"track_name": self.media.title})

    def test_ambiguity_and_explicit_pick(self):
        self.get.return_value = [record(), record(artist="Artist B", synced=True)]
        state = self.ask()
        self.assertEqual(len(state["matches"]), 2, state)
        self.assertIsNone(state["attribution"])
        self.assertNotIn("Test verse", str(state))
        result = self.ask(choice=2, ticket=state["ticket"])
        self.assertEqual(result["state"], "plain")
        self.assertEqual(result["plain"], "Test verse")
        self.assertEqual(self.get.call_count, 1)
        with self.assertRaises(ValueError):
            self.ask(choice=1, ticket=state["ticket"])

    def test_manual_search_overrides_embedded_only_on_demand(self):
        self.tags["USLT"] = "Local"
        self.assertEqual(self.ask()["plain"], "Local")
        self.get.return_value = [record()]
        state = self.ask(query=("Aiyo Ji", "Artist A"))
        self.assertEqual(len(state["matches"]), 1)
        self.assertEqual(self.ask(choice=1, ticket=state["ticket"])["plain"], "Test verse")
        self.assertEqual(self.ask(refresh=True)["plain"], "Local")

    def test_stale_selection_after_hide_and_media_switch(self):
        self.get.return_value = [record(length=202)]
        state = self.ask()
        self.assertEqual(len(state["matches"]), 1)
        self.svc.hide()
        with self.assertRaises(ValueError):
            self.ask(choice=1, ticket=state["ticket"])
        old = self.ask()
        self.snapshot = replace(self.snapshot, session_id="another")
        with self.assertRaises(ValueError):
            self.ask(choice=1, ticket=old["ticket"])

    def test_no_result_can_retry_and_no_false_credit(self):
        self.get.side_effect = [requests.Timeout(), [], [record()]]
        for message in ("reach", "No lyrics"):
            state = self.ask()
            self.assertIn(message, state["unavailable_reason"])
            self.assertIsNone(state["attribution"])
        self.assertEqual(self.ask()["state"], "plain")

    def test_no_private_filename_or_url(self):
        self.media.title = None
        self.assertFalse(self.ask()["available"])
        for query in [("https://example.com/song",""), ("", ""), (str(self.path), ""), ("a"*201,"")]:
            with self.assertRaises(ValueError):
                self.ask(query=query)
        self.get.assert_not_called()

    def test_rate_limit_respected(self):
        session = Mock()
        session.get.return_value.status_code = 429
        session.get.return_value.headers = {"Retry-After": "20"}
        client = LRCLIBClient(session=session)
        for _ in range(2):
            result = client.find(TrackIdentity(IdentityStatus.NO_MATCH, title="Example"))
            self.assertEqual(result.status, IdentityStatus.OFFLINE)
            self.assertIn("busy",result.note)
        self.assertEqual(session.get.call_count, 1)

    def test_album_metadata_and_bad_artist_fallback(self):
        self.media.album = "Fixture"
        self.media.artist = "Incorrect"
        self.get.side_effect = [None, [], [record()]]
        result = self.ask()
        self.assertEqual(result["state"], "unavailable")
        self.assertEqual(result["matches"][0]["artist"], "Artist A")
        self.assertEqual(self.get.call_args_list[0].args[0], "get")
        self.assertEqual(self.get.call_args_list[0].args[1]["duration"], 235)
        self.get.assert_called_with("search", {"track_name": "Aiyo Ji"})

    def test_old_promotional_cache_is_ignored(self):
        self.get.return_value = [record()]
        self.assertEqual(self.ask()["state"], "plain")
        with self.db.transaction() as connection:
            connection.execute("UPDATE lyrics_cache SET plain_lyrics = 'Downloaded From iSongsPK.in'")
        self.snapshot = replace(self.snapshot, session_id="next")
        self.get.return_value = [record(synced=True)]
        self.assertEqual(self.ask()["state"], "timed")
        self.assertEqual(self.get.call_count, 2)
