"""Offline tests of the native picture child, decoder and optional overlay lifecycle."""

import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from mariana import cli_video, video, video_detection, video_window
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.video_sources import VideoAccessExpired, VideoTrack, VideoTracks


class NativePicture(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.folder = Path(cache.name)
        self.host = cli_video.CliVideoWindow(cache=self.folder, video_status=Mock(), ffmpeg=lambda: "ffmpeg")

    def test_only_valid_resources_reach_the_picture_child(self):
        sample = {"state": "ready", "media_id": "recording", "position_seconds": 3, "transport": "source",
                  "resource": "http://127.0.0.1:9000/" + "x" * 32 + "/media", "online_duration_seconds": 10}

        def picture(**fields):
            return cli_video._picture_sample({**sample, **fields}, self.folder, 1.5)

        self.assertEqual(picture()["online_duration_seconds"], 10)
        self.assertIsNone(picture(position_seconds=float("nan"))["source"])
        self.assertIsNone(picture(resource="https://example.com/private")["source"])
        self.assertIsNone(picture(transport="window", handle="a" * 32, window_start_seconds=1,
                                  window_end_seconds=10)["source"])
        self.assertEqual(picture(state="error", error="x" * 512)["message"], "x" * 250)
        self.assertEqual(picture(state="preparing", stage="unknown")["message"], "Preparing video…")

    def test_start_failures_do_not_leave_an_open_window(self):
        self.host.allowed = lambda: False
        with self.assertRaisesRegex(cli_video.CliVideoError, "policy"):
            self.host.open()
        self.host.allowed = lambda: True
        self.host.ffmpeg = lambda: None
        with self.assertRaisesRegex(cli_video.CliVideoError, "FFmpeg"):
            self.host.open()
        self.host.ffmpeg = lambda: "ffmpeg"
        with (patch.object(cli_video.subprocess, "Popen", side_effect=OSError("private")),
              self.assertRaisesRegex(cli_video.CliVideoError, "separate")):
            self.host.open()
        self.host.configure_detector("detector.onnx")
        stalled = cli_video._Window(Mock(), ready=Mock())
        stalled.ready.wait.return_value = False
        with (patch.object(cli_video.subprocess, "Popen"), patch.object(cli_video.threading, "Thread"),
              patch.object(cli_video, "_Window", return_value=stalled), self.assertRaisesRegex(cli_video.CliVideoError, "time")):
            self.host.open()
        self.assertFalse(self.host.is_open)
        self.assertEqual(self.host.detector_status(), "loading")
        window = self.host._window
        window.finished = Mock()
        window.finished.wait.return_value = False
        self.host.close()
        window.process.kill.assert_called_once()
        self.assertEqual(self.host.detector_status(), "waiting")

    def events(self, *events):
        process = Mock()
        process.stdout = io.BytesIO(b"".join((entry if isinstance(entry, bytes) else json.dumps(entry).encode())
                                             + b"\n" for entry in events))
        window = self.host._window = cli_video._Window(process)
        self.host._events(window)
        self.assertTrue(window.stop.is_set() and window.ready.is_set())
        return window

    def test_event_pipe_filters_timing_and_detector_generation(self):
        self.host.configure_detector("local.onnx")
        window = self.events(
            {"event": "ready"}, {"event": "error", "code": "decoder", "fatal": False}, {"event": "showing"},
            {"event": "picture_timing", "revision": 3, "first_frame_ms": 8, "last_seek_ms": True, "stalls": -1},
            {"event": "unknown"}, {"event": "detector", "state": "ready", "version": 1},
            {"event": "detector", "state": "error", "version": 0}, {"event": "closed"})
        self.assertEqual(window.timing, {"revision": 3, "first_frame_ms": 8})
        self.assertTrue(window.started and window.manual)
        self.assertIsNone(window.error)
        self.assertEqual(self.host.detector_status(), "ready")
        for record in (b"x" * 2049, [], b"invalid"):
            self.assertIn("unexpectedly", self.events(record).error)
        stale = cli_video._Window(Mock(stdout=io.BytesIO(b'{"event":"ready"}\n')))
        stale.stop.set()
        self.host._events(stale)
        self.assertFalse(stale.started)
        self.host._fail(stale, "late")
        self.assertIsNone(stale.error)
        replaced = cli_video._Window(Mock())
        before = self.host.status()
        self.host._fail(replaced, "replaced")
        self.assertEqual(self.host.status(), before)

    def test_revoked_or_disconnected_picture_never_writes_a_sample(self):
        for policy, exited in (([True, False], None), ([True, True], None), ([True, True], 0)):
            process = Mock()
            process.stdin.write.side_effect = BrokenPipeError()
            process.poll.return_value = exited
            self.host.allowed = Mock(side_effect=policy)
            self.host.video_status.return_value = {"state": "off"}
            window = self.host._window = cli_video._Window(process, started=True)
            self.host._stream(window)
            self.assertTrue(window.finished.is_set())
            self.assertIsNone(self.host._window)
            if not policy[1]:
                process.stdin.write.assert_not_called()
            elif exited is None:
                self.assertIn("Lost", window.error)
            else:
                self.assertIsNone(window.error)

    def test_inbox_keeps_latest_valid_clock_and_reports_eof(self):
        for payload in (b'{"position":5}\n[]\n', b'{"position":5}\n', b'{"position":5}\n{bad\n'):
            inbox = video_window.Inbox()
            with patch.object(video_window.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload))):
                inbox.read()
            self.assertEqual(inbox.latest, {"position": 5})
            self.assertTrue(inbox.ended.is_set())

    def test_decoder_closes_on_incomplete_process_or_cancelled_launch(self):
        source = self.folder / "sample.mp4"
        source.touch()
        with patch.object(video_window.threading, "Thread"):
            decoder = video_window.Decoder("ffmpeg", str(source), 0, (2, 2))
        with patch.object(video_window.subprocess, "Popen", return_value=Mock(stdout=None)) as launch:
            decoder._decode("ffmpeg", str(source))
            self.assertTrue(decoder.error)
            launch.return_value.kill.assert_called_once()
            decoder.close()
            launch.return_value = Mock()
            decoder._decode("ffmpeg", str(source))
            launch.return_value.stdout.read.assert_not_called()
            launch.return_value.stdout.close.assert_called_once()
            launch.side_effect = OSError()
            decoder._decode("ffmpeg", str(source))
            self.assertIsNone(decoder.process)

    def test_gui_tracks_seek_filter_caption_and_detection_updates(self):
        tk, timer = Mock(), Mock()
        tk.TclError = RuntimeError
        root, canvas = tk.Tk.return_value, tk.Canvas.return_value
        inbox = Mock(ended=threading.Event(), latest=None)
        decoder = Mock(size=(2, 2), target=0., error=False, start=0.)
        detector = Mock()
        detector.snapshot.return_value = ("ready", None)
        canvas.winfo_width.return_value = canvas.winfo_height.return_value = 1
        position = 0.
        timer.monotonic.return_value = 1.
        sample = {"state": "paused", "position": 0., "source": "track", "media_id": "one", "revision": 1,
                  "caption": "line", "filter": {"preset": "threshold", "threshold": 38},
                  "detector": {"version": 1, "path": "model"}}

        def play():
            mapped = root.bind.call_args.args[1]
            mapped(SimpleNamespace(widget=canvas))
            root.lift.assert_not_called()
            mapped(SimpleNamespace(widget=root))
            root.lift.assert_called_once()
            tick = root.after_idle.call_args.args[0]
            tick()
            canvas.winfo_width.return_value = canvas.winfo_height.return_value = 4
            tick()
            inbox.latest = sample
            decoder.advance.return_value = (position, bytes(12))
            tick()
            tk.Label.return_value.place.assert_called_once()
            epoch = detector.offer.call_args.args[1]
            result = (epoch, position, ((0, "person", .8, (.1, .2, .5, .6)),))
            detector.snapshot.return_value = ("ready", result)
            timer.monotonic.return_value += 1
            tick()
            canvas.create_rectangle.assert_called_once()
            tick()
            canvas.create_rectangle.assert_called_once()
            inbox.latest = dict(sample, position=1., caption="", filter={"preset": "bad"}, detector={"version": 1, "path": 2})
            decoder.advance.return_value = (1., bytes(12))
            detector.offer.return_value = False
            tick()
            canvas.create_rectangle.assert_called_once()
            decoder.error = True
            inbox.latest = dict(sample, media_id="two", detector={"version": 2, "path": None})
            detector.snapshot.return_value = ("off", None)
            tick()
            detector.select.assert_called_with(2, None)
            inbox.latest = {"state": "idle", "position": 0.}
            tick()
            tick()
            self.assertTrue(decoder.close.called)
            inbox.ended.set()
            tick()
            root.destroy.assert_called_once()

        root.mainloop.side_effect = play
        with (patch.dict(sys.modules, {"tkinter": tk}), patch("PIL.ImageTk", create=True),
              patch.object(video_window, "Inbox", return_value=inbox), patch.object(video_window, "time", timer),
              patch.object(video_window, "LiveDetection", return_value=detector),
              patch.object(video_window, "Decoder", return_value=decoder), patch.object(video_window, "_event") as event):
            self.assertEqual(video_window.main(["--ffmpeg", "ffmpeg"]), 0)
            event.assert_any_call("detector", version=2, state="off")
            event.assert_any_call("closed")
        detector.close.assert_called_once()


