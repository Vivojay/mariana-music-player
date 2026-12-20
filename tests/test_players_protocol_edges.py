"""Bounded public player extraction, lookup scheduling and provider error projection."""

import json
import unittest
from concurrent.futures import Future
from unittest.mock import Mock, patch

from mariana import home_media as media
from mariana.artwork import ArtworkError

PAGE = "https://pitchfork.com/news/report/"
VIDEO = "abcdefghijk"
KEY = "youtube:" + VIDEO


class PublicPlayerTests(unittest.TestCase):
    def test_nested_player_and_navigation_links(self):
        self.assertEqual(media.player_id("https://youtube.com/oembed?url=https%3A%2F%2Fyoutu.be%2F" + VIDEO), KEY)
        for raw in (
            "https://youtu.be/ab cd",
            "https://youtube.com/oembed?url=https://youtube.com/oembed",
            "https://youtube.com/oembed?url=https://example.org/watch",
            "https://bandcamp.com/EmbeddedPlayer/album=0/",
            "https://music.apple.com/in/artist/abc/123",
            "https://music.apple.com/in/playlist/abc",
            "https://w.soundcloud.com/player?url=not-a-link",
            "https://soundcloud.com/artist/likes",
            "https://soundcloud.com/discover/new",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(media.player_id(raw))

    def test_bandcamp_public_metadata_and_lazy_iframes(self):
        parser = media.PublicPlayers("https://artist.bandcamp.com/album/sample")
        parser.feed("""
            <meta property="og:title" content="  Live album  ">
            <div data-provider="youtube" data-id="short"></div>
            <div data-plyr-provider="youtube" data-plyr-embed-id="abcdefghijk" aria-label="Live  at  noon"></div>
            <meta name="bc-page-properties" content='{"album_id":123}'>
            <meta name="bc-page-properties" content='{"track_id":0}'>
            <meta name="bc-page-properties" content="invalid">
            <div data-tralbum='{"current":{"type":"t","id":999,"title":"Single"}}'></div>
            <div data-tralbum='{"current":{"type":"t","id":0}}'></div>
            <div data-tralbum="not-json"></div>
            <div data-embed-url="https%3A%2F%2Fvimeo.com%2F123456"></div>
            <link href="https://vimeo.com/111111">
            <iframe src="https://vimeo.com/345678" title="https://example.org"></iframe>
            """)
        parser.finish()
        self.assertEqual(parser.players, [KEY, "bandcamp:album:123", "bandcamp:track:999", "vimeo:345678", "vimeo:123456"])
        self.assertEqual(parser.labels, {KEY: "Live at noon", "bandcamp:track:999": "Single"})
        self.assertEqual(parser.deferred, [])
        self.assertEqual(parser.title, "Live album")

    def test_channel_renderers_only_on_video_provider_and_extraction_limits(self):
        renderer = '<script>{"videoRenderer":{"videoId":"abcdefghijk"}}</script>'
        article = media.PublicPlayers(PAGE)
        article.feed(renderer)
        self.assertEqual(article.finish().players, [])
        directory = media.PublicPlayers(PAGE, performance=True)
        directory.consider("https://www.youtube.com/@show?feature=shared")
        self.assertEqual(directory.links, {"https://www.youtube.com/@show": "channel"})
        channel = media.PublicPlayers("https://www.youtube.com/@show")
        channel.feed(renderer)
        channel.feed("<script>" + " ".join("https://vimeo.com/" + str(i) for i in range(10000, 10015)) + "</script>")
        channel.feed('<script>{"youtube_id":"12345678901"}</script>')
        channel.finish()
        self.assertEqual(channel.players[0], KEY)
        self.assertEqual(len(channel.players), media.MAX_PLAYERS)
        self.assertNotIn("youtube:12345678901", channel.players)
        limited = media.PublicPlayers(PAGE)
        limited.feed('<div data-props="{}"></div>' * 101)
        self.assertEqual(len(limited.deferred), 100)
        limited.consider("javascript:void(0)")
        limited.consider(None)
        limited.add(None)
        self.assertFalse(limited.players)

    def test_player_redirects_never_expand_fetch_scope(self):
        fetcher = media._ScopedFetcher(PAGE, "text/html", 1)
        self.addCleanup(fetcher.close)
        with patch.object(media.SafeArtworkFetcher, "_validate_public_target") as validate:
            for raw in ("http://example.org", "https://other.example.org/"):
                with self.assertRaisesRegex(media._Problem, "redirect"):
                    fetcher._validate_public_target(raw)
            with self.assertRaisesRegex(media._PlayerRedirect, KEY):
                fetcher._validate_public_target("https://youtu.be/" + VIDEO)
            self.assertEqual(fetcher.current, PAGE)
            target = "https://www.pitchfork.com/news/next/"
            fetcher._validate_public_target(target)
            validate.assert_called_once_with(target)
            self.assertEqual(fetcher.current, target)

    def test_fetch_failures_expose_only_bounded_reason_codes(self):
        cause = OSError()
        cause.response = Mock(status_code=429)
        blocked = ArtworkError("server details")
        blocked.__cause__ = cause
        for error, reason in (
            (blocked, "blocked"), (ValueError("size limit"), "size"),
            (ValueError("time limit"), "timeout"), (OSError("server details"), "network"),
        ):
            with self.subTest(reason=reason), patch.object(media, "_ScopedFetcher") as factory:
                factory.return_value.fetch.side_effect = error
                with self.assertRaisesRegex(media._Problem, "^" + reason + "$"):
                    media._fetch(PAGE, "text/html", 1024, 1)
                factory.return_value.close.assert_called_once()

    def test_channel_xml_and_uploads_fallback(self):
        suffix = "a" * 22
        channel = "https://www.youtube.com/channel/UC" + suffix
        playlist = "ytlist:UU" + suffix
        feed = (b'<feed xmlns:yt="urn:provider"><entry><yt:videoId>short</yt:videoId></entry>'
                b"<entry><yt:videoId>abcdefghijk</yt:videoId><title>Live</title></entry></feed>")
        with patch.object(media, "_fetch") as fetch:
            self.assertEqual(media._read("https://youtu.be/" + VIDEO).players, [KEY])
            fetch.assert_not_called()
            fetch.return_value = (channel, "application/xml", feed)
            parsed = media._read(channel)
            self.assertEqual(parsed.players, [KEY, playlist])
            self.assertEqual(parsed.labels[KEY], "Live")
            for invalid in (b"<!DOCTYPE feed>" + feed, b"<feed>"):
                fetch.return_value = (channel, "application/xml", invalid)
                self.assertEqual(media._read(channel).players, [playlist])

    def test_pending_child_jobs_are_cancelled_and_inline_ids_retained(self):
        pending = Future()
        main = media.PublicPlayers(PAGE)
        main.consider("https://artist.ffm.to/single")
        main.add(KEY)
        with (
            patch.object(media, "_read", return_value=main),
            patch.object(media, "_POOL") as pool,
            patch.object(media, "wait", return_value=(set(), {pending})),
        ):
            pool.submit.return_value = pending
            result = media._discover(PAGE, False)
        self.assertTrue(pending.cancelled())
        self.assertEqual(result["players"], [KEY])
        self.assertEqual(result["mediaStatus"], "direct")

    def test_related_music_requires_correct_format_and_caps_unique_songs(self):
        title = 'Artist announces "Single"'
        song = {"kind": "song", "artistName": "Artist", "trackName": "Single"}
        rows = [None, {"kind": "movie"}, {**song, "trackId": "0"}, *({**song, "trackId": i} for i in range(1, 8))]
        body = json.dumps({"results": rows}).encode()
        with patch.object(media, "_CALLS", []), patch.object(media, "_fetch") as fetch:
            fetch.return_value = (PAGE, "text/html", body)
            with self.assertRaisesRegex(media._Problem, "format"):
                media._related(PAGE, title)
            fetch.return_value = (PAGE, "application/json", body)
            result = media._related(PAGE, title)
        self.assertEqual(result["players"], [f"apple:in:song:{i}" for i in range(1, 6)])
        self.assertEqual(result["labels"], ["Artist · Single"] * 5)

    def test_lookup_coalescing_busy_state_and_cache_eviction(self):
        homepage = Mock()
        cards = [{"id": f"destination:item-{i}", "link": f"https://example.org/shows/{i}"} for i in range(4)]
        homepage.snapshot.return_value = {
            "online_enabled": True, "sections": [{"key": "performance-links", "items": cards}],
        }
        resolver = media.HomeMedia(homepage)
        self.assertEqual(resolver.lookup(None), {"ok": False})
        homepage.snapshot.assert_not_called()
        with patch.object(media.threading, "Thread") as thread:
            for card in [cards[0], *cards[:3]]:
                self.assertTrue(resolver.lookup(card["id"])["pending"])
            self.assertEqual(thread.call_count, 3)
            self.assertEqual(resolver.lookup(cards[-1]["id"])["mediaStatus"], "busy")
        first = (cards[0]["link"], False, None)
        resolver.cache = {(str(i), False, None): (float("inf"), {}) for i in range(48)}
        with patch.object(media, "_discover", side_effect=OSError("private path")):
            resolver._load(first, True)
        self.assertNotIn(first, resolver.pending)
        self.assertNotIn(("0", False, None), resolver.cache)
        self.assertEqual(len(resolver.cache), 48)
        self.assertEqual(resolver.lookup(cards[0]["id"]), {"ok": True, "players": [], "labels": [], "mediaStatus": "parse"})
