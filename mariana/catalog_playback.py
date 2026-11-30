"""Resolve a durable catalog edition into a short-lived native decoder input."""
from __future__ import annotations

import threading

from .catalog_manifest import TOKEN
from .models import MediaCapabilities, MediaRef, MediaSource
from .paths import runtime_paths
from .private_catalog import PrivateCatalog
from .private_catalog_stream import CatalogStream
from .sources import BaseResolver, FailureCode, MediaFailure, ResolvedMedia


def _edition_ids(target: str) -> tuple[str, str]:
    recording, separator, edition = target.partition("/")
    if not separator or not TOKEN.fullmatch(recording) or not TOKEN.fullmatch(edition):
        raise ValueError("Choose a catalog edition as <recording-id>/<edition-id>.")
    return recording, edition


def catalog_media(target: str) -> MediaRef:
    _, edition = _edition_ids(target)
    return MediaRef(MediaSource.CATALOG, target, title=edition, provenance="catalog",
                    capabilities=MediaCapabilities(downloadable=False, fingerprintable=False))


class CatalogResolver(BaseResolver):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stream: CatalogStream | None = None
        self._store: PrivateCatalog | None = None
        self._closed = False

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        del force
        try:
            recording, edition = _edition_ids(media.original_uri)
            with self._lock:
                if self._closed:
                    raise MediaFailure(FailureCode.CANCELLED, media.source, "Catalog playback has closed.")
                if self._store is None:
                    self._store = PrivateCatalog(runtime_paths().state("data", "private-catalog"))
                if self._stream is None:
                    self._stream = CatalogStream(self._store)
                info = self._store.describe(recording, edition)
                uri = self._stream.url_for(recording, edition)
        except (ValueError, OSError):
            raise MediaFailure(FailureCode.UNAVAILABLE, media.source, "This catalog edition is unavailable for playback.") from None
        media.duration = info.duration_ms / 1000
        capabilities = MediaCapabilities(downloadable=False, fingerprintable=False)
        return ResolvedMedia(media, uri, media.original_uri, capabilities)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._stream is not None:
                self._stream.close()
