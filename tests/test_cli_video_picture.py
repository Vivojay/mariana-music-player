import functools
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import video_window
from mariana.video_window import Clock, Decoder, PictureBudget, _input_protocols, _size


def remove_local_video_fixture(path: Path) -> None:
    """After FFmpeg joins, allow for a brief Windows sharing violation on the test input."""
    deadline = time.monotonic() + 2
    while True:
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError as error:
            if getattr(error, "winerror", None) != 32 or time.monotonic() >= deadline:
                raise
            time.sleep(.05)


class VideoFixtureCleanupTests(unittest.TestCase):
    def test_retries_sharing_violation_only(self):
        path = Mock(spec=Path)
        locked = PermissionError("in use")
        locked.winerror = 32
        path.unlink.side_effect = [locked, None]
        with patch(f"{__name__}.time") as clock:
            clock.monotonic.return_value = 10.0
            remove_local_video_fixture(path)
        clock.sleep.assert_called_once_with(.05)
        self.assertEqual(path.unlink.call_count, 2)
        path.unlink.side_effect = PermissionError("access denied")
        with self.assertRaisesRegex(PermissionError, "access denied"):
            remove_local_video_fixture(path)
        self.assertEqual(path.unlink.call_count, 3)

    def test_persistent_lock_is_reported(self):
        path = Mock(spec=Path)
        locked = PermissionError("still locked")
        locked.winerror = 32
        path.unlink.side_effect = locked
        with patch(f"{__name__}.time") as clock, self.assertRaisesRegex(PermissionError, "still locked"):
            clock.monotonic.side_effect = [10.0, 12.0]
            remove_local_video_fixture(path)
        path.unlink.assert_called_once_with(missing_ok=True)


class VideoClockTests(unittest.TestCase):
    def test_coalesced_audio_blocks_and_seek_after_a_heartbeat_gap(self):
        block = 1024 / 48_000  # DecoderSession.position advances on the output callback.
        for rate in (.8, 1., 2.):
            previous = Clock(6, 100, rate)
            for elapsed in (.098, .211, .867, 1.521, 1.627):
                position = 6 + int(elapsed / block) * block * rate
                clock = Clock(position, 100 + elapsed, rate)
                self.assertFalse(clock.jumped(previous), (rate, elapsed))
                self.assertAlmostEqual(clock.at(200), position + .4 * rate)
                previous = clock

            # After a lost heartbeat, even a seek back to the held display
            # position is a discontinuity relative to the advancing audio.
            when = previous.sampled_at + 1
            self.assertTrue(Clock(previous.at(when), when, rate).jumped(previous))
            self.assertTrue(Clock(previous.position + rate + .25, when, rate).jumped(previous))

    def test_pause_seek_and_delayed_heartbeat(self):
        clock = Clock.read({"state": "playing", "position": 6, "rate": 1.5, "sampled_at": 100}, 100.1)
        self.assertAlmostEqual(clock.at(100.2), 6.3)
        self.assertAlmostEqual(clock.at(103), 6.6)
        pause = Clock.read({"state": "paused", "position": 6.3, "sampled_at": 100.2}, 100.2)
        self.assertFalse(pause.jumped(clock))
        self.assertEqual(pause.at(300), 6.3)
        seek = Clock.read({"state": "paused", "position": 1.5, "sampled_at": 300}, 300)
        self.assertTrue(seek.jumped(pause))
        with self.assertRaises(ValueError):
            Clock.read({"state": "paused", "position": math.inf}, 100)

    def test_only_continuous_windows_may_keep_a_recent_frame(self):
        from mariana.video_window import _handoff_shift

        old = {"state": "playing", "media_id": "one", "revision": 2, "source": "a", "window_start": 0.0}
        new = dict(old, source="b", window_start=4.0)
        before, after = Clock(5.6, 10.0, 1), Clock(1.7, 10.1, 1)
        self.assertEqual(_handoff_shift(old, new, before, after), -4.0)
        for changes in ({"media_id": "two"}, {"revision": 3}, {"state": "paused"}, {"window_start": None}):
            self.assertIsNone(_handoff_shift(old, dict(new, **changes), before, after))
        self.assertIsNone(_handoff_shift(old, new, before, Clock(4.7, 10.1, 1)))

    def test_persistent_lag_reduces_frame_size_while_transient_lag_recovers(self):
        budget = PictureBudget()
        self.assertEqual(budget.limits(), (1920, 1080))
        self.assertEqual(_size(1920, 1080, budget.limits()), (1920, 1080))
        self.assertFalse(budget.needs_recovery(.6, 0))
        self.assertFalse(budget.needs_recovery(.03, .7))
        self.assertFalse(budget.needs_recovery(.6, 3))
        self.assertTrue(budget.needs_recovery(.8, 4.5))
        self.assertEqual(budget.limits(), (1280, 720))
        self.assertFalse(budget.needs_recovery(.8, 5))
        self.assertTrue(budget.needs_recovery(.8, 6.5))
        self.assertEqual(budget.limits(), (640, 360))
        self.assertEqual(_size(10000, 5000, (2560, 1440)), (2560, 1280))

    def test_stall_watchdog_requires_fresh_playing_clock_and_backs_off(self):
        recovery = video_window.PictureRecovery()
        self.assertFalse(recovery.due(20, False, False, 1))
        self.assertFalse(recovery.due(21, False, True, 1))
        self.assertTrue(recovery.due(23, False, True, 1))
        self.assertFalse(recovery.due(26, False, True, 23))
        self.assertTrue(recovery.due(29, False, True, 23))
        self.assertTrue(recovery.due(41, False, True, 29))
        self.assertFalse(recovery.due(80, False, True, 41))
        self.assertFalse(recovery.due(82, True, True, 41))
        self.assertFalse(recovery.due(85, True, True, 41))
        self.assertTrue(recovery.due(88, False, True, 41))

    def test_source_shape_and_working_size(self):
        url = "http://127.0.0.1:8484/" + "a_B-" * 8 + "/media"
        self.assertEqual(_input_protocols(url), "http,tcp")
        for source in (url + "?x", url.replace("127.0.0.1", "example.org"),
                       url.replace("8484", "65536"), "https://example.org/track", "pipe:0"):
            with self.assertRaises(ValueError):
                _input_protocols(source)
        self.assertEqual(_size(1920, 1080), (1280, 720))
        self.assertEqual(_size(801, 453), (800, 452))


