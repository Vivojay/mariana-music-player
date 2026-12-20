import http.client
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import numpy as np

from mariana.models import MediaRef, MediaSource
from mariana.playback import BYTES_PER_FRAME, CHANNELS, SAMPLE_RATE, DecoderSession
from mariana.sources import ResolvedMedia
from mariana.video_cache import BLOCK_BYTES


@unittest.skipUnless(shutil.which("ffmpeg"), "needs FFmpeg")
class AudioRanges(unittest.TestCase):
    def test_indexed_aac(self):
        self.check_recording("m4a", "audio/mp4", ["-c:a", "aac", "-movflags", "+faststart"])

    def test_indexed_opus(self):
        self.check_recording("webm", "audio/webm", ["-c:a", "libopus"])

    def check_recording(self, ext, mime, options):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / f"recording.{ext}"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "aevalsrc=sin(2*PI*(200*t+0.5*t*t)):s=16000:d=450",
                            *options, str(path)], check=True, timeout=30)
            data = path.read_bytes()
            reference = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "448", "-i", str(path),
                                                 "-t", "0.15", "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
                                                 "-f", "f32le", "-"], timeout=10)
        ranges = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                match = re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
                if match is None:
                    self.send_error(416)
                    return
                first, last = map(int, match.groups())
                ranges.append((first, last))
                last = min(last, len(data)-1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {first}-{last}/{len(data)}")
                self.send_header("Content-Length", str(last-first+1))
                self.send_header("Content-Type", mime)
                self.end_headers()
                self.wfile.write(data[first:last+1])

            def log_message(self, *args):
                pass

        media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk", duration=450)
        transport = ResolvedMedia(media, "https://example.test/fixture", media.original_uri, media.capabilities)
        decoder = DecoderSession(media, resolved=transport, start_at=448)
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            def connect(_url):
                return http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=4), "/fixture"
            try:
                with patch("mariana.video_sources._connection", connect):
                    decoder.start()
                    self.assertIsNotNone(decoder._seek_proxy)
                    self.assertTrue(decoder.wait_for_buffer())
                    audio = decoder.read(len(reference) // BYTES_PER_FRAME)
                    np.testing.assert_allclose(np.frombuffer(audio, dtype=np.float32),
                                               np.frombuffer(reference, dtype=np.float32), atol=1e-5)
                    self.assertTrue(any(first > len(data) // 2 for first, _ in ranges))
                    self.assertTrue(all(last-first < BLOCK_BYTES for first, last in ranges))
            finally:
                decoder.stop()
                server.shutdown()
                worker.join()
