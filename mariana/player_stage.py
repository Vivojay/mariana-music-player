"""Bounded waveform extraction. Only the playback backend chooses input files."""
from __future__ import annotations

import math
import subprocess
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .models import MediaSource

BINS = 8192


def decode(path, seconds, ffmpeg_bin=None):
    import numpy as np

    from .playback import find_executable
    if not (0 < seconds <= 6 * 3600):
        raise ValueError("Duration outside waveform range")
    rate = 8000
    # Bound memory even for long recordings. Measure true peaks in decoded mono PCM.
    step = max(1, math.ceil(rate * seconds / BINS))
    args = [find_executable("ffmpeg", ffmpeg_bin), "-nostdin", "-v", "error",
            "-protocol_whitelist", "file,pipe", "-threads", "1", "-i", str(path),
            "-map", "0:a:0", "-vn", "-sn", "-dn", "-t", str(seconds + 1),
            "-ac", "1", "-ar", str(rate), "-f", "s16le", "pipe:1"]
    peaks = []
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        timer = threading.Timer(90, proc.kill)
        timer.daemon = True
        timer.start()
        try:
            if proc.stdout is None:
                raise ValueError("No audio output pipe")
            while chunk := proc.stdout.read(step * 64 * 2):
                pcm = np.frombuffer(chunk, dtype="<i2").astype(np.int32)
                if pcm.size % step:
                    pcm = np.pad(pcm, (0, step - pcm.size % step))
                peaks.extend(np.abs(pcm.reshape(-1, step)).max(axis=1).tolist())
            if proc.wait() or not peaks:
                raise ValueError("No decoded audio")
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
    scale = 255 / max(1, max(peaks))
    return [round(p * scale) for p in peaks[:math.ceil(seconds * rate / step)]]


class Waveforms:
    def __init__(self):
        self.lock = threading.RLock()
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="audio-peaks")
        self.pending = set()
        self.results = OrderedDict()

    def request(self, path, duration, binary=None):
        try:
            source = Path(path).resolve(strict=True)
            stat = source.stat()
            if not source.is_file() or not duration or not 0 < duration <= 21600:
                return "unavailable", []
            key = source, stat.st_size, stat.st_mtime_ns, round(duration, 2)
        except (OSError, TypeError, ValueError, RuntimeError):
            return "unavailable", []
        with self.lock:
            if key in self.results:
                when, values = self.results[key]
                if values or time.monotonic() - when < 60:
                    self.results.move_to_end(key)
                    return ("ready" if values else "unavailable"), values
            if key not in self.pending and len(self.pending) < 2:
                self.pending.add(key)
                self.pool.submit(self._work, key, binary)
        return "pending", []

    def _work(self, key, binary):
        try:
            values = decode(key[0], key[3], binary)
        except Exception:
            values = []
        with self.lock:
            self.pending.discard(key)
            self.results[key] = time.monotonic(), values
            if len(self.results) > 16:
                self.results.popitem(last=False)


WAVES = Waveforms()


def stage_info(snapshot, cache, mode, intent, binary=None):
    media = snapshot.media
    caps = media.capabilities
    local = media.source == MediaSource.LOCAL
    finite = caps.finite and not caps.live
    downloadable = finite and caps.downloadable and media.source in {
        MediaSource.YOUTUBE, MediaSource.PODCAST, MediaSource.URL}
    path = media.original_uri if local else cache.complete_path_for(media)
    if intent == "prepare" and downloadable and not path:
        cache.warm([media])
    state = "local" if local else "cached" if path else (
        "saving" if cache.pending_for(media.stable_id) else "stream")
    wave, peaks = "unavailable", []
    if finite and intent in {"wave", "prepare"}:
        if path:
            wave, peaks = WAVES.request(path, snapshot.duration or media.duration, binary)
        elif state == "saving":
            wave = "pending"
        elif downloadable and intent == "wave":
            wave = "offer"
    return {"ok": True, "stage": {"mode": mode, "cache": state, "download": downloadable,
                                  "wave": wave, "peaks": peaks}}