class PictureRenderTests(unittest.TestCase):
    def test_slow_frames_seek_and_eof_through_window_ticks(self):
        # Drive the callbacks registered by main without a display or wall-clock sleeps.
        tk = Mock()
        root = tk.Tk.return_value
        canvas = tk.Canvas.return_value
        canvas.winfo_width.return_value = canvas.winfo_height.return_value = 2
        canvas.create_image.return_value = "picture"
        canvas.create_text.return_value = "notice"
        inbox = Mock(ended=threading.Event())
        timer = Mock()
        decoder = Mock(size=(2, 2), error=False, exhausted=False)
        raw = bytes(2 * 2 * 3)
        packet = None

        def advance(target):
            decoder.target = target
            return packet

        decoder.advance.side_effect = advance

        def tick(now, position, stamp, notice):
            nonlocal packet
            timer.monotonic.return_value = now
            inbox.latest = {"source": "fixture", "state": "playing", "position": position, "sampled_at": now}
            packet = None if stamp is None else (stamp, raw)
            canvas.itemconfigure.reset_mock()
            callback = root.after.call_args.args[1] if root.after.called else root.after_idle.call_args.args[0]
            callback()
            canvas.itemconfigure.assert_any_call("notice", text=notice, width=100)

        def playback():
            tick(0, 10, 10, "")
            tick(.75, 10.74, 10.50, "")  # Late, still inside the 300 ms limit.
            launch.assert_called_once()
            tick(.85, 10.85, 10.53, "Synchronizing…")
            canvas.itemconfigure.assert_any_call("picture", image="")
            tick(.95, 10.94, 10.70, "")
            tick(1.05, 3, None, "Synchronizing…")  # A real seek clears the old image immediately.
            self.assertEqual(launch.call_count, 2)
            canvas.itemconfigure.assert_any_call("picture", image="")
            tick(1.15, 3.1, 3.08, "")
            decoder.exhausted = True
            tick(1.46, 3.41, None, "Synchronizing…")
            canvas.itemconfigure.assert_any_call("picture", image="")
            tick(1.48, 3.36, None, "")  # A clock correction brings the final frame back within range.
            tick(5.48, 7.36, None, "Synchronizing…")
            launch.assert_called_with("ffmpeg", "fixture", 7.36, (2, 2))
            # No decoder output while the clock and paired viewer keep moving.
            decoder.exhausted = False
            before = launch.call_count
            for step in range(1, 33):
                tick(5.48 + step / 10, 7.36 + step / 10, None, "Synchronizing…")
            self.assertEqual(launch.call_count, before + 1)
            tick(8.78, 10.66, 10.65, "")

        root.mainloop.side_effect = playback
        with (patch.dict(sys.modules, {"tkinter": tk}), patch("PIL.ImageTk", create=True),
              patch.object(video_window, "Inbox", return_value=inbox),
              patch.object(video_window, "Decoder", return_value=decoder) as launch,
              patch.object(video_window, "time", timer), patch.object(video_window, "_event")):
            self.assertEqual(video_window.main(["--ffmpeg", "ffmpeg"]), 0)


