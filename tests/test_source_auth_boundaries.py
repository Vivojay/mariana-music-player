"""Offline provider, credential and transport regressions. No browser or network."""

import unittest
from unittest.mock import Mock, patch

import requests

from mariana.models import MediaCapabilities, MediaRef, MediaSource
from mariana.sources import FailureCode, MediaFailure, ResolvedMedia, ResolverRegistry
from mariana.video_sources import VideoSourceError, VideoTrack, VideoTracks

PAGE = "https://www.youtube.com/watch?v=abcdefghijk"
AUDIO = "https://cdn.example.test/audio?sig=test-only"
PICTURE = VideoTracks(VideoTrack("https://cdn.example.test/picture"))
PROFILE = "firefox:example-profile"


class ResolverBoundaries(unittest.TestCase):
    def setUp(self):
        self.registry = ResolverRegistry(browser_profile=PROFILE)
        self.addCleanup(self.registry.close)
        self.media = MediaRef(MediaSource.YOUTUBE, PAGE)
        self.stream = self.enterContext(patch("beta.youtube_media.resolve_stream", return_value={"url": AUDIO}))
        self.picture = self.enterContext(patch("beta.youtube_media.resolve_video_tracks", return_value=PICTURE))
        self.dedicated = self.enterContext(patch("mariana.sources.is_extractor_page_url", return_value=False))

    def test_profile_is_scoped_to_recording_and_revoked_for_both_transports(self):
        before = self.media.to_dict()
        for url in (PAGE, "https://youtu.be/abcdefghijk", "https://music.youtube.com/watch?v=abcdefghijk",
                    "https://www.youtube.com/shorts/abcdefghijk"):
            media = MediaRef(MediaSource.YOUTUBE, url)
            self.registry.resolve(media)
            self.stream.assert_called_with(url, audio_only=True, browser_profile=PROFILE)
            self.registry.resolve_video(media, terminal_picture=True)
            self.picture.assert_called_with(url, browser_profile=PROFILE, native=True, terminal_picture=True)
        self.registry.resolve(self.media)
        selected = self.registry.recover_stream_identity(AUDIO)
        self.assertIsNotNone(selected)
        self.registry.set_youtube_browser_profile(None)
        self.assertIsNone(self.registry.recover_stream_identity(AUDIO))
        self.registry.resolve(selected)
        self.stream.assert_called_with(PAGE, audio_only=True, browser_profile=None)
        self.registry.resolve_video(self.media)
        self.picture.assert_called_with(PAGE, browser_profile=None, native=True, terminal_picture=False)
        self.assertEqual(before, self.media.to_dict())

    def test_label_alone_cannot_enable_browser_access(self):
        for uri in ("https://youtube.com.example.test/watch?v=abcdefghijk", "https://example.test/?next=" + PAGE,
                    "https://youtu.be@example.test/abcdefghijk", "https://u@youtu.be/abcdefghijk",
                    "https://youtu.be:8443/abcdefghijk", "https://youtu.be:invalid/abcdefghijk",
                    "http://youtu.be/abcdefghijk", PAGE + "&v=abcdefghijk", "https://youtube.com/redirect?q=x"):
            with self.subTest(uri=uri):
                media = MediaRef(MediaSource.YOUTUBE, uri)
                self.registry.resolve(media)
                self.registry.resolve_video(media)
                self.assertIsNone(self.stream.call_args.kwargs["browser_profile"])
                self.assertIsNone(self.picture.call_args.kwargs["browser_profile"])

    def test_recommendation_does_not_trust_a_provider_name_in_the_query(self):
        self.dedicated.return_value = True
        uri = "https://example.test/watch?next=https://youtu.be/abcdefghijk"
        resolved = self.registry.resolve(MediaRef(MediaSource.RECOMMENDATION, uri))
        self.assertEqual(resolved.media.source, MediaSource.URL)
        self.assertNotIn("browser_profile", self.stream.call_args.kwargs)
        self.assertIsNone(self.registry.recover_stream_identity(AUDIO))
        playback = self.registry.resolve(MediaRef(MediaSource.RECOMMENDATION, PAGE))
        self.assertEqual(playback.media.source, MediaSource.YOUTUBE)
        self.stream.assert_called_with(PAGE, audio_only=True, browser_profile=PROFILE)

    def test_ambiguous_recording_cannot_bind_a_transport(self):
        for uri in (PAGE + "&v=12345678901", PAGE.replace("/watch", "/redirect")):
            self.registry.resolve(MediaRef(MediaSource.YOUTUBE, uri))
            self.assertIsNone(self.registry.recover_stream_identity(AUDIO))

    def test_profile_change_during_extraction_blocks_late_cache_writes(self):
        def switch_profile(*_args, **_kwargs):
            self.registry.set_youtube_browser_profile(None)
            return {"url": AUDIO}

        self.stream.side_effect = switch_profile
        self.registry.resolve(self.media)
        self.assertIsNone(self.registry.recover_stream_identity(AUDIO))

    def test_alternate_seek_transport_is_transient_and_copy_isolated(self):
        before = self.media.to_dict()
        self.stream.return_value = {
            "url": AUDIO, "http_headers": {"User-Agent": "one"}, "title": "A",
            "seek_audio": {"url": "https://cdn.example.test/seek", "headers": {"Origin": "two"}, "expires": 12},
        }
        active = self.registry.resolve(self.media)
        self.assertTrue(active.seek_audio.expired)
        self.assertEqual(active.seek_audio.headers, {"Origin": "two"})
        active.seek_audio.headers.clear()
        recovered = self.registry.recover_stream_identity(AUDIO)
        self.assertEqual(recovered.title, "A")
        cached = self.registry.resolve(recovered)
        self.assertEqual(cached.seek_audio.headers, {"Origin": "two"})
        self.assertEqual(cached.headers, {"User-Agent": "one"})
        self.assertEqual(self.stream.call_count, 1)
        self.assertEqual(self.media.to_dict(), before)

    def test_provider_failures_are_typed_without_disclosing_transport_details(self):
        for error, code in (
            (RuntimeError("could not find firefox cookies"), FailureCode.AUTH_REQUIRED),
            (RuntimeError("failed to decrypt"), FailureCode.AUTH_REQUIRED),
            (RuntimeError("rejected browser profile"), FailureCode.AUTH_REQUIRED),
            (RuntimeError("YouTube rate limit: retry"), FailureCode.RATE_LIMITED),
            (RuntimeError("429"), FailureCode.RATE_LIMITED),
            (RuntimeError("connection reset"), FailureCode.TIMEOUT),
            (TimeoutError("opening"), FailureCode.TIMEOUT),
            (RuntimeError("DRM"), FailureCode.DRM),
            (RuntimeError("unavailable in your country"), FailureCode.GEO_BLOCKED),
            (requests.RequestException("transport"), FailureCode.UNAVAILABLE),
            (RuntimeError("extractor failure"), FailureCode.UNAVAILABLE),
        ):
            with self.subTest(code=code):
                error.args = (f"{error} {AUDIO} {PROFILE}",)
                self.stream.side_effect = self.picture.side_effect = error
                with self.assertRaises(MediaFailure) as audio:
                    self.registry.resolve(self.media)
                self.assertEqual(audio.exception.code, code)
                with self.assertRaises(VideoSourceError) as video:
                    self.registry.resolve_video(self.media)
                for failure in (audio.exception, video.exception):
                    self.assertNotIn(PROFILE, str(failure))
                    self.assertNotIn(AUDIO, str(failure))
                    self.assertTrue(failure.__suppress_context__)
                if isinstance(error, TimeoutError):
                    self.assertIn("current playback position", str(video.exception))

    def test_typed_video_error_keeps_recovery_instructions(self):
        self.picture.side_effect = VideoSourceError("Please retry.")
        with self.assertRaisesRegex(VideoSourceError, "Please retry"):
            self.registry.resolve_video(self.media)

    def test_authenticated_and_live_video_are_rejected_before_presentation(self):
        media = MediaRef(MediaSource.URL, "https://example.test/movie")
        result = ResolvedMedia(media, AUDIO, media.original_uri, MediaCapabilities())
        media.resolver_data["credential_ref"] = "example"
        with self.assertRaisesRegex(VideoSourceError, "authenticated"):
            self.registry.resolve_video(media, result)
        media.resolver_data.clear()
        result.metadata["credential_ref"] = "example"
        with self.assertRaisesRegex(VideoSourceError, "authenticated"):
            self.registry.resolve_video(media, result)
        result.metadata.clear()
        result.capabilities.live = True
        with self.assertRaisesRegex(VideoSourceError, "Live"):
            self.registry.resolve_video(media, result)
        media.capabilities.finite = False
        with self.assertRaisesRegex(VideoSourceError, "Live"):
            self.registry.resolve_video(media)
        with self.assertRaisesRegex(VideoSourceError, "does not support"):
            self.registry.resolve_video(MediaRef(MediaSource.LOCAL, "movie.mp4"))
        self.picture.assert_not_called()

    def test_public_video_refresh_and_html_detection_do_not_inherit_profile(self):
        media = MediaRef(MediaSource.URL, "https://example.test/movie")
        direct = ResolvedMedia(media, AUDIO, media.original_uri, MediaCapabilities(), headers={"Origin": "test"})
        direct.metadata["content_type"] = "video/webm"
        selected = self.registry.resolve_video(media, direct)
        self.assertEqual(selected.video.container, "webm")
        self.assertIsNot(selected.video.headers, direct.headers)
        stale = ResolvedMedia(media, AUDIO, media.original_uri, MediaCapabilities(), expires_at=1)
        direct.metadata["extractor_page"] = True
        with patch.object(self.registry, "resolve", return_value=direct) as refresh:
            self.assertIs(self.registry.resolve_video(media, stale), PICTURE)
            refresh.assert_called_once_with(media)
        self.picture.assert_called_once_with(media.original_uri)
        self.dedicated.return_value = True
        self.assertIs(self.registry.resolve_video(media), PICTURE)
        self.picture.assert_called_with(media.original_uri)

    def test_html_probe_can_upgrade_only_public_pages(self):
        media = MediaRef(MediaSource.URL, "https://example.test/movie")
        html = ResolvedMedia(media, AUDIO, media.original_uri, MediaCapabilities())
        html.metadata["content_type"] = "application/xhtml+xml"
        provider = Mock()
        provider.resolve.return_value = html
        with patch.object(self.registry, "for_source", return_value=provider):
            self.assertTrue(self.registry.resolve(media).metadata["extractor_page"])
            media.resolver_data["credential_ref"] = "example"
            self.assertIs(self.registry.resolve(media), html)
        self.stream.assert_called_once_with(media.original_uri, audio_only=True)
