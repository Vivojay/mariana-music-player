"""Explicit-request, session-bound lyrics presentation on the source playback clock.

The resolver is the existing IdentificationService.lyrics boundary: local/embedded
lyrics precede its cache and provider lookup. Merely observing playback never
performs I/O or discloses metadata. One daemon worker and one replaceable pending
request bound work even when the source or user intent changes rapidly.
"""

from __future__ import annotations

import contextlib
import math
import re
import threading
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace
from typing import Protocol

from .lyrics_timeline import (
    MAX_SYNCED_LYRICS_CHARACTERS,
    LyricsTimeline,
    TimedLyricLine,
    timeline_from_result,
    validate_user_offset,
)
from .models import IdentityStatus, LyricsResult, MediaRef, PlaybackSnapshot, PlaybackState, TrackIdentity

MAX_PLAIN_CHARACTERS = 64_000
MAX_LINE_CHARACTERS = 2_000
SOURCE_SAMPLE_INTERVAL_SECONDS = 0.1
_MEDIA_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
_PRIVATE_REFERENCE = re.compile(r"https?://|file:|[A-Za-z]:[\\/]|/(?:home|Users|tmp)/|\\\\", re.IGNORECASE)
_UNSAFE_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


class LyricsResolver(Protocol):
    def lyrics(self, media: MediaRef, identity: TrackIdentity, refresh: bool = False) -> LyricsResult: ...
    def search_lyrics(self, identity: TrackIdentity) -> LyricsResult: ...


@dataclass(frozen=True, slots=True)
class _Request:
    generation: int
    media: MediaRef
    identity: TrackIdentity
    refresh: bool
    query: tuple[str,str] | None = None
    selection: LyricsResult | None = None
    extras: bool = False


def _text(value: object, maximum: int) -> str | None:
    if not isinstance(value, str):
        return None
    return _UNSAFE_TEXT.sub("", value[:maximum]).replace("\r\n", "\n").strip() or None


def _source(result: LyricsResult) -> tuple[str | None, str | None]:
    provider = _text(result.provider, 80)
    if provider and (_PRIVATE_REFERENCE.search(provider) or "\n" in provider or "\t" in provider):
        provider = None
    if provider == "local-sidecar":
        return provider, "Lyrics from the local LRC sidecar"
    if provider == "embedded":
        return provider, "Lyrics from embedded file metadata"
    if provider == "LRCLIB":
        return provider, "Lyrics provided by LRCLIB"
    attribution = _text(result.attribution, 240)
    if attribution and _PRIVATE_REFERENCE.search(attribution):
        attribution = None
    return provider, attribution or (f"Lyrics provided by {provider}" if provider else None)


def _line(line: TimedLyricLine | None) -> dict[str, object] | None:
    return {"start_ms": line.start_ms, "text": _text(line.text, MAX_LINE_CHARACTERS) or ""} if line else None