@unittest.skipUnless(shutil.which("ffmpeg"), "Needs an FFmpeg executable")
class PictureDecoderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.video = self.directory / "Two scenes ü.mp4"
        self.ffmpeg = shutil.which("ffmpeg")
        subprocess.run([self.ffmpeg, "-nostdin", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=red:s=64x48:r=25:d=1",
                        "-f", "lavfi", "-i", "color=c=blue:s=64x48:r=25:d=1",
                        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-threads", "1",
                        "-c:v", "mpeg4", "-movflags", "+faststart", str(self.video)], check=True)

    def frame(self, decoder, position):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            packet = decoder.advance(position)
            if packet is not None and abs(packet[0] - position) < .03:
                return packet[1]
            self.assertFalse(decoder.error, "FFmpeg rejected the fixture")
            time.sleep(.01)
        self.fail("No synchronized frame")

    def exercise(self, source):
        decoder = Decoder(self.ffmpeg, source, .16, (64, 48))
        try:
            self.assertGreater(self.frame(decoder, .16)[0], 220)
            # A paused position holds indefinitely. Advance the same decoder
            # through the cut, then open a new decoder for a backward seek.
            time.sleep(.08)
            self.assertIsNone(decoder.advance(.16))
            self.assertGreater(self.frame(decoder, 1.32)[2], 220)
        finally:
            decoder.close()
            decoder.thread.join(3)
        self.assertFalse(decoder.thread.is_alive())
        decoder = Decoder(self.ffmpeg, source, .52, (64, 48))
        try:
            self.assertGreater(self.frame(decoder, .52)[0], 220)
        finally:
            decoder.close()
            decoder.thread.join(3)
        self.assertFalse(decoder.thread.is_alive())

    @unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("MARIANA_TEST_VIDEO_DISPLAY"),
                         "Needs a graphical desktop")
    def test_failed_picture_then_good_frame_and_eof_close(self):
        bad = self.directory / "broken.mp4"
        bad.write_bytes(b"not a video")
        child = subprocess.Popen([sys.executable, "-m", "mariana.video_window", "--ffmpeg", self.ffmpeg],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        events = queue.Queue()
        def read():
            for line in child.stdout:
                events.put(json.loads(line))
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        def send(path, media):
            child.stdin.write(json.dumps({"source": str(path), "media_id": media, "state": "paused", "position": .2}) + "\n")
            child.stdin.flush()
        def until(kind):
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                event = events.get(timeout=max(.01, deadline - time.monotonic()))
                if event["event"] == kind:
                    return event
            self.fail(f"Missing event {kind}")
        try:
            until("ready")
            send(bad, "first recording")
            self.assertFalse(until("error")["fatal"])
            send(self.video, "second recording")
            until("showing")
            child.stdin.close()
            until("closed")
            self.assertEqual(child.wait(timeout=3), 0)
        finally:
            child.kill()
            child.wait()
            reader.join(2)
            child.stdout.close()
            child.stdin.close()

    def test_clock_controls_local_frames(self):
        self.addCleanup(remove_local_video_fixture, self.video)
        self.exercise(str(self.video))

    def test_clock_controls_loopback_picture(self):
        token = "b" * 32
        directory = self.directory / token
        directory.mkdir()
        self.video.rename(directory / "media")
        class Handler(SimpleHTTPRequestHandler):
            def log_message(self, *_args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=self.directory))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.exercise(f"http://127.0.0.1:{server.server_port}/{token}/media")
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()
