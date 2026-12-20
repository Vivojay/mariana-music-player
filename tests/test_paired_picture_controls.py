"""A paired tab owns its picture, subtitle worker and visual settings."""

import json
import shutil
import subprocess
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from mariana import paired_picture
from mariana.captions import CaptionError, parse_captions
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.provider_captions import ProviderCaptionCandidate
from mariana.video import VideoUnavailable
from mariana.video_filters import PRESETS
from mariana.video_sources import VideoTrack, VideoTracks
from mariana.web_session import NativeSession


class ControllerPicture(unittest.TestCase):
    def test_late_window_cannot_hide_picture_after_new_request_with_same_player(self):
        picture = self.session.picture

        def late(_ticket):
            self.session.picture_revision += 1
            return 200, {"state": "off"}

        with patch.object(picture, "read", side_effect=late):
            code, data = self.session.request("video-window", self.token, {}, [])
        self.assertEqual(code, 409)
        self.assertNotIn("state", data)
        self.assertIs(self.session.picture, picture)

    def test_replacement_failure_keeps_current_picture(self):
        original = self.session.picture
        with self.assertRaises(VideoUnavailable):
            paired_picture.show(self.session, self.root, lambda: self.now, None, None, "open")
        self.assertIs(self.session.picture, original)
        with patch.object(paired_picture, "Presentation") as factory:
            candidate = factory.return_value.player
            candidate.request.side_effect = VideoUnavailable("Unavailable")
            with self.assertRaises(VideoUnavailable):
                paired_picture.show(self.session, self.root, lambda: self.now, None, self.media,
                                    "open", resolve_video=Mock())
            candidate.close.assert_called_once_with()
        self.assertIs(self.session.picture, original)

    def test_revision_change_during_snapshot_stops_caption_edits(self):
        def replaced():
            self.session.picture_revision += 1
            return True

        with patch.object(self.session.picture, "current", side_effect=replaced), \
                patch.object(self.player, "configure_captions") as configure:
            with self.assertRaises(VideoUnavailable):
                self.command("off")
            configure.assert_not_called()

    def test_status_loses_approval_or_occurrence_during_read(self):
        def revoked():
            self.session.picture = None
            return {"state": "ready", "handle": "private"}

        with patch.object(self.player, "status", return_value={"state": "ready"}) as read:
            self.assertEqual(paired_picture.status(self.session), "ready")
            self.now = replace(self.now, session_id="two")
            self.assertEqual(paired_picture.status(self.session), "off")
            self.now = replace(self.now, session_id="one")
            read.side_effect = revoked
            self.assertEqual(paired_picture.status(self.session), "off")

    def setUp(self):
        # macOS can expose its temporary directory through /var -> /private/var.
        # Canonicalize only our new fixture, before constructing the guarded cache.
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve(strict=True)
        self.media = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/abcdefghijk")
        self.now = PlaybackSnapshot(PlaybackState.PAUSED, media=self.media, session_id="one", position=1.)
        self.session = NativeSession(trusted=True, share_output=True)
        self.session.library = list
        self.token = self.session.request("pair", self.session.invite, {"library": True}, [])[1]["token"]
        self.session.picture_revision = 4
        self.session.picture = paired_picture.Presentation(self.root, lambda: self.now, None, self.media)
        self.player = self.session.picture.player
        self.addCleanup(self.player.close)
        self.player._media = self.player._observed = self.media
        self.player._state = {
            "state": "ready", "handle": "private-window", "window_start_seconds": 0., "window_end_seconds": 15.,
        }
        self.track = ProviderCaptionCandidate("private-key", "private-name", "hin", "provider", "vtt",
                                               VideoTrack("https://private.invalid/subtitles"))
        self.tracks = VideoTracks(VideoTrack("https://private.invalid/video"), duration=45, captions=(self.track,))
        self.player._publish_provider_captions(self.tracks, self.media, 0, self.player._cancel)
        self.caption = parse_captions("WEBVTT\n\n00:00.750 --> 00:01.200\nHello\n", source="provider")

    def info(self):
        code, data = self.session.request("video-window", self.token, {}, [])
        self.assertEqual(code, 200)
        self.assertNotIn("private", json.dumps(data))
        return data

    def command(self, words):
        return paired_picture.caption_command(self.session, words.split())

    def settle(self):
        deadline = time.monotonic() + 3
        while self.info()["controls"]["captionLoading"]:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.005)

    def test_auto_audio_only_never_leaves_a_controller_window(self):
        for media in (self.media, MediaRef(MediaSource.LOCAL, "song.wav", resolver_data={"has_video_track": False})):
            with patch.object(paired_picture, "Presentation") as create:
                self.assertEqual(paired_picture.show(self.session, self.root, lambda: self.now, None, media, "auto"),
                                 {"state": "off"})
                create.assert_not_called()
            self.assertIsNone(self.session.picture)

    def test_late_audio_only_probe_releases_the_controller(self):
        released = threading.Event()
        original = self.player.close

        def release():
            original()
            released.set()

        self.player._state = {"state": "off", "handle": None}
        with patch.object(self.player, "close", side_effect=release):
            self.assertEqual(self.info(), {"state": "off"})
            self.assertTrue(released.wait(2))
        self.assertIsNone(self.session.picture)
        self.assertEqual(self.session.picture_revision, 5)
        self.assertFalse(self.session.request("state", self.token, {}, [])[1]["picture"])

    def test_choices_are_bounded_and_remove_provider_labels_and_private_data(self):
        tracks = [{"source": "private", "language": "https://private.invalid", "label": "private",
                   "forced": True, "id": "private"}] * 60
        result = paired_picture.caption_choices({"tracks": tracks, "selected_id": "private"})
        self.assertEqual(len(result), 32)
        self.assertEqual(result[0], {"number": 1, "label": "1. Track · forced", "selected": True})
        self.assertNotIn("private", str(result))

    def test_provider_listing_does_not_fetch_and_stale_guards_cannot_select(self):
        with patch("mariana.video.load_provider_caption") as load:
            self.assertEqual(self.info()["controls"]["tracks"], [
                {"number": 1, "label": "1. Provider · hin", "selected": False},
            ])
            self.assertIn("Provider · hin", self.command("tracks"))
            revision = self.info()["controls"]["captionRevision"]
            for command in ("select 0", "select 2", "select x", "select 1 @4.0", f"select 1 @5.{revision}"):
                with self.subTest(command=command), self.assertRaises(CaptionError):
                    self.command(command)
            load.assert_not_called()

    def test_requested_provider_selection_reuses_the_player_and_updates_active_cues(self):
        before = self.info()
        with patch("mariana.video.load_provider_caption", return_value=self.caption) as load:
            self.command(f"select 1 @4.{before['controls']['captionRevision']}")
            self.settle()
            load.assert_called_once()
            self.assertEqual(load.call_args.args[0], self.track)
        after = self.info()
        self.assertEqual(after["ticket"], before["ticket"])
        self.assertEqual(after["caption"], "Hello")
        self.assertTrue(after["controls"]["tracks"][0]["selected"])
        self.assertNotIn("private", self.command("tracks"))
        self.assertIn("off", self.command("off"))
        self.assertEqual(self.info()["caption"], "")
        self.assertIn("on", self.command("on"))
        self.assertIn("+400 ms", self.command("shift +400"))
        self.assertEqual(self.info()["caption"], "")
        self.command("offset 0")
        self.assertEqual(self.info()["caption"], "Hello")
        self.assertEqual(self.info()["controls"]["captionOffsetMs"], 0)
        self.command("clear")
        self.assertFalse(self.info()["controls"]["captionAvailable"])
        self.assertIn("none loaded", self.command(""))

    def test_failed_load_retains_cue_and_exposes_no_provider_message(self):
        self.player._captions = self.caption
        with patch("mariana.video.load_provider_caption", side_effect=CaptionError("private connection")):
            self.command("select 1")
            self.settle()
        self.assertTrue(self.info()["controls"]["captionError"])
        self.assertEqual(self.info()["caption"], "Hello")
        self.assertIn("failed", self.command("show"))
        self.assertNotIn("private", self.command("show"))

    def test_disallow_host_files_and_unavailable_local_discovery(self):
        with patch.object(self.player, "load_captions") as load:
            for command in ("load chapter.srt", "replace file.vtt", "auto", "shift xyz", "bogus", "select"):
                with self.subTest(command=command), self.assertRaises(CaptionError):
                    self.command(command)
            load.assert_not_called()
        self.assertIn("eng, hin", self.command("language en hi"))
        self.assertIn("eng, hin", self.command("language"))
        self.assertIn("automatic", self.command("language auto"))
        self.player._caption_tracks = ()
        self.assertIn("No caption tracks", self.command("tracks"))

    def test_presentation_expiry_repetition_and_revocation(self):
        first = self.now
        self.now = replace(first, session_id="two")
        with self.assertRaises(VideoUnavailable):
            self.command("tracks")
        self.now = first
        self.session.share_library = False
        with self.assertRaises(VideoUnavailable):
            self.command("select 1")
        self.session.share_library = True
        self.session.picture = None
        with self.assertRaises(VideoUnavailable):
            self.command("language en")

    def test_caption_result_is_discarded_if_controller_picture_replaced(self):
        def switch():
            self.session.picture = Mock()
            return {"captions": {"available": False}}

        with patch.object(self.player, "status", side_effect=switch), self.assertRaises(VideoUnavailable):
            self.command("tracks")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg and FFprobe")
    def test_paused_seek_between_real_mp4_windows_preserves_the_selected_sidecar(self):
        video = self.root / "private-film.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=blue:size=96x64:duration=18:rate=8", "-c:v", "mpeg4", str(video)],
                       check=True, timeout=15)
        for lang in ("en", "hi"):
            video.with_suffix(f".{lang}.srt").write_text(
                f"1\n00:00:00,500 --> 00:00:03,000\nFirst {lang}\n\n"
                f"2\n00:00:12,000 --> 00:00:15,000\nSecond {lang}\n", encoding="utf-8")
        self.now = replace(self.now, media=MediaRef(MediaSource.LOCAL, str(video)))
        paired_picture.show(self.session, self.root / "windows", lambda: self.now, lambda tool: tool,
                            self.now.media, "video")
        self.addCleanup(self.session.picture.player.close)

        def ready():
            deadline = time.monotonic() + 15
            while (data := self.info())["state"] == "preparing":
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.05)
            self.assertEqual(data["state"], "ready")
            self.settle()
            return self.info()

        first = ready()
        self.assertEqual(first["caption"], "First en")
        self.assertIn("Sidecar · hin", self.command("tracks"))
        self.command("select 2")
        self.settle()
        self.assertEqual(self.info()["caption"], "First hi")
        self.now = replace(self.now, position=13.)
        next_window = ready()
        self.assertEqual(next_window["caption"], "Second hi")
        self.assertFalse(next_window["playing"])
        self.assertNotEqual(next_window["ticket"], first["ticket"])
        self.assertEqual(self.session.request("video-window", self.token, {"ticket": first["ticket"]}, [])[0], 409)
        status, blob, mime = self.session.request("video-window", self.token, {"ticket": next_window["ticket"]}, [])
        self.assertEqual((status, mime), (200, "video/mp4"))
        self.assertIn(b"ftyp", blob[:24])
        self.command("auto")
        self.settle()
        self.assertEqual(self.info()["caption"], "Second en")

    def test_browser_timing_and_filter_never_touch_the_native_window(self):
        import main

        self.player._captions = self.caption
        with patch.multiple(main, VIDEO=Mock(), CLI_VIDEO=Mock(), DESKTOP_CONTROL=Mock(), IPrint=Mock(), vas=Mock()):
            main.vas.controller.snapshot.return_value = self.now
            with paired_picture.from_controller(self.session):
                main.captions_command(["shift", "+100"])
                main.avsync_command(["shift", "+250"])
                self.assertEqual(self.info()["controls"]["captionOffsetMs"], 100)
                self.assertEqual(self.info()["controls"]["audioOffsetMs"], 250)
                self.assertEqual(self.info()["position"], 1.25)
                main.avsync_command(["reset"])
                self.assertEqual(self.info()["controls"]["audioOffsetMs"], 0)
                self.assertEqual(main.video_command(["filter", "threshold", "25"]), {"preset": "threshold", "threshold": 25})
                effect = self.info()["controls"]["filter"]
                self.assertEqual(effect["spec"], PRESETS["threshold"])
                self.assertEqual(set(effect["choices"]), set(PRESETS))
                self.assertEqual(main.video_command(["filter", "status"])["threshold"], 25)
                self.assertIn("threshold", main.video_command(["filter", "list"]))
                with self.assertRaisesRegex(VideoUnavailable, "native"):
                    main.video_command(["detect", "off"])
                self.session.share_output = False
                main.captions_command(["tracks"])
                main.avsync_command(["status"])
                with self.assertRaises(VideoUnavailable):
                    main.video_command(["filter", "off"])
            self.assertFalse(main.VIDEO.mock_calls)
            self.assertFalse(main.DESKTOP_CONTROL.mock_calls)
            self.assertFalse(main.CLI_VIDEO.mock_calls)
            main.VIDEO.configure_filter.return_value = {"filter": {"preset": "off", "threshold": 50}}
            main.video_command(["filter", "off"])
            main.VIDEO.configure_filter.assert_called_once_with("off", None)
            main.VIDEO.configure_audio_offset.return_value = {"audio_offset_ms": 0}
            main.avsync_command(["reset"])
            main.VIDEO.configure_audio_offset.assert_called_once_with(0, expected_media=self.media)
            self.assertEqual(self.player.status()["filter"]["preset"], "threshold")
            self.assertEqual(self.now.position, 1.)
