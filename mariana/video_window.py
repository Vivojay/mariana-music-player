"""Muted, independently closable picture window driven by Mariana's playback clock."""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .video_detection import LiveDetection
from .video_filters import DEFAULT as DEFAULT_FILTER
from .video_filters import filter_image, parse_filter
from .video_view import PictureNavigation

FPS = 25
MAX_FRAME_LAG = .30
MAX_FRAME_LEAD = .18
MAX_SEQUENTIAL_ADVANCE = 2.0
# CachedVideoProxy creates its token with secrets.token_urlsafe(24).
_PROXY = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/[A-Za-z0-9_-]{32}/media")


def _input_protocols(source):
    match = _PROXY.fullmatch(source)
    if match and int(match[1]) <= 65535:
        return "http,tcp"
    if "://" not in source and Path(source).is_absolute() and Path(source).is_file():
        return "file"
    raise ValueError("Unavailable picture source")


def _size(width, height, limits=(1280, 720)):
    scale = min(1.0, limits[0] / max(1, width), limits[1] / max(1, height))
    return max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)


def _event(event, **kwargs):
    with contextlib.suppress(BrokenPipeError, OSError):
        print(json.dumps({"event": event, **kwargs}, ensure_ascii=True), flush=True)


@dataclass(frozen=True)
class Clock:
    position: float
    sampled_at: float
    rate: float
    timeline: tuple[str, int] | None = None

    @classmethod
    def read(cls, sample, now):
        position = float(sample["position"])
        when = float(sample.get("sampled_at", now))
        speed = float(sample.get("rate", 1))
        if not all(map(math.isfinite, (position, when, speed))):
            raise ValueError("Invalid clock")
        clock_id, offset = sample.get("audio_clock_id"), sample.get("audio_offset_ms", 0)
        timeline = (clock_id, offset) if isinstance(clock_id, str) and type(offset) is int else None
        return cls(max(0., position), min(now, when), max(0., speed) if sample["state"] == "playing" else 0., timeline)

    def at(self, now):
        # Hold the last authoritative clock if the host stops sending heartbeats.
        return self.position + min(.4, max(0., now - self.sampled_at)) * self.rate

    def jumped(self, previous):
        if self.timeline is not None and previous.timeline is not None:
            # Output callbacks can arrive in bursts. A decoder clock advances
            # monotonically between seeks, regardless of heartbeat spacing.
            return self.timeline != previous.timeline or self.position + .5 / FPS < previous.position
        # Two audio samples can span missed heartbeats. Only the display
        # extrapolation is capped. Audio can advance throughout that interval.
        elapsed = max(0., self.sampled_at - previous.sampled_at)
        expected = previous.position + elapsed * previous.rate
        tolerance = .14 if previous.rate else .5 / FPS
        return abs(self.position - expected) > tolerance


def _handoff_shift(previous, current, old_clock, new_clock):
    """Translate a frame stamp only for continuous playback between two cached windows."""
    if (previous is None or old_clock is None or previous.get("state") != "playing"
            or current.get("state") != "playing" or not current.get("media_id")
            or old_clock.timeline != new_clock.timeline
            or previous.get("media_id") != current["media_id"]
            or previous.get("revision") != current.get("revision")
            or previous.get("source") == current.get("source")):
        return None
    old_start, new_start = previous.get("window_start"), current.get("window_start")
    if old_start is None or new_start is None:
        return None
    shift = old_start - new_start
    translated = Clock(old_clock.position + shift, old_clock.sampled_at, old_clock.rate)
    return None if new_clock.jumped(translated) else shift


class PictureTiming:
    """Time until a displayed frame, per playback revision, using the viewer's monotonic clock."""

    def __init__(self, start):
        self.start = start
        self.first_ms = None
        self.seek_start = None
        self.seek_ms = None
        self.gap_start = None
        self.stalls = 0
        self.decoder_starts = 0
        self.reported_starts = 0

    def seek(self, now):
        self.seek_start = now
        self.gap_start = None

    def sample(self, now, *, visible, advancing):
        changed = self.reported_starts != self.decoder_starts
        self.reported_starts = self.decoder_starts
        if visible:
            if self.first_ms is None:
                self.first_ms = round(1000 * (now - self.start))
                changed = True
            if self.seek_start is not None:
                self.seek_ms = round(1000 * (now - self.seek_start))
                self.seek_start = None
                changed = True
        if visible or not advancing or self.first_ms is None or self.seek_start is not None:
            self.gap_start = None
        elif self.gap_start is None:
            self.gap_start = now
        elif now - self.gap_start >= .5:
            self.stalls += 1
            self.gap_start = math.inf
            changed = True
        return changed


