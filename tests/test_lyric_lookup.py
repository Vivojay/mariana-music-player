"""Offline tests for the lyrics resolver and the playback-bound picker."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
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
        self.brainz = Mock()
        self.brainz.lyric_recordings.return_value = []
        self.resolver = IdentificationService(self.db, lrclib=self.client, musicbrainz=self.brainz)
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
        # Two title queries and two bounded alternate spellings on the miss.
        self.get.side_effect = [requests.Timeout(), [], [], [], [], [record()]]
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

    @staticmethod
    def recording(artist="Salim Merchant", *, duration=235000, title="Aiyo Ji"):
        return {
            "title": title, "length": duration, "artist-credit": [
                {"name": artist, "joinphrase": " & "}, {"artist": {"name": "Shraddha Pandit"}}],
            "releases": [{"title": "Satyagraha"}],
        }

    def test_credit_survives_lyrics_miss(self):
        self.tags["USLT"] = "Downloaded From iSongsPK.in"
        self.brainz.lyric_recordings.return_value = [
            self.recording("Remix performer", duration=277000, title="Aiyo Ji (Remix)"),
            self.recording("Other", duration=277000),
            self.recording(),
        ]
        state = self.ask()
        self.assertEqual(state["state"], "unavailable")
        self.assertEqual(state["query"], ["Aiyo Ji", "Salim Merchant, Shraddha Pandit"])
        self.assertEqual(state["lookup"]["source"], "MusicBrainz")
        self.assertEqual(state["lookup"]["album"], "Satyagraha")
        self.assertEqual(state["lookup"]["records"], 0)
        self.assertEqual(state["lookup"]["requests"], 5)
        self.assertIsNone(self.media.artist)
        self.assertIsNone(state["attribution"])
        self.assertIsNone(self.db.fetchone("SELECT * FROM track_identities"))
        self.assertEqual(self.get.call_args_list[0].args, ("get", {
            "track_name": "Aiyo Ji", "artist_name": "Salim Merchant, Shraddha Pandit",
            "duration": 235, "album_name": "Satyagraha",
        }))
        self.assertEqual(self.get.call_args_list[1].args[1]["artist_name"], "Salim Merchant")
        self.assertEqual(self.get.call_args_list[-1].args, ("search", {"q": "Aiyo Ji"}))

    def test_single_performer_record_and_offline_reopen(self):
        self.brainz.lyric_recordings.return_value = [self.recording()]
        self.get.side_effect = [None, dict(record(artist="Salim Merchant", synced=True), albumName="Satyagraha")]
        state = self.ask()
        self.assertEqual(state["state"], "timed", state)
        self.assertEqual(state["query"][1], "Salim Merchant, Shraddha Pandit")
        self.snapshot = replace(self.snapshot, session_id="offline")
        state = self.ask()
        self.assertEqual(state["state"], "timed")
        self.assertEqual(state["query"][1], "Salim Merchant, Shraddha Pandit")
        self.brainz.lyric_recordings.assert_called_once()
        self.assertEqual(self.get.call_count, 2)

    def test_no_guess_when_distinct_artists_have_matching_times(self):
        self.brainz.lyric_recordings.return_value = [self.recording(), self.recording("Other")]
        state = self.ask()
        self.assertEqual(state["query"][1], "")
        self.assertIn("Several artists", state["lookup"]["musicbrainz"])
        self.assertEqual(self.get.call_args_list[0].args, ("search", {"track_name": "Aiyo Ji"}))

    def test_manual_artist_lookup_without_album(self):
        state = self.ask(query=("Aiyo Ji", "salim merchant"))
        self.assertEqual(self.get.call_args_list[0].args,
                         ("get", {"track_name":"Aiyo Ji", "artist_name":"salim merchant", "duration":235}))
        self.assertEqual(state["query"][1], "salim merchant")
        self.assertIn("No recordings", state["lookup"]["musicbrainz"])

    def test_manual_name_finds_full_credit_and_offers_selection(self):
        self.brainz.lyric_recordings.return_value = [self.recording()]
        self.get.side_effect = [dict(record(artist="Salim Merchant"), albumName="Satyagraha"), []]
        state = self.ask(query=("Aiyo Ji", "salim merchant"))
        self.assertEqual(state["query"][1], "Salim Merchant, Shraddha Pandit")
        self.assertEqual(len(state["matches"]), 1)
        selected = self.ask(choice=1, ticket=state["ticket"])
        self.assertEqual(selected["state"], "plain")
        self.assertEqual(selected["lookup"]["source"], "Selected recording")

    def test_lyrics_still_work_when_musicbrainz_is_offline(self):
        self.brainz.lyric_recordings.side_effect = requests.Timeout()
        self.get.side_effect = [[], [record()]]
        state = self.ask()
        self.assertEqual(state["state"], "plain")
        self.assertIn("unavailable", state["lookup"]["musicbrainz"])
        self.assertEqual(state["query"][1], "Artist A")

    def test_distinguish_instrumental_from_zero_records(self):
        self.get.return_value = [dict(record(), instrumental=True, id=1234)]
        state = self.ask()
        self.assertEqual(state["lookup"]["records"], 1)
        self.assertIn("none contained usable", state["unavailable_reason"])
        self.assertIsNone(state["provider"])

    def test_no_external_requests_for_real_tags(self):
        self.tags["USLT"] = "Test recording"
        self.assertEqual(self.ask()["provider"], "embedded")
        self.brainz.lyric_recordings.assert_not_called()
        self.get.assert_not_called()

    def test_musicbrainz_request_and_bounded_reuse(self):
        from mariana.identity import MusicBrainzClient
        session = Mock()
        session.get.return_value.json.return_value = {"recordings": [self.recording()]}
        client = MusicBrainzClient(session=session, minimum_interval=0)
        client.lyric_recordings("Aiyo Ji")
        client.lyric_recordings("aiyo ji")
        session.get.assert_called_once()
        self.assertEqual(session.get.call_args.args[0], "https://musicbrainz.org/ws/2/recording/")
        self.assertEqual(session.get.call_args.kwargs["params"], {"query": 'recording:"Aiyo Ji"', "limit":50, "fmt":"json"})
        client.lyric_recordings("Aiyo Ji", refresh=True)
        self.assertEqual(session.get.call_count, 2)
        client.lyric_recordings("C:\\Users\\invalid.mp3")
        self.assertEqual(session.get.call_count, 2)

    def test_unrelated_artist_is_not_overwritten(self):
        self.brainz.lyric_recordings.return_value = [self.recording()]
        result = self.ask(query=("Aiyo Ji", "User correction"))
        self.assertEqual(result["query"][1], "User correction")
        self.assertNotEqual(result["lookup"]["source"], "MusicBrainz")

    def test_no_misattribution_when_track_changes(self):
        import threading
        entered, release = threading.Event(), threading.Event()

        def delayed(*args, **kwargs):
            entered.set()
            release.wait(2)
            return [self.recording()]

        self.brainz.lyric_recordings.side_effect = delayed
        self.svc.update_playback(self.snapshot)
        self.svc.request(media_id=self.media.stable_id)
        try:
            self.assertTrue(entered.wait(1))
            next_track = MediaRef(MediaSource.LOCAL, "other.mp3", title="Another song", duration=235)
            self.svc.update_playback(replace(self.snapshot, session_id="second", media=next_track))
        finally:
            release.set()
        self.assertTrue(self.svc.wait_for_idle(2))
        state = self.svc.projection()
        self.assertTrue(state["visible"])
        self.assertEqual(state["media_id"], next_track.stable_id)
        self.assertEqual(state["query"][0], "Another song")
        self.assertEqual(self.brainz.lyric_recordings.call_count, 2)
        self.assertNotIn("Merchant", str(state))

class VersionSelectionTests(unittest.TestCase):
    setUp = LookupTest.setUp
    ask = LookupTest.ask

    def restart_presentation(self):
        self.svc.close()
        self.svc = LyricsPresentationService(self.resolver)
        self.addCleanup(self.svc.close)

    def test_guest_credits_closest_length_and_reversible_cached_choice(self):
        self.media.title = "Majid Jordan with Drake - Stars Align (Official Visualizer)"
        self.media.artist = "MAJID JORDAN"
        self.snapshot = replace(self.snapshot, duration=260)
        def candidate(album, duration, title="Stars Align (with Drake)"):
            return dict(record(title, "Majid Jordan", duration), albumName=album, plainLyrics=album,
                        syncedLyrics="[00:02.00]" + album)
        self.get.side_effect = [None, [candidate("Live", 260, "Stars Align (Live)"),
                                       candidate("First", 262), candidate("Second", 261), candidate("Third", 261)]]
        auto = self.ask()
        self.assertEqual(auto["active"]["text"], "Second", auto)
        self.assertEqual(len(auto["matches"]), 4)
        self.assertTrue(auto["matches"][0]["recommended"] and auto["matches"][0]["current"])
        calls = self.get.call_count
        saved = self.ask(choice=2, ticket=auto["ticket"])
        self.assertEqual(saved["active"]["text"], "Third")
        self.assertTrue(saved["matches"][1]["current"] and saved["matches"][0]["recommended"])
        self.restart_presentation()
        cached = self.ask()
        self.assertEqual(cached["matches"], saved["matches"])
        self.assertEqual(cached["active"]["text"], "Third")
        self.assertEqual(self.get.call_count, calls)
        self.assertEqual(self.ask(choice=1,ticket=cached["ticket"])["active"]["text"], "Second")

    def test_exact_duration_over_album_or_timing(self):
        self.media.artist = "Artist A"
        self.media.album = "Fixture"
        self.get.side_effect = [None, [record(length=236, synced=True), dict(record(), albumName="Correct")]]
        result = self.ask()
        self.assertEqual(result["state"], "plain")
        self.assertTrue(result["matches"][0]["current"])
        self.assertEqual(result["matches"][0]["duration"],235)

    def test_manual_preview_keeps_embedded_until_explicit_pick(self):
        self.tags["USLT"] = "Local version"
        self.get.side_effect = [record(length=238), [record(length=235, synced=True)]]
        result = self.ask(query=("Aiyo Ji", "Artist A"))
        self.assertEqual(result["state"], "timed", result)
        self.assertEqual(len(result["matches"]), 2)
        self.assertEqual(result["matches"][0]["duration"], 235)
        self.assertTrue(result["matches"][0]["current"])
        self.restart_presentation()
        self.assertEqual(self.ask()["plain"], "Local version")
