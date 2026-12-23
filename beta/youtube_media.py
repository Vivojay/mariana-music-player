"""Small yt-dlp adapter used by Mariana's YouTube features."""

from __future__ import annotations

import math
import queue
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from beta import extractor_fallback
from mariana.chapters import normalize_chapters
from mariana.extractor_urls import youtube_recording_id
from mariana.media_details import MediaDiagnosticLogger, normalized_provider_metadata
from mariana.models import MediaSource, canonical_uri
from mariana.toolchain import find_javascript_runtime
from mariana.video_sources import VideoTracks


class YouTubeError(RuntimeError):
    """Raised when yt-dlp cannot resolve a requested YouTube resource."""


@lru_cache(maxsize=1)
def _extractor_runtime() -> tuple[type, type[BaseException]]:
    """Load the sizeable extractor runtime only when an online operation needs it."""
    from yt_dlp import YoutubeDL as extractor
    from yt_dlp.utils import DownloadError as extractor_error

    return extractor, extractor_error


def YoutubeDL(*args: Any, **kwargs: Any) -> Any:
    """Construct the extractor lazily while retaining the established test seam."""
    extractor, _error = _extractor_runtime()
    return extractor(*args, **kwargs)


_RATE_LIMIT_SECONDS = 60
_rate_limit_lock = threading.Lock()
_rate_limited_until = 0.0
_RATE_LIMIT = re.compile(r"\b(?:http error 429|http 429|status(?: code)? 429|too many requests|rate.limit(?:ed|ing)?)\b", re.I)
_TRANSIENT_SEARCH = re.compile(
    r"timed out|timeout|connection reset|temporary failure in name resolution|"
    r"http error (?:502|503|504)\b", re.I,
)


def _is_youtube_request(query: str) -> bool:
    if re.match(r"ytsearch[0-9]+:", query):
        return True
    try:
        parsed = urlsplit(query)
    except ValueError:
        return False
    host = parsed.hostname or ""
    return parsed.scheme in {"http", "https"} and (
        host in {"youtube.com", "youtu.be", "www.youtu.be"} or host.endswith(".youtube.com")
    )


def _youtube_cooldown(*, start: bool = False) -> None:
    global _rate_limited_until
    with _rate_limit_lock:
        now = time.monotonic()
        if start:
            _rate_limited_until = max(_rate_limited_until, now + _RATE_LIMIT_SECONDS)
        seconds = math.ceil(_rate_limited_until - now)
    if seconds > 0:
        raise YouTubeError(f"YouTube rate limit: retry in about {seconds} seconds.")


def youtube_error_message(error: BaseException, browser_profile: str | None = None) -> str | None:
    """Return actionable guidance for recognizable YouTube/TLS failures."""
    detail = str(error).casefold()
    if detail.startswith("youtube rate limit:"):
        return str(error)
    if "certificate_verify_failed" in detail or "self-signed certificate" in detail:
        return (
            "Secure YouTube connection failed because the certificate is not trusted by the operating system. "
            "Install the trusted root certificate and restart Mariana; TLS verification was not disabled."
        )
    if any(marker in detail for marker in (
        "could not copy chrome cookie database", "failed to decrypt", "could not find firefox cookies",
    )):
        return (
            "Mariana could not read the selected browser profile. Close that browser completely and retry. "
            "To select another profile you have signed in to, use `youtube auth set <browser[:profile]>`."
        )
    if any(
        marker in detail
        for marker in (
            "sign in to confirm",
            "not a bot",
            "cookies-from-browser",
            "login required",
            "requires authorization",
            "requires a signed-in",
            "age-restricted",
            "confirm your age",
            "private video",
            "rejected browser profile",
        )
    ):
        if browser_profile:
            return (
                "YouTube requested sign-in or additional verification for the selected profile. "
                "Open YouTube in that browser, complete any verification it requests, then run "
                "`youtube auth test <YouTube URL>` before retrying."
            )
        return (
            "YouTube requires a signed-in browser session. Run `youtube auth set firefox` "
            "(recommended) or `youtube auth set edge:Default`, then retry. Mariana stores only the profile "
            "reference, never the cookies."
        )
    if "429" in detail or "rate limit" in detail or "too many requests" in detail:
        return (
            "YouTube temporarily rate-limited this connection. Wait before retrying; if YouTube also asks you "
            "to sign in, configure an explicit browser profile with `youtube auth set`."
        )
    return None


