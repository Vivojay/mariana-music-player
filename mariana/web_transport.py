"""Typed, media-bound controls for a paired Mariana browser."""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlsplit

from .content_advisories import source_advisories
from .extractor_urls import _dedicated_extractors

_SOURCE_TYPES = {"local": "Local file", "youtube": "YouTube", "podcast": "Podcast", "radio": "Radio",
                 "url": "Online media", "recommendation": "Recommendation"}
_PROVIDER_HOSTS = {"archive.org": "Internet Archive", "podbean.com": "Podbean", "podbean.eu": "Podbean", "librivox.org": "LibriVox",
                   "soundcloud.com": "SoundCloud", "bandcamp.com": "Bandcamp", "vimeo.com": "Vimeo",
                   "youtube.com": "YouTube", "youtu.be": "YouTube", "instagram.com": "Instagram",
                   "facebook.com": "Facebook", "tiktok.com": "TikTok", "somafm.com": "SomaFM"}
_PROVIDER_NAMES = {name.casefold(): name for name in _PROVIDER_HOSTS.values()}


@lru_cache(maxsize=1)
def _installed_provider_names():
    try:
        extractors = _dedicated_extractors()
    except ImportError:
        return {}
    return {key.casefold(): key for extractor in extractors if (key := extractor.ie_key())}


def source_label(media):
    """Expose a named provider only from recognized metadata or a known public host."""
    if media is None:
        return None
    kind = str(media.source)
    if kind == "catalog":
        return "Mariana catalog"
    label = _SOURCE_TYPES.get(kind, "Media")
    if kind == "local":
        return label
    if kind == "podcast" and media.resolver_data.get("librivox_book_id"):
        return "Audiobook · LibriVox"
    if kind == "podcast" and media.resolver_data.get("archive_book_id"):
        return "Audiobook · Internet Archive"
    metadata = media.resolver_data.get("provider_metadata")
    provider = metadata.get("provider") if isinstance(metadata, dict) else None
    known = _PROVIDER_NAMES.get(provider.casefold()) if isinstance(provider, str) else None
    if not known and isinstance(provider, str) and provider.isidentifier():
        known = _installed_provider_names().get(provider.casefold())
    if not known:
        try:
            host = (urlsplit(media.original_uri).hostname or "").lower().rstrip(".")
        except ValueError:
            host = ""
        known = next((name for domain, name in _PROVIDER_HOSTS.items()
                      if host == domain or host.endswith("." + domain)), None)
    if kind == "youtube":
        return known or label
    if kind == "podcast" and (known == "LibriVox" or (known == "Internet Archive" and provider == known)):
        return f"Audiobook · {known}"
    return f"{label} · {known}" if known else label


@dataclass(frozen=True, slots=True)
class BrowserControl:
    action: str
    label: str
    occurrence: str | None = None
    value: str | int | float | None = None
    direct: bool = False


def playback_fields(projection, snapshot, queue_state):
    payload = projection.to_dict()
    if payload.get("safe_error"):
        # Adapter diagnostics can include arbitrary vendor text. Their full context stays on the host.
        payload["safe_error"] = "Playback failed. See the Mariana terminal for details."
    payload.update(
        source_label=source_label(snapshot.media),
        advisories=source_advisories(snapshot.media) if snapshot.media else None,
        occurrence=snapshot.session_id or None,
        playback_rate=snapshot.playback_rate,
        volume=round(snapshot.volume * 100),
        muted=snapshot.muted,
        queue_order=queue_state.get("root_strategy") or "sequential",
        queue_repeat=queue_state.get("repeat_mode") or "off",
    )
    return payload


