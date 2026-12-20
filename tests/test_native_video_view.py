"""Offline geometry checks and a controlled Tk event loop for the terminal picture."""
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from mariana import video_window
from mariana.video_view import PictureNavigation, ViewTransform


class NativeViewTests(unittest.TestCase):
    def test_scale_limits_and_bounded_drag(self):
        unit = ViewTransform()
        self.assertIs(unit.step(0), unit)
        self.assertEqual(unit.pan(3, -2).step(-1), unit)
        view = unit.step(1)
        self.assertEqual(view.zoom, 1.25)
        self.assertEqual(view.pan(20, -10), ViewTransform(1.25, .125, -.125))
        for _ in range(20):
            view = view.step(1)
        self.assertEqual(view.zoom, 4)
        view = view.pan(-5, 8)
        self.assertEqual(view.source_box((640, 360)), (480, 0, 640, 90))
        self.assertEqual(view.source_box((320, 180)), (240, 0, 320, 45))
        for _ in range(20):
            view = view.step(-1)
        self.assertEqual(view, unit)

    def test_crop_and_detection_overlay_use_inverse_transforms(self):
        view = ViewTransform()
        for _ in range(8):
            for x, y in ((0, 0), (-4, -4), (4, 4), (.04, -.07)):
                shifted = view.pan(x, y)
                x0, y0, x1, y1 = shifted.source_box((800, 400))
                self.assertTrue(0 <= x0 < x1 <= 800 and 0 <= y0 < y1 <= 400)
                corners = shifted.project((x0 / 800, y0 / 400, x1 / 800, y1 / 400))
                for actual, expected in zip(corners, (0, 0, 1, 1), strict=True):
                    self.assertAlmostEqual(actual, expected)
            view = view.step(1)
        self.assertIsNone(view.project((0, 0, .1, .2)))
        self.assertIsNone(view.project((.4, .8, .6, 1)))
        self.assertEqual(view.project((0, 0, .5, .5)), (0, 0, .5, .5))

    def test_pointer_drag_release_wheel_and_keyboard(self):
        root, canvas = Mock(), Mock()
        root.tk.call.return_value = "x11"
        nav = PictureNavigation(root, canvas, lambda: (400, 200))
        mouse = dict(c.args for c in canvas.bind.call_args_list)
        keys = dict(c.args for c in root.bind.call_args_list)
        mouse["<Button-4>"](None)
        mouse["<Button-5>"](None)
        self.assertEqual(nav.view, ViewTransform())
        keys["<Key-equal>"](None)
        keys["<Key-plus>"](None)
        keys["<Key-minus>"](None)
        self.assertEqual(nav.view.zoom, 1.25)
        mouse["<ButtonPress-1>"](SimpleNamespace(x=10, y=30))
        mouse["<B1-Motion>"](SimpleNamespace(x=50, y=10))
        self.assertEqual(nav.view, ViewTransform(1.25, .1, -.1))
        mouse["<ButtonRelease-1>"](None)
        mouse["<B1-Motion>"](SimpleNamespace(x=0, y=0))
        self.assertEqual(nav.view, ViewTransform(1.25, .1, -.1))
        keys["<Key-0>"](None)
        self.assertEqual(nav.view, ViewTransform())
        mouse["<MouseWheel>"](SimpleNamespace(delta=120))
        mouse["<Double-Button-1>"](None)
        self.assertEqual(nav.view, ViewTransform())

    def test_paused_frame_redraw_does_not_restart_decoder_or_move_captions(self):
        tk, timer, detector, toolkit = Mock(), Mock(), Mock(), Mock()
        tk.TclError = RuntimeError
        root, canvas = tk.Tk.return_value, tk.Canvas.return_value
        root.tk.call.return_value = "win32"
        canvas.winfo_width.return_value = canvas.winfo_height.return_value = 16
        sample = {"state": "paused", "source": "track", "media_id": "one", "position": 0.0,
                  "caption": "Line", "detector": {"version": 1, "path": "local"}, "revision": 1}
        inbox = Mock(ended=threading.Event(), latest=sample)
        timer.monotonic.return_value = 1.0
        decoder = Mock(size=(16, 16), target=0., error=False, start=0.)
        image = Image.new("RGB", (16, 16), "navy")
        image.paste("white", (4, 4, 12, 12))
        decoder.advance.return_value = (0., image.tobytes())
        detector.snapshot.return_value = ("ready", None)

        def play():
            tick = root.after_idle.call_args.args[0]
            mouse = dict(c.args for c in canvas.bind.call_args_list)
            self.assertNotIn("<Button-4>", mouse)
            tick()
            initial = toolkit.PhotoImage.call_args.args[0]
            self.assertEqual(initial.tobytes(), image.tobytes())
            epoch = detector.offer.call_args.args[1]
            result = (epoch, 0., ((1, "center", .9, (.4, .4, .6, .6)), (2, "edge", .8, (0., 0., .06, .06))))
            detector.snapshot.return_value = ("ready", result)
            tick()
            self.assertEqual(canvas.create_rectangle.call_count, 2)
            decoder.advance.return_value = None
            for _ in range(8):
                mouse["<MouseWheel>"](SimpleNamespace(delta=120))
            tick()
            after = toolkit.PhotoImage.call_args.args[0]
            self.assertEqual(after.size, (16, 16))
            self.assertEqual(after.getpixel((0, 0)), (255, 255, 255))
            self.assertEqual(canvas.create_rectangle.call_count, 3)
            self.assertAlmostEqual(canvas.create_rectangle.call_args.args[0], 1.6)
            tick()
            self.assertEqual(toolkit.PhotoImage.call_count, 2)
            tk.Label.return_value.place.assert_called_once()
            decoder.close.assert_not_called()
            decoder.advance.assert_called_with(0.)
            decoder.advance.return_value = (0., image.tobytes())
            inbox.latest = dict(sample, source="next-piece", revision=2)
            tick()
            self.assertEqual(toolkit.PhotoImage.call_args.args[0].tobytes(), after.tobytes())
            inbox.latest = dict(sample, media_id="other")
            tick()
            self.assertEqual(toolkit.PhotoImage.call_args.args[0].tobytes(), initial.tobytes())

        root.mainloop.side_effect = play
        with (patch.dict(sys.modules, {"tkinter": tk}), patch("PIL.ImageTk", toolkit, create=True),
              patch.object(video_window, "Inbox", return_value=inbox), patch.object(video_window, "time", timer),
              patch.object(video_window, "LiveDetection", return_value=detector),
              patch.object(video_window, "Decoder", return_value=decoder), patch.object(video_window, "_event")):
            self.assertEqual(video_window.main(["--ffmpeg", "ffmpeg"]), 0)