class OptionalDetector(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.model = Path(temp.name) / "sample.onnx"
        self.model.write_bytes(b"test")
        self.session = Mock()
        self.source = SimpleNamespace(name="data", type="tensor(float)", shape=[1, 3, 160, 160])
        self.session.get_inputs.return_value = [self.source]
        self.session.get_modelmeta.return_value.custom_metadata_map = {"names": "['face', 'tree']"}

    def test_only_bounded_local_models_and_printable_names(self):
        self.assertEqual(video_detection.model_path(self.model), self.model.resolve())
        self.model.write_bytes(b"")
        with self.assertRaises(ValueError):
            video_detection.model_path(self.model)
        for item in (None, "x" * 20000, "broken(", "8", "{-1:'x', 500: 'y'}"):
            self.assertEqual(video_detection._names(item), {})
        self.assertEqual(video_detection._names("['ok', '', 'bad\\nlabel']"), {0: "ok"})
        for shape in ([1, 1, 160, 160], [1, 3, 0, 160]):
            self.source.shape = shape
            with self.assertRaises(ValueError):
                video_detection.YoloDetector(self.model, session=self.session)

    def test_raw_detections_stay_bounded_and_skip_invalid_boxes(self):
        runtime = Mock()
        runtime.InferenceSession.return_value = self.session
        with patch.dict(sys.modules, {"onnxruntime": runtime}):
            detector = video_detection.YoloDetector(self.model)
        self.assertEqual(runtime.InferenceSession.call_args.kwargs["providers"], ["CPUExecutionProvider"])
        image = Image.new("RGB", (160, 160))
        for bad in ([], [np.zeros((3, 2, 1))]):
            self.session.run.return_value = bad
            with self.assertRaises(ValueError):
                detector.detect(image)
        boxes = [[float("nan"), 1, 4, 4, 1], [0, 0, -1, 2, 1], [200, 20, 1, 1, 1]]
        boxes.extend([[5 + (i % 10) * 10, 5 + (i // 10) * 10, 4, 4, .95] for i in range(45)])
        self.session.run.return_value = [np.array(boxes).T[None]]
        results = detector.detect(image)
        self.assertEqual(len(results), 36)
        self.assertEqual(results[0][1], "face")

    def test_detector_resets_old_results_and_releases_its_worker(self):
        detector = Mock()
        blocked, release = threading.Event(), threading.Event()

        def detect(frame):
            if frame == "delayed":
                blocked.set()
                release.wait(4)
            if frame == "invalid":
                raise ValueError
            return (frame,)

        detector.detect.side_effect = detect
        with patch.object(video_detection, "YoloDetector", return_value=detector):
            worker = video_detection.LiveDetection()

            def wait_for(predicate):
                with worker.condition:
                    self.assertTrue(worker.condition.wait_for(predicate, 3))

            try:
                worker.select(0, None)
                self.assertFalse(worker.offer("before", 0, 0))
                worker.select(1, str(self.model))
                wait_for(lambda: worker.state == "ready")
                self.assertTrue(worker.offer("current", 1, 3))
                wait_for(lambda: worker.result is not None)
                self.assertEqual(worker.snapshot(), ("ready", (1, 3, ("current",))))
                self.assertTrue(worker.offer("delayed", 1, 4))
                self.assertTrue(blocked.wait(3))
                worker.select(2, None)
                release.set()
                worker.select(3, str(self.model))
                wait_for(lambda: worker.state == "ready")
                self.assertIsNone(worker.snapshot()[1])
                self.assertTrue(worker.offer("invalid", 3, 5))
                wait_for(lambda: worker.state == "error")
            finally:
                release.set()
                worker.close()
                worker.worker.join(3)
            self.assertFalse(worker.worker.is_alive())
            self.assertFalse(worker.offer("late", 3, 6))
            self.assertEqual(worker.snapshot(), ("off", None))


class MediaLifecycle(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.media = MediaRef(MediaSource.YOUTUBE, "private", duration=60.)
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media)
        self.video = video.LocalVideo(self.folder, lambda: self.snapshot, Mock(), executable=lambda name: name,
                                      resolve_video=Mock(), local_viewer=lambda: "electron", enabled=lambda: True)
        self.addCleanup(self.video.close)
        self.track = VideoTrack("private", codec="h264", container="mp4")
        self.tracks = VideoTracks(self.track, duration=60)
        self.cancel = threading.Event()

    def test_browser_intent_is_respected_on_async_commit_and_native_reopen(self):
        audio = MediaRef(MediaSource.LOCAL, "song", resolver_data={"has_video_track": False})
        self.assertEqual(video.default_presentation(audio), "audio")
        clip = MediaRef(MediaSource.LOCAL, "clip", resolver_data={"has_video_track": True})
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=clip)
        self.video.expect(clip, "video", controller_only=True)
        thread = threading.Thread(target=self.video.activate, args=(clip, None))
        thread.start()
        thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertFalse(self.video.auto_open_local(clip))
        self.assertEqual(self.video.status()["state"], "off")
        self.video.expect(clip, "auto")
        self.assertTrue(self.video.auto_open_local(clip))
        self.video._caption_discovery = "loading"
        self.video.request("audio")
        self.assertEqual(self.video._caption_discovery, "idle")
        with self.assertRaises(video.VideoUnavailable):
            self.video.read_window("obsolete")
        with self.assertRaises(video.VideoUnavailable):
            self.video.configure_filter("off", expected_media=audio)
        self.video._preparing(0, "Obsolete")
        self.assertNotIn("stage", self.video.status())

    def test_stale_transcodes_never_reach_disk_or_viewer(self):
        service = self.video
        source = self.folder / "clip.mp4"
        with patch.object(service, "_encode_window") as encode:
            service._windows(source, self.media, 60., 1, self.cancel, lambda: True)
            encode.assert_not_called()
        with patch.object(video, "LocalFileProxy") as proxy:
            self.assertTrue(service._local_original(source, self.media, 60., "h264", 1, self.cancel))
            proxy.return_value.close.assert_called_once()
        self.assertIsNone(service._resource)
        self.cancel.clear()
        service.snapshot = Mock(side_effect=[self.snapshot, PlaybackSnapshot(PlaybackState.IDLE)])
        self.cancel = Mock()
        self.cancel.is_set.return_value = self.cancel.wait.return_value = False
        with patch.object(video, "LocalFileProxy") as proxy, patch.object(service, "_emit"):
            self.assertTrue(service._local_original(source, self.media, 60., "h264", 0, self.cancel))
            proxy.return_value.close.assert_called_once()
        self.cancel.set.assert_called_once()

    def test_encoding_timeout_releases_child_process(self):
        process = Mock()
        process.poll.return_value = None
        self.cancel = Mock()
        self.cancel.wait.return_value = False
        with (patch.object(video.subprocess, "Popen", return_value=process), patch.object(self.video, "_window_cache"),
              patch.object(video, "time", Mock(monotonic=Mock(side_effect=[1., 32.]))),
              self.assertRaisesRegex(video.VideoUnavailable, "time")):
            self.video._encode_window("source", self.folder / "clip.mp4", 0, 5, self.cancel, lambda: True)
        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=2)

    def source(self, tracks):
        self.video._youtube_source(self.media, None, 0, self.cancel, selection=tracks)

    def test_invalid_cancelled_or_expired_tracks_never_start_proxy(self):
        with patch.object(video, "CachedVideoProxy") as proxy, patch.object(video, "VideoByteCache") as cache:
            for tracks in (VideoTracks(self.track, duration=0),
                           VideoTracks(VideoTrack("private", container="unsupported"), duration=60)):
                with self.assertRaises(video.VideoUnavailable):
                    self.source(tracks)
            self.cancel.set()
            self.source(self.tracks)
            cache.assert_not_called()
            self.cancel.clear()
            cache.return_value.bind.side_effect = VideoAccessExpired()
            with self.assertRaises(VideoAccessExpired):
                self.source(self.tracks)
            cache.return_value.bind.side_effect = lambda *_: self.cancel.set()
            self.source(self.tracks)
            proxy.assert_not_called()

    def test_incompatible_tracks_and_late_inspection_close_proxy(self):
        with (patch.object(video, "CachedVideoProxy") as proxy, patch.object(video, "VideoByteCache"),
              patch.object(self.video, "_inspect") as inspect):
            inspect.return_value = ("vp8", 60.)
            with self.assertRaises(video._WindowRequired):
                self.source(self.tracks)
            inspect.return_value = ("h264", 12.)
            with self.assertRaisesRegex(video.VideoUnavailable, "duration differs"):
                self.source(self.tracks)

            def cancelled(*args, **kwargs):
                self.cancel.set()
                return "h264", 60.

            inspect.side_effect = cancelled
            self.source(self.tracks)
            self.assertEqual(proxy.return_value.close.call_count, 3)
            self.assertIsNone(self.video._resource)

    def test_prefetch_cache_expires_then_publication_stops_on_idle(self):
        with (patch.object(video, "CachedVideoProxy") as proxy, patch.object(video, "VideoByteCache") as cache,
              patch.object(self.video, "_inspect", return_value=("h264", 60.)), patch.object(self.video, "_emit")):
            def prefetch(*_):
                self.snapshot = PlaybackSnapshot(PlaybackState.IDLE)
                return True

            cache.return_value.prefetch_next.side_effect = prefetch
            cache.return_value.expired.return_value = True
            self.source(self.tracks)
            cache.return_value.clear.assert_called_once()
            proxy.return_value.close.assert_called_once()
            generation = self.video._generation
            on_error = proxy.call_args.args[2]
            self.video.request("audio")
            on_error("old")
            self.assertEqual(self.video._generation, generation + 1)
            self.assertEqual(self.video.status()["state"], "off")

    def test_cleanup_keeps_in_use_files_and_manual_captions(self):
        path = self.folder / "in-use.mp4"
        self.video._owned.add(path)
        with patch.object(self.video._window_cache, "remove", return_value=False):
            self.video._remove(path)
            self.assertIn(path, self.video._owned)
        self.video._owned.clear()
        self.video._media = self.media
        self.video._caption_discovery = "manual"
        self.video._caption_tracks = (Mock(),)
        self.video._publish_provider_captions(self.tracks, self.media, 0, self.cancel)
        self.assertEqual(self.video._caption_discovery, "manual")
        self.video._caption_workers.add(threading.current_thread())
        self.video.close()
        self.assertEqual(self.video.status()["state"], "off")