def _browser_profile(value: str | None) -> tuple[str, ...] | None:
    if not value:
        return None
    parts = tuple(part.strip() for part in value.split(":", 1))
    if not parts[0] or any(char in value for char in "\r\n\0"):
        raise YouTubeError("Invalid browser profile reference")
    return parts


def parse_browser_profile(value: str | None) -> tuple[str, ...] | None:
    """Validate a yt-dlp browser/profile reference without reading cookies."""
    return _browser_profile(value)


def integration_options(browser_profile: str | None = None) -> dict[str, Any]:
    options: dict[str, Any] = {
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 3,
    }
    if javascript := find_javascript_runtime():
        runtime, runtime_path = javascript
        options["js_runtimes"] = {runtime: {"path": runtime_path}}
    if profile := _browser_profile(browser_profile):
        options["cookiesfrombrowser"] = profile
    return options


def _options(**overrides: Any) -> dict[str, Any]:
    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "logger": MediaDiagnosticLogger(__name__),
        "noplaylist": True,
    }
    browser_profile = overrides.pop("browser_profile", None)
    options.update(integration_options(browser_profile) if browser_profile else integration_options())
    options.update(overrides)
    return options


def _extract(query: str, **options: Any) -> Mapping[str, Any]:
    youtube_request = _is_youtube_request(query)
    if youtube_request:
        _youtube_cooldown()
    _, download_error = _extractor_runtime()
    try:
        with YoutubeDL(cast(Any, _options(**options))) as ydl:
            info = ydl.extract_info(query, download=False)
            if not isinstance(info, Mapping):
                raise YouTubeError("yt-dlp returned an unsupported response")
            return info
    except download_error as exc:
        if youtube_request and (getattr(exc, "status", None) == 429 or _RATE_LIMIT.search(str(exc))):
            _youtube_cooldown(start=True)
        raise YouTubeError(str(exc)) from exc


# A socket timeout alone cannot bound a provider making several requests, DNS
# or reading the browser profile. A stalled in-process lookup may finish late.
# Keep those workers bounded and discard the results once the caller has left.
_PYTHON_BUDGET = 10.0
_YOUTUBE_AUDIO_BUDGET = 45.0
# Leave room inside LocalVideo's 30s resolution deadline for delivery to the host.
_YOUTUBE_PICTURE_BUDGET = 28.0
_LOOKUPS = threading.BoundedSemaphore(4)


class _LookupDeadline(TimeoutError):
    def __init__(self):
        super().__init__("The playback metadata lookup timed out.")


def _start_playback_lookup(url: str, options: dict) -> queue.Queue:
    if not _LOOKUPS.acquire(blocking=False):
        raise YouTubeError("Other playback lookups are still finishing. Try again shortly.")
    done = queue.Queue(maxsize=1)

    def lookup():
        try:
            done.put((True, _extract(url, **options)))
        except Exception as error:
            done.put((False, error))
        finally:
            _LOOKUPS.release()

    try:
        threading.Thread(target=lookup, name="mariana-playback-resolve", daemon=True).start()
    except RuntimeError:
        _LOOKUPS.release()
        raise
    return done


def _read_playback_lookup(done: queue.Queue, timeout: float) -> Mapping[str, Any]:
    try:
        ok, result = done.get(timeout=timeout)
    except queue.Empty:
        raise _LookupDeadline() from None
    if not ok:
        raise result
    return result


