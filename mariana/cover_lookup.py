"""On-demand cover resolution for the local desktop's current item."""
from __future__ import annotations

import threading
from contextlib import suppress
from pathlib import Path
from uuid import UUID

from mutagen import File

from . import cover_files, lyric_recording
from .artwork import ArtworkCancelled, ArtworkError, ArtworkOrigin
from .identity import fingerprint_file
from .listening_cache import MISS, Superseded, checkpoint, lookup_scope
from .lyric_lookup import declared, field, local_identity
from .lyrics_display import lookup_title
from .models import IdentityStatus, MediaSource, TrackIdentity


def mbid(value):
    try:
        result = str(UUID(str(value)))
        return result if result != str(UUID(int=0)) else None
    except (ValueError, TypeError, AttributeError):
        return None


def tags_for(path):
    found = {}
    try:
        audio = File(path, easy=False)
        for k, v in (getattr(audio, "tags", None) or {}).items():
            key = str(k).lower().split(":")[-1].replace(" ", "").replace("_", "")
            if key not in {"musicbrainzalbumid", "musicbrainztrackid", "album", "talb", "©alb",
                           "artist", "tpe1", "©art", "title", "tit2", "©nam"}:
                continue
            v = getattr(v, "text", v)
            if isinstance(v, (list, tuple)):
                v = v[0] if v else ""
            if isinstance(v, bytes):
                v = v.decode("utf-8", errors="ignore")
            if value := field(v):
                found[key] = value
    except Exception:
        pass
    return found


def editions(rows, album, require_unique=False):
    if not isinstance(rows, list):
        return []
    eligible = []
    for row in rows:
        if not isinstance(row, dict) or not (rid := mbid(row.get("id"))):
            continue
        title = lyric_recording.album_key(field(row.get("title")))
        if not title or (album and title != lyric_recording.album_key(album)):
            continue
        if row.get("status") in ("Bootleg", "Pseudo-Release", "Promotion"):
            continue
        eligible.append((title, str(row.get("date") or "9999"), rid))
    if require_unique and len({title for title, _, _ in eligible}) > 1:
        return []
    return list(dict.fromkeys(row[2] for row in sorted(eligible)))[:3]


