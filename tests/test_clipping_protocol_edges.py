"""CLI and desktop clip validation, error redaction and transactional output cleanup."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from mariana import clip_share, clips
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


class ClipBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = self.root / "local.wav"
        self.path.write_bytes(b"fixture")
        media = MediaRef(MediaSource.LOCAL, str(self.path), title="Sample")
        self.playing = PlaybackSnapshot(PlaybackState.PAUSED, position=2, duration=10, media=media)
        self.source = clips.source_for(self.playing)
        self.session = clips.ClipSession()
        self.tools = self.enterContext(patch.object(clips, "find_tool_executable", return_value="tool"))
        self.run = self.enterContext(patch.object(clips.subprocess, "run"))

    def command(self, *args):
        return self.session.command(args, self.playing, self.root)

    def desktop(self, action, **payload):
        return self.session.desktop("clip." + action, payload, self.playing, self.root)

    def render(self, fmt="wav", destination=None):
        return clips.render_clip(self.source, 2, 4, fmt, self.root, destination=destination)

    def test_cli_mark_validation_and_explicit_format(self):
        self.assertIn("clip export", self.command("?"))
        self.assertIn("unset", self.command())
        self.command("range", "1", "4")
        with self.assertRaisesRegex(ValueError, "before the end"):
            self.command("start", "5")
        self.assertEqual(self.session.start, 1)
        with self.assertRaisesRegex(ValueError, "after --format"):
            self.command("export", "--format")
        for args in (("status", "invalid"), ("share", "extra")):
            with self.assertRaisesRegex(ValueError, "clip range"):
                self.command(*args)
        dest = str(self.root / "out.wav")
        with patch.object(clips, "render_clip", return_value=Path(dest)) as render:
            self.assertIn(dest, self.command("export", "--format", "WAV", dest))
            render.assert_called_once_with(self.source, 1, 4, "wav", self.root, None, dest)
            with patch.object(clip_share, "open_share", return_value="handoff") as share:
                self.assertEqual(self.command("share"), "handoff")
                share.assert_called_once_with(Path(dest))
        self.assertEqual(self.command("clear").count("unset"), 2)

    def test_desktop_job_validation_and_concurrent_submit(self):
        payload = {"media_id": self.source.media_id, "start_seconds": 1, "end_seconds": 2}
        self.assertTrue(self.desktop("status")["available"])
        self.assertEqual(self.desktop("range", **payload)["start_seconds"], 1)
        with self.assertRaisesRegex(ValueError, "format"):
            self.desktop("export", **payload, format="unknown")
        with self.assertRaisesRegex(ValueError, "absolute"):
            self.desktop("export", **payload, path="relative.wav")
        with patch.object(clips.threading, "Thread") as thread:
            job = self.desktop("export", **payload)["job_id"]
            with self.assertRaisesRegex(ValueError, "already"):
                self.desktop("export", **payload)
            thread.assert_called_once()
            self.assertEqual(self.desktop("job", job_id=job)["phase"], "rendering")
            with self.assertRaisesRegex(ValueError, "no longer current"):
                self.desktop("job", job_id="other")
            with patch.object(clips, "render_clip", side_effect=OSError("no space")):
                thread.call_args.kwargs["target"]()
        self.assertEqual(self.desktop("job", job_id=job)["phase"], "error")

    def test_replaced_deleted_and_link_only_sources_never_render(self):
        youtube = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk")
        with self.assertRaisesRegex(ValueError, "clip link"):
            clips.source_for(replace(self.playing, media=youtube))
        self.path.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "source file changed"):
            self.render()
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, "no longer available"):
            clips.source_for(self.playing)
        self.run.assert_not_called()

    def test_ffprobe_errors_are_redacted(self):
        self.run.return_value = Mock(returncode=1, stderr=b"https://example.org/?secret=fixture")
        with self.assertRaisesRegex(ValueError, "inspect") as failure:
            self.render()
        self.assertNotIn("secret", str(failure.exception))
        self.run.return_value = Mock(returncode=0, stdout=json.dumps({
            "format": {"duration": 10}, "streams": [{"codec_type": "video", "disposition": {"attached_pic": 1}}],
        }))
        with self.assertRaisesRegex(ValueError, "No finite"):
            self.render()

    def test_missing_tools_unsupported_destinations_and_unavailable_streams(self):
        with self.assertRaisesRegex(ValueError, "Choose auto"):
            self.render("bad")
        self.tools.return_value = None
        with self.assertRaisesRegex(ValueError, "FFmpeg"):
            self.render()
        self.tools.return_value = "tool"
        with patch.object(clips, "_probe", return_value=(False, True, 10)) as probe:
            with self.assertRaisesRegex(ValueError, "no audio"):
                self.render()
            with self.assertRaisesRegex(ValueError, "filename"):
                self.render("auto", self.root / "out.txt")
            probe.return_value = (True, False, 3)
            with self.assertRaisesRegex(ValueError, "range exceeds"):
                self.render()
        self.run.assert_not_called()

    def test_empty_output_and_mid_render_source_replacement_leave_no_files(self):
        def change_source(command, **kwargs):
            Path(command[-1]).write_bytes(b"rendered")
            self.path.write_bytes(b"changed during encoding")
            return Mock(returncode=0, stdout=b"")

        with patch.object(clips, "_probe", return_value=(True, False, 10)):
            self.run.return_value = Mock(returncode=0, stdout=b"")
            with self.assertRaisesRegex(ValueError, "empty clip"):
                self.render()
            self.run.side_effect = change_source
            with self.assertRaisesRegex(ValueError, "while the clip"):
                self.render()
        self.assertEqual(list(self.root.iterdir()), [self.path])
