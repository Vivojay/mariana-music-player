"""A short-lived, authenticated player output for one paired browser.

Use one continuous encoder, one media timeline and a bounded queue of fragments.
The receiver supplies only a cursor and quality. Input comes from Mariana.
"""
from __future__ import annotations

import json
import secrets
import subprocess
import threading
import time
from collections import deque
from contextlib import suppress
from pathlib import Path

from .broadcast import ProgramRing
from .paired_picture import picture_controls
from .playback import CHANNELS, CREATE_NO_WINDOW, SAMPLE_RATE
from .room_mix import RoomRack
from .toolchain import find_tool_executable
from .video import _LOCAL_FORMATS, _REMOTE_FORMATS

LEVELS = {360: (640, 360, 20, "630k"), 720: (1280, 720, 30, "2800k"), 1080: (1920, 1080, 30, "6000k")}
ACTIVE = {"playing", "crossfading", "buffering"}
LIMIT = 4 * 1024 * 1024
# Let a lagging receiver retrieve up to two seconds with one authenticated
# round trip. Never wait for another fragment just to fill a batch.
MAX_BATCH = 4
BATCH_BYTES = 1536 * 1024
CACHE_BYTES = 16 * 1024 * 1024


def encoder_args(executable, source, point, speed, height):
    args = [executable, "-nostdin", "-loglevel", "error", "-probesize", "32", "-analyzeduration", "0",
            "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", "pipe:0"]
    if source is not None:
        local = isinstance(source, Path)
        width, height, fps, limit = LEVELS[height]
        filters = (f"fps='if(gt(source_fps,0),min(source_fps*{speed},{fps}),{fps})',"
                   f"scale='min(iw,{width})':'min(ih,{height})':force_original_aspect_ratio=decrease:"
                   "force_divisible_by=2,setsar=1")
        # Apply playback speed to presentation timestamps before cadence conversion.
        args += ["-protocol_whitelist", "file" if local else "http,tcp",
                 "-format_whitelist", _LOCAL_FORMATS if local else _REMOTE_FORMATS,
                 "-threads", "2", "-ss", str(max(0., point)), "-itsscale", str(1 / speed), "-i", str(source),
                 "-map", "1:V:0", "-vf", filters, "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                 "-threads", "2", "-pix_fmt", "yuv420p", "-profile:v", "main", "-level:v", "4.0", "-bf", "0",
                 "-crf", "20", "-maxrate", limit, "-bufsize", limit, "-sc_threshold", "0",
                 "-force_key_frames", "expr:gte(t,n_forced*1)", "-shortest"]
    return [*args, "-map", "0:a:0", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn",
            "-movflags", "+empty_moov+default_base_moof+frag_keyframe+skip_trailer",
            "-frag_duration", "500000", "-flush_packets", "1", "-f", "mp4", "pipe:1"]


def fragments(pipe):
    """Never depend on pipe reads or HTTP responses ending on box boundaries."""
    pending = bytearray()
    while header := pipe.read(8):
        size = int.from_bytes(header[:4], "big")
        if len(header) != 8 or size < 8 or size + len(pending) > LIMIT:
            raise ValueError("Invalid fragment")
        data = pipe.read(size - 8)
        if len(data) != size - 8:
            raise ValueError("Truncated fragment")
        pending.extend(header)
        pending.extend(data)
        if header[4:] in {b"moov", b"mdat"}:
            yield bytes(pending)
            pending.clear()
    if pending:
        raise ValueError("Incomplete output")