def _transport_expiry(info: Mapping[str, Any], selected: list[Mapping[str, Any]] | None = None) -> float | None:
    """Earliest known expiry of the selected transport, expressed as Unix seconds."""
    values = []
    rows = selected if selected is not None else info.get("requested_formats")
    for row in [info, *(rows if isinstance(rows, (list, tuple)) else ())]:
        if not isinstance(row, Mapping):
            continue
        values.extend((row.get("url_expiry"), row.get("expires")))
        uri = row.get("url")
        if not isinstance(uri, str):
            continue
        try:
            parsed = urlsplit(uri)
            if parsed.scheme == "https" and (parsed.hostname or "").endswith(".googlevideo.com"):
                # This CDN embeds the transport expiry in its URL.
                values.extend(parse_qs(parsed.query, max_num_fields=256).get("expire", []))
        except ValueError:
            continue
    timestamps = []
    for value in values:
        if type(value) in {int, float} or (isinstance(value, str) and value.isascii() and value.isdigit()):
            try:
                timestamp = float(value)
            except (ValueError, OverflowError):
                continue
            if math.isfinite(timestamp):
                timestamps.append(timestamp)
    return min(timestamps, default=None)


def _stale_transport(info: Mapping[str, Any]) -> bool:
    expiry = _transport_expiry(info)
    return expiry is not None and expiry <= time.time() + 15


def _playback_extract(
    url: str, *, format: str, browser_profile: str | None, youtube_audio: bool = False,
    youtube_picture: bool = False,
) -> Mapping[str, Any]:
    options = {"format": format, "browser_profile": browser_profile, "socket_timeout": 8,
               "retries": 0, "extractor_retries": 0, "geo_bypass": False}
    stale_message = "The provider returned an expired media link. Select the recording again later."
    deadline = time.monotonic() + _YOUTUBE_AUDIO_BUDGET if youtube_audio else None
    if youtube_picture:
        deadline = time.monotonic() + _YOUTUBE_PICTURE_BUDGET
    first = _start_playback_lookup(url, options)
    try:
        timeout = _PYTHON_BUDGET
        if youtube_picture and deadline is not None:
            timeout = min(timeout, max(0.0, deadline - time.monotonic()))
        result = _read_playback_lookup(first, timeout)
    except (YouTubeError, OSError, ModuleNotFoundError) as error:
        if not extractor_fallback.retryable(error):
            raise
        alternate = extractor_fallback.external_info(url, format, browser_profile)
        if alternate is not None:
            if _stale_transport(alternate):
                raise YouTubeError(stale_message) from None
            return alternate
        if isinstance(error, ModuleNotFoundError):
            raise YouTubeError("Install yt-dlp in Mariana or configure MARIANA_YTDLP_BINARY. Anonymous public videos may also use MARIANA_YOUTUBE_DL_BINARY.") from error
        if deadline is not None and isinstance(error, _LookupDeadline):
            # A longer wait for the first worker does not consume a second lookup.
            try:
                result = _read_playback_lookup(first, max(0.0, deadline - time.monotonic()))
            except (YouTubeError, OSError) as late_error:
                # A completed transient audio or picture failure can use the second attempt.
                # A caller deadline or a provider denial cannot.
                if (isinstance(late_error, _LookupDeadline)
                        or not extractor_fallback.retryable(late_error)):
                    raise
                result = None
        else:
            result = None
    if result is not None:
        if not _stale_transport(result):
            return result
        # A positive expiry signal permits one refresh of the original public
        # recording with the same extractor and profile. Never retry a denial.
        age = result.get("age_limit")
        selected = result.get("requested_formats")
        selected_drm = isinstance(selected, (list, tuple)) and any(
            isinstance(row, Mapping) and row.get("has_drm") for row in selected
        )
        if (selected_drm or result.get("availability") not in (None, "public", "unlisted")
                or result.get("is_private") or result.get("has_drm") or result.get("geo_restricted")
                or result.get("is_live") or result.get("live_status") in {"is_live", "is_upcoming"}
                or (age is not None and (type(age) not in (int, float) or age >= 18))):
            raise YouTubeError(stale_message)
    timeout = _PYTHON_BUDGET if deadline is None else max(0.0, deadline - time.monotonic())
    if timeout == 0.0:
        raise _LookupDeadline()
    refresh = _start_playback_lookup(url, options)
    result = _read_playback_lookup(refresh, timeout)
    if _stale_transport(result):
        raise YouTubeError(stale_message)
    return result


_picture_hints: OrderedDict[tuple[str, str | None], tuple[float, VideoTracks, VideoTracks]] = OrderedDict()
_hint_lock = threading.Lock()