class CoverLookup:
    def __init__(self, service, originals):
        self.service = service
        self.originals = originals
        self.cache = service.listening_cache
        self._pending = {}
        self._lock = threading.Lock()

    def _by_recording(self, rid, album):
        data = self.service.musicbrainz.recording(rid)
        rows = data.get("releases") if isinstance(data, dict) else []
        return editions(rows, album, not album)

    def releases(self, media, path):
        tags = tags_for(path) if path else {}
        if rid := mbid(tags.get("musicbrainzalbumid")):
            return [rid]
        def tag(keys):
            return next((tags[k] for k in keys if k in tags), None)
        artist = tag(("artist","tpe1","©art")) or field(media.artist)
        title = tag(("title","tit2","©nam")) or field(media.title)
        album = tag(("album","talb","©alb")) or field(media.album)
        track = TrackIdentity(IdentityStatus.NO_MATCH, title=lookup_title(title, artist),
                              artist=artist, album=album, duration=media.duration)
        track = local_identity(self.service, media, declared(track))
        rid = mbid(tags.get("musicbrainztrackid") or track.recording_mbid)
        if rid and (ids := self._by_recording(rid, track.album)):
            return ids
        if track.title:
            try:
                rows = self.service.musicbrainz.lyric_recordings(track.title)
            except (OSError, ValueError):
                rows = []
            winner, _ = lyric_recording.match(track, rows)
            if winner:
                releases = []
                for row in rows:
                    match, _ = lyric_recording.match(track, [row])
                    if match and match.names == winner.names and match.corroboration == winner.corroboration:
                        releases.extend(row.get("releases") or [])
                if ids := editions(releases, track.album, not track.album):
                    return ids
        if path and self.service.acoustid.api_key:
            checkpoint()
            saved = self.service.saved_fingerprint(media)
            if not saved:
                terms = [media.stable_id, cover_files.signature(path)]
                local = self.cache.get("local-fingerprint", terms)
                if isinstance(local, list) and len(local) == 2:
                    saved = local
                else:
                    saved = fingerprint_file(str(path), self.service.fpcalc_bin)
                    if cover_files.signature(path) != terms[1]:
                        return []
                    self.cache.put("local-fingerprint", terms, saved, 30 * 86400)
            length, fingerprint = saved
            candidate = self.service.acoustid.identify(length, fingerprint, expected_duration=media.duration)
            if (candidate.status == IdentityStatus.IDENTIFIED and candidate.confidence >= .85
                    and (rid := mbid(candidate.recording_mbid))):
                return self._by_recording(rid, track.album or candidate.album)
        return []

    def _art(self, manager, rid, cancel):
        cache_key = manager._cache_key("release:" + rid)
        if image := manager._read_cached(cache_key, cancel):
            return manager._validate_image(manager._read_bounded(image.path, cancel), image.mime_type)
        if self.cache.get("caa-missing", rid) is not MISS:
            return None
        missing = 0
        for size in ("1200", "500"):
            cover_files.check(cancel)
            try:
                data = manager._fetcher.fetch("https://coverartarchive.org/release/" + rid + "/front-" + size,
                                              cancel=cancel, max_bytes=manager._max_encoded_bytes)
                image = manager._validate_image(data.data, data.content_type)
                manager._store(cache_key, image, ArtworkOrigin.PROVIDER, cancel)
                return image
            except ArtworkCancelled:
                raise
            except ArtworkError as exc:
                response = getattr(exc.__cause__, "response", None)
                if getattr(response, "status_code", None) == 404:
                    missing += 1
                if getattr(response, "status_code", None) in (429, 503):
                    raise
        if missing == 2:
            self.cache.put("caa-missing", rid, True, 1800)
        return None

    def request(self, manager, request, media, cancel):
        path = request.local_path
        expected = None
        if (path is not None) != (media.source == MediaSource.LOCAL):
            return None, "changed"
        if path:
            raw = Path(media.original_uri)
            if raw.is_symlink() or raw.resolve() != path:
                return None, "changed"
            expected = cover_files.signature(path)
        try:
            with lookup_scope(lambda: not cancel.is_set()):
                if request.trusted_provider_url and path is None:
                    data = manager._fetcher.fetch(request.trusted_provider_url, cancel=cancel,
                                                  max_bytes=manager._max_encoded_bytes)
                    art = manager._validate_image(data.data, data.content_type)
                else:
                    ids = self.releases(media, path)
                    art = next((value for rid in ids if (value := self._art(manager, rid, cancel))), None)
                if art is None:
                    return None, "no_match"
                cover_files.check(cancel)
                key = manager._cache_key(request.media_identity)
                if path and cover_files.signature(path) != expected:
                    return None, "changed"
                image = manager._store(key, art, ArtworkOrigin.PROVIDER, cancel)
                if not path:
                    return image, "cached"
                try:
                    outcome = cover_files.embed(path, expected, art, self.originals, cancel)
                except ArtworkCancelled:
                    raise
                except Exception:
                    outcome = "cached"
                if outcome == "locked" and not cancel.is_set():
                    with self._lock:
                        self._pending[request.media_identity] = (path, expected, image)
                return image, outcome
        except Superseded as exc:
            raise ArtworkCancelled() from exc

    def retry_after_release(self, manager, previous):
        with self._lock:
            job = self._pending.pop(previous, None)
        if job is None:
            return
        def retry():
            path, expected, image = job
            cancel = threading.Event()
            try:
                if manager.projection().media_id == previous:
                    return
                data = manager._read_bounded(image.path, cancel)
                art = manager._validate_image(data, image.mime_type)
                cover_files.embed(path, expected, art, self.originals, cancel)
            except Exception:
                pass
        with suppress(RuntimeError):
            manager._executor.submit(retry)