class Stream:
    def __init__(self, engine, rack, executable, snapshot, picture, lease, height):
        self.identity = secrets.token_hex(12)
        self.engine = engine
        self.rack = RoomRack(rack)
        self.picture = picture
        self.lease = lease
        self.height = height
        self.event = threading.Event()
        self.end_input = threading.Event()
        self.ready = threading.Condition()
        self.buffer = deque(maxlen=48)
        self.cached_bytes = 0
        self.serial = 0
        self.created = self.contact = time.monotonic()
        self.ring = ProgramRing(blocks=128)
        self.anchor = snapshot.position
        self.speed = snapshot.playback_rate
        self.key = self.signature(snapshot)
        self.offset = picture.player.status()["audio_offset_ms"] if picture else 0
        self.failed = False
        self.finished = False
        self.executable = executable
        threading.Thread(target=self.run, daemon=True, name="Mariana combined stream").start()

    @staticmethod
    def signature(sample):
        return sample.session_id, sample.audio_clock_id, id(sample.media), sample.playback_rate

    def close(self):
        self.event.set()
        with self.ready:
            self.ready.notify_all()

    def valid(self):
        if self.event.is_set() or time.monotonic() - self.contact > 12:
            return False
        if self.lease and (self.lease[1].is_set() or not self.lease[2]()):
            return False
        return self.signature(self.engine.snapshot()) == self.key

    def feed(self, pipe):
        try:
            debt = 0
            with pipe:
                while not self.event.is_set() and not self.end_input.is_set():
                    gap, block = self.ring.read_timed(.15)
                    if block and self.engine.snapshot().state in {"playing", "crossfading"}:
                        # Silence spans only missing PCM frames. Never trim the
                        # audio timeline or restart after unrelated old losses.
                        debt = max(0, debt - len(block) // (4 * CHANNELS * 10)) + gap
                        if debt > SAMPLE_RATE // 2:
                            self.failed = True
                            self.close()
                            return
                        if gap:
                            pipe.write(bytes(gap * CHANNELS * 4))
                        pipe.write(self.rack.process(block, True))
        except (OSError, ValueError):
            pass

    def collect(self, pipe):
        try:
            with pipe:
                for fragment in fragments(pipe):
                    with self.ready:
                        while self.buffer and (len(self.buffer) == self.buffer.maxlen
                                               or self.cached_bytes + len(fragment) > CACHE_BYTES):
                            self.cached_bytes -= len(self.buffer.popleft()[1])
                        self.buffer.append((self.serial, fragment))
                        self.cached_bytes += len(fragment)
                        self.serial += 1
                        self.ready.notify_all()
        except (OSError, ValueError):
            self.failed = True
        finally:
            self.finished = True

    def run(self):
        process = remove = None
        try:
            remove = self.engine.add_program_sink(self.ring.write)
            sample = self.engine.snapshot()
            if self.signature(sample) != self.key or self.event.is_set():
                return
            self.anchor = sample.position
            args = encoder_args(self.executable, self.lease[0] if self.lease else None,
                                self.anchor + self.offset / 1000, self.speed, self.height)
            process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
            threading.Thread(target=self.feed, args=(process.stdin,), daemon=True).start()
            threading.Thread(target=self.collect, args=(process.stdout,), daemon=True).start()
            while self.valid() and not self.finished:
                if self.serial < 2 and time.monotonic() - self.created > 15:
                    self.failed = True
                    break
                if self.engine.snapshot().state not in ACTIVE:
                    break
                self.event.wait(.1)
            if not self.event.is_set() and not self.finished and not self.failed:
                self.end_input.set()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(timeout=1)
            if self.finished and process.poll() not in (None, 0):
                self.failed = True
        except (OSError, ValueError, RuntimeError):
            self.failed = True
        finally:
            self.close()
            if process:
                with suppress(OSError, subprocess.TimeoutExpired):
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=2)
            if remove:
                remove()

    def chunk(self, cursor, elapsed, batch=1):
        with self.ready:
            self.contact = time.monotonic()
            self.ready.wait_for(lambda: self.serial > cursor or self.event.is_set(), timeout=.85)
            if self.failed:
                return 503, {"error": "Player output unavailable. Try a lower quality."}
            if self.buffer and cursor < self.buffer[0][0]:
                return 409, {"phase": "expired"}
            if self.serial <= cursor:
                return 200, {"phase": "ended" if self.finished else "waiting"}
            start = cursor - self.buffer[0][0]
            parts = [self.buffer[start][1]]
            size = len(parts[0])
            for i in range(start + 1, min(len(self.buffer), start + batch)):
                part = self.buffer[i][1]
                if size + len(part) > BATCH_BYTES:
                    break
                parts.append(part)
                size += len(part)
        blob = b"".join(parts)
        header = {"stream": self.identity, "index": cursor, "video": bool(self.picture),
                  "start": self.anchor, "speed": self.speed}
        if batch > 1:
            header["next"] = cursor + len(parts)
        if self.picture:
            header.update(projection(self.picture, self.anchor + elapsed * self.speed))
        return 200, json.dumps(header).encode() + b"\n" + blob, "application/octet-stream"


