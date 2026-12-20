"""Capability-aware media source resolution.

Resolvers return transient playback data without mutating the persistent
``MediaRef``.  In particular, signed URLs and authentication headers must not
be written to SQLite or queue snapshots.
"""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

from .extractor_urls import has_dedicated_extractor, is_web_media_url, youtube_recording_id
from .models import MediaCapabilities, MediaRef, MediaSource, canonical_uri
from .video_sources import VideoTracks

ALLOWED_SCHEMES = frozenset({"http", "https"})
SENSITIVE_QUERY_KEYS = re.compile(
    r"(?:token|sig(?:nature)?|key|auth|credential|password|expires?|policy|session)",
    re.IGNORECASE,
)


def is_extractor_page_url(value: str) -> bool:
    """Return whether installed yt-dlp has a dedicated extractor for *value*."""
    return has_dedicated_extractor(value)


class FailureCode(StrEnum):
    AUTH_REQUIRED = "auth_required"
    RATE_LIMITED = "rate_limited"
    GEO_BLOCKED = "geo_blocked"
    DRM = "drm"
    TIMEOUT = "timeout"
    UNAVAILABLE = "unavailable"
    EXPIRED = "expired"
    UNSUPPORTED_PROTOCOL = "unsupported_protocol"
    DECODE = "decode"
    OUTPUT_DEVICE = "output_device"
    CANCELLED = "cancelled"