def prepare(data, playback):
    action, value = data.get("action"), data.get("value")
    target = data.get("occurrence")
    if not isinstance(action, str) or set(data) - {"action", "value", "occurrence"}:
        raise ValueError("Invalid playback control.")
    if action == "shuffle":
        if target is not None or type(value) is not bool:
            raise ValueError("Choose a shuffle state.")
        order = "shuffle" if value else "sequential"
        return BrowserControl(action, f"queue order {order}", value=order)
    if action == "repeat":
        if target is not None or value not in ("off", "one", "all"):
            raise ValueError("Choose a repeat mode.")
        return BrowserControl(action, f"queue repeat {value}", value=value)
    if action == "volume" and target is None and type(value) is int and 0 <= value <= 100:
        return BrowserControl(action, f"volume {value}", value=value, direct=True)
    if action == "mute" and target is None and type(value) is bool:
        return BrowserControl(action, "m", value=value, direct=True)
    if not isinstance(target, str) or target != playback.get("occurrence") or not playback.get("media_id"):
        raise ValueError("Current recording changed. Try again on the current item.")
    if action in {"download-art", "download-audio"}:
        if set(data) != {"action", "occurrence"} or not target:
            raise ValueError("Select the current recording only.")
        if action == "download-art":
            if playback.get("cover_key") or playback.get("cover_state") not in {"unavailable", "disabled", "error"}:
                raise ValueError("Wait for the current artwork or save the existing image.")
            return BrowserControl(action, "Download current artwork on host (may update cover tags)", target)
        if playback.get("audio_downloadable") is not True or playback.get("live"):
            raise ValueError("The current audio is unavailable for download.")
        return BrowserControl(action, "Download current audio on host (MP3)", target)
    if action in {"chapter-like", "chapter-unlike"}:
        if type(value) not in (int, float) or not 0 <= value <= 1e9:
            raise ValueError("Select a current chapter.")
        for marker in playback.get("chapter_markers") or []:
            if marker["start_time"] == value:
                operation = "like" if action == "chapter-like" else "unlike"
                return BrowserControl(action, f"chapters {operation} {marker['index']}", target, value)
        raise ValueError("The chapter list changed.")
    if action == "replay" and value is None and playback.get("seekable") and not playback.get("live"):
        return BrowserControl(action, "..", target, direct=True)
    if action == "seek":
        duration = playback.get("duration_seconds")
        if (not playback.get("seekable") or playback.get("live") or not duration
                or not (type(value) is int or type(value) is float) or not 0 <= value <= duration
                or playback.get("state") not in {"paused", "playing"}):
            raise ValueError("Choose a valid seek position on the current recording.")
        if not math.isfinite(value):
            raise ValueError("Choose a finite seek position.")
        return BrowserControl(action, f"seek {value:.3f}s", target, value, True)
    if action == "speed":
        if (not isinstance(value, (int, float)) or isinstance(value, bool) or not 0.5 <= value <= 2
                or playback.get("live") or not playback.get("seekable")):
            raise ValueError("Playback speed requires a finite seekable recording and a rate from 0.5 to 2.")
        return BrowserControl(action, f"speed {value:g}", target, value, True)
    if action == "favorite" and value is None:
        return BrowserControl(action, "fav !", target)
    if action == "rating" and type(value) is int and 0 <= value <= 5:
        return BrowserControl(action, f"rating {value or 'clear'}", target, value)
    if action in {"play", "pause", "previous", "next"} and value is None:
        return BrowserControl(action, action, target, direct=True)
    raise ValueError("Invalid playback control.")


def apply(intent, *, snap, dispatch, control):
    action = intent.action
    if action in {"shuffle", "repeat", "volume"}:
        dispatch(intent.label)
        return {"ok": True}
    snapshot = snap()
    if action == "mute":
        if snapshot.muted != intent.value:
            dispatch(intent.label)
        return {"ok": True}
    if snapshot.media is None or snapshot.session_id != intent.occurrence:
        return {"ok": False, "error": "Current recording changed. Try again on the current item."}
    target = {"media_id": snapshot.media.stable_id}
    if action == "download-art":
        return control("artwork.download", target)
    if action == "download-audio":
        return control("download.current", {**target, "format": "mp3"})
    if action == "speed":
        dispatch(intent.label)
        return {"ok": True}
    if action == "replay":
        return control("playback.replay", target)
    if action in {"chapter-like", "chapter-unlike"}:
        return control("chapter.like", {**target, "start": intent.value, "liked": action == "chapter-like"})
    if action == "favorite":
        return control("favorite.toggle", target)
    if action == "rating":
        return control("rating.set", {**target, "rating": intent.value})
    if action == "seek":
        target["target_seconds"] = intent.value
    return control(f"playback.{action}", {**target, "origin": "web"})