class PictureBudget:
    """Reduce decode cost when successive delivered frames cannot keep pace with audio."""
    def __init__(self):
        self.level = 0
        self.behind_since = None

    def limits(self):
        return ((1920, 1080), (1280, 720), (640, 360), (320, 180))[self.level]

    def needs_recovery(self, delay, now, *, can_rejoin=False):
        if delay <= MAX_FRAME_LAG:
            self.behind_since = None
        elif self.behind_since is None:
            self.behind_since = now
        elif (self.level < 3 or can_rejoin) and now - self.behind_since >= 1.25:
            self.level = min(3, self.level + 1)
            self.behind_since = None
            return True
        return False


class PictureRecovery:
    """Restart only the picture decoder after a sustained absence of usable frames."""
    def __init__(self):
        self.last_good = None
        self.attempts = 0
        self.stable_since = None

    def due(self, now, visible, advancing, opened):
        if visible:
            self.last_good = now
            if self.stable_since is None:
                self.stable_since = now
            elif now - self.stable_since > 2:
                self.attempts = 0
            return False
        self.stable_since = None
        if not advancing:
            self.last_good = now
            return False
        if self.attempts >= 3 or now - max(opened, self.last_good or opened) < 3 * 2**self.attempts:
            return False
        self.attempts += 1
        self.last_good = now
        return True


