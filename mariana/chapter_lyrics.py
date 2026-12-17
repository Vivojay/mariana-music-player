"""Chapter-local lyrics for multi-track YouTube streams, without altering playback."""
from __future__ import annotations

import math
import re
from typing import NamedTuple

from .lyrics_display import lookup_title
from .models import MediaSource


class ChapterTrack(NamedTuple):
    title: str
    artist: str | None
    start: float
    duration: float


def chapter_track(snapshot):
    media = snapshot.media
    if not media or media.source != MediaSource.YOUTUBE or len(media.chapters) < 2:
        return None
    chapter = snapshot.current_chapter or media.chapter_at(snapshot.position)
    if not chapter or not isinstance(chapter.title, str):
        return None
    start, end = chapter.start_time, chapter.end_time
    if (not all(isinstance(x, (int, float)) and math.isfinite(x) for x in (start, end))
            or not 0 <= start < end or not start <= snapshot.position < end):
        return None
    title = re.sub(r"^\s*(?:track\s*)?\d{1,3}\s*[.):–—-]\s+", "", chapter.title, flags=re.I).strip()
    if not title or re.fullmatch(r"(chapter|track)\s*\d+", title, re.I):
        return None
    artist = (media.artist or "").strip() or None
    if artist:
        artist = re.sub(r"\s+-\s+Topic$", "", artist, flags=re.I)
    if not artist:
        parts = re.split(r"\s+[-–—]\s+", media.title or "", maxsplit=1)
        artist = parts[0].strip() if len(parts) == 2 else None
    if not artist:
        parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
        if len(parts) == 2:
            artist, title = parts
    if re.search(r"(?:https?://|file:|[a-z]:[\\/]|[\x00-\x1f])", title + (artist or ""), re.I):
        return None
    return ChapterTrack(lookup_title(title, artist) or title, artist, start, end - start)
