"""Disk prefetch for online (non-library) queue lookahead + predictions.

The decoder reads remote streams directly, and the RAM ``ChunkCache`` only
ever holds 256 KiB heads nobody reads back, so every queued online track
pays full resolve + first-byte latency at play time. This service fixes
that without touching the audio thread:

* ``observe_queue`` peeks the next few finite, non-live online queue items
  (never moving the persistent cursor) and downloads them to a bounded
  temp dir in a single background worker,
* ``warm`` does the same for caller-supplied predictive candidates
  (favourites, most-played, recents),
* ``complete_path_for`` lets the playback controller play a fully cached
  track straight from disk — instant start, immune to URL expiry,
* LRU eviction keeps the cache within item + byte caps.

Bytes are keyed by durable ``stable_id``, never by signed stream URLs.
Live and local media are always skipped. Failures are contained with a
TTL negative cache so one bad track cannot hot-loop the worker.
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

from .models import MediaRef, MediaSource

_ONLINE_SOURCES = frozenset(
    {
        MediaSource.YOUTUBE,
        MediaSource.URL,
        MediaSource.PODCAST,
        MediaSource.RECOMMENDATION,
    }
)

LOOKAHEAD_ITEMS = 4
MAX_CACHED_TRACKS = 4
MAX_CACHE_BYTES = 512 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 250 * 1024 * 1024
_CHUNK_BYTES = 256 * 1024
_FAILURE_TTL_SECONDS = 3600.0
_DOWNLOAD_TIMEOUT_SECONDS = 30.0


def matches_filter(*texts: Any, filt: str | None) -> bool:
    """Display-only substring predicate shared by list --filter flags."""
    if not filt:
        return True
    needle = str(filt).casefold()
    if not needle:
        return True
    return any(needle in str(text or "").casefold() for text in texts)


def most_played_stable_ids(database: Any, *, limit: int = 10) -> list[tuple[str, int]]:
    """Rank stable_ids by rewarded playback events; [] when unavailable."""
    try:
        rows = database.fetchall(
            "SELECT e.stable_id AS stable_id, COUNT(*) AS plays FROM interaction_events e "
            "WHERE e.event_type IN ('start', 'completion') AND e.stable_id IS NOT NULL "
            "GROUP BY e.stable_id ORDER BY plays DESC LIMIT ?",
            (max(1, int(limit)),),
        )
    except Exception:
        return []
    ranked: list[tuple[str, int]] = []
    try:
        for row in rows or []:
            try:
                ranked.append((str(row["stable_id"]), int(row["plays"])))
            except (KeyError, TypeError, ValueError):
                continue
    except TypeError:
        return []
    return ranked


class OnlinePrefetch:
    """Single-worker lookahead downloader with a bounded disk cache."""

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        resolvers_provider: Any = None,
        online_provider: Any = None,
        max_tracks: int = MAX_CACHED_TRACKS,
        max_bytes: int = MAX_CACHE_BYTES,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self._resolvers_provider = resolvers_provider
        self._online_provider = online_provider
        self.max_tracks = max(1, int(max_tracks))
        self.max_bytes = max(1 * 1024 * 1024, int(max_bytes))
        self._lock = threading.Lock()
        self._completed = threading.Condition(self._lock)
        self._protected_id = None
        self._in_flight: set[str] = set()
        self._failed_at: dict[str, float] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="mariana-online-prefetch",
        )

    # -- observation entry points (never block, never raise) -----------------

    def observe_queue(self, items: list[Any], current_queue_id: Any) -> int:
        """Queue the next few online items after the cursor; return jobs queued."""
        try:
            return self._observe(list(items or []), current_queue_id)
        except Exception:
            return 0

    def warm(self, medias: list[MediaRef]) -> int:
        """Queue caller-ranked predictive candidates (favs/frequents/recents)."""
        queued = 0
        try:
            for media in medias or []:
                if self._submit(media):
                    queued += 1
        except Exception:
            pass
        return queued

    def retain(self, media: MediaRef | None) -> None:
        """Keep the current repeat item ahead of speculative lookahead in LRU order."""
        with self._lock:
            self._protected_id = media.stable_id if media else None
        if media and media.capabilities.downloadable:
            self.warm([media])

    def wait_for_completion(self, stable_id: str, timeout: float) -> bool:
        """Bounded join for the completion worker only, never the playback callback."""
        with self._completed:
            return self._completed.wait_for(lambda: stable_id not in self._in_flight, timeout)

    def pending_for(self, stable_id: str) -> bool:
        with self._lock:
            return stable_id in self._in_flight

    def close(self) -> None:
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self._executor.shutdown(wait=False)

    # -- playback hook --------------------------------------------------------

    def complete_path_for(self, media: MediaRef | str) -> str | None:
        """Return the cached file path when a full track is on disk, else None."""
        try:
            stable_id = media.stable_id if isinstance(media, MediaRef) else str(media)
        except Exception:
            return None
        if not stable_id:
            return None
        path = self._track_path(stable_id)
        sidecar = path.with_suffix(".json")
        try:
            if path.is_file() and path.stat().st_size > 0 and sidecar.is_file():
                record = json.loads(sidecar.read_bytes())
                if isinstance(record, dict) and record.get("stable_id") == stable_id:
                    return str(path)
        except (OSError, ValueError):
            return None
        return None

    def status(self) -> dict[str, Any]:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tracks = sorted(
                (p for p in self.cache_dir.glob("*.media") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
            )
            total = sum(p.stat().st_size for p in tracks)
        except OSError:
            tracks, total = [], 0
        with self._lock:
            in_flight = sorted(self._in_flight)
        return {
            "cached_tracks": len(tracks),
            "cached_bytes": total,
            "max_tracks": self.max_tracks,
            "max_bytes": self.max_bytes,
            "in_flight": in_flight,
            "dir": str(self.cache_dir),
        }

    # -- internals -------------------------------------------------------------

    def _observe(self, items: list[Any], current_queue_id: Any) -> int:
        if not items:
            return 0
        if self._online_provider is not None:
            try:
                if not self._online_provider():
                    return 0
            except Exception:
                return 0
        try:
            position = next(
                index for index, item in enumerate(items) if getattr(item, "queue_id", None) == current_queue_id
            )
        except StopIteration:
            position = -1
        queued = 0
        for item in items[position + 1 : position + 1 + LOOKAHEAD_ITEMS]:
            media = getattr(item, "media", None)
            if self._submit(media):
                queued += 1
        return queued

    def _submit(self, media: Any) -> bool:
        if not isinstance(media, MediaRef) or media.source not in _ONLINE_SOURCES:
            return False
        try:
            if bool(getattr(media.capabilities, "live", False)):
                return False
            if not bool(getattr(media.capabilities, "finite", True)):
                return False
        except AttributeError:
            return False
        stable_id = media.stable_id
        if not stable_id or self.complete_path_for(stable_id) is not None:
            return False
        now = time.monotonic()
        with self._lock:
            if stable_id in self._in_flight:
                return False
            failed_at = self._failed_at.get(stable_id)
            if failed_at is not None and now - failed_at < _FAILURE_TTL_SECONDS:
                return False
            self._in_flight.add(stable_id)
        try:
            self._executor.submit(self._download, self._snapshot_media(media))
        except RuntimeError:
            with self._lock:
                self._in_flight.discard(stable_id)
            return False
        return True

    @staticmethod
    def _snapshot_media(media: MediaRef) -> MediaRef:
        try:
            return MediaRef(
                media.source,
                media.original_uri,
                title=media.title,
                artist=media.artist,
                album=media.album,
                duration=media.duration,
                stable_id=media.stable_id,
                resolver_data=dict(media.resolver_data),
                provenance=media.provenance,
                capabilities=media.capabilities,
            )
        except Exception:
            return media

    def _track_path(self, stable_id: str) -> Path:
        safe = "".join(char if char.isalnum() else "_" for char in stable_id)[:64]
        return self.cache_dir / f"{safe}.media"

    def _download(self, media: MediaRef) -> None:
        stable_id = media.stable_id
        try:
            self._run(media)
        except Exception:
            with self._lock:
                self._failed_at[stable_id] = time.monotonic()
        finally:
            with self._completed:
                self._in_flight.discard(stable_id)
                self._completed.notify_all()

    def _run(self, media: MediaRef) -> None:
        resolvers = self._resolvers_provider() if self._resolvers_provider else None
        if resolvers is None:
            raise RuntimeError("resolver registry is unavailable")
        resolve = getattr(resolvers, "resolve", None)
        if not callable(resolve):
            raise RuntimeError("resolver registry cannot resolve online media")
        resolved = resolve(media, force=True)
        playback_uri = getattr(resolved, "playback_uri", None)
        headers = dict(getattr(resolved, "headers", None) or {})
        if not playback_uri:
            raise RuntimeError("online stream URL did not resolve")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        target = self._track_path(media.stable_id)
        if self.complete_path_for(media):
            return
        tmp = target.with_suffix(".part")
        request = Request(playback_uri, headers=headers or {"User-Agent": "Mozilla/5.0"})
        total = 0
        deadline = time.monotonic() + _DOWNLOAD_TIMEOUT_SECONDS
        try:
            with urlopen(request, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response:  # noqa: S310
                response_headers = getattr(response, "headers", {})
                expected = response_headers.get("Content-Length")
                if response_headers.get("Content-Range"):
                    raise RuntimeError("prefetch returned a partial recording")
                with open(tmp, "wb") as handle:
                    while chunk := response.read(_CHUNK_BYTES):
                        if not total and chunk.lstrip().startswith((b"#EXTM3U", b"<?xml", b"<MPD", b"<html")):
                            raise RuntimeError("prefetch requires a direct media file")
                        total += len(chunk)
                        if total > MAX_DOWNLOAD_BYTES or time.monotonic() > deadline:
                            raise RuntimeError("prefetch exceeded the download limit")
                        handle.write(chunk)
            if not total or (expected is not None and total != int(expected)):
                raise RuntimeError("prefetch download was incomplete")
            target.with_suffix(".json").write_text(
                json.dumps({"stable_id": media.stable_id, "saved_at": time.time()}),
                encoding="utf-8",
            )
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        self._evict_locked()

    def _evict_locked(self) -> None:
        try:
            tracks = sorted(
                (p for p in self.cache_dir.glob("*.media") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
            )
        except OSError:
            return
        with self._lock:
            protected = self._track_path(self._protected_id) if self._protected_id else None
        if protected in tracks:
            tracks.remove(protected)
            tracks.append(protected)
        while len(tracks) > self.max_tracks:
            oldest = tracks.pop(0)
            try:
                oldest.with_suffix(".json").unlink(missing_ok=True)
                oldest.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            total = sum(p.stat().st_size for p in tracks)
        except OSError:
            return
        while total > self.max_bytes and tracks:
            oldest = tracks.pop(0)
            try:
                size = oldest.stat().st_size
                oldest.with_suffix(".json").unlink(missing_ok=True)
                oldest.unlink(missing_ok=True)
                total -= size
            except OSError:
                pass
