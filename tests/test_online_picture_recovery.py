"""Regression cases for a late first picture while the terminal audio clock advances."""
import sys
import threading
from unittest.mock import Mock, patch

import pytest

from beta import youtube_media
from mariana import video_window
from mariana.models import MediaRef, MediaSource
from mariana.sources import ResolverRegistry


@pytest.mark.parametrize("interruption", ["none", "pause", "backward"])
def test_delayed_picture_recovers_against_a_moving_clock(interruption):
    tk, timer = Mock(), Mock()
    root, canvas = tk.Tk.return_value, tk.Canvas.return_value
    canvas.winfo_width.return_value = canvas.winfo_height.return_value = 2
    canvas.create_image.return_value = "picture"
    canvas.create_text.return_value = "notice"
    inbox = Mock(ended=threading.Event())
    starts, visible = [], []
    duration = 90.0
    resumed = False
    now = 0.0
    position = 0.0
    source = "http://127.0.0.1:12345/" + "b" * 32 + "/media"

    def decoder(_, _source, start, size, *, online):
        assert online
        opened = now
        starts.append(start)
        instance = Mock(size=size, error=False, target=start)
        instance.start = start

        def advance(target):
            instance.target = target
            # First picture costs 900 ms. Then the decoder can sustain exactly 1x.
            stamp = min(target, start + now - opened - .9)
            if stamp < start:
                return None
            return stamp, bytes([int(stamp * 10) % 256] * 12)

        instance.advance.side_effect = advance
        return instance

    def play():
        nonlocal now, position, resumed
        for tick in range(90):
            now = tick / 10
            state = "playing"
            if resumed and interruption == "backward":
                position = round(position + .1, 3)
            elif resumed and interruption == "pause":
                state = "paused"
            else:
                position = now
                if len(starts) > 1 and interruption != "none":
                    resumed = True
                    if interruption == "backward":
                        position = .4
                    else:
                        state = "paused"
            timer.monotonic.return_value = now
            inbox.latest = {"source": source, "state": state, "position": position, "sampled_at": now,
                                "media_id": "track", "revision": 1, "online_duration_seconds": duration}
            callback = root.after.call_args.args[1] if root.after.called else root.after_idle.call_args.args[0]
            canvas.itemconfigure.reset_mock()
            callback()
            notices = [c.kwargs["text"] for c in canvas.itemconfigure.call_args_list if c.args == ("notice",)]
            visible.append(notices == [""])
        assert all(visible[-12:]), "Picture never settled at the requested audio position"
        assert 2 <= len(starts) <= 4
        if interruption == "backward":
            assert .4 < starts[-1] < 2
        if interruption == "pause":
            assert starts[-1] == pytest.approx(position)

    root.mainloop.side_effect = play
    with (patch.dict(sys.modules, {"tkinter": tk}), patch("PIL.ImageTk", create=True),
          patch.object(video_window, "Inbox", return_value=inbox), patch.object(video_window, "Decoder", decoder),
          patch.object(video_window, "time", timer), patch.object(video_window, "_event")):
        video_window.main(["--ffmpeg", "ffmpeg"])


@pytest.mark.parametrize("warm", [False, True])
@pytest.mark.parametrize("terminal, preview, expected", [
    (True, "video-only", "720p"), (False, "video-only", "4k"),
    (True, "muxed", "720p"), (False, "muxed", "4k"), (True, "absent", "4k"),
])
def test_youtube_picture_selection_in_terminal_and_desktop(monkeypatch, warm, terminal, preview, expected):
    from yt_dlp import YoutubeDL

    page = "https://www.youtube.com/watch?v=picture0001"
    rows = [{"protocol": "https", "vcodec": codec, "acodec": "none", "ext": ext, "height": height, "fps": fps,
                 "format_id": name, "url": "https://cdn.example/" + name}
            for name, height, fps, codec, ext in [("360p", 360, 25, "avc1", "mp4"),
                                                  ("720p", 720, 30, "avc1", "mp4"),
                                                  ("720p60", 720, 60, "vp9", "webm"),
                                                  ("4k", 2160, 60, "av01", "mp4")]]
    if preview == "absent":
        rows = rows[-1:]
    elif preview == "muxed":
        rows = rows[1:]
        rows[0].update(acodec="aac", fps=None)
    info = {"id": "picture0001", "duration": 120, "formats": rows}
    if warm:
        youtube_media._remember_available_picture(page, None, info)
    with YoutubeDL({"quiet": True}) as ydl:
        def extract(_url, **options):
            assert not warm, "The cached audio selection must supply the picture"
            candidates = ydl.build_format_selector(options["format"])(
                {"formats": rows, "has_merged_format": False, "incomplete_formats": False})
            return dict(info, **next(iter(candidates)))
        monkeypatch.setattr(youtube_media, "_playback_extract", extract)
        registry = ResolverRegistry()
        try:
            result = registry.resolve_video(MediaRef(MediaSource.YOUTUBE, page), terminal_picture=terminal)
            assert result.video.format_id == expected
        finally:
            registry.close()


def test_frame_queue_absorbs_a_short_read_stall_while_clock_moves(tmp_path):
    source = tmp_path / "clip.mp4"
    source.touch()
    stalled, release = threading.Event(), threading.Event()
    index = 0
    process = Mock()

    def read(count):
        nonlocal index
        if index == 6:
            stalled.set()
            if not release.wait(3):
                raise AssertionError("Test did not release the simulated decoder")
            return b""
        index += 1
        return bytes([index]) * count

    process.stdout.read.side_effect = read
    process.wait.return_value = 0
    with patch.object(video_window.subprocess, "Popen", return_value=process):
        decoder = video_window.Decoder("ffmpeg", str(source), 1., (2, 2))
        try:
            assert stalled.wait(2), "Decoder did not read ahead during pause"
            for i in range(6):
                stamp = 1. + i / video_window.FPS
                assert decoder.advance(stamp) == (stamp, bytes([i + 1]) * 12)
                assert decoder.advance(stamp) is None
        finally:
            release.set()
            decoder.close()
            decoder.thread.join(3)
        assert not decoder.thread.is_alive()
