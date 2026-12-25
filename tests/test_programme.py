"""Exercise the same authenticated route as Flow with silent, disposable input."""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from collections import deque
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import occasions, paired_picture
from mariana.broadcast import ProgramRing
from mariana.cli_video import _picture_sample
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.occasions import Occasion, _visual_day, device_calendar, visual_names
from mariana.programme import BATCH_BYTES, Programme, Stream, fragments
from mariana.public_session import allowed, permissions
from mariana.video import LocalVideo
from mariana.video_window import Decoder
from mariana.web_session import NativeSession
from tests.test_cli_video_picture import remove_local_video_fixture


class BannerTests(unittest.TestCase):
    def test_compact_and_full_greetings_keep_credit_and_reset_styles(self):
        import re

        day = date(2026, 12, 25)
        message, matches, code = occasions.occasion_greeting(day, country_setting="IN")
        for compact in (True, False):
            raw = occasions.banner_line(message, matches, code, compact=compact, styled=True)
            plain = occasions.banner_line(message, matches, code, compact=compact, styled=False)
            self.assertIn("\x1b[1;4mChristmas\x1b[0m", raw)
            self.assertIn("\x1b[3m", raw)
            self.assertTrue(raw.endswith("\x1b[0m"))
            self.assertEqual(re.sub(r"\x1b\[[0-9;]+m", "", raw), plain)
            self.assertEqual(plain.count("William Wordsworth"), 1)
            self.assertEqual(plain.count("\n"), int(not compact))
        self.assertIn("Wishing you a peaceful Christmas", plain)

    def test_themed_lines_and_reference_dates(self):
        lines = {item.name: occasions.occasion_verse(item.name)[0]
                 for item in (*occasions.INTERNATIONAL_OCCASIONS, *occasions.COUNTRY_OCCASIONS)}
        self.assertEqual(len(set(lines.values())), len(lines))
        self.assertNotIn(occasions.occasion_verse("Local Observance")[0], lines.values())
        self.assertEqual(occasions.occasion_verse("Deepavali"), occasions.occasion_verse("Diwali"))
        self.assertNotEqual(occasions.occasion_verse("Independence Day", "IN"),
                            occasions.occasion_verse("Independence Day", "US"))
        self.assertIn("quiet", occasions.occasion_verse("Memorial Day")[0])
        self.assertEqual(occasions.occasion_verse("New Year’s Day")[1], "Alfred Tennyson")
        items = (Occasion("Diwali", "Light", 11, 8, calendar="IN"), Occasion("Deepavali", "Light", 11, 8))
        text = occasions.banner_line("Diwali", items, "JP", compact=True, styled=False)
        self.assertIn("IN calendar", text)
        self.assertNotIn("Deepavali", text)
        self.assertIn("local dates may differ", text)

    def test_desktop_and_browser_have_independent_calendars(self):
        day = date(2026, 12, 25)
        host = occasions.desktop_verse({"banner": {"country": "JP"}}, current=day)
        self.assertEqual(set(host), {"label", "line", "poet"})
        self.assertEqual(host["poet"], "William Wordsworth")
        self.assertFalse(occasions.desktop_verse({"banner": {"occasion greetings": False}}, current=day))
        self.assertFalse(occasions.desktop_verse({"banner": {"country": "wrong"}}, current=day))
        query = f"day={date.today().isoformat()}&auto=0&region=IN"
        with patch.object(occasions, "_visual_day", return_value=("festival", ["Independence Day"])):
            result = device_calendar(query, {})
            self.assertEqual(result["verse"][1], "Rabindranath Tagore")

    def test_transcript_restyles_plain_text_without_control_codes(self):
        from prompt_toolkit.document import Document

        from mariana.terminal_player import _BannerLexer

        lines = ["ordinary", "♫ Christmas  Greeting ♫", "  Verse — author", "  ordinary"]
        render = _BannerLexer().lex_document(Document("\n".join(lines)))
        self.assertIn("underline", render(1)[0][0])
        self.assertIn("italic", render(2)[0][0])
        self.assertEqual(render(3), [("", "  ordinary")])
        self.assertEqual(render(4), [])
        for index, line in enumerate(lines):
            self.assertEqual("".join(part[1] for part in render(index)), line)