def _position(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return 0.0
    return max(0.0, min(float(value), 1e9))


def _identity_key(identity: TrackIdentity | None) -> tuple[object, ...] | None:
    if identity is None:
        return None
    return (identity.status, identity.recording_mbid, identity.title, identity.artist, identity.album, identity.duration)


class LyricsPresentationService:
    """Thread-safe, bounded projection; callers own playback and provider lifetime.

    ``on_change`` receives only allowlisted dictionaries, serialized in revision
    order. It should be fast (e.g. enqueue a desktop event). ``session_id`` is an
    internal playback token and is never included in the projection. ``close``
    invalidates work immediately without waiting for an in-flight source/provider
    call; the existing resolver's own timeouts bound its I/O. Optional ``snapshot``
    sampling runs only while the lyrics view is open and calls the
    authoritative source outside the lyrics condition.
    """

    def __init__(
        self,
        identification: LyricsResolver,
        *,
        database=None,
        on_change: Callable[[dict[str, object]], None] | None = None,
        snapshot: Callable[[], PlaybackSnapshot] | None = None,
        permitted: Callable[[MediaRef], bool] | None = None,
    ):
        self._database = database
        self._identification = identification
        self._on_change = on_change
        self._snapshot = snapshot
        self._permitted = permitted
        self._condition = threading.Condition(threading.RLock())
        self._closed = False
        self._worker: threading.Thread | None = None
        self._pending: _Request | None = None
        self._working = False
        self._generation = 0
        self._observation_revision = 0
        self._session_revision = 0
        self._session_id: object = None
        self._media: MediaRef | None = None
        self._identity: TrackIdentity | None = None
        self._track = None
        self._choices = ()
        self._selected = self._recommended = 0
        self._query = None
        self._lookup_info: dict[str, str | int] = {}
        self._duration = None
        self._extras = False
        self._position = 0.0
        self._timeline: LyricsTimeline | None = None
        self._plain: str | None = None
        self._provider: str | None = None
        self._attribution: str | None = None
        self._state = "idle"
        self._reason: str | None = "Request lyrics for the current media"
        self._visible = False
        self._offset = 0
        self._revision = 0
        self._last: dict[str, object] | None = None

    def update_playback(
        self,
        snapshot: PlaybackSnapshot,
        *,
        session_id: object = None,
        identity: TrackIdentity | None = None,
    ) -> dict[str, object]:
        """Refresh the source and follow chapter changes while lyrics are open.

        Pass the source playback-session token to distinguish repeat plays of the
        same media. Supplying changed track identity also invalidates old lyrics.
        Pauses and seeks inside the current song only reselect the cursor.
        """
        with self._condition:
            if self._closed:
                return self._project_locked()
            self._observation_revision += 1
            if session_id is None:
                session_id = getattr(snapshot, "session_id", None)
            media = snapshot.media if snapshot.state not in {PlaybackState.IDLE, PlaybackState.STOPPING} else None
            old_id = self._media.stable_id if self._media else None
            new_id = media.stable_id if media else None
            from .chapter_lyrics import chapter_track
            track = chapter_track(snapshot) if media else None
            changed = old_id != new_id or session_id != self._session_id
            chapter_change = not changed and self._track != track
            # Visibility is a listening-session choice, independent of the active item.
            was_open = self._visible
            self._track = track
            if chapter_change:
                # Keep the view/session open, retire every response for the previous cue sheet.
                self._invalidate_locked()
            if not changed and identity is not None:
                changed = _identity_key(identity) != _identity_key(self._identity)
            if changed:
                self._invalidate_locked()
                self._session_revision += 1
                self._identity = deepcopy(identity)
            elif identity is not None:
                self._identity = deepcopy(identity)
            self._media = media
            if changed or chapter_change:
                self._offset = self._read_offset() if media else 0
            self._duration = getattr(snapshot,"duration",None)
            self._session_id = session_id
            self._position = max(0.0, _position(snapshot.position) - (track.start if track else 0.0))
            if was_open and (changed or chapter_change) and media and _MEDIA_ID.fullmatch(media.stable_id):
                return self.request(media_id=media.stable_id)
            if media is None:
                self._reason = "Waiting for the next track…" if self._visible else "No media is active"
            self._condition.notify_all()
            return self._emit_locked()

    def request(
        self,
        *,
        media_id: str,
        refresh: bool = False,
        identity: TrackIdentity | None = None,
        query: tuple[str,str] | None = None,
        choice: int | None = None,
        ticket: int | None = None,
        extras: bool | None = None,
    ) -> dict[str, object]:
        """Explicitly show/load lyrics through the existing resolver, asynchronously.

        Optional identity should come from the application's existing identity
        cache. Without it, use the current media's declared metadata; there is no
        automatic fingerprinting or inference from private filenames/URLs.
        """
        with self._condition:
            self._require_current_locked(media_id)
            if not isinstance(refresh, bool):
                raise ValueError("Lyrics refresh must be a boolean")
            from .lyric_lookup import field
            selection = None
            if query is not None:
                if (not isinstance(query,tuple) or len(query)!=2
                        or any(not isinstance(v,str) or len(v)>200 for v in query)
                        or not field(query[0]) or (query[1].strip() and not field(query[1]))):
                    raise ValueError("Use a song title and optional artist without URLs or paths.")
                query = (field(query[0]), field(query[1]))
            if choice is not None:
                if (type(choice) is not int or type(ticket) is not int or ticket != self._generation
                        or not self._visible or choice<1 or choice>len(self._choices)):
                    raise ValueError("Those matches have changed. Search for lyrics again.")
                from .lyric_lookup import version, with_info
                match = self._choices[choice-1]
                selection = with_info(version(match.lyrics, self._choices, choice, self._recommended), {"artist": match.artist, "album": match.album,
                                                      "source": "Selected recording", "title": match.title})
            if choice is not None or query is not None:
                refresh = True
            identity_changed = identity is not None and _identity_key(identity) != _identity_key(self._identity)
            if identity_changed:
                self._invalidate_locked()
                self._session_revision += 1
                self._identity = deepcopy(identity)
            if extras is not None and type(extras) is not bool:
                raise ValueError("Invalid lyrics source preference")
            changed_sources = extras is not None and self._extras != extras
            if extras is not None:
                self._extras = extras
            self._visible = True
            if not changed_sources and not refresh and self._state in {"loading", "timed", "plain"}:
                self._condition.notify_all()
                return self._emit_locked()
            self._generation += 1
            media = self._media
            assert media is not None
            # Copy only resolver input fields: large/private resolver_data is not
            # needed by IdentificationService.lyrics and must not be retained.
            request_media = replace(media, resolver_data={}, chapters=[], capabilities=replace(media.capabilities))
            from .lyrics_display import lookup_title
            request_identity = deepcopy(self._identity) if self._identity else TrackIdentity(
                IdentityStatus.IDENTIFIED if media.title and media.artist else IdentityStatus.NO_MATCH,
                title=lookup_title(media.title, media.artist),
                artist=media.artist,
                album=media.album,
                duration=media.duration,
            )
            track = self._track
            if track is not None:
                request_media = replace(request_media, title=track.title, artist=track.artist,
                                        duration=track.duration, album=None)
                request_identity = TrackIdentity(
                    IdentityStatus.IDENTIFIED if track.artist else IdentityStatus.NO_MATCH,
                    title=track.title, artist=track.artist, duration=track.duration,
                    metadata={"chapter_ms": round(track.start*1000)},
                )
            if not request_identity.duration and self._duration:
                request_identity = replace(request_identity,duration=self._duration)
                request_media = replace(request_media,duration=self._duration)
            self._pending = _Request(self._generation,request_media,request_identity,refresh,query,selection,self._extras)
            self._clear_result_locked()
            self._query = query or (field(request_identity.title), field(request_identity.artist))
            self._state = "loading"
            self._reason = "Searching LRCLIB…" if query else "Looking for lyrics…"
            projection = self._emit_locked()
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, name="mariana-lyrics", daemon=True)
                self._worker.start()
            self._condition.notify_all()
            return projection

    def language_source(self, media_id, ticket):
        with self._condition:
            if (not self._visible or not self._media or media_id != self._media.stable_id
                    or ticket != self._generation or self._state not in ("plain", "timed")):
                raise ValueError("The open lyrics changed")
            text = "\n".join(line.text for line in self._timeline.lines) if self._timeline else self._plain
            if not text or len(text) > 64000:
                raise ValueError("No suitable lyrics")
            return text

    def _offset_key(self):
        if self._media is None:
            raise ValueError("Play a recording before setting a lyrics offset")
        chapter = round(self._track.start * 1000) if self._track else "whole"
        return f"lyrics.offset.v1.{self._media.stable_id}.{chapter}"

    def _read_offset(self):
        import sqlite3
        if self._database is not None:
            try:
                return validate_user_offset(self._database.get_state(self._offset_key(), 0))
            except (ValueError, TypeError, sqlite3.Error, OSError):
                pass
        return 0

    def set_offset(self, media_id: str, offset_ms: int) -> dict[str, object]:
        offset = validate_user_offset(offset_ms)
        with self._condition:
            self._require_current_locked(media_id)
            if self._database is not None:
                import sqlite3
                try:
                    self._database.set_state(self._offset_key(), offset)
                except (sqlite3.Error, OSError) as exc:
                    raise ValueError("Could not save lyrics timing on this device") from exc
            self._offset = offset
            return self._emit_locked()

    def hide(self) -> dict[str, object]:
        with self._condition:
            self._visible = False
            self._extras = False
            self._observation_revision += 1
            # Hidden work must not reopen the panel. Drop its ability to publish.
            if self._state == "loading":
                self._invalidate_locked()
            self._condition.notify_all()
            return self._emit_locked()

    def projection(self, *, delay_seconds: float = 0., sample: PlaybackSnapshot | None = None) -> dict[str, object]:
        """An optional per-view delay never changes the host cursor or recording offset."""
        with self._condition:
            delay = float(delay_seconds) if math.isfinite(delay_seconds) else 0.
            if sample is not None and sample.session_id != self._session_id:
                return {}
            return deepcopy(self._project_locked(max(-60., min(240., delay)), sample))

    def wait_for_idle(self, timeout: float = 1.0) -> bool:
        """Bounded synchronization for tests and non-UI callers, never polling."""
        with self._condition:
            return self._condition.wait_for(lambda: not self._working and self._pending is None, timeout)

    def close(self) -> None:
        with self._condition:
            if self._closed:
                return
            self._closed = True
            self._invalidate_locked()
            self._visible = False
            self._reason = "Lyrics service is closed"
            self._condition.notify_all()

    def _require_current_locked(self, media_id: str) -> None:
        if self._closed:
            raise RuntimeError("Lyrics service is closed")
        if not self._media or media_id != self._media.stable_id or not _MEDIA_ID.fullmatch(media_id):
            raise ValueError("Playback changed; request lyrics for the current media")

    def _clear_result_locked(self) -> None:
        self._timeline = None
        self._choices = ()
        self._selected = self._recommended = 0
        self._query = None
        self._lookup_info = {}
        self._plain = None
        self._provider = None
        self._attribution = None

    def _invalidate_locked(self) -> None:
        self._generation += 1
        self._pending = None
        self._clear_result_locked()
        self._state = "idle"
        self._reason = "Request lyrics for the current media"

    def _run(self) -> None:
        while True:
            with self._condition:
                observation = None
                while not self._closed and self._pending is None:
                    if not self._can_sample_locked():
                        self._condition.wait()
                        continue
                    interval = SOURCE_SAMPLE_INTERVAL_SECONDS if self._state == "timed" else .7
                    notified = self._condition.wait(interval)
                    if not notified and self._can_sample_locked() and self._pending is None:
                        observation = (self._generation, self._observation_revision)
                        break
                if self._closed:
                    return
                request = self._pending
                self._pending = None
                self._working = True
            if observation is not None and request is None:
                self._sample_source(observation)
                continue
            assert request is not None
            choices = ()
            totals = {}
            try:
                from .listening_cache import lookup_scope, meter

                def current(generation=request.generation):
                    with self._condition:
                        return not self._closed and self._visible and generation == self._generation

                force = request.refresh and not request.query and not request.selection
                with lookup_scope(current, force), meter(request.extras) as totals:
                    if self._permitted is not None and not self._permitted(request.media):
                        raise ValueError("Lyrics unavailable for blocked media")
                    if request.selection is not None:
                        result = request.selection
                        remember = getattr(self._identification, "remember_lyrics", None)
                        if remember and current():
                            try:
                                remember(request.media, request.identity, result)
                            except Exception:
                                totals["unsaved"] = True
                    elif request.query is not None:
                        title,artist = request.query
                        from .lyric_lookup import Options, norm
                        album = request.identity.album if norm(title) == norm(request.identity.title) else None
                        manual = TrackIdentity(IdentityStatus.NO_MATCH, title=title, artist=artist or None,
                                               album=album, duration=request.identity.duration)
                        result = self._identification.search_lyrics(manual)
                        # A confident manual search previews immediately. Only the explicit
                        # choice path above persists an override for this file and chapter.
                        suggested = getattr(result, "recommended", 0)
                        if isinstance(result, Options) and 1 <= suggested <= len(result.choices):
                            from .lyric_lookup import version, with_info
                            preview = version(result.choices[suggested-1].lyrics, result.choices, suggested, suggested)
                            result = with_info(preview, getattr(result, "lookup_info", None))
                    else:
                        result = self._identification.lyrics(request.media, request.identity, refresh=request.refresh)
                if not isinstance(result, LyricsResult):
                    raise ValueError("Malformed lyrics result")
                # Never send an over-sized or incorrectly typed provider payload
                # into the parser. The parser separately bounds cue counts.
                synced = result.synced if isinstance(result.synced, str) else None
                if synced is not None and len(synced) > MAX_SYNCED_LYRICS_CHARACTERS:
                    synced = None
                result = replace(result, synced=synced)
                try:
                    timeline = timeline_from_result(
                        request.media.stable_id, result, duration_seconds=request.media.duration,
                    )
                except (TypeError, ValueError, OverflowError):
                    # For example, a malformed offset can exceed Python's
                    # integer-digit limit before the LRC parser can validate it.
                    timeline = None
                plain = _text(result.plain, MAX_PLAIN_CHARACTERS) if result.status == IdentityStatus.IDENTIFIED else None
                provider, attribution = _source(result) if timeline or plain else (None,None)
                choices = getattr(result,"choices",())
                state = "timed" if timeline else "plain" if plain else "unavailable"
                reason = None if timeline else (
                    "Plain lyrics without timestamps" if plain else
                    getattr(result,"note","") or
                    ("Lyrics provider is offline and no cached lyrics were available" if result.status == IdentityStatus.OFFLINE else
                    "Missing artist or title metadata. Add the tags or a matching .lrc file."
                    if not request.identity.title or not request.identity.artist else
                    "No matching lyrics found. Try another title or artist.")
                )
            except Exception:
                timeline, plain, provider, attribution = None, None, None, None
                state, reason = "error", "Lyrics could not be loaded safely"
            with self._condition:
                self._working = False
                if not self._closed and request.generation == self._generation:
                    self._choices = choices
                    self._selected = getattr(result, "selected", 0) if choices else 0
                    self._recommended = getattr(result, "recommended", 0) if choices else 0
                    info = getattr(result, "lookup_info", None) if state != "error" else None
                    if isinstance(info, dict):
                        from .lyric_lookup import field
                        artist = field(info.get("artist"))
                        if artist and self._query:
                            self._query = (field(info.get("title")) or self._query[0], artist)
                        self._lookup_info = {k: field(info.get(k)) for k in ("album", "musicbrainz", "source")}
                        for key in ("other", "alternate"):
                            self._lookup_info[key] = field(info.get(key))
                        if type(info.get("requests")) is int:
                            self._lookup_info.update(requests=info["requests"], records=info.get("records", 0))
                    self._lookup_info.update(totals)
                    self._timeline, self._plain = timeline, plain
                    self._provider, self._attribution = provider, attribution
                    self._state, self._reason = state, reason
                    self._emit_locked()
                self._condition.notify_all()

    def _can_sample_locked(self) -> bool:
        return self._snapshot is not None and self._visible and not self._closed

    def _sample_source(self, observation: tuple[int, int]) -> None:
        # Never call the source while holding the lyrics condition. A slow or
        # re-entrant source must not block hide, media updates, or shutdown.
        snapshot_provider = self._snapshot
        sampled = None
        if snapshot_provider is not None:
            with contextlib.suppress(Exception):
                candidate = snapshot_provider()
                if isinstance(candidate, PlaybackSnapshot):
                    sampled = candidate
        with self._condition:
            self._working = False
            if (
                sampled is not None
                and self._can_sample_locked()
                and observation == (self._generation, self._observation_revision)
            ):
                # The revision also protects seeks/pauses supplied by an explicit
                # observer while this source read was in flight. This RLock keeps
                # checking the observation and applying it one atomic operation.
                self.update_playback(sampled)
            self._condition.notify_all()

    def _project_locked(self, delay_seconds: float = 0., sample: PlaybackSnapshot | None = None) -> dict[str, object]:
        source = self._position
        if sample is not None:
            # The last desktop notification may be older than the programme clock.
            source = max(0., _position(sample.position) - (self._track.start if self._track else 0.))
        position = max(0., source - delay_seconds)
        media_id = self._media.stable_id if self._media and _MEDIA_ID.fullmatch(self._media.stable_id) else None
        cursor = self._timeline.cursor(position, user_offset_ms=self._offset) if self._timeline else None
        result: dict[str, object] = {
            "schema_version": 1,
            "revision": self._revision,
            "session_revision": self._session_revision,
            "media_id": media_id,
            "state": self._state,
            "visible": self._visible,
            "available": self._state in {"timed", "plain"},
            "position_ms": round(position * 1_000),
            "offset_ms": self._offset,
            "source_offset_ms": self._timeline.source_offset_ms if self._timeline else 0,
            "extras": self._extras,
            "word_timed": bool(self._visible and self._timeline and self._timeline.word_timed),
            "voice_slots": cursor.active.voice_slots if cursor and cursor.active and self._visible else (),
            "word_lanes": cursor.active.lanes if cursor and cursor.active and self._visible else (),
            "active_index": cursor.active_index if cursor else None,
            "line_count": len(self._timeline.lines) if self._timeline else 0,
            "matches": [dict(m.summary(), current=i == self._selected, recommended=i == self._recommended)
                        for i, m in enumerate(self._choices, 1)] if self._visible else [],
            "ticket": self._generation,
            "lookup": dict(self._lookup_info) if self._visible else {},
            "query": [s[:200] if isinstance(s,str) and not (_PRIVATE_REFERENCE.search(s) or _UNSAFE_TEXT.search(s)) else ""
                      for s in self._query] if self._visible and self._query else [],
            "previous": _line(cursor.previous) if cursor else None,
            "active": _line(cursor.active) if cursor else None,
            "following": _line(cursor.following) if cursor else None,
            "plain": self._plain if self._state == "plain" else None,
            "provider": self._provider,
            "attribution": self._attribution,
            "unavailable_reason": self._reason,
        }

        if sample is not None and self._visible and self._timeline and cursor and self._state == "timed":
            # Permit a local boundary crossing in either direction between state reads.
            # Do not change the desktop projection or share the full timeline.
            index = cursor.active_index
            start = -1 if index is None else index
            lines = self._timeline.lines[max(0, start - 1):start + 4]
            if index is None and cursor.following is None:
                lines = ()
            result["cueWindow"] = [
                {"start_ms": line.start_ms, "text": _text(line.text, MAX_LINE_CHARACTERS) or "",
                 "lanes": line.lanes, "voices": line.voice_slots}
                for line in lines
            ]
            result["sampleMs"] = round(source * 1000)
        return result

    def _emit_locked(self) -> dict[str, object]:
        projection = self._project_locked()
        if projection != self._last:
            self._revision += 1
            projection["revision"] = self._revision
            self._last = deepcopy(projection)
            if not self._closed and self._on_change:
                with contextlib.suppress(Exception):
                    self._on_change(deepcopy(projection))
        return deepcopy(projection)
