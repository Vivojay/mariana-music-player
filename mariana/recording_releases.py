"""Resolve album appearances from catalog evidence for the selected YouTube recording."""

from __future__ import annotations

import math
from datetime import date

from .extractor_urls import youtube_recording_id
from .models import MediaRef, MediaSource

_PREFIX = "recording-album:v1:youtube:"
_NO_MATCH = "No matching album found in the catalog results. The source release is still available in media info."
_AMBIGUOUS = "More than one album matches this recording. No album was selected."
_MAX_TRACKLISTS = 6


def _key(media: MediaRef | None) -> str | None:
    if media is None or media.source != MediaSource.YOUTUBE or media.capabilities.live or not media.capabilities.finite:
        return None
    return youtube_recording_id(media.original_uri)


def _text(value: object) -> str:
    if isinstance(value, str) and value.isprintable() and len(value) <= 240:
        return " ".join(value.split())
    return ""


def _id(value):
    return value if type(value) is int and value > 0 else None


def _release(database, key):
    saved = database.get_state(_PREFIX + key)
    if isinstance(saved, dict) and _text(saved.get("album")) and type(saved.get("year")) is int:
        return saved
    return None


def album_details(database, media: MediaRef) -> dict:
    """Passive inspection uses saved evidence and makes no network request."""
    key = _key(media)
    if not key or media.resolver_data.get("album_id"):
        return {}
    release = _release(database, key)
    if release is None:
        if media.album and _text(media.album).casefold() == _text(media.title).casefold():
            return {"album": None, "source_release": media.album, "album_credit": "Unconfirmed. Try 'media album'."}
        return {}
    credit = "Apple Music catalog match"
    if album_id := _id(release.get("collection_id")):
        credit += f" (collection {album_id}, matched by artist, title and duration)"
    details = {"album": release["album"], "album_year": release["year"], "album_credit": credit}
    if media.album and media.album != release["album"]:
        details["source_release"] = media.album
    return details


def _same_recording(row, artist, title, seconds):
    millis = row.get("trackTimeMillis")
    return (row.get("kind") == "song" and _text(row.get("trackName")).casefold() == title.casefold()
            and _text(row.get("artistName")).casefold() == artist.casefold()
            and type(millis) is int and abs(millis / 1000 - seconds) <= 2)


def _album_id(row):
    name = _text(row.get("collectionName"))
    count = row.get("trackCount")
    if name and not name.casefold().endswith((" - single", " - ep")) and type(count) is int and count > 1:
        return _id(row.get("collectionId"))
    return None


def _artist_tracklists(fetch, artist_id, artist, title, seconds):
    # Song search sometimes returns only the single. Inspect this artist's album
    # tracklists and require the same recording evidence inside a collection.
    releases = fetch("lookup", id=artist_id, entity="album", limit=200)
    albums = {album for row in releases if row.get("wrapperType") == "collection"
              and row.get("artistId") == artist_id and _text(row.get("artistName")).casefold() == artist.casefold()
              and (album := _album_id(row))}
    if len(releases) >= 200 or len(albums) > _MAX_TRACKLISTS:
        raise ValueError("The artist catalog is too large to verify in one lookup. No album was selected.")
    matches = set()
    for album in sorted(albums):
        rows = fetch("lookup", id=album, entity="song", limit=200)
        if any(row.get("collectionId") == album and row.get("artistId") == artist_id
               and _same_recording(row, artist, title, seconds) for row in rows):
            matches.add(album)
            if len(matches) > 1:
                break
    return matches


def lookup_album(database, media: MediaRef | None, *, fetch=None) -> str:
    key = _key(media)
    if media is None or not key:
        raise ValueError("Play a finite YouTube recording before looking up its album.")
    if media.resolver_data.get("album_id") and media.album:
        return f"Selected album: {media.album}"
    existing = _release(database, key)
    if existing:
        return f"Album: {existing['album']} ({existing['year']})"
    artist, title = _text(media.artist), _text(media.title)
    seconds = media.duration
    if (not artist or not title or not isinstance(seconds, (int, float)) or isinstance(seconds, bool)
            or not math.isfinite(seconds) or seconds <= 0):
        raise ValueError("Album lookup needs the recording's artist, title, and duration.")
    if fetch is None:
        from .artist_catalogues import apple_rows

        fetch = apple_rows
    songs = fetch("search", term=f"{artist} {title}", media="music", entity="song", limit=100)
    tracks = [song for song in songs if _same_recording(song, artist, title, seconds)]
    candidates = {album for song in tracks if (album := _album_id(song))}
    if not candidates:
        artists = {artist_id for song in tracks if (artist_id := _id(song.get("artistId")))}
        if len(artists) == 1:
            candidates = _artist_tracklists(fetch, artists.pop(), artist, title, seconds)
    if not candidates:
        return _NO_MATCH
    if len(candidates) != 1:
        return _AMBIGUOUS
    album_id = candidates.pop()
    for row in fetch("lookup", id=album_id, entity="album"):
        name = _text(row.get("collectionName"))
        if (row.get("wrapperType") != "collection" or row.get("collectionId") != album_id or not name
                or name.casefold().endswith((" - single", " - ep"))
                or _text(row.get("artistName")).casefold() != artist.casefold()):
            continue
        try:
            year = date.fromisoformat(_text(row.get("releaseDate"))[:10]).year
        except ValueError:
            continue
        database.set_state(_PREFIX + key, {"album": name, "year": year, "collection_id": album_id})
        return f"Album: {name} ({year})"
    return "Could not confirm the album and its release year in the catalog."
