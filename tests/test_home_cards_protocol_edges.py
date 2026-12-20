"""End-to-end offline contracts for publisher cards, cached images and concert metadata."""

import io
import json
import threading
import unittest
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from PIL import Image

from mariana import homepage as home
from mariana import homepage_events as events
from mariana.artwork import ArtworkCancelled, FetchedArtwork

NEWS = "https://pitchfork.com/news/"
PHOTO = "https://media.pitchfork.com/art.jpg"
TICKET = "https://www.ticketmaster.com/event/link"


class PublisherCardsTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.fetcher = Mock()
        self.enterContext(patch.object(home, "SafeArtworkFetcher", return_value=self.fetcher))

    def test_news_merges_image_and_title_links_and_resolves_missing_preview(self):
        markup = b"""
            Outside text <a href="first/?ref=one"><img src="https://other.example/image.png"
                data-srcset="https://media.pitchfork.com/art.jpg 150w, more 250w"></a>
            <a href="/news/first/#top">Artist <b>releases</b> music</a>
            <a href="/story/second/" aria-label="Feature"><img src="https://example.org/foo.jpg"></a>
            <a href="/news/third/">Third</a>
            <a href="https://example.org/news/impostor/">Not news</a>"""
        detail = b'<meta property="og:image" content="https://media.pitchfork.com/feature.png?size=2#skip">'
        self.fetcher.fetch.side_effect = [FetchedArtwork(markup), FetchedArtwork(detail)]
        provider = home.MusicNewsProvider("Pitchfork")
        articles = provider.fetch(self.cancel)
        self.assertEqual([row.title for row in articles], ["Artist releases music", "Feature", "Third"])
        self.assertEqual(articles[0].link, NEWS + "first/")
        self.assertEqual(articles[0].image_url, PHOTO)
        self.assertEqual(articles[1].image_url, "https://media.pitchfork.com/feature.png?size=2")
        self.assertIsNone(articles[2].image_url)
        self.assertEqual([call.args[0] for call in self.fetcher.fetch.call_args_list], [NEWS, articles[1].link])
        provider.close()
        self.fetcher.close.assert_called_once()

    def test_preview_failure_and_provider_cancellation_are_distinct(self):
        page = FetchedArtwork(b'<a href="first/">Story</a>')
        self.fetcher.fetch.side_effect = [
            page, FetchedArtwork(b'<meta property="og:image" content="/untrusted.jpg">'),
            page, OSError(), page, ArtworkCancelled(),
        ]
        provider = home.MusicNewsProvider("Pitchfork")
        self.assertIsNone(provider.fetch(self.cancel)[0].image_url)
        self.assertIsNone(provider.fetch(self.cancel)[0].image_url)
        with self.assertRaises(home._RefreshCancelled):
            provider.fetch(self.cancel)

    def test_news_fallback_rejects_unsafe_xml_invalid_feed_and_cancelled_items(self):
        self.fetcher.fetch.side_effect = [FetchedArtwork(b"<html></html>"), FetchedArtwork(b"<!DOCTYPE rss>")]
        with self.assertRaisesRegex(home.HomepageProviderError, "Unsupported news"):
            home.MusicNewsProvider("Pitchfork").fetch(self.cancel)
        self.fetcher.fetch.side_effect = None
        self.fetcher.fetch.return_value = FetchedArtwork(b"<rss/>")
        provider = home.MusicNewsProvider("BrooklynVegan")
        article = {
            "link": "https://www.brooklynvegan.com/tour-news/?tracking=yes",
            "title": "Artist <b>returns</b>",
            "description": "<img alt='no source'>Tour dates",
            "published": "Wed, 12 Aug 2020 12:00:00",
            "links": [{"href": "https://cdn.brooklynvegan.com/thumb.png", "type": "image/png"}],
        }
        with patch.object(home.feedparser, "parse") as parse:
            parse.return_value = SimpleNamespace(version="")
            with self.assertRaisesRegex(home.HomepageProviderError, "Invalid news"):
                provider.fetch(self.cancel)
            parse.return_value = SimpleNamespace(version="rss20", entries=[{}, article, article])
            result, = provider.fetch(self.cancel)
            self.assertEqual(result.excerpt, "Tour dates")
            self.assertEqual(result.published_at, "2020-08-12T12:00:00+00:00")
            self.assertEqual(result.title, "Artist returns")
            self.assertEqual(result.link, "https://www.brooklynvegan.com/tour-news/")
            self.assertEqual(result.image_url, "https://cdn.brooklynvegan.com/thumb.png")
            self.cancel.set()
            with self.assertRaises(home._RefreshCancelled):
                provider.fetch(self.cancel)

    def test_unsafe_provider_keys_and_non_news_links_do_not_enter_projection(self):
        row = home.HomepageArticle("supplied", "Title", "Body", "Pitchfork", NEWS + "story/",
                                   image_key="supplied.png", image_mime="image/png", image_url=PHOTO)
        clean = home._safe_provider_article(row)
        self.assertIsNone(clean.image_key)
        self.assertIsNone(clean.image_mime)
        self.assertNotEqual(clean.article_id, row.article_id)
        for raw in (None, replace(row, source="Unknown"), replace(row, title="")):
            self.assertIsNone(home._safe_provider_article(raw))
        for link in (None, "https://pitchfork.com/news/bad link", "http://pitchfork.com/news/item/",
                     "https://user@pitchfork.com/news/item/", "https://www.brooklynvegan.com/feed/"):
            self.assertIsNone(home.official_news_link(link))
        self.assertIsNone(home._news_image("not an image", "Pitchfork"))

    def test_cached_pitchfork_cover_directory_and_logo_attribution(self):
        cover = "a" * 64 + ".jpg"
        cache = Mock()
        cache.directory.snapshot.return_value = {
            "brand:Pitchfork:logo": ("logo", "image/png", 0),
            "destination:sxsw": ("preview", "image/png", 0),
        }
        cache.directory.read.return_value = (b"logo data", "image/png")
        row = home._safe_provider_article(home.HomepageArticle("unused", "News", "Story", "Pitchfork", NEWS + "one/"))
        item = replace(row, image_key=cover, image_mime="image/jpeg")
        state = {"schema_version": home.HOMEPAGE_SCHEMA_VERSION, "fetched_at": 90,
                 "sources": ["Pitchfork"], "items": [item.to_cache_dict()]}
        service = home.HomepageService(
            configuration=home.HomepageConfiguration(online_enabled=True), image_cache=cache,
            provider=Mock(source_name="Pitchfork"), cache_load=lambda: state, now=lambda: 100,
        )
        self.addCleanup(service.close)
        groups = {section["key"]: section["items"] for section in service.snapshot()["sections"]}
        desks = {card["id"]: card for card in groups["publisher-editions"]}
        self.assertEqual(desks["destination:pitchfork"]["image_key"], cover)
        self.assertEqual(desks["destination:sxsw"]["image_key"], "preview")
        self.assertEqual(groups["pitchfork-news"][0]["logo_key"], "logo")
        self.assertEqual(service.cached_image("logo"), (b"logo data", "image/png"))
        service.configure(online_enabled=False)
        self.assertIsNone(service.cached_image("logo"))
        cache.directory.read.assert_called_once_with("logo")
        service.close()
        self.assertIsNone(service.cached_image(cover))

    def test_actual_favicon_is_reencoded_bounded_and_readable_only_as_png(self):
        ico = io.BytesIO()
        Image.new("RGBA", (16, 16), (50, 60, 70, 255)).save(ico, format="ICO", sizes=[(16, 16)])
        self.fetcher.fetch.return_value = FetchedArtwork(ico.getvalue(), "image/x-icon")
        root = Path(self.enterContext(TemporaryDirectory()))
        cache = home.HomepageImageCache(root)
        self.addCleanup(cache.close)
        cache.directory = Mock()
        item = cache.resolve("brand", NEWS + "favicon.ico", self.cancel, publisher_icon=True)
        self.assertEqual(self.fetcher.fetch.call_args.kwargs["max_bytes"], 256 * 1024)
        self.assertEqual(item.mime_type, "image/png")
        self.assertTrue(cache.has_image(item.cache_key, item.mime_type))
        self.assertTrue(cache.read(item.cache_key, item.mime_type).startswith(b"\x89PNG"))
        self.assertFalse(cache.has_image(item.cache_key, "image/jpeg"))
        self.assertFalse(cache.has_image("../logo", item.mime_type))
        self.assertIsNone(cache.read(item.cache_key, "image/jpeg"))
        with patch.object(home.os.path, "samestat", return_value=False):
            self.assertIsNone(cache.read(item.cache_key, item.mime_type))
        cache.close()
        cache.directory.close.assert_called_once()
        self.fetcher.close.assert_called_once()
        self.assertIsNone(cache.read(item.cache_key, item.mime_type))


class ConcertMetadataTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.db.get_state.return_value = None
        self.followed = {"one": "Band"}
        self.shows = events.FollowedShows(self.db, lambda: "fixture")
        self.cancel = Mock()
        self.cancel.wait.return_value = False
        self.cancel.is_set.return_value = False
        self.session = self.enterContext(patch.object(events.requests, "Session")).return_value.__enter__.return_value

    @staticmethod
    def response(body, status=200):
        context = MagicMock()
        answer = context.__enter__.return_value
        answer.status_code = status
        answer.iter_content.return_value = [body[:10], body[10:]]
        return context

    def test_streamed_responses_filter_undated_events_and_keep_billing(self):
        music = [{"segment": {"name": "Music"}}]
        artist = {"id": "one", "name": "BAND", "classifications": music}
        event = {"name": "Tour", "_embedded": {"attractions": [artist]}, "url": TICKET, "classifications": music}
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        listings = [{**event, "dates": {"start": {"dateTBD": True}}},
                    {**event, "dates": {"start": {"localDate": tomorrow}}}]
        self.session.get.side_effect = [
            self.response(json.dumps({"_embedded": {"attractions": [artist]}}).encode()),
            self.response(json.dumps({"_embedded": {"events": listings}}).encode()),
        ]
        self.shows.refresh(self.followed, self.cancel)
        self.assertFalse(self.session.trust_env)
        self.assertFalse(self.session.get.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.session.get.call_args.kwargs["params"]["attractionId"], "one")
        stored = self.db.set_state.call_args.args[1]
        self.assertEqual([row["date"] for row in stored["rows"]], [tomorrow])
        self.db.get_state.return_value = stored
        self.shows.refresh(self.followed, self.cancel)
        self.assertEqual(self.session.get.call_count, 2)

    def test_invalid_data_and_interruption_preserve_cached_dates(self):
        for response in (
            self.response(b"{}", 503), self.response(b"[]"), self.response(b" " * (events._MAX_BYTES + 1)),
        ):
            self.session.get.return_value = response
            self.shows.refresh(self.followed, self.cancel)
        self.cancel.wait.return_value = True
        self.cancel.is_set.side_effect = [False, True]
        self.shows.refresh(self.followed, self.cancel)
        self.assertEqual(self.session.get.call_count, 3)
        self.db.set_state.assert_not_called()

    def test_unusable_cache_and_missing_api_key_return_no_cards(self):
        for stamp in (True, float("inf"), 0):
            self.db.get_state.return_value = {"checked": stamp, "rows": []}
            self.assertEqual(self.shows.cards(self.followed, home._plain_text), [])
        today = date.today().isoformat()
        rows = [None, {}, {"date": today, "link": "bad link"}, {"date": "2000-01-01", "link": TICKET}]
        self.db.get_state.return_value = {"checked": events.time.time(), "rows": rows}
        self.assertEqual(self.shows.cards(self.followed, home._plain_text), [])
        disabled = events.FollowedShows(self.db, lambda: "")
        disabled.refresh(self.followed, self.cancel)
        self.assertEqual(disabled.cards(self.followed, home._plain_text), [])
        self.session.get.assert_not_called()
