"""Offline regression tests for public Home players."""
import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

from mariana import home_media as media

KEY = "editorial:" + "e" * 20
STORY = "https://pitchfork.com/story/music-news/"
BANDCAMP = "https://daily.bandcamp.com/lists/albums"
VIDEO = "youtube:abCdEfGhIj0"


def html(body):
    return "text/html", body.encode()


def lookup(service, key):
    for _ in range(150):
        result = service.lookup(key)
        if not result.get("pending"):
            return result
        time.sleep(.01)
    raise AssertionError("Pending lookup did not finish")


class FlowPublicPlayers(unittest.TestCase):
    def setUp(self):
        self.home = Mock()
        self.card = {"id": KEY, "title": "Jane Doe Shares New Song “Daylight”", "link": STORY}
        self.section = {"key": "pitchfork-news", "items": [self.card]}
        self.home.snapshot.return_value = {"online_enabled": True, "sections": [self.section]}
        self.service = media.HomeMedia(self.home)
        self.pages = {}
        self.requests = []

        def fake(url, *args, **kwargs):
            self.requests.append(url)
            data = self.pages[url]
            if isinstance(data, Exception):
                raise data
            return url, *data

        mock = patch.object(media, "_fetch", fake)
        mock.start()
        self.addCleanup(mock.stop)

    def test_follow_pitchfork_and_cache(self):
        self.pages[STORY] = html('<iframe data-lazy-src="//youtube.com/embed/abCdEfGhIj0"></iframe>')
        self.assertEqual(lookup(self.service, "follow:" + KEY)["players"], [VIDEO])
        self.assertEqual(lookup(self.service, KEY)["mediaStatus"], "direct")
        self.assertEqual(self.requests, [STORY])
        self.home.snapshot.return_value["online_enabled"] = False
        self.assertFalse(self.service.lookup(KEY)["ok"])

    def test_card_boundary(self):
        for bad in ("https://example.org", "editorial:" + "a" * 20, "related:destination:colors", "related:related:" + KEY):
            self.assertFalse(self.service.lookup(bad)["ok"])
        self.card["link"] = "https://pitchfork.com.example.org/story/something/"
        self.assertFalse(self.service.lookup(KEY)["ok"])
        self.assertEqual(self.requests, [])

    def test_players(self):
        self.pages[STORY] = html(r'''
        <a href="https://music.youtube.com/watch?v=abCdEfGhIj0">video</a>
        <lite-youtube videoid="abCdEfGhIj0"></lite-youtube>
        <a href="https://open.spotify.com/intl-de/track/abcdefghijabcdefghijab?si=abc"></a>
        <a href="https://soundcloud.com/artist/sets/daylight"></a>
        <iframe src="https://w.soundcloud.com/player/?url=https%3A%2F%2Fapi.soundcloud.com%2Ftracks%2F123"></iframe>
        <a href="https://music.apple.com/gb/album/dawn/123?i=456"></a>
        <video src="/music/music.mp4"></video>
        <audio src="https://example.org/no.mp3"></audio><video src="/other.mp4?secret=z"></video>
        <a href="https://www.youtube.com/playlist?list=PL1234567891234"></a>
        <a href="https://vimeo.com/1234567"></a>
        <script type="application/ld+json">{"embedUrl":"https:\/\/www.youtube.com\/embed\/ZzzZzzZZZ00"}</script>
        <div data-embed-html="&lt;iframe src=&quot;https://bandcamp.com/EmbeddedPlayer/album=123/size=large/&quot;&gt;"></div>
        <script>window.data={"youtubeId":"01234567890"}</script>''')
        result = lookup(self.service, KEY)
        self.assertEqual(result["players"], [VIDEO, "spotify:track:abcdefghijabcdefghijab", "scpath:artist/sets/daylight",
                         "soundcloud:tracks:123", "apple:gb:song:456", "clip:https://pitchfork.com/music/music.mp4",
                         "ytlist:PL1234567891234", "vimeo:1234567", "youtube:ZzzZzzZZZ00", "bandcamp:album:123",
                         "youtube:01234567890"])
        self.assertNotIn("secret", json.dumps(result))

    def test_invalid_ids(self):
        for url in ("https://www.youtube.com.evil.com/embed/12345678901", "https://example.org@youtube.com/embed/12345678901",
                    "file:///C:/media.mp4", "https://soundcloud.com/user/track?secret_token=x",
                    "https://open.spotify.com/track/no", "https://vimeo.com/123456?h=unlisted"):
            self.assertIsNone(media.player_id(url))

    def test_bandcamp_and_link_budget(self):
        self.card["link"] = BANDCAMP
        urls = ["https://artist.bandcamp.com/album/song-" + str(i) for i in range(9)]
        self.pages[BANDCAMP] = html('<a href="https://127.0.0.1/album/test"></a>' +
                                    ''.join(f'<a href="{link}?utm=x"></a>' for link in urls))
        for i, url in enumerate(urls):
            metadata = json.dumps({"current": {"id": i + 100, "type": "album", "title": f"Album {i}"}})
            self.pages[url] = html(f"""<script data-tralbum='{metadata}'></script>
                            <a href="https://third.bandcamp.com/album/other"></a>""")
        result = lookup(self.service, KEY)
        self.assertEqual(result["mediaStatus"], "linked")
        self.assertEqual(result["players"], ["bandcamp:album:" + str(i) for i in range(100, 104)])
        self.assertEqual(result["labels"][1], "Album 1")
        self.assertCountEqual(self.requests, [BANDCAMP, *urls[:4]])

    def test_bandcamp_inline(self):
        self.card["link"] = BANDCAMP
        self.pages[BANDCAMP] = html('<div data-tralbum-type="t" data-tralbum-id="222"></div><div data-album-id="444"></div>')
        self.assertEqual(lookup(self.service, KEY)["players"], ["bandcamp:track:222", "bandcamp:album:444"])

    def test_release_detail_and_isolated_failure(self):
        self.pages[STORY] = html('<a href="https://artist.ffm.to/release"></a><a href="https://music.lnk.to/other"></a>')
        self.pages["https://artist.ffm.to/release"] = media._Problem("blocked")
        self.pages["https://music.lnk.to/other"] = html('<div data-youtube-id="abCdEfGhIj0"></div>')
        self.assertEqual(lookup(self.service, KEY)["players"], [VIDEO])

    def test_mixed_and_lazy(self):
        self.pages[STORY] = html('<div data-plyr-provider="youtube" data-plyr-embed-id="abCdEfGhIj0"></div>'
                                '<a href="https://artist.ffm.to/ep"></a>')
        self.pages["https://artist.ffm.to/ep"] = html('<a href="https://music.apple.com/us/album/ep/123"></a>')
        result = lookup(self.service, KEY)
        self.assertEqual(result["players"], [VIDEO, "apple:us:album:123"])
        self.assertEqual(result["mediaStatus"], "mixed")

    def test_catalog_limit_and_ambiguous(self):
        with patch.object(media, "_CALLS", [time.monotonic()] * 15):
            self.assertEqual(lookup(self.service, "related:" + KEY)["mediaStatus"], "limit")
        self.card["title"] = "The Best Ambient Music of the Year"
        self.assertEqual(lookup(self.service, "related:" + KEY)["mediaStatus"], "ambiguous")
        self.assertEqual(self.requests, [])

    def test_unavailable(self):
        for page, code in ((html('<title>Just a moment...</title>'), "blocked"),
                           (media._Problem("timeout"), "timeout"), (html('<article>news</article>'), "empty"),
                           (("image/webp", b"image"), "format"), (ValueError("secret"), "parse")):
            self.pages[STORY] = page
            result = lookup(media.HomeMedia(self.home), KEY)
            self.assertEqual(result["mediaStatus"], code)
            self.assertNotIn("secret", json.dumps(result))

    def test_catalog_only_on_request(self):
        self.pages[STORY] = html("<article>Text</article>")
        self.assertEqual(lookup(self.service, KEY)["mediaStatus"], "empty")
        self.assertEqual(self.requests, [STORY])
        expected = "https://itunes.apple.com/search?term=Jane+Doe+Daylight&country=IN&media=music&entity=song&limit=12"
        self.pages[expected] = "application/json", json.dumps({"results": [
            {"kind":"song","trackName":"Daylight","artistName":"Other Singer","trackId":22},
            {"kind":"song","trackName":"Night","artistName":"Jane Doe","trackId":33},
            {"kind":"song","trackName":"Daylight","artistName":"Jane Doe","trackId":44}]}).encode()
        with patch.object(media, "_CALLS", []):
            result = lookup(self.service, "related:" + KEY)
        self.assertEqual(result["players"], ["apple:in:song:44"])
        self.assertEqual(result["mediaStatus"], "related")

    def test_performance_and_archive(self):
        self.section["key"] = "performance-links"
        self.card.update(id="destination:colors", link="https://colorsxstudios.com/")
        self.pages[self.card["link"]] = html('<a href="/shows/concert">Show</a>')
        self.pages[self.card["link"]+"shows/concert"] = html('<a href="https://youtu.be/abCdEfGhIj0"></a>')
        self.assertEqual(lookup(self.service, self.card["id"])["players"], [VIDEO])
        self.pages[self.card["link"]] = html("<p>Nothing here</p>")
        self.assertEqual(lookup(media.HomeMedia(self.home), self.card["id"])["mediaStatus"], "archive")

    def test_channel(self):
        self.section["key"] = "performance-links"
        channel = "UC3I2GFN_F8WudD_2jUZbojA"
        self.card.update(id="destination:kexp-video", link="https://www.youtube.com/channel/" + channel)
        self.pages["https://www.youtube.com/feeds/videos.xml?channel_id=" + channel] = ("application/atom+xml",
            b'<feed xmlns:yt="urn:yt"><entry><yt:videoId>abCdEfGhIj0</yt:videoId><title>Live</title></entry></feed>')
        result = lookup(self.service, self.card["id"])
        self.assertEqual(result["players"], [VIDEO, "ytlist:UU" + channel[2:]])

    def test_scoped_redirect(self):
        fetcher = media._ScopedFetcher(STORY, "text/html", 1)
        self.addCleanup(fetcher.close)
        with self.assertRaises(media._Problem):
            fetcher._validate_public_target("https://localhost/example")
        with self.assertRaises(media._PlayerRedirect):
            fetcher._validate_public_target("https://youtu.be/abCdEfGhIj0")

    def test_pending_dedup(self):
        event = threading.Event()
        def fetch(*args):
            event.wait(1)
            return STORY, *html("<div/>")
        with patch.object(media, "_fetch", side_effect=fetch) as req:
            self.assertTrue(self.service.lookup(KEY)["pending"])
            self.assertTrue(self.service.lookup(KEY)["pending"])
            event.set()
            self.assertEqual(lookup(self.service, KEY)["mediaStatus"], "empty")
            self.assertEqual(req.call_count, 1)