class ProgrammeTests(unittest.TestCase):
    def setUp(self):
        self.session = NativeSession(trusted=True, share_output=True)
        self.session.library = list
        self.token = self.session.request("pair", self.session.invite, {"library": True}, [])[1]["token"]
        self.engine = Mock()
        self.session.programme = Programme(lambda: self.engine, None, None)
        self.addCleanup(self.session.programme.close)

    def post(self, **kwargs):
        return self.session.request("programme", self.token, kwargs, [])

    def test_timed_ring_marks_exact_gaps_without_shifting_later_blocks(self):
        ring = ProgramRing(2, 4)
        ring.write(bytes(8 * 11), 11)
        self.assertEqual(ring.read_timed(0), (4, bytes(32)))
        with ring._lock:
            ring.write(bytes(8 * 7), 7)
        ring.write(bytes(8 * 3), 3)
        self.assertEqual(ring.read_timed(0), (0, bytes(24)))
        self.assertEqual(ring.read_timed(0), (7, bytes(24)))
        self.assertEqual(ring.read_timed(0), (0, None))
        ring.write(bytes(32), 4)
        ring.clear()
        ring.write(bytes(8), 1)
        self.assertEqual(ring.read_timed(0), (0, bytes(8)))

    def test_request_contract(self):
        self.assertTrue(allowed("programme", {}, permissions(["all"])))
        self.assertTrue(allowed("programme", {}, permissions(["listen"])))
        for name in ("view", "transport", "library"):
            self.assertFalse(allowed("programme", {}, permissions([name])))
        self.assertEqual(self.session.request("programme", "invalid", {}, [])[0], 403)
        self.assertEqual(self.post(path="private.mp4")[0], 400)
        self.assertEqual(self.post(stream="", index=-1, height=360, elapsed=0)[0], 400)
        self.assertEqual(self.post(stream="", index=False, height=720, elapsed=0)[0], 400)
        self.engine.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
        self.assertEqual(self.post(stream="", index=0, height=360, elapsed=0)[1]["phase"], "idle")
        self.assertEqual(self.post(stop=True)[0], 200)
        self.session._change_policy(False)
        self.assertEqual(self.post(stop=True)[0], 403)
        self.engine.add_program_sink.assert_not_called()

    def test_picture_changed_during_read_is_distinct_from_revocation(self):
        def switch(*_args):
            self.session.picture_revision += 1
            return 200, b"old picture"

        def deny(*_args):
            self.session._change_policy(False)
            return 200, b"private"

        with patch.object(self.session.programme, "read", side_effect=switch):
            self.assertEqual(self.post(), (409, {"phase": "changed"}))
        with patch.object(self.session.programme, "read", side_effect=deny):
            self.assertEqual(self.post()[0], 403)

    def test_backlog_batched_in_order_with_byte_and_permission_limits(self):
        stream = Stream.__new__(Stream)
        stream.picture = None
        stream.ready = threading.Condition()
        stream.event = threading.Event()
        stream.identity = "a"
        stream.failed = False
        stream.serial = 8
        stream.anchor = 12.0
        stream.speed = 1.0
        stream.buffer = deque((i, bytes([i])) for i in range(2, 8))
        self.assertEqual(stream.chunk(1, 0, 4), (409, {"phase": "expired"}))
        first = stream.chunk(2, 0, 4)
        header, content = first[1].split(b"\n", 1)
        self.assertEqual(json.loads(header)["next"], 6)
        self.assertEqual(content, bytes(range(2, 6)))
        self.assertEqual(stream.chunk(2, 0, 4), first)
        self.assertEqual(stream.chunk(6, 0, 4)[1].split(b"\n", 1)[1], bytes([6, 7]))
        self.assertEqual(stream.chunk(2, 0)[1].split(b"\n", 1)[1], bytes([2]))
        stream.buffer[1] = (3, bytes(BATCH_BYTES))
        self.assertEqual(json.loads(stream.chunk(2, 0, 4)[1].split(b"\n", 1)[0])["next"], 3)
        for batch in (None, -1, False, 0, 1.5, 5, "4"):
            self.assertEqual(self.post(stream="", index=0, height=720, elapsed=0, batch=batch)[0], 400)
        self.engine.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
        self.assertEqual(self.post(stream="", index=0, height=720, elapsed=0, batch=4)[1]["phase"], "idle")
        self.session._change_policy(False)
        self.assertEqual(self.post(stream="", index=0, height=720, elapsed=0, batch=4)[0], 403)

    def test_bounded_boxes(self):
        for payload in (b"!", b"\x00\x00\x00\x09mdat", b"\xff\xff\xff\xffmdat", b"\x00\x00\x00\x08moof"):
            with self.assertRaises(ValueError):
                list(fragments(io.BytesIO(payload)))

    def test_region_and_global(self):
        query = f"day={date.today().isoformat()}&auto=1&region=IN"
        with patch("mariana.occasions.validate_region"), patch("mariana.occasions._visual_day", return_value=("", [])):
            self.assertEqual(device_calendar(query, {"CF-IPCountry": "us"})["region"], "US")
            self.assertEqual(device_calendar(query.replace("auto=1", "auto=0"), {"CF-IPCountry": "US"})["region"], "IN")
            self.assertEqual(device_calendar(query, {"X-Forwarded-For": "ignored"})["origin"], "device")
            self.assertEqual(device_calendar(query + "&extra=1", {}), {})
        self.assertEqual(_visual_day(date(2026, 12, 25), "JP", None)[0], "winter")
        self.assertEqual(_visual_day(date(2026, 1, 1), "IN", None)[0], "lights")
        self.assertIn("Independence Day", _visual_day(date(2026, 7, 4), "US", None)[1])
        self.assertNotIn("Independence Day", _visual_day(date(2026, 7, 4), "IN", None)[1])
        matches = [Occasion("Easter", "", 4, 5, calendar="Western Christian")]
        self.assertEqual(visual_names(matches, "US"), ["Easter"])
        self.assertEqual(visual_names(matches, "JP"), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_one_timeline(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base).resolve(strict=True)
            path = folder / "fixture.mp4"
            # An interactive FFmpeg can exit successfully with a short file.
            # Verify the input independently before starting either viewer.
            seconds, fps = 20, 24
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={fps}",
                 "-frames:v", str(seconds * fps), "-c:v", "mpeg4", "-threads", "2", str(path)],
                stdin=subprocess.DEVNULL, check=True, timeout=20,
            )
            source_probe = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                 "stream=nb_read_packets,avg_frame_rate,duration:format=duration", "-of", "json", str(path)],
                stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10,
            )
            source_info = json.loads(source_probe.stdout)
            track = source_info["streams"][0]
            self.assertEqual(int(track["nb_read_packets"]), seconds * fps, source_info)
            self.assertEqual(track["avg_frame_rate"], f"{fps}/1", source_info)
            self.assertAlmostEqual(float(track["duration"]), seconds, delta=1 / fps, msg=source_info)
            source_duration = float(source_info["format"]["duration"])
            self.assertAlmostEqual(source_duration, seconds, delta=1 / fps, msg=source_info)
            media = MediaRef(MediaSource.LOCAL, str(path), duration=seconds)
            snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="track", position=2)
            self.engine.snapshot.return_value = snapshot
            halted = threading.Event()
            feeders = []

            def register(callback):
                def feed():
                    while not halted.wait(.02):
                        callback(bytes(480 * 8 * 4), 1920)

                worker = threading.Thread(target=feed, daemon=True)
                worker.start()
                feeders.append(worker)
                return halted.set

            self.engine.add_program_sink.side_effect = register
            paired_picture.show(self.session, folder / "frames", self.engine.snapshot, lambda tool: tool, media, "video")
            player = self.session.picture.player
            host = LocalVideo(folder / "host", self.engine.snapshot, Mock(), enabled=lambda: True,
                              local_viewer=lambda: "cli", executable=lambda tool: tool)
            decoder = None
            try:
                host.request("video")
                end = time.monotonic() + 25
                while not player.programme_input or not host.host_status().get("resource"):
                    self.assertLess(time.monotonic(), end)
                    time.sleep(.05)
                sample = _picture_sample(host.host_status(include_clock=True), folder / "host", time.monotonic())
                self.assertAlmostEqual(sample["online_duration_seconds"], source_duration, delta=1 / fps)
                decoder = Decoder("ffmpeg", sample["source"], 2, (160, 90), online=True)
                chunks = []
                key = ""
                while len(chunks) < 8:
                    self.assertLess(time.monotonic(), end)
                    reply = self.post(index=len(chunks), stream=key, height=720, elapsed=0)
                    self.assertEqual(reply[0], 200, str(reply)[:160])
                    if isinstance(reply[1], dict):
                        continue
                    meta, data = reply[1].split(b"\n", 1)
                    header = json.loads(meta)
                    self.assertTrue(header["video"])
                    self.assertEqual(header["index"], len(chunks))
                    if key:
                        self.assertEqual(header["stream"], key)
                    key = header["stream"]
                    chunks.append(data)
                    self.assertEqual(self.post(index=len(chunks) - 1, stream=key, height=720, elapsed=0), reply)
                burst = self.post(index=3, stream=key, height=720, elapsed=0, batch=4)
                metadata, joined = burst[1].split(b"\n", 1)
                self.assertEqual(json.loads(metadata)["next"], 7)
                self.assertEqual(joined, b"".join(chunks[3:7]))
                output = folder / "received.mp4"
                output.write_bytes(b"".join(chunks))
                probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                        "stream=codec_name,r_frame_rate,start_time,duration", "-of", "json", str(output)],
                                       capture_output=True, check=True, timeout=10)
                video, audio = json.loads(probe.stdout)["streams"]
                self.assertEqual((video["codec_name"], audio["codec_name"]), ("h264", "aac"))
                self.assertEqual(video["r_frame_rate"], "24/1")
                self.assertAlmostEqual(float(video["start_time"]), float(audio["start_time"]), delta=.045)
                self.assertGreater(float(video["duration"]), 2.)
                self.assertAlmostEqual(float(video["duration"]), float(audio["duration"]), delta=.075)
                while decoder.advance(2) is None:
                    self.assertFalse(decoder.error)
                    self.assertLess(time.monotonic(), end)
                    time.sleep(.02)
                self.engine.add_program_sink.assert_called_once()
                self.session._change_policy(False)
                self.assertTrue(halted.wait(3))
                self.assertEqual(host.host_status()["resource"], sample["source"])
                while decoder.advance(2.16) is None:
                    self.assertFalse(decoder.error)
                    self.assertLess(time.monotonic(), end)
                    time.sleep(.02)
                self.assertEqual(self.post(index=8, stream=key, height=720, elapsed=0)[0], 403)
            finally:
                halted.set()
                self.session.programme.close()
                if decoder:
                    decoder.close()
                    decoder.thread.join(3)
                host.close()
                player.close()
                for worker in feeders:
                    worker.join(3)
                    self.assertFalse(worker.is_alive(), "Synthetic audio feeder did not stop")
                if decoder:
                    self.assertFalse(decoder.thread.is_alive(), "FFmpeg picture decoder did not stop")
                remove_local_video_fixture(path)
