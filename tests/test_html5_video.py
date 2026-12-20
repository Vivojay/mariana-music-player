"""The plain HTML video optimization must leave unsupported pages to the provider."""

import io
import unittest
from unittest.mock import Mock, patch

import requests
from urllib3.exceptions import ProtocolError

from mariana.html5_video import single_video
from mariana.models import MediaRef, MediaSource
from mariana.sources import ResolverRegistry

PAGE = "https://media.example/series/episode.html"
VIDEO = "https://media.example/series/clip.mp4"
BODY = b'<html><title> A &amp; B </title><video controls><source src="clip.mp4" type="video/mp4"></video></html>'


def response(url, mime, body):
    result = requests.Response()
    result.status_code = 200
    result.url = url
    result.request = requests.Request("GET", url).prepare()
    result.headers.update({"Content-Type": mime, "Content-Length": str(len(body))})
    result.raw = io.BytesIO(body)
    return result


class PlainVideoTests(unittest.TestCase):
    def fixture(self, body=BODY):
        self.session = Mock()
        self.probe = response(PAGE, "text/html", body)
        self.page = response(PAGE, "text/html", body)
        self.media = response(VIDEO, "video/mp4", b"video")
        self.session.get.return_value = self.page
        self.session.head.return_value = self.media

    def select(self):
        return single_video(self.session, PAGE, self.probe)

    def test_relative_mp4_is_confirmed_without_following_redirects(self):
        self.fixture()
        self.media.headers["Accept-Ranges"] = "bytes"
        result = self.select()
        self.assertEqual((result.url, result.title, result.content_type, result.seekable),
                         (VIDEO, "A & B", "video/mp4", True))
        self.assertFalse(self.session.get.call_args.kwargs["allow_redirects"])
        self.assertFalse(self.session.head.call_args.kwargs["allow_redirects"])
        self.assertTrue(self.page.raw.closed)
        self.assertTrue(self.media.raw.closed)

    def test_root_relative_webm_source_without_codec_hints(self):
        self.fixture(b'<video src="/sample.webm"></video>')
        self.media.url = "https://media.example/sample.webm"
        self.media.headers["Content-Type"] = "video/webm"
        result = self.select()
        self.assertEqual((result.url, result.title, result.seekable), (self.media.url, None, False))

    def test_ambiguous_or_active_markup_never_probes_a_file(self):
        for body in (
            b'<base href="https://other.example/">', b'<script src="a.js"></script>', b'<track src="cc.vtt">',
            b'<video src="another.webm"></video>', b'<iframe></iframe>', b'<meta http-equiv="refresh">',
        ):
            with self.subTest(body=body):
                self.fixture(body + BODY)
                self.assertIsNone(self.select())
                self.session.head.assert_not_called()
        for body in (b'<video><source src="a.mp4"><source src="b.mp4"></video>',
                     b'<video src="x.mp4" onplay="request()"></video>',
                     b'<video><source src="a.mp4" type="video/webm"></video>',
                     b'<video><source src="a.mp4" media="narrow"></video>',
                     b'<video src="a.mp4" src="b.mp4"></video>',
                     b'<video src="a.mp4">', b'<video></video>', b'\xff', b'<![invalid]>', b'no player'):
            with self.subTest(body=body):
                self.fixture(body)
                self.assertIsNone(self.select())
                self.session.head.assert_not_called()

    def test_unsafe_or_signed_targets_do_not_leave_the_parser(self):
        for src in ("https://other.example/clip.mp4", "//other.example/a.mp4", "http://user@host/a.mp4",
                    "../a.mp4", "a.mp4?sig=x", "a.mp4#x", "data:video/mp4,abc", "a.m3u8", "a.webm%0d", "mp4"):
            with self.subTest(src=src):
                self.fixture(BODY.replace(b"clip.mp4", src.encode()))
                self.assertIsNone(self.select())
                self.session.head.assert_not_called()

    def test_ineligible_heads_skip_the_page_request(self):
        for change in ("redirect", "type", "unknown", "large", "cookie", "auth", "invalid"):
            with self.subTest(change=change):
                self.fixture()
                if change == "redirect":
                    self.probe.history = [Mock()]
                elif change == "type":
                    self.probe.headers["Content-Type"] = "audio/mpeg"
                elif change == "unknown":
                    del self.probe.headers["Content-Length"]
                elif change == "large":
                    self.probe.headers["Content-Length"] = "32769"
                elif change == "cookie":
                    self.probe.headers["Set-Cookie"] = "fixture"
                elif change == "auth":
                    self.probe.request.headers["Authorization"] = "fixture"
                else:
                    self.probe.headers["Content-Length"] = "invalid"
                self.assertIsNone(self.select())
                self.session.get.assert_not_called()
        for url in (PAGE + "?key=test", PAGE + "#fragment", "https://u@host/episode", "file:///episode"):
            self.fixture()
            self.probe.url = url
            self.assertIsNone(single_video(self.session, url, self.probe))
            self.session.get.assert_not_called()

    def test_short_changed_encoded_and_stalled_pages_decline(self):
        for key, value in (("Content-Length", "10"), ("Content-Encoding", "gzip"),
                           ("Transfer-Encoding", "chunked"), ("Content-Type", "text/plain")):
            self.fixture()
            self.page.headers[key] = value
            self.assertIsNone(self.select())
        self.fixture()
        self.page.raw = io.BytesIO(BODY[:-1])
        self.assertIsNone(self.select())
        self.fixture()
        self.page.raw = Mock()
        self.page.raw.read1.side_effect = ProtocolError("incomplete read")
        self.assertIsNone(self.select())
        self.fixture()
        with patch("mariana.html5_video.monotonic", side_effect=[0, 4]):
            self.assertIsNone(self.select())
        self.fixture()
        self.session.get.side_effect = requests.Timeout()
        self.assertIsNone(self.select())

    def test_file_requires_matching_mime_size_and_no_redirect(self):
        for change in ("changed", "empty", "redirect", "forbidden", "cookie"):
            self.fixture()
            if change == "changed":
                self.media.headers["Content-Type"] = "text/html"
            elif change == "empty":
                self.media.headers["Content-Length"] = "0"
            elif change == "redirect":
                self.media.url = "https://other.example/movie.mp4"
            elif change == "forbidden":
                self.media.status_code = 403
            else:
                self.media.request.headers["Cookie"] = "fixture"
            self.assertIsNone(self.select())

    def test_registry_preserves_fallback_and_private_identity(self):
        self.fixture(BODY + b"<script></script>")
        self.session.head.return_value = self.probe
        registry = ResolverRegistry(http_session=self.session, browser_profile="firefox:test")
        self.addCleanup(registry.close)
        item = MediaRef(MediaSource.URL, PAGE)
        with (patch("mariana.sources.is_extractor_page_url", return_value=False),
              patch("beta.youtube_media.resolve_stream", return_value={"url": VIDEO}) as resolve):
            result = registry.resolve(item)
            self.assertTrue(result.metadata["extractor_page"])
            resolve.assert_called_once_with(PAGE, audio_only=True)
            item.resolver_data["credential_ref"] = "private"
            private = registry.resolve(item)
            self.assertEqual(private.playback_uri, PAGE)
            self.assertEqual(self.session.get.call_count, 1)
            self.assertEqual(resolve.call_count, 1)