class Decoder:
    """Decode a short bounded runway and present only frames due on the audio clock."""
    def __init__(self, executable, source, start, size: tuple[int, int], *, online=False):
        self.size = size
        self.start = start
        self.target = start
        self.condition = threading.Condition()
        self.process = None
        self.closed = False
        self.error = False
        self.exhausted = False
        self.frames: deque[tuple[float, bytes]] = deque()
        max_frames, max_mib = (32, 64) if online else (12, 16)
        self.capacity = max(1, min(max_frames, (max_mib * 1024 * 1024) // (size[0] * size[1] * 3)))
        self.thread = threading.Thread(target=self._decode, args=(executable, source), daemon=True)
        self.thread.start()

    def advance(self, target):
        with self.condition:
            self.target = target
            frame = None
            while self.frames and self.frames[0][0] <= target + .5 / FPS:
                frame = self.frames.popleft()
            self.condition.notify()
            return frame

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify()
            if self.process is not None:
                self.process.kill()

    def _decode(self, executable, source):
        width, height = self.size
        process = None
        output = None
        try:
            protocols = _input_protocols(source)
            filters = (f"fps={FPS}:start_time=0,scale=w='min({width},max(1,round({height}*dar)))':"
                       f"h='min({height},max(1,round({width}/dar)))',setsar=1,"
                       f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
            args = [executable, "-nostdin", "-hide_banner", "-loglevel", "error", "-protocol_whitelist",
                    protocols, "-format_whitelist", "mov,mp4,matroska,webm", "-ss", f"{self.start:.6f}",
                    "-threads", "2", "-i", source, "-map", "0:V:0", "-an", "-sn", "-dn", "-filter_threads", "1",
                    "-vf", filters, "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
            # The only network endpoint is Mariana's own range server. Never route its
            # capability through a proxy configured for unrelated Internet traffic.
            env = dict(os.environ, no_proxy="127.0.0.1", NO_PROXY="127.0.0.1")
            process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, env=env,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            output = process.stdout
            if output is None:
                raise OSError("FFmpeg picture output is unavailable.")
            with self.condition:
                if self.closed:
                    return
                self.process = process
            count = width * height * 3
            index = 0
            while True:
                raw = output.read(count)
                if len(raw) != count:
                    self.error = process.wait() != 0 or index == 0
                    self.exhausted = True
                    return
                stamp = self.start + index / FPS
                with self.condition:
                    self.condition.wait_for(lambda: self.closed or len(self.frames) < self.capacity)
                    if self.closed:
                        return
                    self.frames.append((stamp, raw))
                index += 1
        except (OSError, ValueError):
            self.error = True
        finally:
            if process is not None:
                process.kill()
                if output is not None:
                    output.close()
                process.wait()
            with self.condition:
                self.process = None


class Inbox:
    def __init__(self):
        self.latest = None
        self.ended = threading.Event()

    def read(self):
        try:
            for line in sys.stdin.buffer:
                sample = json.loads(line)
                if not isinstance(sample, dict):
                    break
                self.latest = sample
        except (OSError, UnicodeError, ValueError):
            pass
        finally:
            self.ended.set()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", required=True)
    args = parser.parse_args(argv)
    try:
        import tkinter as tk

        from PIL import Image, ImageTk
    except ImportError:
        _event("error", code="dependency", message="The video window needs Tk and Pillow.", fatal=True)
        return 1
    try:
        root = tk.Tk()
    except tk.TclError:
        _event("error", code="display", message="No graphical display is available.", fatal=True)
        return 1

    root.title("Mariana Video")
    root.geometry("800x450")
    compact = False
    if hasattr(root, "attributes"):
        root.attributes("-topmost", True)
        root.bind("<Control-Shift-T>", lambda _: root.attributes("-topmost", not root.attributes("-topmost")))
    root.minsize(180, 110)
    canvas = tk.Canvas(root, background="#08090c", highlightthickness=0)
    canvas.pack(expand=True, fill="both")
    navigation = PictureNavigation(root, canvas, lambda: _size(canvas.winfo_width(), canvas.winfo_height(), (2560, 1440)))
    drawn_view = navigation.view
    picture = canvas.create_image(0, 0, anchor="center")
    message = canvas.create_text(0, 0, text="Preparing video…", fill="white", justify="center")
    caption = tk.Label(canvas, bg="#141414", fg="white", font=("TkDefaultFont", 14),
                       padx=8, pady=3, justify="center")
    inbox = Inbox()
    threading.Thread(target=inbox.read, name="video-clock", daemon=True).start()
    decoder = None
    previous = clock = identity = None
    last_size = render_size = None
    resized = 0.
    budget = PictureBudget()
    recovery = PictureRecovery()
    opened_at = 0.
    startup_delay = None
    warmup_seconds = 0.
    rejoined = False
    photo = shown_at = last_frame = None
    selection = drawn_filter = DEFAULT_FILTER
    announced = reported = False
    detector = None
    detector_setting = (0, None)
    detection_status = None
    overlay_epoch = 0
    latest_probe = None
    overlay_drawn = None
    last_offer = 0.
    timing = PictureTiming(time.monotonic())

    def reset(handoff_shift=None):
        nonlocal decoder, photo, shown_at, last_frame, reported, announced
        nonlocal overlay_epoch
        if decoder is not None:
            decoder.close()
            decoder = None
        if handoff_shift is not None and last_frame is not None and shown_at is not None:
            last_frame = (last_frame[0] + handoff_shift, last_frame[1])
            shown_at += handoff_shift
        else:
            canvas.itemconfigure(picture, image="")
            photo = shown_at = last_frame = None
        canvas.delete("detections")
        overlay_epoch += 1
        announced = reported = False

    def start_decoder(source, target, rate, duration, size, now):
        nonlocal opened_at, startup_delay
        start = target
        if duration and rate and warmup_seconds:
            lead = min(3., warmup_seconds * rate)
            if target + lead + MAX_FRAME_LAG < duration:
                start += lead
        opened_at, startup_delay = now, None
        timing.decoder_starts += 1
        if duration:
            return Decoder(args.ffmpeg, source, start, size, online=True)
        return Decoder(args.ffmpeg, source, start, size)

    def tick():
        nonlocal compact, recovery
        nonlocal decoder, previous, identity, clock, photo, shown_at, last_size, render_size, resized, timing
        nonlocal reported, announced, budget, last_frame, selection, drawn_filter, startup_delay, warmup_seconds, rejoined
        nonlocal detector, detector_setting, detection_status, overlay_drawn, latest_probe, last_offer, drawn_view
        if inbox.ended.is_set():
            root.destroy()
            return
        now = time.monotonic()
        sample = inbox.latest
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1 or height <= 1:
            # Tk can report a placeholder size before its first geometry pass.
            root.after(12, guarded_tick)
            return
        canvas.coords(picture, width // 2, height // 2)
        canvas.coords(message, width // 2, height // 2)
        size = _size(width, height, budget.limits())
        if size != last_size:
            last_size, resized = size, now
            caption.configure(wraplength=max(100, width - 36))
        if render_size != size and (render_size is None or now - resized > .2):
            reset()
            render_size = size
        if sample is not None:
            if compact != bool(sample.get("compact")):
                compact = not compact
                root.geometry("384x216" if compact else "800x450")
            if sample is not previous:
                new_clock = Clock.read(sample, now)
                key = (sample.get("source"), sample.get("media_id"), sample.get("revision"))
                jumped = clock is not None and new_clock.jumped(clock)
                if identity is None or key[1:] != identity[1:]:
                    timing = PictureTiming(now)
                elif key == identity and jumped:
                    timing.seek(now)
                if key != identity:
                    warmup_seconds = 0.
                if key != identity or jumped:
                    recovery = PictureRecovery()
                    reset(_handoff_shift(previous, sample, clock, new_clock))
                    budget.behind_since = None
                    rejoined = False
                if identity is not None and key[1] != identity[1]:
                    budget = PictureBudget()
                    navigation.reset()
                identity, clock, previous = key, new_clock, sample
                effect = sample.get("filter")
                if isinstance(effect, dict):
                    try:
                        preset = effect.get("preset")
                        selection = parse_filter(preset, effect.get("threshold") if preset == "threshold" else None)
                    except ValueError:
                        selection = DEFAULT_FILTER
                model = sample.get("detector")
                if isinstance(model, dict) and type(model.get("version")) is int:
                    path = model.get("path")
                    if path is None or isinstance(path, str):
                        detector_setting = (model["version"], path)
                        if path and detector is None:
                            detector = LiveDetection()
                        if detector:
                            detector.select(*detector_setting)
                title = str(sample.get("title") or "").strip()
                root.title("Mariana Video" + (" — " + title if title else ""))
                text = sample.get("caption")
                if text and sample.get("source"):
                    caption.configure(text=text)
                    caption.place(relx=.5, rely=.95, anchor="s")
                else:
                    caption.place_forget()
            source = sample.get("source")
            if source and clock is not None and sample.get("state") != "idle":
                target = clock.at(now)
                # After a long suspension the sequential decoder would otherwise
                # have to read every skipped frame before showing a picture again.
                online_end = sample.get("online_duration_seconds")
                if decoder is not None and (target - decoder.target > MAX_SEQUENTIAL_ADVANCE
                        or (online_end and not clock.rate and target + .5 / FPS < decoder.start)):
                    reset()
                if decoder is None:
                    decoder = start_decoder(source, target, clock.rate, online_end, render_size or size, now)
                frame = decoder.advance(target)
                if frame is not None:
                    if startup_delay is None:
                        startup_delay = now - opened_at
                    can_rejoin = bool(online_end and clock.rate and not rejoined)
                    if budget.needs_recovery(target - frame[0], now, can_rejoin=can_rejoin):
                        reset()
                        last_size = render_size = _size(width, height, budget.limits())
                        if online_end and clock.rate:
                            # Reuse the measured startup cost on later playing seeks to this source.
                            warmup_seconds = startup_delay + .2
                            rejoined = True
                        decoder = start_decoder(source, target, clock.rate, online_end, render_size, now)
                    else:
                        last_frame = frame
                        if abs(target - frame[0]) <= MAX_FRAME_LAG:
                            rejoined = False
                # Check held frames too, including the final frame after decoder EOF.
                visible_frame = last_frame
                if visible_frame is not None and not -MAX_FRAME_LEAD <= target - visible_frame[0] <= MAX_FRAME_LAG:
                    visible_frame = None
                advancing = bool(clock.rate and now - clock.sampled_at < .5
                                 and (not online_end or target < online_end - MAX_FRAME_LAG))
                if recovery.due(now, visible_frame is not None, advancing, opened_at):
                    # A wedged FFmpeg pipe may never deliver another late frame.
                    # Reopen at the live position without touching audio or the paired stream.
                    reset()
                    if online_end:
                        warmup_seconds = min(1.5, max(.25, startup_delay or .35))
                    decoder = start_decoder(source, target, clock.rate, online_end, render_size or size, now)
                view = navigation.view
                if visible_frame is not None and (
                    visible_frame[0] != shown_at or selection != drawn_filter or view != drawn_view
                ):
                    stamp, raw = visible_frame
                    img = filter_image(Image.frombytes("RGB", decoder.size, raw), selection)
                    display_size = _size(width, height, (2560, 1440))
                    if view.zoom > 1:
                        img = img.resize(display_size, Image.Resampling.BILINEAR, box=view.source_box(decoder.size))
                    elif decoder.size != display_size:
                        img = img.resize(display_size, Image.Resampling.BILINEAR)
                    drawn_view = view
                    photo = ImageTk.PhotoImage(img)
                    shown_at = stamp
                    drawn_filter = selection
                    if not announced:
                        _event("showing")
                        announced = True
                    canvas.itemconfigure(picture, image=photo)
                elif visible_frame is None and photo is not None:
                    canvas.itemconfigure(picture, image="")
                    photo = shown_at = None
                if (detector and detector.snapshot()[0] == "ready" and visible_frame is not None
                        and detector_setting[1] and now - last_offer >= .25):
                    stamp, raw = visible_frame
                    sample_key = (detector_setting[0], overlay_epoch, stamp)
                    if sample_key != latest_probe and detector.offer(Image.frombytes("RGB", decoder.size, raw), overlay_epoch, stamp):
                        latest_probe, last_offer = sample_key, now
                if decoder.error and not reported:
                    reported = True
                    _event("error", code="decoder", message="FFmpeg could not decode this picture.", fatal=False)
                notice = "Picture unavailable" if reported else ("" if photo is not None else "Synchronizing…")
                if photo is None and advancing and recovery.attempts >= 3 and now - opened_at > 6:
                    notice = "No picture from decoder. Check video status."
            else:
                if decoder is not None:
                    reset()
                notice = str(sample.get("message") or "Waiting for video…")
            updated_at = time.monotonic()
            if timing.sample(updated_at, visible=photo is not None,
                             advancing=bool(clock and clock.rate and updated_at - clock.sampled_at < .5)):
                _event("picture_timing", revision=sample.get("revision"), first_frame_ms=timing.first_ms,
                       last_seek_ms=timing.seek_ms, stalls=timing.stalls, decoder_starts=timing.decoder_starts)
            canvas.itemconfigure(message, text=notice, width=max(100, width - 36))
            if detector:
                state, result = detector.snapshot()
                status = (detector_setting[0], state)
                if status != detection_status:
                    _event("detector", version=status[0], state=status[1])
                    detection_status = status
                if (not source or photo is None or not result or result[0] != overlay_epoch
                        or abs(target - result[1]) > .75):
                    result = None
                displayed = (result, width, height, overlay_epoch, drawn_view)
                if displayed != overlay_drawn:
                    canvas.delete("detections")
                    overlay_drawn = displayed
                    if result:
                        frame_width, frame_height = _size(width, height, (2560, 1440))
                        left, top = (width - frame_width) / 2, (height - frame_height) / 2
                        for _category, label, confidence, bounds in result[2]:
                            projected = drawn_view.project(bounds)
                            if projected is None:
                                continue
                            x0, y0, x1, y1 = projected
                            x, y = left + x0 * frame_width, top + y0 * frame_height
                            canvas.create_rectangle(x, y, left + x1 * frame_width, top + y1 * frame_height,
                                                    outline="#f4df68", width=2, tags="detections")
                            canvas.create_text(x + 4, y + 2, text=f"{label} {confidence:.0%}", anchor="nw",
                                               fill="#f4df68", font=("TkDefaultFont", 10, "bold"), tags="detections")
        root.after(12, guarded_tick)

    def guarded_tick():
        try:
            tick()
        except (TypeError, ValueError, KeyError, OSError, tk.TclError):
            _event("error", code="decoder", message="Unable to display the picture.", fatal=True)
            root.destroy()

    # Tk drives all drawing. The control and decoder threads never call into Tk.
    root.bind("<Escape>", lambda _event: root.destroy())
    root.after_idle(guarded_tick)
    def mapped(event):
        if event.widget is root:
            root.unbind("<Map>", map_binding)
            root.lift()
            _event("ready")

    map_binding = root.bind("<Map>", mapped)
    try:
        root.mainloop()
    finally:
        if detector is not None:
            detector.close()
        if decoder is not None:
            decoder.close()
            decoder.thread.join(timeout=1)
        _event("closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
