"""Nearby online seeks can land on the requested PCM even when reconnecting is impossible."""
import shutil
import threading
import wave
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from mariana import playback
from mariana.models import MediaRef, MediaSource, PlaybackState
from mariana.playback import BYTES_PER_FRAME, SAMPLE_RATE, DecoderSession, PlaybackController
from mariana.seek import parse_seek_target
from mariana.sources import ResolvedMedia


@pytest.fixture
def one_connection_recording():
    # Alternate known levels every 40 seconds to distinguish the destination from the origin.
    lane = np.tile(np.repeat(np.array([4096, 12288], dtype="<i2"), 40 * 8000), 2)
    with BytesIO() as encoded:
        with wave.open(encoded, "wb") as writer:
            writer.setparams((1, 2, 8000, 0, "NONE", ""))
            writer.writeframes(lane.tobytes())
        data = encoded.getvalue()
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.headers.get("Range"))
            if len(requests) > 1:
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            with suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/fixture.wav", requests
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
@pytest.mark.parametrize("paused", [False, True])
def test_two_forty_second_seeks_use_one_stream_and_emit_the_correct_samples(one_connection_recording, paused):
    uri, requests = one_connection_recording
    media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk", duration=160)
    transport = ResolvedMedia(media, uri, media.original_uri, media.capabilities)
    events = []
    controller = PlaybackController(output_factory=Mock, playback_event_sink=lambda **event: events.append(event))
    try:
        controller.play(media, resolved=transport, probe=False, start_paused=paused)
        decoder = controller._active
        state = PlaybackState.PAUSED if paused else PlaybackState.PLAYING
        for tokens, level in ((["+", "40"], 0.375), (["+40"], 0.125)):
            target = parse_seek_target(tokens, position=controller.snapshot().position, duration=160).seconds
            old_clock = getattr(decoder, "clock_id", None)
            controller.seek(target)
            snapshot = controller.snapshot()
            assert snapshot.state == state and snapshot.position == pytest.approx(target, abs=1 / SAMPLE_RATE)
            assert controller._active is decoder and decoder.clock_id != old_clock
            assert decoder._seek_ahead_bytes == 0 and len(requests) == 1
            if paused:
                controller.resume()
            out = np.zeros((1024, 2), dtype=np.float32)
            controller._audio_callback(out, len(out), None, None)
            # FFmpeg applies -3 dB when converting mono to stereo.
            assert np.allclose(out[64:], level / np.sqrt(2), atol=0.001)
            if paused:
                controller.pause()
        assert len([event for event in events if event["action"] == "seek"]) == 2
    finally:
        controller.close()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
def test_oversize_or_starved_read_ahead_preserves_audio():
    session = DecoderSession(MediaRef(MediaSource.URL, "https://example.test/audio", duration=900))
    session._buffer.extend(bytes(100 * BYTES_PER_FRAME))
    for target in (40, 240, -2):
        assert not session.wait_for_forward_audio(target, timeout=0)
        assert not session.skip_buffered_audio(target)
        assert session.position == 0 and len(session._buffer) == 100 * BYTES_PER_FRAME
        assert session._seek_ahead_bytes == 0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")
@pytest.mark.parametrize(
    ("seconds_per_tick", "target", "ready", "elapsed"),
    [(0, 9, False, 3), (1, 5, True, 6), (1, 30, False, 12)],
)
def test_read_ahead_requires_progress_and_caps_wait(monkeypatch, seconds_per_tick, target, ready, elapsed):
    session = playback.DecoderSession(MediaRef(MediaSource.URL, "https://example.test/audio", duration=120))
    clock = SimpleNamespace(now=0.0)
    block = bytes(seconds_per_tick * playback.SAMPLE_RATE * playback.BYTES_PER_FRAME)

    def advance(seconds):
        assert 0 < seconds <= 3 and clock.now < 12
        clock.now += min(1, seconds)
        session._buffer.extend(block)

    monkeypatch.setattr(playback, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(session._condition, "wait", advance)
    assert session.wait_for_forward_audio(target) is ready
    assert clock.now == elapsed
    assert session._seek_ahead_bytes == 0