class Programme:
    def __init__(self, engine, rack, configured):
        self.engine = engine
        self.rack = rack
        self.configured = configured
        self.stream: Stream | None = None
        self.lock = threading.Lock()

    def close(self):
        with self.lock:
            self.stop()

    def stop(self):
        stream, self.stream = self.stream, None
        if stream:
            stream.close()
            if stream.picture:
                stream.picture.player.combined_until = 0.

    def read(self, data, picture):
        if set(data) == {"stop"} and data["stop"] is True:
            self.close()
            return 200, {"phase": "off"}
        cursor, quality, key = data.get("index"), data.get("height"), data.get("stream")
        elapsed = data.get("elapsed")
        batch = data.get("batch", 1)
        if (not isinstance(elapsed, (int, float)) or isinstance(elapsed, bool) or not 0 <= elapsed < 1_000_000
                or type(batch) is not int or not 1 <= batch <= MAX_BATCH
                or set(data) - {"batch"} != {"index", "height", "stream", "elapsed"}
                or type(cursor) is not int or not 0 <= cursor <= 10**8
                or type(quality) is not int or quality not in LEVELS or not isinstance(key, str) or len(key) > 24):
            return 400, {"error": "Invalid player request."}
        with self.lock:
            engine = self.engine()
            sample = engine.snapshot()
            if not sample.media or sample.state not in ACTIVE:
                self.stop()
                phase = "paused" if sample.state == "paused" else "idle"
                return 200, {"phase": phase}
            if sample.state == "buffering" and not self.stream:
                return 200, {"phase": "waiting"}
            lease = None
            if picture and picture.current():
                lease = picture.player.programme_input
                if not lease or lease[1].is_set() or not lease[2]():
                    picture = None
            else:
                picture = None
            stream = self.stream
            if stream and (stream.engine is not engine or stream.key != Stream.signature(sample)
                           or stream.picture is not picture or stream.lease is not lease
                           or (picture and (stream.height != quality or stream.offset != picture.player.status()["audio_offset_ms"]))):
                self.stop()
                stream = None
            if stream and time.monotonic() - stream.contact > 12:
                self.stop()
                return 409, {"phase": "expired"}
            if stream and stream.event.is_set() and not stream.failed and not stream.finished:
                self.stop()
                return 409, {"phase": "changed"}
            if stream and stream.failed:
                self.stop()
                return 503, {"error": "Output interrupted. Tap Listen here to retry."}
            if not stream:
                executable = find_tool_executable("ffmpeg", self.configured)
                if not executable:
                    return 503, {"error": "FFmpeg unavailable on the host."}
                stream = self.stream = Stream(engine, self.rack, executable, sample, picture, lease, quality)
            if picture:
                picture.player.combined_until = time.monotonic() + 12
            if key != stream.identity:
                cursor = 0
            if cursor > stream.serial:
                return 400, {"error": "Invalid cursor."}
        response = stream.chunk(cursor, elapsed, batch)
        with self.lock:
            if self.stream is not stream or stream.key != Stream.signature(engine.snapshot()):
                return 409, {"phase": "changed"}
            if response[0] != 200:
                self.stop()
            return response


def projection(picture, seconds):
    state = picture.player.status()
    cue = picture.player.programme_caption(seconds)
    return {"controls": picture_controls(state), "caption": cue}
