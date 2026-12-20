import http.client
import os
import socket
import struct
import threading
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import pytest

from mariana.cli_video import _picture_sample
from mariana.models import MediaRef, MediaSource, PlaybackState
from mariana.playback import DecoderSession, PlaybackController
from mariana.video import LocalVideo
from mariana.video_cache import CachedVideoProxy
from mariana.video_sources import VideoSourceError, VideoTrack
from mariana.video_window import Clock, Decoder, _handoff_shift


@pytest.fixture
def proxy():
    cache = Mock(track=VideoTrack("https://example.test/video"), total=32, mime="video/mp4")
    server = CachedVideoProxy(cache, threading.Event(), Mock())
    try:
        yield server
    finally:
        server.close()


@pytest.mark.parametrize("abort", [ConnectionResetError, ConnectionAbortedError, BrokenPipeError])
def test_local_client_can_close_before_sending_request_line(proxy, abort):
    handler_type = proxy.server.RequestHandlerClass
    handler = handler_type.__new__(handler_type)
    handler.rfile = Mock()
    handler.rfile.readline.side_effect = abort()
    handler.handle_one_request()
    assert handler.close_connection
    proxy.on_error.assert_not_called()


def test_unexpected_request_reader_errors_remain_visible(proxy):
    handler_type = proxy.server.RequestHandlerClass
    handler = handler_type.__new__(handler_type)
    handler.rfile = Mock()
    handler.rfile.readline.side_effect = RuntimeError("unexpected error")
    with pytest.raises(RuntimeError, match="unexpected error"):
        handler.handle_one_request()


def test_closed_picture_client_gets_no_second_response(proxy):
    handler = Mock(path=f"/{proxy.token}/media", headers={"Range": "bytes=0-3"})
    proxy.cache.block.return_value = b"clip"
    handler.end_headers.side_effect = ConnectionResetError()
    proxy.handle(handler, include_body=True)
    handler.send_response.assert_called_once_with(206)
    handler.send_error.assert_not_called()
    proxy.on_error.assert_not_called()
    handler.end_headers.side_effect = None
    proxy.handle(handler, include_body=True)
    handler.wfile.write.assert_called_once_with(b"clip")


@pytest.mark.parametrize("upstream", [ConnectionResetError(), VideoSourceError("source changed")])
def test_provider_error_before_first_block_still_returns_gateway_error(proxy, upstream):
    handler = Mock(path=f"/{proxy.token}/media", headers={})
    proxy.cache.block.side_effect = upstream
    proxy.handle(handler, include_body=True)
    handler.send_error.assert_called_once_with(502)
    if isinstance(upstream, VideoSourceError):
        proxy.on_error.assert_called_once_with(str(upstream))


def test_backend_decoder_identity_reaches_gui_and_distinguishes_real_seeks(tmp_path):
    item = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=picture0001", duration=20)
    controller = PlaybackController(output_factory=Mock())
    source = "http://127.0.0.1:12345/" + "b" * 32 + "/media"
    with patch("mariana.playback.find_executable", return_value="ffmpeg"):
        first, second = DecoderSession(item), DecoderSession(item, start_at=.55)
    controller._active = first
    controller._state = PlaybackState.PLAYING
    video = LocalVideo(tmp_path, controller.snapshot, lambda _: None, enabled=lambda: False)
    try:
        video._media = item
        video._state.update(state="ready", transport="source")
        video._resource = (video._generation, source)
        def clock(now):
            sample = _picture_sample(video.host_status(include_clock=True), tmp_path, now)
            return Clock.read(sample, now)
        a = clock(0.)
        first.frames_emitted = 24000
        b = clock(.25)  # Several audio blocks landed together.
        assert not b.jumped(a)
        with (patch.object(controller, "_new_session", return_value=second),
              patch.object(second, "start"), patch.object(second, "wait_for_buffer", return_value=True)):
            controller.seek(.55)
        assert video.status().get("audio_clock_id") is None
        c = clock(.30)  # A true seek lands exactly where extrapolation predicts.
        assert c.jumped(b)
        video._audio_offset_ms = -10
        assert clock(.31).jumped(c)
    finally:
        video.close()
        controller.close()


def test_old_clocks_still_detect_a_seek_and_new_window_never_reuses_old_timeline():
    a = Clock.read({"state": "playing", "position": 2.}, 10.)
    b = Clock.read({"state": "playing", "position": .3}, 10.1)
    assert b.jumped(a)
    before = {"state": "playing", "source": "a", "media_id": "m", "revision": 1, "window_start": 0.,
                  "audio_clock_id": "a" * 32, "position": 1.}
    after = dict(before, source="b", audio_clock_id="b" * 32, window_start=.5, position=.6)
    assert _handoff_shift(before, after, Clock.read(before, 10.), Clock.read(after, 10.1)) is None


def test_online_decoder_can_cover_a_gap_of_almost_a_second(tmp_path):
    source = tmp_path / "picture.mp4"
    source.touch()
    waiting, resume = threading.Event(), threading.Event()
    process = Mock()
    emitted = 0

    def read(count):
        nonlocal emitted
        if emitted == 24:
            waiting.set()
            if not resume.wait(3):
                raise AssertionError("Timed out waiting to finish the interrupted read")
            return b""
        emitted += 1
        return bytes([emitted]) * count

    process.stdout.read.side_effect = read
    process.wait.return_value = 0
    with patch("mariana.video_window.subprocess.Popen", return_value=process):
        decoder = Decoder("ffmpeg", str(source), .4, (2, 2), online=True)
        try:
            assert waiting.wait(2)
            for ix in range(24):
                position = .4 + ix / 25
                assert decoder.advance(position) == (position, bytes([ix + 1]) * 12)
        finally:
            resume.set()
            decoder.close()
            decoder.thread.join(3)
        assert not decoder.thread.is_alive()


def test_real_loopback_reader_can_disconnect_and_reopen_a_range(proxy):
    address = urlsplit(proxy.url)
    proxy.cache.block.return_value = b"clip"
    started, handled = threading.Event(), threading.Event()
    serve = proxy.server.process_request_thread

    def observe(*args):
        started.set()
        try:
            serve(*args)
        finally:
            handled.set()

    with (patch.object(proxy.server, "process_request_thread", observe),
          patch.object(proxy.server, "handle_error", wraps=proxy.server.handle_error) as errors):
        proxy.start()
        with socket.create_connection(proxy.server.server_address, timeout=3) as reader:
            assert started.wait(2)
            reader.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH" if os.name == "nt" else "ii", 1, 0))
        assert handled.wait(3)
        client = http.client.HTTPConnection(address.hostname, address.port, timeout=3)
        try:
            client.request("GET", address.path, headers={"Range": "bytes=0-3"})
            response = client.getresponse()
            assert (response.status, response.read()) == (206, b"clip")
        finally:
            client.close()
        errors.assert_not_called()
