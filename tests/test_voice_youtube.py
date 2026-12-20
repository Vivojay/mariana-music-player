"""Exercise Windows-compatible extractor recovery without running an executable or reading cookies."""

import io
import json
import os
import subprocess
import sys
import unittest
from collections import OrderedDict
from unittest.mock import MagicMock, Mock, patch

from beta import extractor_fallback as fallback
from beta import youtube_media as yt
from mariana.video_sources import VideoSourceError

PAGE = "https://www.youtube.com/watch?v=abcdefghijk"
PROFILE = "firefox:review"


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"MARIANA_YTDLP_BINARY": sys.executable,
                                                   "MARIANA_YOUTUBE_DL_BINARY": ""}))
        self.spawn = self.enterContext(patch.object(subprocess, "Popen"))
        self.proc = self.spawn.return_value
        self.proc.returncode = 0

    def resolve(self, data, *, profile=None, selector="bestvideo*"):
        self.proc.stdout = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
        return fallback.external_info(PAGE, selector, profile)

    def test_only_explicit_recording_passes_profile(self):
        for page in (PAGE + "&v=another", "https://elsewhere.example/", "https://www.youtube.com/redirect?q=x",
                     PAGE.replace("https:", "http:"), PAGE.replace("www.", "me@www.")):
            self.assertIsNone(fallback.external_info(page, "best", PROFILE))
        self.spawn.assert_not_called()
        self.assertEqual(self.resolve({"id": "abcdefghijk"}, profile=PROFILE)["id"], "abcdefghijk")
        args = self.spawn.call_args.args[0]
        self.assertEqual(args[args.index("--cookies-from-browser") + 1], PROFILE)
        self.assertEqual(args[-2:], ["--", PAGE])
        self.assertIn("--ignore-config", args)
        self.assertIn("--no-geo-bypass", args)

    def test_legacy_selector_and_identity_are_bound_to_public_content(self):
        os.environ["MARIANA_YTDLP_BINARY"] = ""
        os.environ["MARIANA_YOUTUBE_DL_BINARY"] = sys.executable
        self.assertIsNone(fallback.external_info(PAGE, "best", PROFILE))
        self.assertIsNone(fallback.external_info("https://other.example", "best", None))
        self.spawn.assert_not_called()
        video = {"id": "abcdefghijk", "age_limit": 0}
        for selector in ("bestvideo*+bestaudio", "bestvideo[protocol=https][vcodec~=avc1]"):
            self.assertEqual(self.resolve(video, selector=selector), video)
            args = self.spawn.call_args.args[0]
            self.assertNotIn("--cookies-from-browser", args)
            self.assertNotIn("*", args[args.index("--format") + 1])
        for rejected in ({"is_live": True}, {"age_limit": 18}, {"availability": "private"}, {"id": "mismatch"}):
            with self.assertRaisesRegex(ValueError, "unrestricted"):
                self.resolve({**video, **rejected})

    def test_external_failure_timeout_oversize_and_unsupported_json(self):
        with patch.dict(os.environ, {"MARIANA_YTDLP_BINARY": "relative"}), self.assertRaisesRegex(ValueError, "installed"):
            self.resolve({})
        self.spawn.side_effect = OSError()
        with self.assertRaisesRegex(ValueError, "could not start"):
            self.resolve({})
        self.spawn.side_effect = None
        self.proc.wait.side_effect = [subprocess.TimeoutExpired("extractor", 18), 0]
        with self.assertRaisesRegex(TimeoutError, "timed out"):
            self.resolve({})
        self.proc.kill.assert_called_once()
        self.proc.wait.side_effect = None
        for malformed in (b"{", [], {"_type": "playlist"}):
            with self.assertRaisesRegex(ValueError, "unsupported"):
                self.resolve(malformed)
        with self.assertRaisesRegex(ValueError, "could not resolve"):
            self.resolve(b"x" * (8 * 1024 * 1024 + 1))
        self.assertEqual(self.proc.kill.call_count, 2)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(yt, "_rate_limited_until", 0.0))
        self.enterContext(patch.object(yt, "_picture_hints", OrderedDict()))
        self.enterContext(patch.object(yt, "find_javascript_runtime", return_value=None))
        self.extractor = MagicMock()
        self.extract = self.extractor.return_value.__enter__.return_value.extract_info
        self.enterContext(patch.object(yt, "_extractor_runtime", return_value=(self.extractor, OSError)))

    def test_cooldown_blocks_followup_commands_even_with_a_profile(self):
        self.extract.side_effect = OSError("HTTP Error 429")
        with self.assertRaisesRegex(yt.YouTubeError, "rate limit") as failure:
            yt.search("quiet", browser_profile=PROFILE)
        self.assertEqual(yt.youtube_error_message(failure.exception), str(failure.exception))
        with self.assertRaisesRegex(yt.YouTubeError, "rate limit"):
            yt._extract(PAGE)
        self.extract.assert_called_once()
        self.extract.side_effect = None
        self.extract.return_value = {}
        self.assertEqual(yt._extract("https://other.example"), {})

    def test_transient_search_reuses_selected_profile_once_and_denial_never_retries(self):
        self.extract.side_effect = [OSError("timeout"), {"entries": [{"id": "abcdefghijk"}]}, OSError("login required")]
        with patch.object(yt.time, "sleep") as sleep:
            self.assertEqual(yt.search("fixture", browser_profile=PROFILE)[0]["url"], PAGE)
            with self.assertRaisesRegex(yt.YouTubeError, "login"):
                yt.search("second", browser_profile=PROFILE)
            sleep.assert_called_once_with(1)
        self.assertEqual(self.extract.call_count, 3)
        for call in self.extractor.call_args_list:
            self.assertEqual(call.args[0]["cookiesfrombrowser"], ("firefox", "review"))
        self.extract.side_effect = None
        self.extract.return_value = {"entries": [None, {"url": "http://example.com"}]}
        with self.assertRaisesRegex(yt.YouTubeError, "no usable"):
            yt.playlist_entries(PAGE, limit=1)

    def test_missing_dependencies_and_exhausted_workers(self):
        self.assertFalse(fallback.retryable(ModuleNotFoundError(name="third_party")))
        with patch.object(yt, "_start_playback_lookup", return_value=None), \
                patch.object(yt, "_read_playback_lookup", side_effect=ModuleNotFoundError(name="yt_dlp")), \
                patch.object(fallback, "external_info", return_value=None), \
                self.assertRaisesRegex(yt.YouTubeError, "Install yt-dlp"):
            yt.resolve_stream(PAGE)
        gate = Mock()
        gate.acquire.return_value = False
        with patch.object(yt, "_LOOKUPS", gate), self.assertRaisesRegex(yt.YouTubeError, "Other playback"):
            yt.resolve_stream(PAGE)
        self.assertIsNone(yt._transport_expiry({"expires": float("inf"), "requested_formats": [None]}))
        self.assertEqual(yt._published_value({"upload_date": 20240502}), "2024-05-02")
        self.assertIsNone(yt._published_value({"upload_date": "99999999"}))
        self.assertIsNone(yt._published_value({"upload_date": "unknown"}))
        with (
            patch.object(yt, "_YOUTUBE_AUDIO_BUDGET", 0),
            patch.object(yt, "_start_playback_lookup", return_value=None),
            patch.object(yt, "_read_playback_lookup", return_value={"expires": 1}),
            self.assertRaises(TimeoutError),
        ):
            yt._playback_extract(PAGE, format="best", browser_profile=PROFILE, youtube_audio=True)

    def test_unsupported_or_protected_picture_is_rejected(self):
        with patch.object(yt, "_playback_extract", side_effect=yt.YouTubeError("Requested format is not available")), \
                self.assertRaisesRegex(VideoSourceError, "compatible direct picture"):
            yt.resolve_video_tracks(PAGE)
        with self.assertRaisesRegex(VideoSourceError, "protected"):
            yt._selected_video_tracks({}, [{"vcodec": "avc1", "has_drm": True}])
        yt._remember_available_picture(PAGE, PROFILE, {"id": "abcdefghijk", "formats": [None, {"protocol": "http"}]})
        self.assertIsNone(yt._take_available_picture(PAGE, PROFILE))
        yt._remember_available_picture(PAGE, PROFILE, {"id": "abcdefghijk", "formats": {}})
        with self.assertRaisesRegex(VideoSourceError, "no supported picture"):
            yt._selected_video_tracks({}, [{"vcodec": "none"}])

    def test_short_lived_hints_have_a_hard_bound_and_expire(self):
        row = {"vcodec": "avc1", "acodec": "aac", "url": "https://example.test/track", "height": 1080,
               "protocol": "https", "ext": "mp4"}
        info = {"id": "abcdefghijk", "formats": [{**row, "height": 720}, row]}
        for i in range(9):
            yt._remember_available_picture(PAGE, str(i), info)
        self.assertEqual(len(yt._picture_hints), 8)
        self.assertIsNone(yt._take_available_picture(PAGE, "0"))
        self.assertEqual(yt._take_available_picture(PAGE, "8", terminal_picture=True).video.height, 720)
        with patch.object(yt.time, "monotonic", return_value=float("inf")):
            self.assertIsNone(yt._take_available_picture(PAGE, "1"))
            self.assertFalse(yt._picture_hints)
        audio = {**row, "ext": "webm", "vcodec": "none"}
        other = {**audio, "url": "https://example.test/other"}
        self.assertEqual(yt._alternate_audio({"formats": [None, audio, other]}, "")["url"], other["url"])
