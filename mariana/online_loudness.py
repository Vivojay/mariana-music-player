"""Background loudness analysis for online (non-library) media.

Local files get ReplayGain profiles from embedded tags or the library's
rsgain scan. Online streams (YouTube/URL/podcast) never flow through that
pipeline, so ``PlaybackController._program_gain_db`` always saw ``None``
and applied 0 dB. This service closes the gap without delaying playback:

* it subscribes as an active-media sink (fire-and-forget, never on the
  audio thread),
* when a finite online track with no cached profile starts, it resolves a
  fresh stream URL in a single background worker, downloads it to a temp
  file, runs the existing ``RSGainAnalyzer`` over it, and stores the
  result in the shared ``loudness_profiles`` table keyed by the online
  ``MediaRef.stable_id`` (no schema change — the PK is source-agnostic),
* once saved, the normal ``repository.get(stable_id)`` path applies the
  gain on subsequent plays, and the current session is hot-updated when
  the analysis lands early in the track.

Live media is excluded (covered by the ``loudnorm`` live-leveling filter).
Failures are contained: an in-memory negative cache with TTL prevents hot
retry loops, temp files are always removed, and worker exceptions never
propagate to playback.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from urllib.request import Request, urlopen

from .loudness import LoudnessProfile, LoudnessRepository, RSGainAnalyzer
from .models import MediaRef, MediaSource

_ONLINE_SOURCES = frozenset(
    {
        MediaSource.YOUTUBE,
        MediaSource.URL,
        MediaSource.PODCAST,
        MediaSource.RECOMMENDATION,
    }
)

# Cap background downloads so a pathological stream cannot fill the disk.
_MAX_DOWNLOAD_BYTES = 250 * 1024 * 1024
_CHUNK_BYTES = 256 * 1024
# Failed analyses are retried at most this often per track.
_FAILURE_TTL_SECONDS = 3600.0
# Mid-track gain jumps are jarring; only hot-apply while still in the intro.
_HOT_APPLY_POSITION_SECONDS = 15.0
_DOWNLOAD_TIMEOUT_SECONDS = 30.0


def _online_content_signature(media: MediaRef) -> str | None:
    """Return a URL-variant-stable signature so repeats dedupe via by_content."""
    try:
        from .models import canonical_uri
    except ImportError:
        return None
    try:
        canonical = canonical_uri(media.source, media.original_uri)
    except Exception:
        return None
    if media.source == MediaSource.YOUTUBE:
        marker = "watch?v="
        index = canonical.find(marker)
        if index >= 0:
            video_id = canonical[index + len(marker) :].split("&")[0].strip()
            if video_id:
                return f"youtube:{video_id}"
        return None
    if canonical:
        return f"url:{media.stable_id}"
    return None


class OnlineLoudnessAnalyzer:
    """Single-worker background analyzer keyed by online stable_id."""

    def __init__(
        self,
        repository: LoudnessRepository,
        *,
        controller_provider: Callable[[], object] | None = None,
        resolvers_provider: Callable[[], object] | None = None,
        analyzer_provider: Callable[[], RSGainAnalyzer | None] | None = None,
        enabled_provider: Callable[[], bool] | None = None,
    ) -> None:
        self._repository = repository
        self._controller_provider = controller_provider
        self._resolvers_provider = resolvers_provider
        self._analyzer_provider = analyzer_provider
        self._enabled_provider = enabled_provider
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()
        self._failed_at: dict[str, float] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="mariana-online-loudness",
        )

    def observe(self, media: MediaRef | None, _resolved: object = None) -> bool:
        """Active-media sink entry point; never blocks, never raises."""
        try:
            return self.ensure_for(media)
        except Exception:
            return False

    def ensure_for(self, media: MediaRef | None) -> bool:
        """Schedule background analysis; True when a job was submitted."""
        if media is None or media.source not in _ONLINE_SOURCES:
            return False
        try:
            if bool(getattr(media.capabilities, "live", False)):
                return False
        except AttributeError:
            return False
        if self._enabled_provider is not None:
            try:
                if not self._enabled_provider():
                    return False
            except Exception:
                return False
        stable_id = media.stable_id
        if not stable_id:
            return False
        try:
            if self._repository.get(stable_id) is not None:
                return False
        except Exception:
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
            self._executor.submit(self._analyze, self._snapshot_media(media))
        except RuntimeError:
            with self._lock:
                self._in_flight.discard(stable_id)
            return False
        return True

    def pending_for(self, stable_id: str) -> bool:
        with self._lock:
            return stable_id in self._in_flight

    def close(self) -> None:
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self._executor.shutdown(wait=False)

    @staticmethod
    def _snapshot_media(media: MediaRef) -> MediaRef:
        """Detach a minimal copy so later queue mutations cannot race the worker."""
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

    def _analyze(self, media: MediaRef) -> None:
        stable_id = media.stable_id
        try:
            self._run(media)
        except Exception:
            with self._lock:
                self._failed_at[stable_id] = time.monotonic()
        finally:
            with self._lock:
                self._in_flight.discard(stable_id)

    def _run(self, media: MediaRef) -> None:
        resolvers = self._resolvers_provider() if self._resolvers_provider else None
        analyzer = self._analyzer_provider() if self._analyzer_provider else None
        if resolvers is None or analyzer is None:
            raise RuntimeError("online loudness backends are unavailable")
        resolve = getattr(resolvers, "resolve", None)
        if not callable(resolve):
            raise RuntimeError("resolver registry cannot resolve online media")
        resolved = resolve(media, force=True)
        playback_uri = getattr(resolved, "playback_uri", None)
        headers = dict(getattr(resolved, "headers", None) or {})
        if not playback_uri:
            raise RuntimeError("online stream URL did not resolve")
        values = self._scan_stream(playback_uri, headers, analyzer)
        track_gain = values.get("track_gain_db")
        track_peak = values.get("track_peak")
        if track_gain is None and values.get("album_gain_db") is None:
            raise RuntimeError("online scan returned no usable gain results")
        self._repository.save(
            LoudnessProfile(
                stable_id=media.stable_id,
                content_signature=_online_content_signature(media),
                track_gain_db=track_gain,
                track_peak=track_peak,
                source="online-rsgain",
                scanned_at=time.time(),
            )
        )
        self._hot_apply(media)

    def _scan_stream(
        self,
        playback_uri: str,
        headers: dict[str, str],
        analyzer: RSGainAnalyzer,
    ) -> dict[str, float | None]:
        import tempfile

        tmp_path: Path | None = None
        try:
            request = Request(playback_uri, headers=headers or {"User-Agent": "Mozilla/5.0"})
            total = 0
            with tempfile.NamedTemporaryFile(delete=False, suffix=".mariana-online") as tmp:
                tmp_path = Path(tmp.name)
            with (
                urlopen(request, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as response,
                open(tmp_path, "wb") as handle,
            ):
                while True:
                    chunk = response.read(_CHUNK_BYTES)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_DOWNLOAD_BYTES:
                        raise RuntimeError("online stream exceeds background scan cap")
                    handle.write(chunk)
            if not tmp_path or tmp_path.stat().st_size == 0:
                raise RuntimeError("online stream download was empty")
            parsed = analyzer.analyze([tmp_path])
            return parsed.get(str(tmp_path.resolve()), {})
        finally:
            if tmp_path is not None:
                with suppress(OSError):
                    tmp_path.unlink(missing_ok=True)

    def _hot_apply(self, media: MediaRef) -> None:
        """Refresh the live session gain when analysis lands early in the track."""
        if self._controller_provider is None:
            return
        try:
            controller = self._controller_provider()
        except Exception:
            return
        if controller is None:
            return
        try:
            get_snapshot = getattr(controller, "snapshot", None)
            if not callable(get_snapshot):
                return
            snapshot = get_snapshot()
        except Exception:
            return
        active = getattr(snapshot, "media", None)
        if active is None or getattr(active, "stable_id", None) != media.stable_id:
            return
        try:
            position = float(getattr(snapshot, "position", 0.0) or 0.0)
        except (TypeError, ValueError):
            position = 0.0
        if position > _HOT_APPLY_POSITION_SECONDS:
            return
        refresh = getattr(controller, "configure_replaygain", None)
        if not callable(refresh):
            return
        with suppress(Exception):
            refresh()
