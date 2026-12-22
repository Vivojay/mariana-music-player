"""Chromaprint-only identification, MusicBrainz enrichment, and LRCLIB lyrics."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import wave
from array import array
from collections.abc import Iterable
from contextlib import suppress
from pathlib import Path
from typing import Any

import requests
from mutagen import File as MutagenFile  # pyright: ignore[reportMissingImports]
from mutagen import MutagenError  # pyright: ignore[reportMissingImports]

from . import lyric_lookup, lyric_recording, lyric_timing
from .artist_catalogues import busy_message, catalogue_error, retry_delay
from .database import MarianaDatabase
from .listening_cache import DAY, MISS, ListeningCache, checkpoint, count, extra_sources, key_for, refreshing
from .lyric_fallback import OtherLyrics
from .models import IdentityStatus, LyricsResult, MediaRef, MediaSource, TrackIdentity
from .playback import CHANNELS, CREATE_NO_WINDOW, SAMPLE_RATE, SAMPLE_WIDTH, PlaybackError, find_executable
from .version import __version__

APP_NAME = "Mariana"
APP_VERSION = __version__
USER_AGENT = f"{APP_NAME}/{APP_VERSION} (https://github.com/Vivojay/mariana-music-player)"
ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"
MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2"
LRCLIB_URL = "https://lrclib.net/api"
MIN_FINGERPRINT_SECONDS = 8
MIN_SCORE = 0.85
MIN_MARGIN = 0.05
MAX_DURATION_DIFFERENCE = 5.0
MAX_LYRICS_FILE_BYTES = 4 * 1024 * 1024
MAX_LYRICS_RESPONSE_BYTES = 8 * 1024 * 1024


class IdentificationError(RuntimeError):
    pass


def find_fpcalc(configured: str | None = None) -> str:
    return find_executable("fpcalc", configured)


def _run_fpcalc(path: Path | str, fpcalc_bin: str | None = None) -> tuple[float, str]:
    try:
        executable = find_fpcalc(fpcalc_bin)
    except PlaybackError as error:
        raise IdentificationError(
            "Chromaprint fpcalc is unavailable; run 'tools setup' to configure or install it"
        ) from error
    try:
        result = subprocess.run(
            [executable, "-json", "-length", "120", str(path)],
            capture_output=True,
            text=True,
            timeout=150,
            check=True,
            creationflags=CREATE_NO_WINDOW,
        )
        payload = json.loads(result.stdout)
        duration, fingerprint = float(payload["duration"]), payload["fingerprint"]
        if not math.isfinite(duration) or duration <= 0 or not isinstance(fingerprint, str) or not fingerprint or len(fingerprint) > 1_000_000:
            raise ValueError("Invalid fingerprint output")
        return duration, fingerprint
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise IdentificationError(f"Chromaprint could not fingerprint the audio: {error}") from error


def fingerprint_file(path: Path | str, fpcalc_bin: str | None = None) -> tuple[float, str]:
    return _run_fpcalc(Path(path), fpcalc_bin)


def fingerprint_pcm(pcm: bytes, fpcalc_bin: str | None = None) -> tuple[float, str]:
    duration = len(pcm) / (SAMPLE_RATE * CHANNELS * SAMPLE_WIDTH)
    if duration < MIN_FINGERPRINT_SECONDS:
        raise IdentificationError(f"At least {MIN_FINGERPRINT_SECONDS} seconds of audio are required")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temporary:
        path = Path(temporary.name)
    try:
        float_samples = array("f")
        float_samples.frombytes(pcm)
        signed_samples = array(
            "h",
            (int(max(-1.0, min(1.0, sample)) * 32767) for sample in float_samples),
        )
        with wave.open(str(path), "wb") as output:
            output.setnchannels(CHANNELS)
            output.setsampwidth(2)
            output.setframerate(SAMPLE_RATE)
            output.writeframes(signed_samples.tobytes())
        return _run_fpcalc(path, fpcalc_bin)
    finally:
        path.unlink(missing_ok=True)


class AcoustIDClient:
    _listening: ListeningCache | None = None

    def __init__(self, api_key: str | None = None, *, session=None, timeout: float = 15):
        self.api_key = api_key or os.getenv("ACOUSTID_API_KEY")
        self.session = session or requests.Session()
        self.timeout = timeout

    def _lookup(self, duration: float, fingerprint: str, meta: str) -> list[dict[str, Any]]:
        if not self.api_key:
            return self._fetch_matches(duration, fingerprint, meta)
        cache = getattr(self, "_listening", None)
        terms = [meta, round(duration), hashlib.sha256(fingerprint.encode()).hexdigest()]
        if cache is not None:
            rows = cache.get("acoustid", terms)
            if isinstance(rows, list):
                return rows
        checkpoint()
        rows = self._fetch_matches(duration, fingerprint, meta)
        if cache is not None:
            cache.put("acoustid", terms, rows, 30 * DAY if rows else 3600)
        return rows

    def _fetch_matches(self, duration: float, fingerprint: str, meta: str) -> list[dict[str, Any]]:
        if not self.api_key:
            raise IdentificationError("No AcoustID application key. Run media identify key in the native terminal.")
        try:
            count("http")
            response = self.session.get(
                ACOUSTID_URL,
                params={
                    "client": self.api_key,
                    "duration": round(duration),
                    "fingerprint": fingerprint,
                    "meta": meta,
                    "format": "json",
                },
                headers={"User-Agent": USER_AGENT},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
            results = payload.get("results", [])
            if not isinstance(results, list):
                raise ValueError("Invalid results")
            if payload.get("status") == "error":
                code = (payload.get("error") or {}).get("code")
                detail = f" (code {code})" if type(code) is int else ""
                raise IdentificationError(f"AcoustID rejected the lookup{detail}. Check the application key.")
            return sorted(results, key=lambda item: float(item.get("score", 0)), reverse=True)
        except requests.HTTPError as error:
            status = getattr(error.response, "status_code", None)
            detail = f" (HTTP {status})" if type(status) is int else ""
            raise IdentificationError(f"AcoustID lookup failed{detail}. Check the application key and connection.") from None
        except (requests.RequestException, ValueError, TypeError, AttributeError):
            raise IdentificationError("AcoustID did not return usable results. Try again shortly.") from None

    def lookup_candidates(self, duration: float, fingerprint: str) -> list[dict[str, Any]]:
        """Show all linked recordings without applying the automatic match threshold."""
        return self._lookup(duration, fingerprint, "recordings")

    def identify(self, duration: float, fingerprint: str, expected_duration: float | None = None) -> TrackIdentity:
        if not self.api_key:
            return TrackIdentity(IdentityStatus.UNAVAILABLE, metadata={"reason": "ACOUSTID_API_KEY is not configured"})
        try:
            results = self._lookup(duration, fingerprint, "recordings releasegroups compress")
        except IdentificationError as error:
            return TrackIdentity(IdentityStatus.OFFLINE, metadata={"reason": str(error)})
        if not results:
            return TrackIdentity(IdentityStatus.NO_MATCH, provenance=["acoustid"])
        best = results[0]
        score = float(best.get("score", 0))
        runner_up = float(results[1].get("score", 0)) if len(results) > 1 else 0.0
        recordings = best.get("recordings") or []
        recording = recordings[0] if recordings else {}
        candidate_duration = recording.get("duration")
        duration_ok = True
        if expected_duration is not None and candidate_duration is not None:
            duration_ok = abs(float(candidate_duration) - expected_duration) <= MAX_DURATION_DIFFERENCE
        if score < MIN_SCORE or score - runner_up < MIN_MARGIN or not duration_ok or not recording.get("id"):
            return TrackIdentity(
                IdentityStatus.AMBIGUOUS,
                acoustid=best.get("id"),
                confidence=score,
                provenance=["acoustid"],
                metadata={"runner_up": runner_up, "duration_ok": duration_ok},
            )
        artists = recording.get("artists") or []
        releasegroups = recording.get("releasegroups") or []
        return TrackIdentity(
            IdentityStatus.IDENTIFIED,
            acoustid=best.get("id"),
            recording_mbid=recording.get("id"),
            title=recording.get("title"),
            artist=", ".join(artist.get("name", "") for artist in artists if artist.get("name")) or None,
            album=releasegroups[0].get("title") if releasegroups else None,
            duration=float(candidate_duration) if candidate_duration is not None else None,
            confidence=score,
            provenance=["chromaprint", "acoustid"],
        )


class MusicBrainzClient:
    _listening: ListeningCache | None = None

    def __init__(
        self,
        *,
        session=None,
        timeout: float = 15,
        minimum_interval: float = 1.0,
        retries: int = 3,
        backoff: float = 0.5,
    ):
        self.session = session or requests.Session()
        self.timeout = timeout
        self.minimum_interval = minimum_interval
        self.retries = max(1, retries)
        self.backoff = max(0.0, backoff)
        self._last_request = 0.0
        self._lock = threading.Lock()
        self._cache: dict[str, dict[str, Any]] = {}
        self._lyric_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._explore_retry_at = 0.0
        self._explore_status = 503

    def _request(
        self,
        endpoint: str,
        *,
        params: dict[str, Any],
        cache_key: str | None,
        refresh: bool = False,
        report_errors: bool = False,
        exploring: bool = False,
    ) -> dict[str, Any] | None:
        checkpoint()
        cache = getattr(self, "_listening", None)
        terms = [endpoint, params]
        refresh = refresh or refreshing()
        if cache is not None:
            hit = cache.get("musicbrainz", terms, refresh=refresh)
            if isinstance(hit, dict):
                return hit
        elif cache_key is not None and not refresh and cache_key in self._cache:
            return self._cache[cache_key]
        with self._lock:
            payload = None
            if exploring and (remaining := self._explore_retry_at - time.monotonic()) > 0:
                raise ValueError(busy_message("MusicBrainz", self._explore_status, math.ceil(remaining)))
            for attempt in range(self.retries):
                earliest = self._last_request + self.minimum_interval
                if exploring:
                    earliest = max(earliest, self._explore_retry_at)
                delay = earliest - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                checkpoint()
                try:
                    count("http")
                    response = self.session.get(
                        f"{MUSICBRAINZ_URL}/{endpoint.lstrip('/')}",
                        params=params,
                        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                        timeout=min(8, self.timeout) if report_errors else self.timeout,
                    )
                    self._last_request = time.monotonic()
                    response.raise_for_status()
                    payload = response.json()
                    break
                except (requests.RequestException, ValueError, AttributeError) as error:
                    self._last_request = time.monotonic()
                    if exploring and isinstance(error, requests.HTTPError) and error.response is not None:
                        status = error.response.status_code
                        if status in (429, 503):
                            # Retry a brief outage once. Keep a longer cooldown off the
                            # interactive path and let the listener use another catalogue.
                            requested = retry_delay(error.response)
                            pause = max(2, requested or 0)
                            self._explore_retry_at = self._last_request + pause
                            self._explore_status = status
                            if status == 503 and attempt == 0 and self.retries > 1 and pause <= 3:
                                continue
                            raise ValueError(busy_message("MusicBrainz", status, pause)) from error
                    if report_errors:
                        raise ValueError(catalogue_error("MusicBrainz", error)) from error
                    if attempt + 1 < self.retries:
                        time.sleep(self.backoff * (2**attempt))
            if payload is None:
                return self._cache.get(cache_key) if cache_key is not None else None
        if not isinstance(payload, dict):
            return None
        if cache is not None:
            if not payload.get("error"):
                empty = not payload or any(payload.get(k) == [] for k in ("recordings", "artists", "releases", "release-groups") if k in payload)
                cache.put("musicbrainz", terms, payload, 1800 if empty else 7 * DAY)
        elif cache_key is not None:
            self._cache[cache_key] = payload
        return payload

    def lyric_recordings(self, title: str, *, refresh: bool = False) -> list[dict[str, Any]]:
        """Use the existing paced MusicBrainz client. Compare album and length locally."""
        title = lyric_lookup.field(title)
        if not title:
            return []
        escaped = re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r'\\\1', title)
        query = f'recording:"{escaped}"'
        key = "lyric-recording:" + title.casefold()
        # Keep only positive results, with a bounded lifetime, including on repeated searches.
        now = time.monotonic()
        cached = getattr(self, "_lyric_cache", {}).get(key)
        if not refresh and not refreshing() and cached and now < cached[0]:
            count("hits")
            return cached[1]
        if refresh or refreshing():
            with self._lock:
                self._lyric_cache.pop(key, None)
        data = self._request("recording/", params={"query": query, "fmt": "json", "limit": 50},
                             cache_key=None, refresh=refresh, report_errors=True)
        if not isinstance(data, dict) or not isinstance(data.get("recordings"), list):
            raise ValueError("MusicBrainz returned no recording list.")
        rows = [row for row in data["recordings"][:50] if isinstance(row, dict)]
        if rows:
            compact = []
            for row in rows:
                albums = row.get("releases")
                names = row.get("artist-credit")
                compact.append({
                    "title": row.get("title"), "length": row.get("length"),
                    "artist-credit": names[:16] if isinstance(names, list) else [],
                    "disambiguation": row.get("disambiguation"),
                    "releases": [{"title": r.get("title"), "id": r.get("id"), "status": r.get("status"),
                                  "date": r.get("date")} for r in albums[:25] if isinstance(r, dict)]
                                if isinstance(albums, list) else [],
                })
            with self._lock:
                if len(self._lyric_cache) >= 32:
                    self._lyric_cache.pop(next(iter(self._lyric_cache)))
                self._lyric_cache[key] = (now + 1800, compact)
            return compact
        return []

    def explore(self, endpoint, **params):
        result = self._request(endpoint, params={"fmt": "json", **params}, cache_key=None,
                               report_errors=True, exploring=True)
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError("MusicBrainz could not supply this catalogue page.")
        return result

    def artist_catalogue_search(self, entity: str, query: str) -> list[dict[str, Any]]:
        result_key = {"artist": "artists", "recording": "recordings", "release-group": "release-groups"}[entity]
        payload = self._request(
            f"{entity}/", params={"fmt": "json", "query": query, "limit": 100}, cache_key=None, report_errors=True
        )
        if payload is None or not isinstance(payload.get(result_key), list):
            raise ValueError("MusicBrainz returned an unexpected search response.")
        return [item for item in payload[result_key] if isinstance(item, dict)]

    def recording(self, mbid: str, refresh: bool = False) -> dict[str, Any] | None:
        return self._request(
            f"recording/{mbid}",
            params={"fmt": "json", "inc": "artists+releases+work-rels+work-level-rels+artist-rels+tags+genres"},
            cache_key=mbid,
            refresh=refresh,
        )

    def search_releases(
        self,
        query: str,
        *,
        limit: int = 10,
        offset: int = 0,
        refresh: bool = False,
    ) -> list[dict[str, Any]]:
        normalized = query.strip()
        if not normalized or limit < 1:
            return []
        payload = self._request(
            "release/",
            params={
                "fmt": "json",
                "query": normalized,
                "limit": min(100, limit),
                "offset": max(0, offset),
            },
            cache_key=f"release-search:{normalized.casefold()}:{limit}:{offset}",
            refresh=refresh,
        )
        return [
            item
            for item in (payload or {}).get("releases", [])
            if isinstance(item, dict) and item.get("id") and item.get("title")
        ]

    def release(self, mbid: str, refresh: bool = False) -> dict[str, Any] | None:
        return self._request(
            f"release/{mbid}",
            params={
                "fmt": "json",
                "inc": "recordings+artist-credits+release-groups+media",
            },
            cache_key=f"release:{mbid}",
            refresh=refresh,
        )

    def enrich(self, identity: TrackIdentity) -> TrackIdentity:
        if identity.status != IdentityStatus.IDENTIFIED or not identity.recording_mbid:
            return identity
        data = self.recording(identity.recording_mbid)
        if not data:
            return identity
        credits = data.get("artist-credit") or []
        artists = [credit.get("name") for credit in credits if credit.get("name")]
        releases = data.get("releases") or []
        relations = data.get("relations") or []
        work = next((relation.get("work") for relation in relations if relation.get("target-type") == "work"), None)
        identity.title = data.get("title") or identity.title
        identity.artist = ", ".join(artists) or identity.artist
        identity.album = (releases[0].get("title") if releases else None) or identity.album
        identity.work_mbid = work.get("id") if work else identity.work_mbid
        identity.metadata["musicbrainz"] = data
        if "musicbrainz" not in identity.provenance:
            identity.provenance.append("musicbrainz")
        return identity


def _plain_from_lrc(value: str) -> str:
    lines = []
    for line in value.splitlines():
        cleaned = re.sub(r"^(?:\[[0-9:.]+\])+", "", line).strip()
        if cleaned and not re.match(r"^\[[a-z]+:.*\]$", cleaned, flags=re.IGNORECASE):
            lines.append(cleaned)
    return "\n".join(lines)


def _tag_text_values(value: Any) -> tuple[str, ...]:
    text = getattr(value, "text", value)
    if isinstance(text, str):
        return (text,)
    if isinstance(text, (list, tuple)):
        return tuple(item for item in text if isinstance(item, str))
    return ()


def _lrc_from_sylt(value: Any) -> tuple[str | None, str | None]:
    entries = getattr(value, "text", None)
    if not isinstance(entries, (list, tuple)):
        return None, None
    plain = []
    timed = []
    # ID3 SYLT uses 1 for MPEG frames and 2 for absolute milliseconds.
    # Unknown units remain plain lyrics; do not invent a time conversion.
    milliseconds = getattr(value, "format", None) == 2
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        text, timestamp = entry
        if not isinstance(text, str):
            continue
        plain.append(text)
        if milliseconds and isinstance(timestamp, int) and not isinstance(timestamp, bool) and timestamp >= 0:
            minutes, remainder = divmod(timestamp, 60_000)
            seconds, fraction = divmod(remainder, 1_000)
            timed.append(f"[{minutes:02d}:{seconds:02d}.{fraction:03d}]{text}")
    return ("\n".join(timed) or None, "\n".join(plain) or None)


def local_lyrics(media: MediaRef) -> LyricsResult | None:
    if media.source != MediaSource.LOCAL:
        return None
    path = Path(media.original_uri)
    sidecar = path.with_suffix(".lrc")
    try:
        if sidecar.is_file() and sidecar.stat().st_size <= MAX_LYRICS_FILE_BYTES:
            # The extra byte detects growth between stat and read. Oversized,
            # unreadable or incorrectly encoded sidecars fall through to tags.
            with sidecar.open("rb") as source:
                payload = source.read(MAX_LYRICS_FILE_BYTES + 1)
            if len(payload) <= MAX_LYRICS_FILE_BYTES:
                synced = lyric_lookup.clean_text(payload.decode("utf-8-sig"))
                if not synced:
                    raise ValueError("Empty or promotional sidecar")
                return LyricsResult(
                    IdentityStatus.IDENTIFIED,
                    plain=_plain_from_lrc(synced),
                    synced=synced,
                    provider="local-sidecar",
                    attribution=str(sidecar),
                    retrieved_at=time.time(),
                )
    except (OSError, ValueError):
        pass
    try:
        audio = MutagenFile(path)
        tags = getattr(audio, "tags", None)
        if tags:
            synced_candidates = []
            plain_candidates = []
            for key in tags:
                value = tags[key]
                key_text = str(key).lower()
                if key_text.startswith("sylt"):
                    synced, plain = _lrc_from_sylt(value)
                    if synced:
                        synced_candidates.append(synced)
                    if plain:
                        plain_candidates.append(plain)
                elif ("syncedlyrics" in key_text or "synced_lyrics" in key_text) and "unsynced" not in key_text:
                    synced_candidates.extend(_tag_text_values(value))
                elif "lyrics" in key_text or key_text.startswith("uslt"):
                    plain_candidates.extend(_tag_text_values(value))
            synced = next(filter(None,map(lyric_lookup.clean_text,synced_candidates)),None)
            plain = next(filter(None,map(lyric_lookup.clean_text,plain_candidates)),None)
            if synced or plain:
                return LyricsResult(
                    IdentityStatus.IDENTIFIED,
                    plain=plain or (_plain_from_lrc(synced) if synced else None),
                    synced=synced,
                    provider="embedded",
                    attribution="embedded file metadata",
                    retrieved_at=time.time(),
                )
    except (OSError, ValueError, TypeError, MutagenError):
        pass
    return None


class LRCLIBClient:
    _listening: ListeningCache | None = None

    def __init__(self, *, session=None, timeout: float = 7):
        self.session = session or requests.Session()
        self.timeout = timeout
        self._retry_at = 0.0
        self._last_end = 0.0
        self._lookup_lock = threading.Lock()

    def _get(self, endpoint: str, params: dict[str, Any]) -> Any:
        checkpoint()
        with self._lookup_lock:
            cache = getattr(self, "_listening", None)
            terms = [endpoint, params]
            if cache is not None:
                hit = cache.get("lrclib", terms)
                if hit is not MISS:
                    return hit
            remaining = self._last_end + .225 - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            try:
                checkpoint()
                if time.monotonic() < self._retry_at:
                    raise requests.HTTPError("Lyrics provider is cooling down")
                count("http")
                result = self._get_one(endpoint, params)
                if cache is not None:
                    keys = ("id", "name", "trackName", "artistName", "albumName", "duration",
                            "instrumental", "syncedLyrics", "plainLyrics", "hasWordSync", "lyricsfile")
                    def public(row):
                        return {k: row[k] for k in keys if k in row and (
                            k != "lyricsfile" or row.get("hasWordSync") is True)}
                    if isinstance(result, list) and endpoint == "search":
                        rows = [public(row) for row in result[:20] if isinstance(row, dict)]
                        if not result or rows:
                            cache.put("lrclib", terms, rows, 3 * DAY if rows else 1800)
                    elif isinstance(result, dict) and endpoint == "get" and ("trackName" in result or "plainLyrics" in result):
                        cache.put("lrclib", terms, public(result), 7 * DAY)
                    elif result is None:
                        cache.put("lrclib", terms, None, 1800)
                return result
            finally:
                self._last_end = time.monotonic()

    def _get_one(self, endpoint: str, params: dict[str, Any]) -> Any:
        response = self.session.get(
            f"{LRCLIB_URL}/{endpoint}", params=params, headers={"User-Agent": USER_AGENT},
            timeout=self.timeout, stream=True,
        )
        try:
            if response.status_code == 404:
                return None
            if response.status_code in (429, 503):
                import random
                from email.utils import parsedate_to_datetime
                raw = str(getattr(response, "headers", {}).get("Retry-After", "60" if response.status_code == 429 else "2"))
                try:
                    delay = int(raw) if raw.isdigit() else parsedate_to_datetime(raw).timestamp()-time.time()
                except (TypeError,ValueError,OverflowError):
                    delay = 60
                self._retry_at = time.monotonic() + min(86400, max(1, delay)) + random.uniform(.1, 1)
                raise requests.HTTPError("Lyrics provider rate limit")
            response.raise_for_status()
            headers = getattr(response, "headers", {})
            declared = headers.get("Content-Length") if hasattr(headers, "get") else None
            if declared is not None:
                try:
                    declared_bytes = int(declared)
                except (TypeError, ValueError):
                    declared_bytes = 0  # The streamed limit remains authoritative.
                if declared_bytes > MAX_LYRICS_RESPONSE_BYTES:
                    raise ValueError("Lyrics response exceeds the supported size")
            iterator = getattr(response, "iter_content", None)
            if not callable(iterator):
                # Compatibility for injected in-memory response adapters. Real
                # requests.Response objects always use the bounded stream below.
                payload = response.json()
                if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > MAX_LYRICS_RESPONSE_BYTES:
                    raise ValueError("Lyrics response exceeds the supported size")
                return payload
            payload = bytearray()
            deadline = time.monotonic() + max(0.1, self.timeout)
            chunks = iterator(chunk_size=16_384)
            if not isinstance(chunks, Iterable) or isinstance(chunks, (str, bytes, bytearray)):
                raise ValueError("Lyrics response stream is malformed")
            for chunk in chunks:
                checkpoint()
                if time.monotonic() > deadline:
                    raise requests.Timeout("Lyrics response exceeded the time limit")
                if not isinstance(chunk, bytes):
                    raise ValueError("Lyrics response stream is malformed")
                if not chunk:
                    continue
                if len(payload) + len(chunk) > MAX_LYRICS_RESPONSE_BYTES:
                    raise ValueError("Lyrics response exceeds the supported size")
                payload.extend(chunk)
            return json.loads(payload)
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

    @staticmethod
    def _result(payload: dict[str, Any], confidence: float) -> LyricsResult:
        result = LyricsResult(
            IdentityStatus.IDENTIFIED,
            plain=payload.get("plainLyrics"),
            synced=payload.get("syncedLyrics"),
            provider="LRCLIB",
            provider_id=str(payload.get("id")) if payload.get("id") is not None else None,
            retrieved_at=time.time(),
            attribution="Lyrics provided by LRCLIB",
            identity_confidence=confidence,
        )

        if payload.get("hasWordSync") is True:
            return lyric_timing.enrich(result, payload.get("lyricsfile"), "lyricsfile")
        return result

    def find(self, identity: TrackIdentity, *, manual: bool = False) -> LyricsResult:
        try:
            return lyric_lookup.lookup(self,identity,manual=manual)
        except (requests.RequestException,ValueError,AttributeError,TypeError):
            if self._retry_at > time.monotonic():
                return lyric_lookup.unavailable("Lyrics service is busy. Retry in about "
                                                f"{math.ceil(self._retry_at-time.monotonic())} seconds.",
                                                IdentityStatus.OFFLINE)
            return lyric_lookup.unavailable("Could not reach the lyrics service. Try again or use a local .lrc file.",
                                            IdentityStatus.OFFLINE)


class IdentificationService:
    def __init__(
        self,
        database: MarianaDatabase,
        *,
        acoustid: AcoustIDClient | None = None,
        musicbrainz: MusicBrainzClient | None = None,
        lrclib: LRCLIBClient | None = None,
        fpcalc_bin: str | None = None,
    ):
        self.database = database
        self.acoustid = acoustid or AcoustIDClient()
        self.musicbrainz = musicbrainz or MusicBrainzClient()
        self.lrclib = lrclib or LRCLIBClient()
        self.listening_cache = ListeningCache(database)
        self.other_lyrics = OtherLyrics(self.listening_cache)
        for client in (self.musicbrainz, self.lrclib, self.acoustid):
            if isinstance(client, (MusicBrainzClient, LRCLIBClient, AcoustIDClient)):
                client._listening = self.listening_cache
        self.fpcalc_bin = fpcalc_bin

    @staticmethod
    def _file_signature(media: MediaRef) -> str | None:
        if media.source != MediaSource.LOCAL:
            return None
        stat = Path(media.original_uri).stat()
        return f"{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"

    def saved_fingerprint(self, media: MediaRef) -> tuple[float, str] | None:
        """Read the existing identification store without a provider request."""
        if media.capabilities.live or not media.capabilities.finite:
            return None
        row = self.database.fetchone(
            "SELECT identity_json, fingerprint, fingerprint_duration FROM track_identities WHERE stable_id=?",
            (media.stable_id,),
        )
        if not row or not row["fingerprint"] or not row["fingerprint_duration"]:
            return None
        if media.source == MediaSource.LOCAL:
            metadata = json.loads(row["identity_json"]).get("metadata", {})
            try:
                if metadata.get("fingerprint_file_signature") != self._file_signature(media):
                    return None
            except OSError:
                return None
        return float(row["fingerprint_duration"]), str(row["fingerprint"])

    def calculate_fingerprint(self, media: MediaRef, pcm: bytes | None = None) -> tuple[float, str]:
        """Calculate locally, without recognition requests or playback changes.

        A fingerprint-only row is not an identification result. A subsequent
        explicit identify operation can enrich it without repeating calculation.
        """
        if media.capabilities.live or not media.capabilities.finite or not media.capabilities.fingerprintable:
            raise IdentificationError("Whole-media fingerprints require finite audio; use 'media identify listen' for a live segment")
        before = self._file_signature(media)
        if media.source == MediaSource.LOCAL:
            duration, fingerprint = fingerprint_file(media.original_uri, self.fpcalc_bin)
            if self._file_signature(media) != before:
                raise IdentificationError("The local file changed during fingerprint calculation; retry the command")
        else:
            if pcm is None:
                raise IdentificationError("Play this online item before calculating its fingerprint")
            duration, fingerprint = fingerprint_pcm(pcm, self.fpcalc_bin)
        pending = TrackIdentity(
            IdentityStatus.UNAVAILABLE,
            provenance=["chromaprint"],
            metadata={"fingerprint_only": True, "fingerprint_file_signature": before,
                      "reason": "Fingerprint calculated; recognition has not been requested"},
        )
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO track_identities(stable_id,identity_json,fingerprint,fingerprint_duration,updated_at) "
                "VALUES(?,?,?,?,?) ON CONFLICT(stable_id) DO UPDATE SET identity_json=excluded.identity_json, "
                "fingerprint=excluded.fingerprint,fingerprint_duration=excluded.fingerprint_duration,updated_at=excluded.updated_at",
                (media.stable_id, json.dumps(pending.to_dict()), fingerprint, duration, time.time()),
            )
        return duration, fingerprint

    def identify(self, media: MediaRef, pcm: bytes | None = None, refresh: bool = False) -> TrackIdentity:
        if not refresh:
            row = self.database.fetchone("SELECT identity_json FROM track_identities WHERE stable_id=?", (media.stable_id,))
            if row:
                cached = TrackIdentity.from_dict(json.loads(row["identity_json"]))
                if not cached.metadata.get("fingerprint_only"):
                    return cached
                if saved := self.saved_fingerprint(media):
                    return self.identify_fingerprint(media, *saved)
        try:
            if pcm is not None:
                duration, fingerprint = fingerprint_pcm(pcm, self.fpcalc_bin)
            elif media.source == MediaSource.LOCAL:
                duration, fingerprint = fingerprint_file(media.original_uri, self.fpcalc_bin)
            else:
                return TrackIdentity(IdentityStatus.INSUFFICIENT_AUDIO)
        except IdentificationError as error:
            status = IdentityStatus.INSUFFICIENT_AUDIO if "seconds" in str(error) else IdentityStatus.UNAVAILABLE
            return TrackIdentity(status, metadata={"reason": str(error)})
        if refresh:
            from .listening_cache import lookup_scope
            with lookup_scope(lambda: True, refresh=True):
                return self.identify_fingerprint(media, duration, fingerprint)
        return self.identify_fingerprint(media, duration, fingerprint)

    def identify_fingerprint(self, media: MediaRef, duration: float, fingerprint: str) -> TrackIdentity:
        """Enrich a fingerprint already calculated by the library profiler."""
        return self._identify_fingerprint(
            media,
            duration,
            fingerprint,
            expected_duration=media.duration,
            persist=True,
        )

    def identify_pcm_window(self, media: MediaRef, pcm: bytes) -> TrackIdentity:
        """Identify one invocation-time PCM window without changing whole-media identity."""
        try:
            duration, fingerprint = fingerprint_pcm(pcm, self.fpcalc_bin)
        except IdentificationError as error:
            status = (
                IdentityStatus.INSUFFICIENT_AUDIO
                if "seconds" in str(error)
                else IdentityStatus.UNAVAILABLE
            )
            return TrackIdentity(status, metadata={"reason": str(error)})
        return self._identify_fingerprint(
            media,
            duration,
            fingerprint,
            expected_duration=None,
            persist=False,
        )

    def _identify_fingerprint(
        self,
        media: MediaRef,
        duration: float,
        fingerprint: str,
        *,
        expected_duration: float | None,
        persist: bool,
    ) -> TrackIdentity:
        identity = self.acoustid.identify(duration, fingerprint, expected_duration)
        identity = self.musicbrainz.enrich(identity)
        if persist:
            if media.source == MediaSource.LOCAL:
                with suppress(OSError):
                    identity.metadata["fingerprint_file_signature"] = self._file_signature(media)
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT INTO track_identities(stable_id, identity_json, fingerprint, fingerprint_duration, updated_at) "
                    "VALUES(?, ?, ?, ?, ?) ON CONFLICT(stable_id) DO UPDATE SET "
                    "identity_json=excluded.identity_json, fingerprint=excluded.fingerprint, "
                    "fingerprint_duration=excluded.fingerprint_duration, updated_at=excluded.updated_at",
                    (media.stable_id, json.dumps(identity.to_dict()), fingerprint, duration, time.time()),
                )
        return identity

    def search_lyrics(self, identity: TrackIdentity) -> LyricsResult:
        recording, info = lyric_recording.resolve(self.musicbrainz, identity, manual=True)
        result = self.lrclib.find(recording, manual=True)
        if extra_sources() and result.status not in (IdentityStatus.AMBIGUOUS, IdentityStatus.IDENTIFIED):
            suggestion = self._upgrade(recording, result, info)
            if suggestion is not result:
                candidate = lyric_lookup.Match(recording.title or "", recording.artist or "",
                                               recording.album or "", recording.duration, suggestion)
                result = lyric_lookup.Options(IdentityStatus.AMBIGUOUS, choices=(candidate,),
                                              note="Check this extra source before selecting the recording.")
        return lyric_lookup.with_info(result, info)

    def _pick_key(self, media, identity):
        # A manual correction belongs to the exact item, including the chapter and file version.
        try:
            signature = self._file_signature(media)
        except OSError:
            return None
        return "picked:" + key_for("lyrics", [media.stable_id, signature, identity.title, identity.artist,
                                                identity.album, identity.duration, identity.metadata.get("chapter_ms")])

    def remember_lyrics(self, media, identity, result):
        key = self._pick_key(media, identity)
        if not key:
            raise ValueError("Cannot bind lyrics to this file version")
        if result.status == IdentityStatus.IDENTIFIED:
            checkpoint()
            self._save_lyrics(key, result, getattr(result, "lookup_info", None) or {})

    def _saved_lyrics(self, key):
        if not key or self.database is None:
            return None
        row = self.database.fetchone("SELECT * FROM lyrics_cache WHERE cache_key=?", (key,))
        if not row or row["status"] != IdentityStatus.IDENTIFIED.value:
            return None
        saved = LyricsResult(
            status=IdentityStatus.IDENTIFIED, plain=row["plain_lyrics"], synced=row["synced_lyrics"],
            provider=row["provider"], provider_id=row["provider_id"], retrieved_at=row["retrieved_at"],
            attribution=f"Lyrics provided by {row['provider']}", identity_confidence=row["identity_confidence"],
        )
        details = {}
        with suppress(AttributeError, ValueError, RecursionError):
            details = self.database.get_state("lyrics-credit:" + key, {})
        if not isinstance(details, dict):
            details = {}
        if details.get("timing"):
            saved = lyric_timing.enrich(saved, details["timing"], "cache")
        saved = lyric_lookup.cleaned(saved)
        if not saved:
            return None
        count("hits")
        saved = lyric_lookup.restore_versions(saved, details.get("versions"))
        return lyric_lookup.with_info(saved, {
            **{name: lyric_lookup.field(details.get(name)) for name in ("artist", "album", "title")},
            "source": "Saved selection" if key.startswith("picked:") else "Saved lyrics match",
        })

    def _save_lyrics(self, key, result, info):
        details: dict[str, object] = {name: lyric_lookup.field(info.get(name)) for name in ("artist", "album", "title")}
        if result.timing:
            details["timing"] = result.timing
        if versions := lyric_lookup.versions_for_cache(result):
            details["versions"] = versions
        now = time.time()
        with self.database.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO lyrics_cache(cache_key,status,provider,plain_lyrics,synced_lyrics,"
                "provider_id,identity_confidence,retrieved_at) VALUES(?,?,?,?,?,?,?,?)",
                (key, result.status.value, result.provider or "LRCLIB", result.plain, result.synced,
                 result.provider_id, result.identity_confidence, result.retrieved_at or now),
            )
            db.execute("INSERT OR REPLACE INTO app_state(key,value_json,updated_at) VALUES(?,?,?)",
                       ("lyrics-credit:" + key, json.dumps(details, ensure_ascii=False), now))

    def _upgrade(self, recording, result, info):
        if not extra_sources() or lyric_timing.word_sync(result) or result.status == IdentityStatus.AMBIGUOUS:
            return result
        alternative = self.other_lyrics.find(recording, info, need_line=not result.synced)
        if alternative and (lyric_timing.word_sync(alternative) or not result.synced):
            if getattr(result, "choices", ()):
                # Keep the original list for a one-click return to LRCLIB.
                return lyric_lookup.version(alternative, result.choices, 0, result.recommended)
            return alternative
        return result

    def lyrics(self, media: MediaRef, identity: TrackIdentity, refresh: bool = False) -> LyricsResult:
        if not refresh:
            selected = self._saved_lyrics(self._pick_key(media, identity))
            if selected:
                return selected
        local = lyric_lookup.cleaned(lyric_timing.local_timing(media) or local_lyrics(media))
        if local:
            return local
        identity = lyric_lookup.local_identity(self,media,identity)
        cache_key = identity.recording_mbid or hashlib.sha256(
            f"{identity.artist}\0{identity.title}\0{identity.album}\0{identity.duration}".encode()
        ).hexdigest()
        cached = self._saved_lyrics(cache_key)
        if not refresh and cached and (not identity.title or lyric_timing.word_sync(cached)
                                       or time.time() - (cached.retrieved_at or 0) < 7 * DAY):
            if not extra_sources() or lyric_timing.word_sync(cached):
                return cached
            from dataclasses import replace
            info = dict(cached.lookup_info or {})
            enriched = replace(identity, artist=info.get("artist") or identity.artist,
                               album=info.get("album") or identity.album)
            result = self._upgrade(enriched, cached, info)
            if result is not cached:
                checkpoint()
                self._save_lyrics(cache_key, result, info)
            return lyric_lookup.with_info(result, info)
        recording, info = lyric_recording.resolve(self.musicbrainz, identity, refresh=refresh)
        result = self.lrclib.find(recording)
        if not recording.artist and info.get("artist"):
            from dataclasses import replace
            recording = replace(recording, artist=info["artist"], album=info.get("album") or recording.album)
        result = self._upgrade(recording, result, info)
        if cached and ((result.status != IdentityStatus.IDENTIFIED and (not refresh or not getattr(result, "choices", ())))
                       or (result.status == IdentityStatus.IDENTIFIED and (
                           (cached.synced and not result.synced)
                           or (lyric_timing.word_sync(cached) and not lyric_timing.word_sync(result))))):
            info["source"] = "Saved lyrics match"
            return lyric_lookup.with_info(cached, info)
        if result.status == IdentityStatus.IDENTIFIED:
            checkpoint()
            self._save_lyrics(cache_key, result, info)
        return lyric_lookup.with_info(result, info)
