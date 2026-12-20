"""Exercise a finite recording whose original URL stalls when reopened for seeking."""
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from beta import youtube_media
from mariana.models import MediaRef, MediaSource, PlaybackState
from mariana.playback import PlaybackController
from mariana.sources import ResolvedMedia
from mariana.video_window import Decoder


class OnlineSeekRecovery(unittest.TestCase):
    def test_seek_audio_prefers_same_language_m4a_and_retains_its_headers(self):
        current = "https://example.test/current"
        row = {"protocol": "https", "ext": "m4a", "acodec": "aac", "vcodec": "none", "language": "en",
                   "audio_channels": 2, "url": "https://example.test/alternate", "http_headers": {"Referer": "fixture"}}
        info = {"language": "en", "audio_channels": 2, "formats": [
            row, dict(row, url=current), dict(row, language="de"), dict(row, has_drm=True),
            dict(row, ext="webm", url="https://example.test/webm"),
        ]}
        self.assertEqual(youtube_media._alternate_audio(info, current),
                         {"url": row["url"], "headers": row["http_headers"], "expires": None})
        self.assertIsNone(youtube_media._alternate_audio(dict(info, is_live=True), current))

    def test_late_completed_audio_lookup_gets_one_transient_retry(self):
        attempts = Mock()
        result = {"title": "fixture"}
        reads = [youtube_media._LookupDeadline(), TimeoutError("socket timed out"), result]
        with (patch.object(youtube_media, "_start_playback_lookup", attempts),
              patch.object(youtube_media, "_read_playback_lookup", side_effect=reads),
              patch.object(youtube_media.extractor_fallback, "external_info", return_value=None)):
            got = youtube_media._playback_extract("fixture", format="bestaudio", browser_profile=None,
                                                 youtube_audio=True)
        self.assertIs(got, result)
        self.assertEqual(attempts.call_count, 2)

    def test_denied_or_still_running_lookup_is_not_retried(self):
        for error in (youtube_media._LookupDeadline(), youtube_media.YouTubeError("403 forbidden")):
            with self.subTest(error=error):
                reads = [youtube_media._LookupDeadline(), error]
                with (
                    patch.object(youtube_media, "_start_playback_lookup") as attempts,
                    patch.object(youtube_media, "_read_playback_lookup", side_effect=reads),
                    patch.object(youtube_media.extractor_fallback, "external_info", return_value=None),
                    self.assertRaises(type(error)),
                ):
                    youtube_media._playback_extract("fixture", format="bestaudio", browser_profile=None,
                                                    youtube_audio=True)
                self.assertEqual(attempts.call_count, 1)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
    def test_short_seek_then_long_seek_after_stalled_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture.mkv"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                "color=black:s=16x16:r=1:d=450,drawbox=color=white:t=fill:enable='gte(t,400)'",
                "-f", "lavfi", "-i", "aevalsrc=if(lt(t\\,400)\\,0.125\\,0.375):s=8000:d=450",
                "-c:v", "ffv1", "-g", "1", "-c:a", "pcm_s16le", str(path),
            ], check=True, timeout=30)
            data = path.read_bytes()

        stall = threading.Event()
        release = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/original" and stall.is_set():
                    release.wait(20)
                    return
                offset = re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))
                start = int(offset[1]) if offset else 0
                self.send_response(206 if offset else 200)
                if offset:
                    self.send_header("Content-Range", f"bytes {start}-{len(data)-1}/{len(data)}")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                with suppress(ConnectionError):
                    self.wfile.write(data[start:])

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f"http://127.0.0.1:{server.server_port}"
            media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk", duration=450)
            old = ResolvedMedia(media, base + "/original", media.original_uri, media.capabilities)
            fresh = ResolvedMedia(media, base + "/fresh", media.original_uri, media.capabilities)
            old.seek_audio = fresh
            resolver = Mock()
            resolver.resolve.return_value = fresh
            player = PlaybackController(output_factory=Mock, resolvers=resolver)
            try:
                player.play(media, resolved=old, probe=False, start_paused=True)
                active = player._active
                self.assertTrue(active.wait_for_buffer(minimum_seconds=41))
                player.seek(40)
                self.assertIs(player._active, active)
                self.assertEqual(player.snapshot().position, 40)
                samples = np.frombuffer(active.read(256), dtype=np.float32)
                self.assertAlmostEqual(float(samples[-1]), 0.125 / np.sqrt(2), places=3)
                stall.set()
                player.seek(440)
                resolver.resolve.assert_not_called()
                snapshot = player.snapshot()
                self.assertEqual(snapshot.position, 440)
                self.assertEqual(snapshot.state, PlaybackState.PAUSED)
                samples = np.frombuffer(player._active.read(256), dtype=np.float32)
                self.assertAlmostEqual(float(samples[-1]), 0.375 / np.sqrt(2), places=3)
                picture_source = base + "/" + "p" * 32 + "/media"
                picture = Decoder("ffmpeg", picture_source, snapshot.position, (16, 16))
                try:
                    deadline = time.monotonic() + 5
                    frame = picture.advance(snapshot.position)
                    while frame is None and time.monotonic() < deadline:
                        time.sleep(.01)
                        frame = picture.advance(snapshot.position)
                    self.assertIsNotNone(frame)
                    stamp, pixels = frame
                    self.assertEqual(stamp, 440)
                    self.assertGreater(min(pixels), 240)
                finally:
                    picture.close()
                    picture.thread.join(5)
            finally:
                release.set()
                player.close()
                server.shutdown()
                worker.join()
