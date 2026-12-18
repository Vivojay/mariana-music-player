"""Recording credits for a requested lyrics panel. Keep media/library identity unchanged."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

import requests

from .lyric_lookup import declared, field, norm, seconds

_EDITION = re.compile(r"\b(remix|live|karaoke|instrumental|cover|demo|acoustic|sped up|slowed|radio edit)\b", re.I)
_SOUNDTRACK = re.compile(r"\s*[\[(](?:original (?:motion picture |film )?soundtrack|soundtrack|ost|(?:19|20)\d\d)[\])]\s*$", re.I)


def album_key(name):
    return norm(_SOUNDTRACK.sub("", _SOUNDTRACK.sub("", name or "")))


def credits(record):
    """Use the recording's credited names, in order, never the release's various artists."""
    people = record.get("artist-credit")
    if not isinstance(people, list):
        return ()
    names = []
    for credit in people[:16]:
        if not isinstance(credit, dict):
            continue
        artist = credit.get("artist")
        name = field(credit.get("name")) or field(artist.get("name") if isinstance(artist, dict) else None)
        if name and name not in names:
            names.append(name)
    return tuple(names) if field(", ".join(names)) else ()


def millis(value):
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) < 10:
        value = int(value)
    if isinstance(value, (float, int)) and not isinstance(value, bool) and 0 < value <= 86400000:
        return seconds(value / 1000)
    return None


@dataclass(frozen=True)
class Candidate:
    names: tuple[str, ...]
    album: str
    corroboration: int


def match(identity, rows):
    """Accept an exact title with corroboration. Ties across artists require a choice."""
    choices = []
    wanted = norm(identity.title)
    for row in rows[:50]:
        if not isinstance(row, dict) or norm(field(row.get("title"))) != wanted:
            continue
        part = field(row.get("disambiguation"))
        if _EDITION.search(part) and not _EDITION.search(identity.title):
            continue
        names = credits(row)
        if not names:
            continue
        if identity.artist and norm(identity.artist) not in {norm(s) for s in (*names, ", ".join(names))}:
            continue
        releases = row.get("releases")
        albums = [field(r.get("title")) for r in releases[:25] if isinstance(r, dict)] if isinstance(releases, list) else []
        albums = [a for a in albums if a]
        album = next((a for a in albums if album_key(a) == album_key(identity.album)), "")
        length = millis(row.get("length"))
        delta = abs(length - identity.duration) if length and identity.duration else None
        if delta is not None and delta > 4:
            continue
        if not album and (delta is None or delta > 3):
            continue
        if identity.album and albums and not album and not identity.artist:
            continue
        score = 2 * bool(album) + int(delta is not None and delta <= 3)
        choices.append(Candidate(names, album or identity.album or (albums[0] if albums else ""), score))
    if not choices:
        return None, "No confident recording match" if rows else "No recordings returned"
    best = max(choices, key=lambda c: c.corroboration)
    keys = {tuple(sorted(norm(n) for n in c.names)) for c in choices if c.corroboration == best.corroboration}
    if len(keys) != 1:
        return None, "Several artists match this title"
    return best, "Recording matched"


def resolve(client, identity, *, manual=False, refresh=False):
    """Resolve missing credits or disambiguate a manually entered performer."""
    identity = declared(identity)
    reason = ""
    names = ()
    if identity.title and (not identity.artist or manual) and (identity.duration or identity.album):
        try:
            rows = client.lyric_recordings(identity.title, refresh=refresh)
            if not isinstance(rows, list):
                raise ValueError("Malformed recording list")
            matched, reason = match(identity, rows)
        except (ValueError, TypeError, AttributeError, requests.RequestException, OSError):
            matched, reason = None, "Recording search unavailable"
        if matched:
            names = matched.names
            identity = replace(identity, artist=", ".join(names), album=matched.album or None)
    info: dict[str, Any] = {
        "artist": identity.artist or "",
        "album": identity.album or "",
        "musicbrainz": reason,
        "source": "MusicBrainz" if names else "",
    }
    if not names and identity.artist and "acoustid" in (identity.provenance or ()):
        info["source"] = "Saved fingerprint"
    return replace(identity, metadata={"lyric_names": names, "lyric_info": info}), info
