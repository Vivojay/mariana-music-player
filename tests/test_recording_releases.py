"""A provider's single release and a recording's album can both be legitimate."""

from random import Random
from unittest import TestCase
from unittest.mock import Mock

from mariana.media_details import flattened_details
from mariana.models import MediaRef, MediaSource
from mariana.recording_releases import album_details, lookup_album


class RecordingReleaseTests(TestCase):
    def setUp(self):
        self.saved = {}
        self.db = Mock(get_state=self.saved.get, set_state=self.saved.__setitem__)
        self.media = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/abcdefghijk", artist="An artist",
                              title="The song", album="The song", duration=190)
        self.track = {"kind": "song", "artistName": "An artist", "trackName": "The song",
                      "trackTimeMillis": 189990, "trackCount": 12, "collectionId": 42,
                      "collectionName": "The album", "releaseDate": "2021-04-09T00:00:00Z"}
        self.album = {"wrapperType": "collection", "artistName": "An artist", "collectionId": 42,
                      "collectionName": "The album", "releaseDate": "2023-12-08T00:00:00Z"}

    def test_reported_recording_changes_only_when_catalog_evidence_changes(self):
        song = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=ecJQoz1f0Sg", artist="Florrie",
                        title="Walk Away", album="Walk Away", duration=189)
        self.assertIn("No matching album", lookup_album(self.db, song, fetch=Mock(return_value=[])))
        self.assertIsNone(album_details(self.db, song)["album"])
        for name, year in (("Personal", 2023), ("Counterfactual release", 2016)):
            with self.subTest(name=name):
                self.saved.clear()
                track = dict(self.track, artistName=song.artist, trackName=song.title,
                             collectionName=name, trackTimeMillis=189000)
                album = dict(self.album, artistName=song.artist, collectionName=name, releaseDate=f"{year}-12-08")
                fetch = Mock(side_effect=[[track], [album]])
                self.assertEqual(lookup_album(self.db, song, fetch=fetch), f"Album: {name} ({year})")
                rows = dict(flattened_details({"metadata": {"published": "2022-01-21", **album_details(self.db, song)}}))
                self.assertEqual((rows["Album"], rows["Album Year"], rows["Source Release"]), (name, str(year), "Walk Away"))
                self.assertIn("collection 42", rows["Album Credit"])
                self.assertEqual(rows["Published"], "2022-01-21")

    def test_generated_unrelated_recordings_use_only_their_own_catalog_rows(self):
        rng = Random(121)
        for index in range(32):
            artist, title, name = (f"{label} {rng.getrandbits(64):016x}" for label in ("Artist", "Song", "Album"))
            year, seconds = rng.randint(1960, 2025), rng.randint(30, 500)
            song = MediaRef(MediaSource.YOUTUBE, f"https://youtu.be/{index:011d}", artist=artist, title=title,
                            album=title, duration=seconds)
            song_row = dict(self.track, artistName=artist, trackName=title, trackTimeMillis=seconds * 1000,
                            collectionId=index + 1, collectionName=name)
            album_row = dict(self.album, artistName=artist, collectionName=name, collectionId=index + 1,
                             releaseDate=f"{year}-07-01")
            with self.subTest(recording=index):
                fetch = Mock(side_effect=[[self.track, song_row], [album_row]])
                self.assertEqual(lookup_album(self.db, song, fetch=fetch), f"Album: {name} ({year})")
                fetch.assert_any_call("search", term=f"{artist} {title}", media="music", entity="song", limit=100)
                self.assertEqual(album_details(self.db, song)["source_release"], title)
        self.assertEqual(len(self.saved), 32)

    def test_single_only_search_discovers_album_through_artist_tracklist(self):
        single = dict(self.track, artistId=7, trackCount=1, collectionId=11)
        album = dict(self.album, artistId=7, trackCount=12)
        fetch = Mock(side_effect=[[single], [album], [dict(self.track, artistId=7)], [album]])
        self.assertEqual(lookup_album(self.db, self.media, fetch=fetch), "Album: The album (2023)")
        fetch.assert_any_call("lookup", id=7, entity="album", limit=200)
        fetch.assert_any_call("lookup", id=42, entity="song", limit=200)

    def test_tracklist_requires_matching_recording_and_reports_conflicting_albums(self):
        single = dict(self.track, artistId=7, trackCount=1)
        albums = [dict(self.album, artistId=7, trackCount=4, collectionId=i) for i in (8, 9)]
        first, second = (dict(self.track, artistId=7, collectionId=i) for i in (8, 9))
        cases = (([[first], [second]], "More than one"), ([[second], [dict(second, trackTimeMillis=200000)]],
                                                           "No matching album"))
        for lists, message in cases:
            with self.subTest(message=message):
                fetch = Mock(side_effect=[[single], albums, *lists])
                self.assertIn(message, lookup_album(self.db, self.media, fetch=fetch))
                self.assertFalse(self.saved)

    def test_large_artist_catalog_does_not_guess_after_a_partial_scan(self):
        single = dict(self.track, artistId=7, trackCount=1)
        albums = [dict(self.album, artistId=7, trackCount=8, collectionId=i) for i in range(1, 8)]
        fetch = Mock(side_effect=[[single], albums])
        with self.assertRaisesRegex(ValueError, "too large"):
            lookup_album(self.db, self.media, fetch=fetch)
        self.assertFalse(self.saved)

    def test_catalog_match_is_saved_by_recording_id_and_uses_collection_date(self):
        single = {**self.track, "collectionId": 1, "collectionName": "The song - Single", "trackCount": 2}
        fetch = Mock(side_effect=[[single, self.track, self.track], [self.album]])
        self.assertEqual(lookup_album(self.db, self.media, fetch=fetch), "Album: The album (2023)")
        fetch.assert_any_call("lookup", id=42, entity="album")
        cached = MediaRef.from_dict(self.media.to_dict())
        self.assertEqual(album_details(self.db, cached)["album_year"], 2023)
        self.assertEqual(lookup_album(self.db, cached, fetch=Mock(side_effect=AssertionError)), "Album: The album (2023)")
        cached.original_uri = "https://youtu.be/Abcdefghijk"
        self.assertNotIn("album_year", album_details(self.db, cached))

    def test_distinct_cuts_other_artists_and_single_only_results_do_not_supply_an_album(self):
        for change in ({"trackName": "The song (Live)"}, {"artistName": "A cover band"}, {"trackTimeMillis": 200000},
                       {"trackCount": 1}, {"collectionName": "The song - Single"}, {"kind": "music-video"}):
            with self.subTest(change=change):
                fetch = Mock(return_value=[{**self.track, **change}])
                self.assertIn("No matching album", lookup_album(self.db, self.media, fetch=fetch))
                self.assertEqual(fetch.call_count, 1)
        self.assertFalse(self.saved)

    def test_multiple_album_editions_are_ambiguous(self):
        fetch = Mock(return_value=[self.track, {**self.track, "collectionId": 43}])
        self.assertIn("More than one", lookup_album(self.db, self.media, fetch=fetch))
        self.assertFalse(self.saved)

    def test_collection_must_confirm_year_artist_and_id(self):
        for change in ({"releaseDate": "2023-02-31"}, {"releaseDate": None}, {"artistName": "Various Artists"},
                       {"collectionId": 2}, {"wrapperType": "track"}, {"collectionName": "A song - Single"}):
            with self.subTest(change=change):
                fetch = Mock(side_effect=[[self.track], [{**self.album, **change}]])
                self.assertIn("Could not confirm", lookup_album(self.db, self.media, fetch=fetch))
        self.assertFalse(self.saved)

    def test_already_selected_album_and_local_tags_keep_their_context(self):
        self.media.resolver_data["album_id"] = "selected-edition"
        self.assertEqual(album_details(self.db, self.media), {})
        self.assertIn("Selected album", lookup_album(self.db, self.media, fetch=Mock(side_effect=AssertionError)))
        local = MediaRef(MediaSource.LOCAL, "Walk Away.flac", title="Walk Away", artist="Florrie", album="Walk Away")
        self.assertEqual(album_details(self.db, local), {})
        with self.assertRaises(ValueError):
            lookup_album(self.db, local)

    def test_timeout_does_not_cache_a_failure_or_replace_the_source(self):
        with self.assertRaisesRegex(ValueError, "timed out"):
            lookup_album(self.db, self.media, fetch=Mock(side_effect=ValueError("Apple Music timed out.")))
        self.assertFalse(self.saved)
        self.assertEqual(self.media.album, "The song")
