"""Offline publisher preview, cover metadata and file lifecycle regression tests."""

import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mariana import cover_lookup, homepage_directory_art
from mariana.artwork import ArtworkCancelled, ArtworkError, FetchedArtwork
from mariana.cover_lookup import CoverLookup, editions, tags_for
from mariana.homepage_directory_art import DirectoryArtwork, publisher_images
from mariana.listening_cache import MISS
from mariana.models import IdentityStatus, MediaRef, MediaSource, TrackIdentity

PAGE = "https://example.org/shows/"
MARKUP = b'<link rel="icon" href="logo.png"><meta name="twitter:image" content="cover.jpg">'
ALBUM = "4df8ebcd-a78b-421f-b070-23152b764c1d"
RECORDING = "182b1cf9-d06d-47cc-93b6-88c4ae9c391d"
RELEASE = {"title": "Album", "id": ALBUM}


class PublisherArtworkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cache = Mock(cache_dir=self.root)
        self.cancel = threading.Event()
        self.notify = Mock()
        self.pages = Mock()
        self.pages.fetch.return_value = FetchedArtwork(MARKUP, "text/html", PAGE)
        self.clock = 172800
        self.index = self.root / "directory-v1.json"

    def gallery(self, *cards):
        return DirectoryArtwork(dict.fromkeys(cards, PAGE), self.cache, pages=self.pages, now=lambda: self.clock)

    def test_image_selection_prioritizes_touch_icon_and_caps_distinct_previews(self):
        html = """
        <head><meta charset="utf-8"><meta property="og:image">
        <meta property="og:image" content="https://user@example.org/a">
        <meta property="og:image" content="https://example.org:99/a">
        <meta property="og:image" content="https://example.org:bad/a">
        <meta property="og:image" content="http://example.org/a">
        <meta property="og:image" content="/preview.ico">
        <meta property="og:image" content="bad.SVG">
        <meta property="og:image" content="first.jpg">
        <meta property="og:image:secure_url" content="./first.jpg">
        <meta name="twitter:image:src" content="second.png">
        <meta name="twitter:image" content="third.png">
        <meta name="twitter:image" content="fourth.png">
        <link rel="stylesheet"><link rel="shortcut icon" href="one.ico">
        <link rel="APPLE-TOUCH-ICON-precomposed" href="apple.png"></head>"""
        previews, icons = publisher_images(PAGE, html)
        self.assertEqual(previews, [PAGE + name for name in ("first.jpg", "second.png", "third.png")])
        self.assertEqual(icons, [PAGE + "apple.png", PAGE + "one.ico", "https://example.org/favicon.ico"])
        self.assertEqual(publisher_images(PAGE, "")[0], [])

    def test_shared_publisher_and_logo_only_brand_persist_and_reuse_cached_images(self):
        def resolve(key, url, cancel, *, publisher_icon):
            self.assertEqual(key, "2:" + url)
            self.assertIs(cancel, self.cancel)
            self.assertEqual(publisher_icon, url.endswith("logo.png"))
            return SimpleNamespace(cache_key=url.split("/")[-1], mime_type="image/png")

        self.cache.resolve.side_effect = resolve
        gallery = self.gallery("brand:radio", "show-a", "show-b")
        with patch.object(homepage_directory_art.time, "monotonic", return_value=50):
            gallery.refresh(self.cancel, self.notify)
        self.pages.fetch.assert_called_once_with(PAGE, cancel=self.cancel, max_bytes=384 * 1024)
        self.assertEqual(self.notify.call_count, 2)
        self.assertEqual(set(gallery.snapshot()), {"brand:radio:logo", "show-a:logo", "show-b:logo", "show-a", "show-b"})
        self.assertEqual(gallery.snapshot()["show-a"], ("cover.jpg", "image/png", self.clock))
        self.assertFalse(list(self.root.glob("*.tmp")))
        reloaded = self.gallery("brand:radio", "show-a", "show-b")
        self.assertEqual(reloaded.snapshot(), gallery.snapshot())
        reloaded.refresh(self.cancel, self.notify)
        self.pages.fetch.assert_called_once()
        self.cache.read.return_value = b"validated"
        self.assertEqual(reloaded.read("cover.jpg"), (b"validated", "image/png"))
        self.assertIsNone(reloaded.read("missing"))
        self.cache.read.assert_called_once_with("cover.jpg", "image/png")
        reloaded.close()
        self.pages.close.assert_called_once()
        self.cache.close.assert_called_once()

    def test_index_rejects_stale_ids_invalid_stamps_and_missing_files(self):
        rows = {
            "old": ["a", "image/png", 42],
            "invalid": ["b", "image/png", True],
            "future": ["c", "image/png", self.clock + 500],
            "missing": ["d", "image/png", 42],
            "good": ["e", "image/png", 42],
        }
        self.cache.has_image.side_effect = lambda key, mime: key == "e"
        self.index.write_text(json.dumps(rows), encoding="utf-8")
        gallery = self.gallery("invalid", "future", "missing", "good")
        self.assertEqual(gallery.snapshot(), {"good": ("e", "image/png", 42)})
        for raw in (b"[]", b"{", b" " * 65537 + json.dumps(rows).encode()):
            self.index.write_bytes(raw)
            self.assertEqual(self.gallery("good").snapshot(), {})

    def test_failed_refresh_retains_prior_art_and_backs_off_before_icon_fallback(self):
        self.index.write_text(json.dumps({"show": ["old", "image/png", 1]}), encoding="utf-8")
        gallery = self.gallery("show")
        self.pages.fetch.side_effect = [OSError(), FetchedArtwork(b"", "image/png"), FetchedArtwork(MARKUP, "text/html")]
        gallery.refresh(self.cancel, self.notify)
        gallery.refresh(self.cancel, self.notify)
        self.pages.fetch.assert_called_once()
        self.clock += 3600
        gallery.refresh(self.cancel, self.notify)
        self.cache.resolve.assert_not_called()
        self.notify.assert_not_called()
        self.clock += 3600
        self.cache.resolve.side_effect = [
            ArtworkError(), SimpleNamespace(cache_key="fallback", mime_type="image/png"), OSError(),
        ]
        gallery.refresh(self.cancel, self.notify)
        self.assertEqual(gallery.snapshot()["show:logo"][0], "fallback")
        self.assertEqual(gallery.snapshot()["show"][0], "old")
        self.assertEqual(self.cache.resolve.call_args_list[1].args[1], "https://example.org/favicon.ico")

    def test_cancelled_resolution_never_publishes_partial_data(self):
        gallery = self.gallery("show")
        self.cancel.set()
        gallery.refresh(self.cancel, self.notify)
        self.pages.fetch.assert_not_called()

        def interrupt(*args, **kwargs):
            self.cancel.set()
            raise ArtworkCancelled()

        self.cancel.clear()
        self.cache.resolve.side_effect = interrupt
        gallery.refresh(self.cancel, self.notify)
        self.assertEqual(gallery.snapshot(), {})
        self.cancel.clear()

        def stop_on_second(*args, **kwargs):
            if not kwargs["publisher_icon"]:
                self.cancel.set()
            return SimpleNamespace(cache_key="logo", mime_type="image/png")

        self.cache.resolve.side_effect = stop_on_second
        gallery.refresh(self.cancel, self.notify)
        self.assertEqual(set(gallery.snapshot()), {"show:logo"})
        self.assertEqual(set(json.loads(self.index.read_bytes())), {"show:logo"})
        self.notify.assert_not_called()


class CoverMetadataTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root / "test.wav"
        self.path.write_bytes(b"test")
        self.media = MediaRef(MediaSource.LOCAL, str(self.path), title="Song", artist="Artist", duration=123)
        self.remote = MediaRef(MediaSource.URL, "https://example.org/audio")
        self.cancel = threading.Event()
        self.service = Mock()
        self.service.musicbrainz.recording.return_value = {"releases": [RELEASE]}
        self.service.musicbrainz.lyric_recordings.return_value = []
        self.service.acoustid.api_key = None
        self.service.saved_fingerprint.return_value = None
        self.cache = self.service.listening_cache
        self.cache.get.return_value = MISS
        self.lookup = CoverLookup(self.service, self.root / "backup")
        self.manager = Mock()
        self.manager._read_cached.return_value = None
        self.req = SimpleNamespace(media_identity=self.media.stable_id, local_path=self.path, trusted_provider_url=None)

    def test_tag_variants_and_release_precedence(self):
        tags = {"TXXX:MusicBrainz Album Id": SimpleNamespace(text=[ALBUM.upper()]), "musicbrainz_trackid": RECORDING,
                "TIT2": [b"Song", b"Alt"], "TPE1": "Artist", "TALB": [], "APIC": b"ignored"}
        with patch.object(cover_lookup, "File", return_value=SimpleNamespace(tags=tags)):
            self.assertEqual(tags_for(self.path), {"musicbrainzalbumid": ALBUM.upper(), "musicbrainztrackid": RECORDING,
                                                   "tit2": "Song", "tpe1": "Artist"})
            self.assertEqual(self.lookup.releases(self.media, self.path), [ALBUM])
            self.service.musicbrainz.recording.assert_not_called()
            del tags["TXXX:MusicBrainz Album Id"]
            self.assertEqual(self.lookup.releases(self.media, self.path), [ALBUM])
            self.service.musicbrainz.recording.assert_called_once_with(RECORDING)
            self.service.musicbrainz.lyric_recordings.assert_not_called()
        self.assertEqual(editions({}, ""), [])
        self.assertEqual(editions([{**RELEASE, "status": "Bootleg"}], ""), [])

    def test_lyric_recording_without_official_edition_does_not_borrow_another_artists_cover(self):
        song = {"title": "Song", "length": 123000, "artist-credit": [{"name": "Artist"}]}
        self.service.musicbrainz.lyric_recordings.return_value = [
            {**song, "releases": [{**RELEASE, "status": "Promotion"}]},
            {**song, "artist-credit": [{"name": "Other"}], "releases": [RELEASE]},
        ]
        self.assertEqual(self.lookup.releases(self.media, self.path), [])
        self.service.musicbrainz.lyric_recordings.reset_mock()
        self.assertEqual(self.lookup.releases(self.remote, None), [])
        self.service.musicbrainz.lyric_recordings.assert_not_called()
        self.service.acoustid.identify.assert_not_called()

    def test_fingerprint_cache_miss_hit_and_saved_result(self):
        self.service.acoustid.api_key = "fixture"
        self.service.acoustid.identify.return_value = TrackIdentity(
            IdentityStatus.IDENTIFIED, recording_mbid=RECORDING, confidence=0.85
        )
        with patch.object(cover_lookup, "fingerprint_file", return_value=[123, "fp"]) as calc:
            self.assertEqual(self.lookup.releases(self.media, self.path), [ALBUM])
            self.cache.put.assert_called_once_with("local-fingerprint", self.cache.get.call_args.args[1],
                                                   [123, "fp"], 30 * 86400)
            self.cache.get.return_value = [123, "fp"]
            self.assertEqual(self.lookup.releases(self.media, self.path), [ALBUM])
            self.service.saved_fingerprint.return_value = [123, "saved"]
            self.service.acoustid.identify.return_value.confidence = 0.84
            self.assertEqual(self.lookup.releases(self.media, self.path), [])
            self.service.acoustid.identify.assert_called_with(123, "saved", expected_duration=123)
            calc.assert_called_once()

    def test_replaced_file_is_never_cached_by_old_fingerprint(self):
        self.service.acoustid.api_key = "fixture"

        def replace(path, binary):
            Path(path).write_bytes(b"replacement")
            return [123, "stale"]

        with patch.object(cover_lookup, "fingerprint_file", side_effect=replace):
            self.assertEqual(self.lookup.releases(self.media, self.path), [])
        self.service.acoustid.identify.assert_not_called()
        self.cache.put.assert_not_called()

    def test_only_two_missing_sizes_produce_a_negative_cache_entry(self):
        def failure(status):
            cause = OSError()
            cause.response = SimpleNamespace(status_code=status)
            error = ArtworkError()
            error.__cause__ = cause
            return error

        fetch = self.manager._fetcher.fetch
        fetch.side_effect = [failure(404), failure(404)]
        self.assertIsNone(self.lookup._art(self.manager, ALBUM, self.cancel))
        self.assertEqual([c.args[0].split("-")[-1] for c in fetch.call_args_list], ["1200", "500"])
        self.cache.put.assert_called_once_with("caa-missing", ALBUM, True, 1800)
        self.cache.put.reset_mock()
        fetch.side_effect = [failure(404), failure(500), failure(429), ArtworkCancelled()]
        self.assertIsNone(self.lookup._art(self.manager, ALBUM, self.cancel))
        with self.assertRaises(ArtworkError):
            self.lookup._art(self.manager, ALBUM, self.cancel)
        with self.assertRaises(ArtworkCancelled):
            self.lookup._art(self.manager, ALBUM, self.cancel)
        self.cache.put.assert_not_called()
        self.cache.get.return_value = True
        fetch.reset_mock()
        self.assertIsNone(self.lookup._art(self.manager, ALBUM, self.cancel))
        fetch.assert_not_called()

    def test_request_checks_source_path_and_signature_before_saving(self):
        def request(media):
            return self.lookup.request(self.manager, self.req, media, self.cancel)

        self.assertEqual(request(self.remote), (None, "changed"))
        self.req.local_path = self.root / "another.wav"
        self.assertEqual(request(self.media), (None, "changed"))
        self.req.local_path = self.path
        self.assertEqual(request(self.media), (None, "no_match"))

        def changed(*args):
            self.path.write_bytes(b"new recording")
            return [ALBUM]

        self.manager._read_cached.return_value = SimpleNamespace(path="image", mime_type="image/png")
        with patch.object(self.lookup, "releases", side_effect=changed):
            self.assertEqual(request(self.media), (None, "changed"))
        self.manager._store.assert_not_called()
        self.req.local_path = None
        self.req.trusted_provider_url = PAGE + "cover.png"
        self.assertEqual(request(self.remote), (self.manager._store.return_value, "cached"))
        self.manager._fetcher.fetch.assert_called_once()

    def test_locked_cover_retries_once_after_player_releases_track(self):
        self.manager._read_cached.return_value = SimpleNamespace(path="image", mime_type="image/png")
        self.manager._executor.submit.side_effect = lambda retry: retry()
        with (
            patch.object(self.lookup, "releases", return_value=[ALBUM]),
            patch.object(cover_lookup.cover_files, "embed", side_effect=["locked", "embedded", "locked", OSError()]) as embed,
        ):
            def attempt():
                return self.lookup.request(self.manager, self.req, self.media, self.cancel)[1]

            self.assertEqual(attempt(), "locked")
            self.manager.projection.return_value.media_id = "next"
            self.lookup.retry_after_release(self.manager, self.req.media_identity)
            self.lookup.retry_after_release(self.manager, self.req.media_identity)
            self.assertEqual(embed.call_count, 2)
            self.assertEqual(embed.call_args_list[0].args[:2], embed.call_args_list[1].args[:2])
            self.assertEqual(attempt(), "locked")
            self.manager.projection.return_value.media_id = self.req.media_identity
            self.lookup.retry_after_release(self.manager, self.req.media_identity)
            self.assertEqual(embed.call_count, 3)
            self.assertEqual(attempt(), "cached")