def _picture_key(url: str, profile: str | None) -> tuple[str, str | None] | None:
    identity = canonical_uri(MediaSource.YOUTUBE, url)
    match = re.fullmatch(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})", identity)
    return (match[1], profile) if match else None


def _remember_available_picture(url, profile, info):
    key = _picture_key(url, profile)
    if (key is None or info.get("id") != key[0] or info.get("has_drm") or info.get("is_live")
            or info.get("live_status") in {"is_live", "is_upcoming"}):
        return
    # yt-dlp sorts formats from least to most preferable for this extraction.
    # Keep only the chosen metadata. No video bytes are fetched during audio playback.
    formats = info.get("formats")
    if not isinstance(formats, list):
        return
    best = terminal = muxed = muxed_terminal = None
    for row in reversed(formats):
        if (not isinstance(row, Mapping) or row.get("protocol") != "https" or row.get("has_drm")
                or row.get("ext") not in {"mp4", "webm"} or not row.get("acodec")
                or not str(row.get("vcodec", "")).startswith(("avc1", "h264", "av01", "av1", "vp9", "vp09"))
                or not str(row.get("url", "")).startswith("https://")):
            continue
        height, fps = row.get("height"), row.get("fps")
        fits = (isinstance(height, (int, float)) and 0 < height <= 720
                and (fps is None or (isinstance(fps, (int, float)) and 0 < fps <= 30)))
        picture_only = row["acodec"] == "none"
        if picture_only and best is not None and not fits:
            continue
        if not picture_only and muxed is not None and (muxed_terminal is not None or not fits):
            continue
        try:
            tracks = replace(_selected_video_tracks(info, [row]), from_audio_selection=True)
        except (TypeError, ValueError, OverflowError):
            continue
        if picture_only:
            if best is None:
                best = tracks
            if fits:
                terminal = tracks
                break
        else:
            if muxed is None:
                muxed = tracks
            if fits:
                muxed_terminal = tracks
    best = best or muxed
    if best is not None:
        with _hint_lock:
            _picture_hints[key] = (time.monotonic() + 120, best, terminal or muxed_terminal or best)
            _picture_hints.move_to_end(key)
            while len(_picture_hints) > 8:
                _picture_hints.popitem(last=False)


def _take_available_picture(url, profile, *, terminal_picture=False):
    key = _picture_key(url, profile)
    with _hint_lock:
        now = time.monotonic()
        for stale in [entry for entry, (deadline, _, _) in _picture_hints.items() if deadline <= now]:
            del _picture_hints[stale]
        hint = _picture_hints.pop(key, None) if key else None
    if hint:
        tracks = hint[2] if terminal_picture else hint[1]
        if tracks.expires_at is None or tracks.expires_at > time.time() + 30:
            return tracks
    return None


def _webpage_url(entry: Mapping[str, Any]) -> str:
    if entry.get("webpage_url"):
        return str(entry["webpage_url"])
    video_id = entry.get("id")
    if video_id:
        return f"https://www.youtube.com/watch?v={video_id}"
    return str(entry.get("url") or "")


