"""Optional Better Lyrics reads. Send only sanitized, explicitly allowed metadata."""
from __future__ import annotations

import json
import re
import threading
import time

import requests

from .listening_cache import MISS, checkpoint, count
from .lyric_timing import enrich, word_sync
from .models import IdentityStatus, LyricsResult

_LIMIT = 1024 * 1024


class OtherLyrics:
    def __init__(self, cache, session=None):
        self.cache = cache
        self.session = session or requests.Session()
        self.lock = threading.Lock()
        self.resume = 0.
        self.last = 0.

    def _read(self, provider, params):
        terms = [provider, params]
        with self.lock:
            saved = self.cache.get("betterlyrics", terms)
            if saved is not MISS:
                return saved, True
            if time.monotonic() < self.resume:
                raise requests.HTTPError("cooldown")
            gap = self.last + .35 - time.monotonic()
            if gap > 0:
                time.sleep(gap)
            checkpoint()
            count("http")
            with self.session.get(f"https://api.betterlyrics.org/{provider}/getLyrics", params=params,
                                  timeout=(2, 3), allow_redirects=False, stream=True) as response:
                self.last = time.monotonic()
                if response.status_code in (429, 503):
                    from email.utils import parsedate_to_datetime
                    raw = response.headers.get("Retry-After", "60")
                    try:
                        delay = int(raw) if raw.isdigit() else parsedate_to_datetime(raw).timestamp() - time.time()
                    except (ValueError, TypeError, OverflowError):
                        delay = 60
                    self.resume = self.last + max(1, delay) + 1
                    raise requests.HTTPError("cooldown")
                if str(response.headers.get("X-Cache-Status","")).upper() == "NEGATIVE_HIT":
                    self.cache.put("betterlyrics", terms, None, 1800)
                    return None, False
                if response.status_code == 404 or (provider == "ttml" and response.status_code == 401):
                    # Anonymous TTML misses are authorization failures, not missing lyrics.
                    value = "unauthorized" if response.status_code == 401 else None
                    self.cache.put("betterlyrics", terms, value, 900 if value else 1800)
                    return value, False
                if response.status_code != 200:
                    raise requests.HTTPError("unavailable")
                data = bytearray()
                for chunk in response.iter_content(16384):
                    checkpoint()
                    if len(chunk) + len(data) > _LIMIT or time.monotonic() - self.last > 5:
                        raise ValueError("Response too large or slow")
                    data.extend(chunk)
                payload = json.loads(data.decode("utf8"))
                if not isinstance(payload, dict):
                    raise ValueError("Invalid payload")
                text = payload.get("lyrics") or payload.get("ttml")
                if not isinstance(text, str) or not text.strip():
                    raise ValueError("No timed content")
                return text, False

    def find(self, track, info, *, need_line=True):
        from .lyric_lookup import cleaned, field, seconds
        title, artist, album = map(field, (track.title, track.artist, track.album))
        duration = seconds(track.duration)
        if not (title and artist and duration):
            info["other"] = "Extra sources need a title, performer and duration."
            return None
        params = {"s": title, "a": artist, "d": round(duration)}
        if album:
            params["al"] = album
        messages = []
        best = None
        for provider in ("ttml", "qq", "kugou"):
            if provider == "kugou" and (best or not need_line):
                break
            checkpoint()
            try:
                value, cached = self._read(provider, params)
                if value == "unauthorized":
                    messages.append("TTML needs a key for this recording")
                    continue
                if value is None:
                    messages.append(provider.upper() + " unavailable")
                    continue
                name = "Better Lyrics · " + provider.upper()
                result = LyricsResult(IdentityStatus.IDENTIFIED, provider=name, attribution=name,
                                      retrieved_at=time.time(), identity_confidence=track.confidence)
                if provider == "kugou":
                    if not re.search(r"(?m)^\[\d{1,3}:[0-5]\d", value):
                        continue
                    result.synced = value
                else:
                    result = enrich(result, value, "ttml" if provider == "ttml" else "qrc")
                result = cleaned(result)
                if not result or not result.synced or len(result.synced) > 256000 or len(result.plain or "") > 64000:
                    messages.append(provider.upper() + " timing unreadable")
                    continue
                if result.timing and any(r["start_ms"] > duration*1000+2000 for r in result.timing):
                    messages.append(provider.upper() + " duration mismatch")
                    continue
                if not cached:
                    self.cache.put("betterlyrics", [provider, params], value, 7 * 86400)
                best = result
                if word_sync(result):
                    break
            except requests.RequestException:
                messages.append("Extra sources temporarily unavailable")
                break
            except (TypeError, ValueError, RecursionError):
                messages.append(provider.upper() + " unreadable")
        info["other"] = " · ".join(messages)[:190]
        return best