class MediaFailure(RuntimeError):
    """A safe, typed source or playback failure."""

    def __init__(
        self,
        code: FailureCode,
        source: MediaSource,
        message: str,
        *,
        retryable: bool = False,
        cause: BaseException | None = None,
        retry_after: float | None = None,
        request_generation: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.source = source
        self.retryable = retryable
        self.cause = cause
        self.retry_after = retry_after
        # Backend ownership only; never serialized into public source metadata.
        self.request_generation = request_generation


@dataclass(slots=True)
class ResolvedMedia:
    media: MediaRef
    playback_uri: str
    canonical_uri: str
    capabilities: MediaCapabilities
    headers: dict[str, str] = field(default_factory=dict)
    expires_at: float | None = None
    endpoints: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    seek_audio: ResolvedMedia | None = field(default=None, repr=False, compare=False)

    @property
    def expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= time.time() + 15


class SourceResolver(Protocol):
    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia: ...
    def refresh(self, media: MediaRef) -> ResolvedMedia: ...
    def probe(self, resolved: ResolvedMedia) -> ResolvedMedia: ...
    def classify_failure(self, error: BaseException, media: MediaRef) -> MediaFailure: ...


def redacted_uri(value: str) -> str:
    """Strip credentials and redact secret-like query values for diagnostics."""
    parsed = urlparse(value)
    if parsed.scheme not in ALLOWED_SCHEMES:
        return value
    host = parsed.hostname or ""
    if parsed.port:
        host += f":{parsed.port}"
    query = [
        (key, "[REDACTED]" if SENSITIVE_QUERY_KEYS.search(key) else item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
    ]
    return urlunparse((parsed.scheme, host, parsed.path, "", urlencode(query), ""))


def sanitized_resolver_data(value: dict[str, Any]) -> dict[str, Any]:
    """Return only stable resolver hints suitable for persistence."""
    allowed = {
        "youtube",
        "underlying_source",
        "station_id",
        "station_slug",
        "recording_mbid",
        "fingerprint",
        "library_id",
        "content_id",
        "credential_ref",
        "credential_username",
        "podcast_identity_kind",
        "archive_book_id",
        "librivox_book_id",
        "librivox_section_id",
        "librivox_section_number",
        "librivox_section_count",
    }
    return {key: item for key, item in value.items() if key in allowed}


class BaseResolver:
    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        raise NotImplementedError

    def refresh(self, media: MediaRef) -> ResolvedMedia:
        return self.resolve(media, force=True)

    def probe(self, resolved: ResolvedMedia) -> ResolvedMedia:
        return resolved

    def classify_failure(self, error: BaseException, media: MediaRef) -> MediaFailure:
        if isinstance(error, MediaFailure):
            return error
        if isinstance(error, (requests.Timeout, TimeoutError)):
            return MediaFailure(FailureCode.TIMEOUT, media.source, "The media source timed out", retryable=True, cause=error)
        if isinstance(error, requests.RequestException):
            status = getattr(error.response, "status_code", None)
            if status in {401, 403}:
                return MediaFailure(
                    FailureCode.AUTH_REQUIRED,
                    media.source,
                    "The media source requires authorization or is unavailable in this region",
                    cause=error,
                )
            if status == 429:
                return MediaFailure(FailureCode.RATE_LIMITED, media.source, "The media source rate-limited Mariana", retryable=True, cause=error)
            return MediaFailure(FailureCode.UNAVAILABLE, media.source, "The media source is unavailable", retryable=True, cause=error)
        return MediaFailure(FailureCode.UNAVAILABLE, media.source, str(error) or "The media source is unavailable", cause=error)


class LocalResolver(BaseResolver):
    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        del force
        path = Path(media.original_uri).expanduser()
        try:
            path = path.resolve(strict=True)
            stat = path.stat()
        except (OSError, RuntimeError) as error:
            raise MediaFailure(FailureCode.UNAVAILABLE, media.source, f"Local media is unavailable: {path}", cause=error) from error
        if not path.is_file():
            raise MediaFailure(FailureCode.UNAVAILABLE, media.source, f"Local media is not a file: {path}")
        capabilities = MediaCapabilities(
            finite=True,
            live=False,
            seekable=True,
            fingerprintable=True,
            downloadable=False,
            metadata_available=media.capabilities.metadata_available,
        )
        return ResolvedMedia(
            media,
            str(path),
            canonical_uri(MediaSource.LOCAL, str(path)),
            capabilities,
            metadata={"size": stat.st_size, "mtime_ns": stat.st_mtime_ns},
        )


class HttpResolver(BaseResolver):
    def __init__(self, session: requests.Session | None = None, timeout: tuple[float, float] = (5, 20)) -> None:
        self.session = session or requests.Session()
        self.session.max_redirects = 5
        self.timeout = timeout

    @staticmethod
    def _validate(media: MediaRef) -> str:
        parsed = urlparse(media.original_uri)
        if parsed.scheme.casefold() not in ALLOWED_SCHEMES or not parsed.hostname:
            raise MediaFailure(
                FailureCode.UNSUPPORTED_PROTOCOL,
                media.source,
                f"Unsupported or invalid media protocol: {parsed.scheme or '[missing]'}",
            )
        if parsed.username or parsed.password:
            raise MediaFailure(FailureCode.AUTH_REQUIRED, media.source, "Credentials embedded in media URLs are not accepted")
        return media.original_uri

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        del force
        url = self._validate(media)
        capabilities = MediaCapabilities(
            finite=media.capabilities.finite,
            live=media.capabilities.live,
            seekable=False,
            fingerprintable=True,
            downloadable=media.source != MediaSource.RADIO,
            metadata_available=media.capabilities.metadata_available,
        )
        resolved = ResolvedMedia(media, url, canonical_uri(media.source, url), capabilities, endpoints=[url])
        if media.source == MediaSource.PODCAST:
            artwork = media.resolver_data.get("artwork")
            if isinstance(artwork, str) and artwork.strip():
                resolved.metadata["artwork"] = artwork.strip()
        if reference := media.resolver_data.get("credential_ref"):
            resolved.metadata["credential_ref"] = str(reference)
            resolved.metadata["credential_username"] = str(
                media.resolver_data.get("credential_username") or "source"
            )
            return resolved
        try:
            return self.probe(resolved)
        except MediaFailure as error:
            if not error.retryable:
                raise
            resolved.metadata["probe_warning"] = str(error)
            return resolved

    def probe(self, resolved: ResolvedMedia) -> ResolvedMedia:
        request_headers = {"User-Agent": "Mariana/0.7", "Icy-MetaData": "1"}
        try:
            response = self.session.head(
                resolved.playback_uri,
                allow_redirects=True,
                timeout=self.timeout,
                headers=request_headers,
            )
            if response.status_code in {405, 501}:
                response = self.session.get(
                    resolved.playback_uri,
                    allow_redirects=True,
                    timeout=self.timeout,
                    headers={**request_headers, "Range": "bytes=0-0"},
                    stream=True,
                )
            response.raise_for_status()
        except requests.RequestException as error:
            raise self.classify_failure(error, resolved.media) from None
        resolved.playback_uri = response.url
        content_type = response.headers.get("content-type", "").split(";", 1)[0].casefold()
        accepts_ranges = response.headers.get("accept-ranges", "").casefold() == "bytes" or response.status_code == 206
        playlist_live = content_type in {"audio/x-mpegurl", "application/vnd.apple.mpegurl"}
        icy = bool(response.headers.get("icy-name") or response.headers.get("icy-metaint"))
        known_length = response.headers.get("content-length") not in {None, "", "0"}
        live = resolved.media.source == MediaSource.RADIO or icy or (playlist_live and resolved.media.capabilities.live)
        if (content_type == "text/html" and not live and resolved.media.source == MediaSource.URL
                and not resolved.media.resolver_data.get("credential_ref") and known_length):
            from .html5_video import single_video

            direct = single_video(self.session, resolved.media.original_uri, response)
            if direct is not None:
                # Keep the page as the durable identity and share one transient
                # media selection between audio playback and the picture.
                resolved.playback_uri = direct.url
                resolved.endpoints = [direct.url]
                resolved.metadata.update(html5_page=True, title=direct.title)
                content_type = direct.content_type
                accepts_ranges = direct.seekable
        resolved.capabilities = MediaCapabilities(
            finite=not live,
            live=live,
            seekable=not live and (accepts_ranges or playlist_live),
            fingerprintable=True,
            downloadable=not live,
            metadata_available=icy or bool(resolved.metadata.get("title")) or resolved.media.capabilities.metadata_available,
        )
        icy_metadata: dict[str, Any] = {
            name.removeprefix("icy-"): response.headers.get(f"icy-{name}")
            for name in ("name", "genre", "url", "br", "metaint")
            if response.headers.get(f"icy-{name}") is not None
        }
        if "br" in icy_metadata:
            with suppress(ValueError):
                icy_metadata["bitrate_kbps"] = int(str(icy_metadata["br"]))
        if "metaint" in icy_metadata:
            with suppress(ValueError):
                icy_metadata["metadata_interval"] = int(str(icy_metadata["metaint"]))
        resolved.metadata.update({
            "content_type": content_type,
            "content_length_known": known_length,
            "accepts_ranges": accepts_ranges,
            "icy": icy_metadata,
        })
        return resolved


class ExtractorPageResolver(BaseResolver):
    """Resolve supported public media pages through yt-dlp without persisting streams."""

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        del force
        if not is_extractor_page_url(media.original_uri):
            raise MediaFailure(
                FailureCode.UNSUPPORTED_PROTOCOL,
                media.source,
                "This media page is not supported",
            )
        return self.resolve_page(media)

    def resolve_page(self, media: MediaRef) -> ResolvedMedia:
        """Accept a dedicated page or an HTTP source already probed as HTML."""
        HttpResolver._validate(media)
        from beta.youtube_media import resolve_stream

        source_url = canonical_uri(MediaSource.URL, media.original_uri)
        try:
            # Browser authentication is intentionally scoped to YouTube.  Public
            # extractor pages must never inherit that credential reference.
            payload = resolve_stream(source_url, audio_only=True)
        except Exception as error:
            raise self.classify_failure(error, media) from None
        is_live = bool(payload.get("is_live"))
        return ResolvedMedia(
            media,
            str(payload["url"]),
            source_url,
            MediaCapabilities(
                finite=not is_live,
                live=is_live,
                seekable=not is_live,
                fingerprintable=True,
                downloadable=not is_live,
                metadata_available=True,
            ),
            headers=dict(payload.get("http_headers") or {}),
            expires_at=payload.get("expires_at"),
            metadata={
                "extractor_page": True,
                **{
                    key: payload.get(key)
                    for key in (
                        "title",
                        "artist",
                        "album",
                        "duration",
                        "categories",
                        "track",
                        "chapters",
                        "provider_metadata",
                    )
                },
                "artwork": payload.get("thumbnail"),
            },
        )

    def classify_failure(self, error: BaseException, media: MediaRef) -> MediaFailure:
        text = str(error).casefold()
        if "drm" in text:
            return MediaFailure(FailureCode.DRM, media.source, "DRM-protected media is not supported", cause=error)
        if "geo" in text or "country" in text:
            return MediaFailure(
                FailureCode.GEO_BLOCKED,
                media.source,
                "This media page is unavailable in the current region",
                cause=error,
            )
        if re.search(r"\b(?:401|403)\b", text) or any(
            marker in text for marker in ("sign in", "login", "private", "authentication", "authorization")
        ):
            return MediaFailure(
                FailureCode.AUTH_REQUIRED,
                media.source,
                "This media page requires authorization or is private",
                cause=error,
            )
        if "429" in text or "rate limit" in text or "too many requests" in text:
            return MediaFailure(
                FailureCode.RATE_LIMITED,
                media.source,
                "The media provider rate-limited Mariana; retry later",
                cause=error,
            )
        if "timed out" in text or "timeout" in text:
            return MediaFailure(
                FailureCode.TIMEOUT,
                media.source,
                "The media page timed out after its playback lookup attempts",
                cause=error,
            )
        return MediaFailure(
            FailureCode.UNAVAILABLE,
            media.source,
            "The media page could not be resolved to a playable audio stream",
            cause=error,
        )


class YouTubeResolver(BaseResolver):
    def __init__(self, browser_profile: str | None = None) -> None:
        self.browser_profile = browser_profile or None

    def profile_for(self, media: MediaRef) -> str | None:
        """Scope an explicit profile to a single unambiguous HTTPS recording."""
        uri = media.original_uri
        if is_web_media_url(uri) and urlparse(uri).scheme == "https" and youtube_recording_id(uri):
            return self.browser_profile
        return None

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        del force
        from beta.youtube_media import resolve_stream

        try:
            payload = resolve_stream(media.original_uri, audio_only=True, browser_profile=self.profile_for(media))
        except Exception as error:
            raise self.classify_failure(error, media) from None
        selected = ResolvedMedia(
            media,
            payload["url"],
            canonical_uri(MediaSource.YOUTUBE, media.original_uri),
            MediaCapabilities(
                finite=not payload.get("is_live", False),
                live=bool(payload.get("is_live")),
                seekable=not payload.get("is_live", False),
                fingerprintable=True,
                downloadable=not payload.get("is_live", False),
                metadata_available=True,
            ),
            headers=dict(payload.get("http_headers") or {}),
            expires_at=payload.get("expires_at"),
            metadata={
                **{
                    key: payload.get(key)
                    for key in (
                        "title",
                        "artist",
                        "album",
                        "duration",
                        "categories",
                        "track",
                        "chapters",
                        "provider_metadata",
                    )
                },
                "artwork": payload.get("thumbnail"),
            },
        )

        alternate = payload.get("seek_audio")
        if alternate:
            selected.seek_audio = replace(selected, playback_uri=alternate["url"], headers=alternate["headers"],
                                          expires_at=alternate["expires"])
        return selected

    def classify_failure(self, error: BaseException, media: MediaRef) -> MediaFailure:
        text = str(error).casefold()
        if text.startswith("youtube rate limit:"):
            return MediaFailure(FailureCode.RATE_LIMITED, media.source, "YouTube rate-limited Mariana. Retry later.", cause=error)
        if "drm" in text:
            return MediaFailure(FailureCode.DRM, media.source, "DRM-protected media is not supported", cause=error)
        if any(token in text for token in ("geo-block", "geo restrict", "geo-restrict", "country", "in your region")):
            return MediaFailure(FailureCode.GEO_BLOCKED, media.source, "This media is unavailable in the current region", cause=error)
        if re.search(r"\b(?:401|403)\b", text) or any(
            marker in text
            for marker in (
                "sign in",
                "login",
                "private",
                "age-restrict",
                "confirm your age",
                "not a bot",
                "cookies-from-browser",
                "could not copy chrome cookie database",
                "could not find firefox cookies",
                "failed to decrypt",
                "rejected browser profile",
                "requires authorization",
                "requires a signed-in",
            )
        ):
            from beta.youtube_media import youtube_error_message

            message = youtube_error_message(error, self.browser_profile) or "This YouTube media requires authorization"
            return MediaFailure(FailureCode.AUTH_REQUIRED, media.source, message, cause=error)
        if any(token in text for token in ("429", "rate limit", "too many requests", "quota")):
            return MediaFailure(FailureCode.RATE_LIMITED, media.source, "YouTube rate-limited Mariana; retry later", retryable=False, cause=error)
        if isinstance(error, TimeoutError):
            return MediaFailure(FailureCode.TIMEOUT, media.source,
                                "YouTube took too long to open this recording. Try playing it again.", cause=error)
        if any(token in text for token in ("timed out", "timeout", "connection reset", "connection refused", "proxy error")):
            return MediaFailure(FailureCode.TIMEOUT, media.source, "YouTube connection failed after the configured attempts. Check the network or proxy, then retry.", cause=error)
        if isinstance(error, (MediaFailure, requests.RequestException)):
            return super().classify_failure(error, media)
        return MediaFailure(FailureCode.UNAVAILABLE, media.source,
                            "YouTube could not open this recording. Check the connection and try again.", cause=error)


class DelegatingResolver(BaseResolver):
    def __init__(self, registry: ResolverRegistry) -> None:
        self.registry = registry

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        underlying = media.resolver_data.get("underlying_source")
        if underlying:
            source = MediaSource(str(underlying))
        elif youtube_recording_id(media.original_uri):
            source = MediaSource.YOUTUBE
        elif Path(media.original_uri).is_file():
            source = MediaSource.LOCAL
        else:
            source = MediaSource.URL
        delegated = MediaRef(
            source,
            media.original_uri,
            title=media.title,
            artist=media.artist,
            album=media.album,
            duration=media.duration,
            stable_id=media.stable_id,
            provenance=media.provenance,
            capabilities=media.capabilities,
        )
        return self.registry.resolve(delegated, force=force)


class ResolverRegistry:
    def __init__(
        self,
        *,
        browser_profile: str | None = None,
        http_session: requests.Session | None = None,
        radio_endpoints: Callable[[MediaRef], list[str]] | None = None,
    ) -> None:
        from .catalog_playback import CatalogResolver

        http = HttpResolver(http_session)
        self._catalog = CatalogResolver()
        self._extractor_pages = ExtractorPageResolver()
        self._resolvers: dict[MediaSource, SourceResolver] = {
            MediaSource.LOCAL: LocalResolver(),
            MediaSource.CATALOG: self._catalog,
            MediaSource.URL: http,
            MediaSource.PODCAST: http,
            MediaSource.RADIO: http,
            MediaSource.YOUTUBE: YouTubeResolver(browser_profile),
        }
        self._resolvers[MediaSource.RECOMMENDATION] = DelegatingResolver(self)
        self.radio_endpoints = radio_endpoints
        # Transient transport-to-identity bindings, never queue/database data.
        self._recent_streams: OrderedDict[str, tuple[float, ResolvedMedia]] = OrderedDict()
        self._selected_streams: OrderedDict[str, tuple[float, ResolvedMedia]] = OrderedDict()
        self._stream_lock = threading.Lock()
        self._stream_generation = 0

    def close(self) -> None:
        self._catalog.close()

    def set_youtube_browser_profile(self, browser_profile: str | None) -> None:
        """Atomically replace the YouTube resolver for subsequent resolutions."""
        with self._stream_lock:
            self._resolvers[MediaSource.YOUTUBE] = YouTubeResolver(browser_profile)
            self._stream_generation += 1
            self._recent_streams.clear()
            self._selected_streams.clear()

    def _prune_streams(self) -> None:
        now = time.time()
        for bindings in (self._recent_streams, self._selected_streams):
            for key, (deadline, _) in list(bindings.items()):
                if deadline <= now:
                    del bindings[key]
            while len(bindings) > 16:
                bindings.popitem(last=False)

    def recover_stream_identity(self, uri: str) -> MediaRef | None:
        """Bind an exact, recent stream selection to its known YouTube identity.

        No host, title, or last-search guessing. The selected transport is used
        once; subsequent retries resolve the canonical source normally.
        """
        with self._stream_lock:
            self._prune_streams()
            binding = self._recent_streams.get(uri)
            if binding is None:
                return None
            deadline, previous = binding
            selected = deepcopy(previous)
            media = selected.media
            media.capabilities = selected.capabilities
            for name in ("title", "artist", "album", "duration"):
                if getattr(media, name) is None and selected.metadata.get(name) is not None:
                    setattr(media, name, selected.metadata[name])
            self._selected_streams[str(id(media))] = (deadline, selected)
            self._prune_streams()
            return media

    def _remember_stream(self, resolved: ResolvedMedia, *, generation: int | None = None) -> None:
        if resolved.media.source != MediaSource.YOUTUBE or resolved.playback_uri == resolved.media.original_uri:
            return
        # Only canonical provider identities created by the YouTube resolver
        # qualify. A direct CDN URL cannot assert its own provider identity.
        if not youtube_recording_id(resolved.media.original_uri):
            return
        deadline = min(time.time() + 600, resolved.expires_at - 15 if resolved.expires_at else float("inf"))
        with self._stream_lock:
            if generation is not None and generation != self._stream_generation:
                return
            self._recent_streams[resolved.playback_uri] = (deadline, deepcopy(resolved))
            self._recent_streams.move_to_end(resolved.playback_uri)
            self._prune_streams()

    def resolve_video(self, media: MediaRef, resolved: ResolvedMedia | None = None, *,
                      terminal_picture: bool = False) -> VideoTracks:
        """Fresh video resolution; never store presentation links on MediaRef."""
        from beta.youtube_media import resolve_video_tracks

        from .video_sources import VideoSourceError, VideoTrack

        if media.capabilities.live or not media.capabilities.finite or media.source == MediaSource.RADIO:
            raise VideoSourceError("Live video is not supported by this transport yet")
        if media.source == MediaSource.YOUTUBE:
            resolver = self.for_source(MediaSource.YOUTUBE)
            profile = resolver.profile_for(media) if isinstance(resolver, YouTubeResolver) else None
            try:
                return resolve_video_tracks(media.original_uri, browser_profile=profile, native=True,
                                            terminal_picture=terminal_picture)
            except VideoSourceError:
                raise
            except (RuntimeError, OSError, ValueError, ImportError) as error:
                failure = resolver.classify_failure(error, media)
                if failure.code == FailureCode.TIMEOUT and isinstance(error, TimeoutError):
                    raise VideoSourceError(
                        "YouTube picture lookup timed out. Use video open to retry at the current playback position."
                    ) from None
                if failure.code in {FailureCode.AUTH_REQUIRED, FailureCode.GEO_BLOCKED, FailureCode.RATE_LIMITED,
                                    FailureCode.TIMEOUT, FailureCode.DRM}:
                    raise VideoSourceError(str(failure)) from None
                raise VideoSourceError("YouTube could not resolve a supported picture. Check the connection, "
                                       "run youtube auth status, then try video open again.") from None
        if media.source not in {MediaSource.URL, MediaSource.PODCAST}:
            raise VideoSourceError("This source does not support online video presentation")
        if media.resolver_data.get("credential_ref"):
            raise VideoSourceError("This video requires an unsupported authenticated transport")
        if media.source == MediaSource.URL and is_extractor_page_url(media.original_uri):
            return resolve_video_tracks(media.original_uri)
        current = resolved if resolved is not None and resolved.media is media and not resolved.expired else self.resolve(media)
        if current.metadata.get("credential_ref"):
            raise VideoSourceError("This video requires an unsupported authenticated transport")
        if current.metadata.get("extractor_page") and media.source == MediaSource.URL:
            return resolve_video_tracks(media.original_uri)
        if current.capabilities.live or not current.capabilities.finite:
            raise VideoSourceError("Live video is not supported by this transport yet")
        container = {"video/mp4": "mp4", "video/webm": "webm"}.get(current.metadata.get("content_type", ""))
        return VideoTracks(VideoTrack(current.playback_uri, dict(current.headers), container=container), duration=media.duration)

    def for_source(self, source: MediaSource) -> SourceResolver:
        try:
            return self._resolvers[source]
        except KeyError as error:
            raise MediaFailure(FailureCode.UNSUPPORTED_PROTOCOL, source, f"Unsupported media source: {source}") from error

    def resolve(self, media: MediaRef, *, force: bool = False) -> ResolvedMedia:
        with self._stream_lock:
            self._prune_streams()
            selection = self._selected_streams.pop(str(id(media)), None)
            generation = self._stream_generation
        if selection is not None and selection[1].media is media and not force:
            return selection[1]
        resolved = self._resolver_for_media(media).resolve(media, force=force)
        if (media.source == MediaSource.URL and not media.resolver_data.get("credential_ref")
                and resolved.metadata.get("content_type") in {"text/html", "application/xhtml+xml"}):
            resolved = self._extractor_pages.resolve_page(media)
        self._remember_stream(resolved, generation=generation)
        if media.source == MediaSource.RADIO and self.radio_endpoints:
            endpoints = self.radio_endpoints(media)
            if endpoints:
                resolved.endpoints = endpoints
                resolved.playback_uri = endpoints[0]
        return resolved

    def classify_failure(self, error: BaseException, media: MediaRef) -> MediaFailure:
        return self._resolver_for_media(media).classify_failure(error, media)

    def _resolver_for_media(self, media: MediaRef) -> SourceResolver:
        if (media.source == MediaSource.URL and not media.resolver_data.get("credential_ref")
                and is_extractor_page_url(media.original_uri)):
            return self._extractor_pages
        return self.for_source(media.source)