def _published_value(info: Mapping[str, Any]) -> str | None:
    """Normalize extractor publication facts without exposing provider URLs."""
    for key in ("release_timestamp", "timestamp"):
        value = info.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        try:
            timestamp = float(value)
            if math.isfinite(timestamp) and timestamp >= 0:
                return datetime.fromtimestamp(timestamp, tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        except (OverflowError, OSError, ValueError):
            pass
    for key in ("release_date", "upload_date"):
        raw = info.get(key)
        if type(raw) is int and 10_000_000 <= raw <= 99_999_999:
            value = str(raw)
        elif isinstance(raw, str):
            value = raw.strip()
        else:
            continue
        if len(value) == 8 and value.isdigit():
            try:
                return datetime.strptime(value, "%Y%m%d").strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def provider_metadata(info: Mapping[str, Any]) -> dict[str, str | int]:
    """Return source-aware public facts from an extractor response."""
    return normalized_provider_metadata(
        {
            "provider": info.get("extractor_key") or info.get("extractor"),
            "provider_media_id": info.get("id") or info.get("display_id"),
            "publisher": info.get("channel") or info.get("uploader") or info.get("creator"),
            "publisher_id": info.get("channel_id") or info.get("uploader_id"),
            "published": _published_value(info),
            "views": info.get("view_count"),
            "likes": info.get("like_count"),
            "dislikes": info.get("dislike_count"),
            "comments": info.get("comment_count"),
            "reposts": info.get("repost_count"),
            "followers": info.get("channel_follower_count"),
            "concurrent_viewers": info.get("concurrent_view_count"),
            "content_advisory": info.get("is_explicit"),
            "nsfw_advisory": info.get("is_nsfw"),
            "minimum_age": info.get("age_limit"),
        }
    )


def _search_video_id(entry: Mapping[str, Any]) -> str | None:
    """Flat search also returns channel and playlist references."""
    video_id = entry.get("id")
    url = entry.get("webpage_url") or entry.get("url")
    if url and url != video_id:
        return youtube_recording_id(str(url), video_id)
    if isinstance(video_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return video_id
    return None


def search(
    query: str,
    limit: int = 1,
    *,
    browser_profile: str | None = None,
) -> list[dict[str, Any]]:
    if not query.strip() or limit < 1:
        return []
    # A standalone handle requests a channel's Videos tab. Keep text searches unchanged.
    handle = re.fullmatch(r"@[\w.-]{1,100}", query.strip())
    request = f"https://www.youtube.com/{handle[0]}/videos" if handle else f"ytsearch{limit}:{query}"
    options: dict[str, Any] = {
        "extract_flat": "in_playlist",
        "playlistend": limit,
        "browser_profile": browser_profile,
        "socket_timeout": 8,
        "retries": 0,
        "extractor_retries": 0,
    }
    if handle:
        options["noplaylist"] = False
    try:
        result = _extract(request, **options)
    except YouTubeError as error:
        if not _TRANSIENT_SEARCH.search(str(error)) or not extractor_fallback.retryable(error):
            raise
        time.sleep(1)
        result = _extract(request, **options)
    entries = result.get("entries") or []
    videos = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        video_id = _search_video_id(entry)
        if video_id is None:
            continue
        videos.append({
            "id": video_id,
            "title": entry.get("title") or "[Untitled YouTube result]",
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "duration": entry.get("duration"),
            "thumbnail": entry.get("thumbnail"),
        })
        if len(videos) >= limit:
            break
    return videos


def playlist_entries(
    url: str,
    *,
    browser_profile: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Return a canonical, metadata-only snapshot of a YouTube playlist."""

    if limit is not None and limit < 1:
        raise YouTubeError("YouTube playlist limit must be positive")
    options: dict[str, Any] = {
        "noplaylist": False,
        "extract_flat": "in_playlist",
        "browser_profile": browser_profile,
    }
    if limit is not None:
        options["playlistend"] = limit
    result = _extract(url, **options)
    entries = []
    for index, entry in enumerate(result.get("entries") or [], 1):
        if not isinstance(entry, Mapping):
            continue
        canonical_url = _webpage_url(entry)
        video_id = str(entry.get("id") or "").strip()
        if not video_id or not canonical_url.startswith(("https://www.youtube.com/", "https://youtu.be/")):
            continue
        entries.append(
            {
                "id": video_id,
                "title": str(entry.get("title") or "[Untitled YouTube media]"),
                "url": canonical_url,
                "duration": entry.get("duration"),
                "artist": entry.get("artist") or entry.get("uploader"),
                "playlist_index": entry.get("playlist_index") or index,
            }
        )
    if not entries:
        raise YouTubeError("The YouTube playlist contains no usable videos")
    return {
        "id": result.get("id"),
        "title": result.get("title") or "Imported YouTube playlist",
        "url": result.get("webpage_url") or url,
        "entries": entries,
    }


def media_info(
    url: str,
    detailed: bool = False,
    *,
    browser_profile: str | None = None,
) -> dict[str, Any]:
    info = _playback_extract(url, format="bestvideo*+bestaudio/best", browser_profile=browser_profile)
    _remember_available_picture(url, browser_profile, info)
    stream_options = {"browser_profile": browser_profile} if browser_profile else {}
    normalized: dict[str, Any] = {
        "title": info.get("title") or "[Untitled YouTube media]",
        "duration": info.get("duration"),
        "streams": {
            "bestaudurl": stream_url(url, audio_only=True, **stream_options),
            "bestvidurl": stream_url(url, audio_only=False, **stream_options),
        },
    }
    if detailed:
        normalized.update(
            {
                "dislikes": info.get("dislike_count"),
                "likes": info.get("like_count"),
                "views": info.get("view_count"),
                "thumbnail": info.get("thumbnail"),
                "formats": list(info.get("formats") or []),
                "artist": info.get("artist") or info.get("uploader"),
                "track": info.get("track"),
                "album": info.get("album"),
                "categories": list(info.get("categories") or []),
                "is_live": bool(info.get("is_live") or info.get("live_status") == "is_live"),
                "chapters": normalize_chapters(info.get("chapters"), info.get("duration")),
                **provider_metadata(info),
            }
        )
    return normalized


def stream_url(
    url: str,
    *,
    audio_only: bool = True,
    browser_profile: str | None = None,
) -> str:
    format_selector = "bestaudio/best" if audio_only else "best[acodec!=none][vcodec!=none]/best"
    info = _playback_extract(url, format=format_selector, browser_profile=browser_profile)
    _remember_available_picture(url, browser_profile, info)
    direct_url = info.get("url")
    if not direct_url:
        requested = info.get("requested_formats") or []
        candidates = [item.get("url") for item in requested if isinstance(item, Mapping)]
        direct_url = next((candidate for candidate in candidates if candidate), None)
    if not direct_url:
        raise YouTubeError("yt-dlp could not resolve a playable stream URL")
    return str(direct_url)


def _alternate_audio(info, current_url):
    """Retain one direct audio file from the same extraction for random access."""
    if info.get("is_live") or info.get("has_drm") or info.get("live_status") in {"is_live", "is_upcoming"}:
        return None
    rows = info.get("formats")
    if not isinstance(rows, list):
        return None
    fallback = None
    for row in reversed(rows):
        if not isinstance(row, Mapping):
            continue
        uri = row.get("url")
        if (not isinstance(uri, str) or uri == current_url or not uri.startswith("https://")
                or row.get("protocol") != "https" or row.get("ext") not in {"m4a", "webm"}
                or row.get("vcodec") != "none" or row.get("acodec") in {None, "none"}
                or row.get("language") != info.get("language") or row.get("has_drm")
                or row.get("audio_channels") != info.get("audio_channels") or _stale_transport(row)):
            continue
        candidate = {"url": uri, "headers": dict(row.get("http_headers") or {}), "expires": _transport_expiry(row)}
        if row.get("ext") == "m4a":
            return candidate
        if fallback is None:
            fallback = candidate
    return fallback


def resolve_stream(
    url: str,
    *,
    audio_only: bool = True,
    browser_profile: str | None = None,
) -> dict[str, Any]:
    """Return transient stream information without persisting credentials."""
    format_selector = "bestaudio/best" if audio_only else "best[acodec!=none][vcodec!=none]/best"
    info = _playback_extract(
        url, format=format_selector, browser_profile=browser_profile,
        youtube_audio=audio_only and youtube_recording_id(url) is not None,
    )
    _remember_available_picture(url, browser_profile, info)
    direct_url = info.get("url")
    if not direct_url:
        requested = info.get("requested_formats") or []
        direct_url = next(
            (item.get("url") for item in requested if isinstance(item, Mapping) and item.get("url")),
            None,
        )
    if not direct_url:
        raise YouTubeError("yt-dlp could not resolve a playable stream URL")
    return {
        "url": str(direct_url),
        "seek_audio": _alternate_audio(info, direct_url) if audio_only and youtube_recording_id(url) else None,
        "http_headers": {
            str(key): str(value)
            for key, value in (info.get("http_headers") or {}).items()
            if value is not None
        },
        "expires_at": _transport_expiry(info),
        "is_live": bool(info.get("is_live") or info.get("live_status") == "is_live"),
        "title": info.get("title"),
        "artist": info.get("artist") or info.get("uploader"),
        "album": info.get("album"),
        "duration": info.get("duration"),
        "categories": list(info.get("categories") or []),
        "track": info.get("track"),
        "thumbnail": info.get("thumbnail"),
        "chapters": normalize_chapters(info.get("chapters"), info.get("duration")),
        "provider_metadata": provider_metadata(info),
    }


def resolve_video_tracks(
    url: str, *, browser_profile: str | None = None, native: bool = False, terminal_picture: bool = False,
) -> VideoTracks:
    """Select finite HTTP file tracks without collapsing separate audio/video."""
    selector = "bestvideo[protocol=https]/best[protocol=https]/bestvideo[protocol=http]/best[protocol=http]"
    if native:
        hint = _take_available_picture(url, browser_profile, terminal_picture=terminal_picture)
        if hint is not None:
            return hint
        supported = '[protocol=https][vcodec~="^(avc1|h264|av01|av1|vp0?9)"]'
        selector = f"bestvideo{supported}/best{supported}"
        if terminal_picture:
            # Match the terminal's render budget before falling back to an uncapped format.
            fit = supported + "[height<=720][fps<=?30]"
            selector = f"bestvideo{fit}/best{fit}/{selector}"
    try:
        info = _playback_extract(
            url,
            format=selector,
            browser_profile=browser_profile,
            youtube_picture=native and youtube_recording_id(url) is not None,
        )
    except YouTubeError as error:
        if "requested format is not available" in str(error).casefold():
            from mariana.video_sources import VideoSourceError

            raise VideoSourceError(
                "No compatible direct picture was available. For a completed recording, "
                "use download-ml current mkv and open the saved file."
            ) from None
        raise
    return _selected_video_tracks(info, info.get("requested_formats") or [info])


def _selected_video_tracks(info, selected) -> VideoTracks:
    from mariana.provider_captions import provider_caption_tracks
    from mariana.video_sources import VideoSourceError, VideoTrack

    if info.get("is_live") or info.get("live_status") in {"is_live", "is_upcoming"} or info.get("has_drm"):
        raise VideoSourceError("Live or protected video is not supported by this transport")
    rows = [row for row in selected if isinstance(row, Mapping)]
    picture = next((row for row in rows if row.get("vcodec") not in {None, "none"}), None)
    if picture is None:
        # Generic HTML video sources often provide a container but omit codec metadata.
        # FFprobe checks the actual streams before the player publishes the picture.
        picture = next((row for row in rows if row.get("vcodec") is None
                        and row.get("video_ext") in {"mp4", "webm", "mkv", "mov", "avi", "flv"}), None)
    audio = next((row for row in rows if row.get("acodec") not in {None, "none"}), None)
    if picture is None:
        raise VideoSourceError("This source has no supported picture file")

    def track(row: Mapping[str, Any]) -> VideoTrack:
        if row.get("has_drm"):
            raise VideoSourceError("The selected format is protected")
        uri = str(row.get("url") or "")
        if not uri.startswith(("https://", "http://")) or row.get("protocol") not in {None, "http", "https"}:
            raise VideoSourceError("This source requires an unsupported video transport")
        headers = {str(key): str(value) for key, value in (info.get("http_headers") or {}).items()}
        headers.update({str(key): str(value) for key, value in (row.get("http_headers") or {}).items()})
        codec = row.get("vcodec") if row.get("vcodec") not in {None, "none"} else row.get("acodec")
        return VideoTrack(
            uri, headers, str(codec or ""), str(row.get("format_id") or ""),
            str(row.get("ext") or ""),
            int(row["width"]) if isinstance(row.get("width"), (int, float)) else None,
            int(row["height"]) if isinstance(row.get("height"), (int, float)) else None,
            float(row["fps"]) if isinstance(row.get("fps"), (int, float)) else None,
        )

    duration = info.get("duration")
    return VideoTracks(
        track(picture), track(audio) if audio is not None else None,
        float(duration) if isinstance(duration, (int, float)) else None,
        _transport_expiry(info, rows),
        provider_caption_tracks(info),
    )


def is_resolvable(url: str, *, browser_profile: str | None = None) -> bool:
    try:
        info = _playback_extract(url, format="bestaudio/best", browser_profile=browser_profile)
        _remember_available_picture(url, browser_profile, info)
    except (YouTubeError, ValueError, OSError):
        return False
    return True
