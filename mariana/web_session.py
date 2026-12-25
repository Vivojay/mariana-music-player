"""Single-browser, loopback presentation of the owning Mariana terminal session."""
from __future__ import annotations

import asyncio
import hmac
import json
import math
import re
import secrets
import sys
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from contextlib import nullcontext, redirect_stdout, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from . import paired_picture, studio_api
from .browser_assets import browser_surface_assets
from .command_diagnostics import capture_command_failure
from .command_parser import split_command
from .install_prompt_context import InstallPrompt, bind_install_prompt
from .studio_view import VIEWS as STUDIO_VIEWS
from .terminal_player import _TERMINAL_CODES, _OutputTail
from .web_console_style import styled_console_output
from .web_transport import prepare as prepare_control

if TYPE_CHECKING:
    from prompt_toolkit.formatted_text import AnyFormattedText

# These exact noninteractive commands can run without additional approval.
TRANSPORT = frozenset(("p", ".next", ".prev", "seek -10s", "seek +10s", "now", "progress"))
STUDIO_ROUTES = studio_api.ROUTES | frozenset(("video-window", *("studio-" + name for name in STUDIO_VIEWS)))
STUDIO_PATHS = frozenset("/api/" + route for route in STUDIO_ROUTES)
SESSION_LIMIT = 8 * 3600
ACTION_LIMIT = 20
BROWSER_VIEWS = frozenset(("console", "flow"))
BROWSER_FOCUS = frozenset(("command", "search", "library", "now"))
PUBLIC_STATE = ("title", "artist", "display_state", "position_seconds", "duration_seconds",
                "queue_position", "queue_count")
PLAYBACK_CONTROLS = ("cover_key", "cover_state", "audio_downloadable", "chapter_markers", "occurrence", "playback_rate", "state", "media_id", "seekable", "live",
                     "source", "source_label", "advisories", "safe_error", "library_index", "favorite", "queue_order", "queue_repeat",
                     "buffered_seconds", "region", "volume", "muted", "listener_target", "occasion")
FILES = {"/": ("companion.html", "text/html; charset=utf-8"),
         "/device.css": ("device.css", "text/css"), "/region.js": ("region.js", "text/javascript"),
         "/programme.js": ("programme.js", "text/javascript"),
         "/command-input.js": ("command-input.js", "text/javascript"),
         "/command-input.css": ("command-input.css", "text/css"),
         "/video-filters.js": ("video-filters.js", "text/javascript"),
         "/companion-explore.js": ("companion-explore.js", "text/javascript"),
         "/companion-explore.css": ("companion-explore.css", "text/css"),
         "/companion-flow.js": ("companion-flow.js", "text/javascript"),
         "/companion-similar.js": ("companion-similar.js", "text/javascript"),
         "/companion-similar.css": ("companion-similar.css", "text/css"),
         "/companion-console.js": ("companion-console.js", "text/javascript"),
         "/companion-console.css": ("companion-console.css", "text/css"),
         "/companion-home.js": ("companion-home.js", "text/javascript"),
         "/companion-home.css": ("companion-home.css", "text/css"),
         "/companion-collections.js": ("companion-collections.js", "text/javascript"),
         "/companion-collections.css": ("companion-collections.css", "text/css"),
         "/studio-desk.js": ("studio-desk.js", "text/javascript"),
         "/studio-desk.css": ("studio-desk.css", "text/css"),
         "/companion.js": ("companion.js", "text/javascript"),
         "/platform.js": ("platform.js", "text/javascript"),
         "/companion.css": ("companion.css", "text/css"), "/player.css": ("player.css", "text/css")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' blob:; font-src 'self'; frame-src https:; "
       "media-src blob: https://www.brooklynvegan.com https://cdn.brooklynvegan.com https://media.pitchfork.com https://pitchfork.com https://daily.bandcamp.com; "
       "form-action 'none'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")


class _PublishedOutput:
    """Continue local output and share only approved, foreground command writes."""
    def __init__(self, stream, capture):
        self.stream = stream
        self.capture = capture
        self.owner = threading.get_ident()

    def __getattr__(self, key):
        return getattr(self.stream, key)

    def write(self, value):
        written = self.stream.write(value)
        if threading.get_ident() == self.owner:
            self.capture.write(value)
        return written

    def flush(self):
        self.stream.flush()

    def writelines(self, lines):
        for line in lines:
            self.write(line)


def clean_command(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 2048 or not text.strip():
        raise ValueError("Enter a command between 1 and 2048 characters.")
    if any(unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"} for char in text):
        raise ValueError("Use a single line without control characters.")
    command = text.strip()
    words = split_command(command)
    if not words or not words[0]:
        raise ValueError("Enter a Mariana command.")
    if words[0].casefold() == "live":
        raise ValueError("Manage public rooms at the host terminal.")
    if words[0].casefold() == "web":
        raise ValueError("The native browser session is already open.")
    return command


def assist_command(data):
    """Expose the installed command syntax to the paired tab using DOM cursor offsets."""
    from .command_assist import command_corrections, command_suggestions

    line, cursor = data.get("line"), data.get("cursor")
    reviewing = data.get("correctionsOnly", False)
    if (not isinstance(line, str) or len(line) > 2048 or type(cursor) is not int
            or type(reviewing) is not bool or any(unicodedata.category(c) in
                {"Cc", "Cf", "Cs", "Zl", "Zp"} for c in line)):
        raise ValueError("Invalid command text or cursor.")
    # JavaScript uses UTF-16 units. Reject a cursor that bisects a surrogate pair.
    offsets = [0]
    for char in line:
        offsets.append(offsets[-1] + (2 if ord(char) > 0xffff else 1))
    try:
        index = offsets.index(cursor)
    except ValueError as error:
        raise ValueError("Invalid command cursor.") from error
    matches = command_corrections(line) if reviewing else command_suggestions(line, index, limit=20)
    results = []
    for match in matches:
        text = line[:match.start] + match.text + line[match.end:]
        if text.strip().split(maxsplit=1)[0].casefold() == "web":
            continue
        results.append({"start": offsets[match.start], "end": offsets[match.end], "value": match.text,
                        "label": match.label, "description": match.summary, "correction": match.kind == "correction"})
    return {"suggestions": results}


class NativeSession:
    def __init__(self, *, clock=time.monotonic, trusted=False, share_output=False):
        self.lock = threading.Lock()
        self.clock = clock
        self.host_managed = False
        self.programme: Any = None
        self.output_granted = False
        self.picture_granted = False
        self.started = self.last_contact = clock()
        self.invite = secrets.token_urlsafe(32)
        self.token: str | None = None
        self.reload_ticket: str | None = None
        self.closed = False
        self.playback = {}
        self.sample_time: float | None = None
        self.timing_name = ""
        self.timing_store: Any = None
        self.timing_cache: dict[str, Any] | None = None
        self.listener_delay: Callable[[str], int | None] | None = None
        self.job: dict[str, Any] | None = None
        self.terminal_revision = 0
        self.terminal_error = None
        self.wake = threading.Event()
        self.lyrics_projection: Callable[..., dict[str, Any] | None] | None = None
        self.lyrics_target: str | None = None
        self.lyrics_ticket: int | None = None
        self.search_choice: tuple[str, float, str, tuple] | None = None
        self.current_cover = None
        self.stream_page = None
        self.picture: Any = None
        self.picture_height: int | None = None
        self.studio_view: Any = None
        self.studio_epoch = 0
        self.picture_revision = 0
        self.service_routes = studio_api.ROUTES
        self.service_revision = 0
        self.service_start = self.started
        self.service_count = 0
        self.studio_lock = threading.Lock()
        self.picture_lock = threading.Lock()
        self.history_page = None
        self.recall_requested = False
        self.share_library = False
        self.library: Callable[[], Iterable[tuple[str, str, object, object]]] | None = None
        self.library_path = None
        self.library_request = None
        self.homepage = None
        self.homepage_media = None
        self.homepage_image: Callable[[str], tuple[bytes, str] | None] | None = None
        self.similarity = None
        self.similarity_lock = threading.Lock()
        self.explore: Callable | None = None
        self.explore_lock = threading.Lock()
        self.collections = None
        self.collection_request = None
        self.controls = False
        self.control_request = None
        self.trusted = trusted
        self.install_revocations = 0
        self.share_output = trusted and share_output
        self.browser_action = None
        self.browser_result = ""
        self.action_deadline = 0.0

    @staticmethod
    def _browser_history():
        # A different file from the native prompt. A fresh reader never exposes
        # any session-only text, even when a later invitation uses the same port.
        from .paths import runtime_paths
        from .terminal_history import SessionHistory
        return SessionHistory(runtime_paths().state("terminal", "paired-history.sqlite3"))

    def _recall_allowed(self):
        return bool(self.token and self.trusted and self.share_output and self.share_library and not self.expired())

    def remember_completed(self):
        with self.lock:
            if self.recall_requested and self._recall_allowed() and self.job and self.job["state"] == "running":
                self._browser_history().append_string(self.job["command"])
            self.recall_requested = False

    def expired(self):
        if self.host_managed and self.token:
            return self.closed
        now = self.clock()
        return (self.closed or now - self.started >= SESSION_LIMIT or
                (now - self.last_contact >= (90 if self.token else 300)))

    def _policy(self):
        return {"mode": "session" if self.trusted else "review",
                "shareOutput": self.share_output,
                "expirySeconds": None if self.host_managed else max(0, math.ceil(SESSION_LIMIT - (self.clock() - self.started)))}

    def _change_policy(self, trusted, share_output=False):
        if not (trusted and share_output):
            self.search_choice = None
            self.studio_epoch += 1
            self.picture_height = None
            if self.programme:
                self.programme.close()
            picture, self.picture = self.picture, None
            if picture:
                threading.Thread(target=picture.player.close, daemon=True).start()
            self.recall_requested = False
        if not trusted:
            self.install_revocations += 1
        self.trusted = trusted
        self.share_output = trusted and share_output
        if self.terminal_error and not self.share_output:
            self.terminal_error = {**self.terminal_error, "details": ""}
        return self._policy()

    def approve(self, share_output=False):
        with self.lock:
            if not self.token or self.expired():
                raise ValueError("Connect the browser before changing its approval.")
            self._change_policy(True, share_output)

    def review(self):
        with self.lock:
            self._change_policy(False)

    def _expire_action(self):
        if self.browser_action and self.clock() >= self.action_deadline:
            self.browser_action = None
            self.browser_result = "Browser action expired before acknowledgement."

    def push_browser(self, action, value=None):
        with self.lock:
            if not self.token or self.expired():
                raise ValueError("Connect the browser before sending an action.")
            self._expire_action()
            if self.browser_action:
                raise ValueError("The previous browser action is still waiting for acknowledgement.")
            self.browser_action = {"id": secrets.token_hex(8), "action": action, "value": value}
            self.action_deadline = self.clock() + ACTION_LIMIT
            self.browser_result = "Browser action queued."

    def status(self):
        with self.lock:
            self._expire_action()
            policy = ("Approved for this session; command output "
                      + ("shared." if self.share_output else "private.")) if self.trusted else "Review each browser command."
            return " ".join(filter(None, ("Browser connected." if self.token else "Waiting for browser.",
                                         policy, self.browser_result)))

    def queued(self):
        with self.lock:
            return bool(self.job and self.job["state"] == "queued")

    def browser_policy(self, cmd):
        with self.lock:
            transport = (self.control_request.direct if self.control_request else cmd in TRANSPORT)
            review = not (transport or self.trusted)
            if review and self.job:
                self.job = dict(self.job, state="review")
            return review, transport or self.share_output

    def library_key(self, path):
        token = self.token
        if token is None:
            raise ValueError("Pair the browser first.")
        return hmac.new(token.encode(), str(path).encode('utf-8', 'surrogatepass'), 'sha256').hexdigest()

    def library_page(self, data):
        from .terminal_library import library_page

        library = self.library
        if library is None:
            raise ValueError("The library is not available.")
        return library_page(library(), data.get('query', ''), data.get('offset', 0), self.library_key)

    def library_matches(self, number, key):
        path = self.library_path(number) if self.library_path else None
        return path is not None and hmac.compare_digest(key, self.library_key(path))

    def similarity_page(self, bearer, data):
        from .media_similarity import MODES

        with self.lock:
            if self.expired():
                return 410, {"error": "The connection ended. Run web session in Mariana again."}
            if not self.token or not hmac.compare_digest(bearer, self.token) or not self.share_library:
                return 403, {"error": "Native library access is required to find similar recordings."}
            if not self.similarity:
                return 404, {"error": "Similarity is unavailable in this session."}
            self.last_contact = self.clock()
            number, key, occurrence = data.get("number"), data.get("key"), data.get("occurrence")
            mode, limit = data.get("mode", "hybrid"), data.get("limit", 12)
            if mode not in MODES or type(limit) is not int or not 1 <= limit <= 20:
                return 400, {"error": "Choose a similarity mode and a result limit of 1–20."}
            source = None
            if "number" in data or "key" in data:
                if type(number) is not int or not 1 <= number <= 100_000_000 or occurrence is not None:
                    return 400, {"error": "Invalid library selection."}
                if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
                    return 400, {"error": "Invalid library selection."}
                source = self.library_path(number) if self.library_path else None
                if source is None or not hmac.compare_digest(key, self.library_key(source)):
                    return 409, {"error": "The library changed. Select the recording again."}
            elif not isinstance(occurrence, str) or not occurrence or occurrence != self.playback.get("occurrence"):
                return 409, {"error": "Choose a recording in the native library or play it first."}
        if not self.similarity_lock.acquire(blocking=False):
            return 409, {"error": "A similarity search is still running. Try again shortly."}
        try:
            page = self.similarity(source, occurrence, mode, limit, self.library_key)
        except ValueError as error:
            return 400, {"error": str(error)}
        finally:
            self.similarity_lock.release()
        with self.lock:
            if self.expired():
                return 410, {"error": "The connection ended. Run web session in Mariana again."}
            if occurrence is not None and occurrence != self.playback.get("occurrence"):
                return 409, {"error": "Playback changed. Choose the recording again."}
        return 200, page

    def services(self, value):
        """Restrict the paired v1 adapters for this invitation from the owner prompt."""
        words = value.split()
        with self.lock:
            if words:
                if len(words) != 2 or words[0] not in ("allow", "deny"):
                    raise ValueError("Use web services [allow|deny NAME|all].")
                names = studio_api.ROUTES if words[1] == "all" else frozenset({studio_api.PREFIX + words[1]})
                if not names <= studio_api.ROUTES:
                    raise ValueError("Unknown service. Use web services to list adapters.")
                routes = self.service_routes | names if words[0] == "allow" else self.service_routes - names
                if routes != self.service_routes:
                    self.service_revision += 1
                    self.service_routes = routes

            def listing(paths):
                return ", ".join(sorted(name.removeprefix(studio_api.PREFIX) for name in paths)) or "none"

            return (f"Allowed v1 services: {listing(self.service_routes)}. "
                    f"Denied: {listing(studio_api.ROUTES - self.service_routes)}.")

    def publish_playback(self, playback):
        """Retire the controller picture when its playback occurrence ends."""
        with self.lock:
            if not self.share_library:
                playback.pop("cover_key", None)
                playback.pop("cover_state", None)
                playback.pop("audio_downloadable", None)
            # Retain the source time only on the host, including when a cached
            # projection is handed to a newly approved public device.
            self.sample_time = playback.pop("_sample_time", None)
            self.playback = playback
            picture = self.picture
            if picture is None or picture.occurrence == playback.get("occurrence"):
                return
            self.picture = None
            self.picture_revision += 1
        # Closing may wait on the decoder. Keep the foreground prompt responsive.
        threading.Thread(target=picture.player.close, daemon=True).start()

    def _studio(self, route, bearer, data):
        def approved():
            token = self.token
            return (token is not None and self._recall_allowed() and isinstance(bearer, str)
                    and bearer.isascii() and hmac.compare_digest(token, bearer))

        with self.lock:
            if not approved():
                return 403, {"error": "Session, output and library approval required."}
            routes, revision = self.service_routes, self.service_revision
            if route in studio_api.ROUTES:
                if route not in routes:
                    return 403, {"error": "The owner disabled this service."}
                if data != {}:
                    return 400, {"error": "Expected an empty object."}
                now = self.clock()
                if now - self.service_start >= studio_api.PERIOD:
                    self.service_start, self.service_count = now, 0
                if self.service_count >= studio_api.BURST:
                    return 429, {"error": "Retry after one second."}
                self.service_count += 1
                self.last_contact = now
            epoch, picture, reader = self.studio_epoch, self.picture, self.studio_view
            picture_revision = self.picture_revision
            playback, controls = self.playback, self.controls
        guard = self.picture_lock if route == "video-window" else self.studio_lock
        if not guard.acquire(blocking=False):
            return 409, {"error": "Another studio request is running."}
        try:
            if route in studio_api.ROUTES:
                showing = route in ("studio/v1/transport", "studio/v1/caption-summary") and picture is not None and picture.current()
                captions = None
                if route == "studio/v1/caption-summary" and showing and picture is not None:
                    captions = picture.player.status().get("captions")
                    if not picture.current():
                        return 409, {"error": "Picture changed. Refresh the player."}
                reply = 200, studio_api.describe(route, similarity=self.similarity is not None, routes=routes,
                                                 playback=playback, controls=controls, picture=showing,
                                                 reader=reader, captions=captions)
            elif route == "video-window" and picture and isinstance(data, dict):
                if set(data) in ({"quality"}, {"autoHeight"}):
                    height = data.get("quality", data.get("autoHeight"))
                    if type(height) is not int or height not in (360, 720, 1080):
                        return 400, {"error": "Unsupported video quality."}
                    with self.lock:
                        if not approved() or epoch != self.studio_epoch or picture is not self.picture:
                            return 403, {"error": "Session changed."}
                        self.picture_height = height if "quality" in data else None
                        picture.player.viewer_height = height
                elif data and not (set(data) == {"ticket"} and isinstance(data["ticket"], str)
                                   and re.fullmatch(r"[0-9a-f]{64}", data["ticket"])):
                    return 400, {"error": "Unavailable request."}
                reply = picture.read(data.get("ticket"))
            elif route != "video-window" and reader and not data:
                reply = 200, reader(route.removeprefix("studio-"))
            else:
                return 400, {"error": "Unavailable request."}
        except Exception:
            return 409, {"error": "The studio state changed. Retry from the player."}
        finally:
            guard.release()
        with self.lock:
            if not approved() or epoch != self.studio_epoch or picture is not self.picture:
                return 403, {"error": "Session changed."}
            if route in studio_api.ROUTES and revision != self.service_revision:
                return 403, {"error": "Service permissions changed."}
            if route in studio_api.PLAYBACK_ROUTES and playback.get("occurrence") != self.playback.get("occurrence"):
                return 409, {"error": "Playback changed. Refresh the player."}
            if route in ("video-window", "studio/v1/transport", "studio/v1/caption-summary") and self.picture_revision != picture_revision:
                # A failed replacement may retain the same player. Its old response
                # must not hide a newly requested picture or reapply an old window.
                return 409, {"error": "Picture changed. Refresh the player."}
            if route == "video-window" and picture is not None and reply == (200, {"state": "off"}):
                # An automatic probe can discover an audio-only file after opening.
                self.picture = None
                self.picture_revision += 1
                threading.Thread(target=picture.player.close, daemon=True).start()
        return reply

    def _profile(self):
        # Only a name assigned at the host terminal can select a durable profile.
        if self.timing_name and self.timing_store is not None and self.timing_cache is None:
            saved = self.timing_store.get_state("web.timing.v1." + self.timing_name, {})
            if not isinstance(saved, dict) or not isinstance(saved.get("songs", []), list):
                raise ValueError("Invalid timing profile")
            self.timing_cache = saved
        return self.timing_cache

    def _save_timing(self, data):
        media = self.playback.get("media_id")
        if not self._recall_allowed() or not self.timing_name or self.timing_store is None:
            return 403, {"error": "No host-assigned timing profile."}
        if not media or not data.get("occurrence") or data["occurrence"] != self.playback.get("occurrence"):
            return 409, {"error": "The song changed. Adjust timing for the current song."}
        base, trim = data.get("baseMs"), data.get("trimMs")
        if (set(data) != {"occurrence", "baseMs", "trimMs"} or type(trim) is not int or abs(trim) > 60000
                or (base is not None and (type(base) is not int or not 1 <= base <= 30000))):
            return 400, {"error": "Invalid timing settings."}
        try:
            saved = self._profile() or {}
            rows: list[list[Any]] = [[media, trim]] if trim else []
            rows.extend(row for row in saved.get("songs", []) if row[0] != media)
            replacement = {"baseMs": base, "songs": rows[:200]}
            self.timing_store.set_state("web.timing.v1." + self.timing_name, replacement)
            self.timing_cache = replacement
        except Exception:
            return 503, {"error": "Could not save device timing. Try again."}
        return 200, {"saved": True}

    def _device_timing(self, data, *, picture=False) -> dict[str, Any]:
        # Never read another device's settings or expose the contents of its history.
        media = self.playback.get("media_id")
        saved = self._profile()
        if saved is not None:
            base = saved.get("baseMs")
            trim = next((ms for key, ms in saved.get("songs", []) if key == media), 0)
        else:
            base = data.get("baseMs")
            trim = data.get("trimMs") if data.get("occurrence") == self.playback.get("occurrence") else 0
        if type(base) is not int or not 1 <= base <= 30000:
            base = None
        if type(trim) is not int or abs(trim) > 60000:
            trim = 0
        room = self.playback.get("listener_target")
        code = data.get("code")
        measured = None
        if room and self.listener_delay and isinstance(code, str) and re.fullmatch(r"[0-9]{8}", code):
            measured = self.listener_delay(code)
        target = round(1000 * room["delay"]) if room else 0
        # The same-browser estimate is untrusted, short lived and scoped to this read.
        automatic = data.get("autoLag")
        if (not room or not room.get("timingRoom") or room["timingRoom"] != data.get("autoRoom")
                or type(automatic) is not int or not 0 <= automatic <= 30000
                or data.get("occurrence") != self.playback.get("occurrence") or measured is not None):
            automatic = None
        if picture:
            base = None
        lag = base or measured or automatic or target
        following = bool(room and data.get("follow") is True)
        source = "manual" if base else "measured" if measured else "browser" if automatic else "target"
        return {"baseMs": base, "trimMs": trim, "lagMs": lag if room else 0, "following": following,
                "source": source if room else "host", "profile": saved is not None,
                "linked": measured is not None, "buffering": base is None and (measured == 0 or automatic == 0)}

    def _may_listen(self):
        granted = self.output_granted if self.host_managed else self.share_library
        return bool(granted and self.programme and self.trusted and self.share_output and not self.expired())

    def _programme(self, bearer, data):
        def allowed():
            return (self.token and isinstance(bearer, str) and hmac.compare_digest(self.token, bearer)
                    and self._may_listen())

        denied = 403, {"error": "Listening permission required."}
        with self.lock:
            if not allowed():
                return denied
            picture = self.picture if self.share_library and (self.picture_granted or not self.host_managed) else None
            epoch = self.studio_epoch
            revision = self.picture_revision
            output = self.programme
        reply = output.read(data, picture)
        with self.lock:
            if not allowed() or epoch != self.studio_epoch:
                output.close()
                return denied
            if revision != self.picture_revision:
                # An authorized open/close can race an in-flight audio read.
                # Throw away the old reply, but keep the listening grant.
                output.close()
                return 409, {"phase": "changed"}
        return reply

    def request(self, route, bearer, data, catalog):
        if route == "programme":
            return self._programme(bearer, data)
        if route in STUDIO_ROUTES:
            return self._studio(route, bearer, data)
        lyrics: dict[str, Any] | None = None
        device_timing: dict[str, Any] | None = None
        occurrence = None
        revision = -1
        timing = data.get("timing")
        if route == "state" and (data.get("lyrics") is True or isinstance(timing, dict)):
            with self.lock:
                allowed = (self.token and isinstance(bearer, str) and hmac.compare_digest(bearer, self.token)
                           and self.trusted and self.share_output and self.share_library and not self.expired())
                read = self.lyrics_projection if allowed and data.get("lyrics") is True else None
                viewer = self.picture
                room = self.playback.get("listener_target")
                picture_timing = None
                if allowed and isinstance(timing, dict):
                    try:
                        device_timing = self._device_timing(timing)
                        if isinstance(viewer, paired_picture.Presentation):
                            picture_timing = self._device_timing(timing, picture=True) if device_timing.get("baseMs") else device_timing
                        if read and timing.get("precise") is True:
                            device_timing["precise"] = True
                    except Exception:
                        return 503, {"error": "Unable to read timing preferences."}
                follow = data.get("followListener") is True and self.playback.get("listener_target") is not None
                occurrence = self.playback.get("occurrence")
                revision = self.install_revocations
            # Avoid taking the controller/lyrics locks under the session lock.
            if (picture_timing and isinstance(timing, dict) and timing.get("occurrence") == occurrence
                    and isinstance(viewer, paired_picture.Presentation)):
                viewer.follow(picture_timing, timing.get("pictureClock"), room)
            if read:
                try:
                    if device_timing is not None:
                        transit = timing.get("transitMs") if isinstance(timing, dict) else 0
                        lyrics = read(follow_listener=device_timing["following"], device_timing=device_timing,
                                      transit_ms=transit if type(transit) is int and 0 <= transit <= 350 else 0)
                    else:
                        lyrics = read(follow_listener=True) if follow else read()
                except Exception:
                    lyrics = None
        if route == "explore":
            with self.lock:
                if (not self.token or not self._recall_allowed() or not isinstance(bearer, str)
                        or not hmac.compare_digest(bearer, self.token) or not self.explore):
                    return 403, {"error": "Connect with library access and use web approve share on the host."}
                revision = self.studio_epoch
                read_page = self.explore
                self.last_contact = self.clock()
            if not self.explore_lock.acquire(blocking=False):
                return 409, {"error": "Another search is in progress."}
            try:
                page = read_page(data)
            except ValueError as error:
                return 400, {"error": str(error)}
            except Exception:
                return 503, {"error": "Catalogue unavailable. Try searching the local library."}
            finally:
                self.explore_lock.release()
            with self.lock:
                if not self._recall_allowed() or revision != self.studio_epoch or bearer != self.token:
                    return 403, {"error": "Search access ended."}
                return 200, page
        if route == "similarity":
            return self.similarity_page(bearer, data)
        if route in {"homepage-image", "current-image"}:
            return self.homepage_image_request(bearer, data, current=route == "current-image")
        with self.lock:
            if self.expired():
                return 410, {"error": "The connection ended. Run web session in Mariana again."}
            if route == "pair":
                if data == {"reload": True}:
                    if not self.token or not self.reload_ticket or not hmac.compare_digest(bearer, self.reload_ticket):
                        return 410, {"error": "Tab approval expired. Open a fresh invitation."}
                else:
                    if self.token or not self.invite or not hmac.compare_digest(bearer, self.invite):
                        return 403, {"error": "This invitation is invalid or has already been used."}
                    self.share_library = data.get("library") is True and self.library is not None
                # Preserve the host policy, absolute expiry and any running job across a reload.
                self.token, self.invite = secrets.token_urlsafe(32), None
                self.reload_ticket = secrets.token_urlsafe(32)
                self.last_contact = self.clock()
                return 200, {"token": self.token, "reloadTicket": self.reload_ticket,
                             "catalog": catalog, "library": self.share_library,
                             "session": self._policy(), "homepage": self.homepage is not None,
                             "collections": self.share_library and self.collections is not None,
                             "controls": self.controls,
                             "similarity": self.share_library and self.similarity is not None}
            if not self.token or not hmac.compare_digest(bearer, self.token):
                return 403, {"error": "Pair this browser with the running Mariana session."}
            self.last_contact = self.clock()
            if route == "lyric-timing":
                return self._save_timing(data)
            if route == "state":
                self._expire_action()
                picture = self.picture is not None and self._recall_allowed()
                reply: dict[str, Any] = {"picture": picture, "pictureRevision": self.picture_revision if picture else None,
                         "studio": self.studio_view is not None and self._recall_allowed(), "playback": self.playback, "job": self.job, "session": self._policy(),
                         "browserAction": self.browser_action, "terminalRevision": self.terminal_revision,
                         "terminalError": self.terminal_error}
                if self._may_listen():
                    reply["programme"] = True
                if (device_timing is not None and self._recall_allowed() and revision == self.install_revocations
                        and occurrence == self.playback.get("occurrence")):
                    reply["deviceTiming"] = device_timing
                if self.sample_time is not None:
                    reply["sampleAge"] = max(0., time.monotonic() - self.sample_time)
                if self.job and "videos" in self.job and not self._recall_allowed():
                    reply["job"] = {key: value for key, value in self.job.items() if key != "videos"}
                if reply["studio"]:
                    reply["serviceRevision"] = self.service_revision
                if (self.trusted and self.share_output and self.share_library and isinstance(lyrics, dict)
                        and revision == self.install_revocations and occurrence == self.playback.get("occurrence")
                        and lyrics.get("visible") is True and lyrics.get("media_id")
                        and lyrics["media_id"] == self.playback.get("media_id")):
                    projected: dict[str, Any] = {k: lyrics.get(k) for k in (
                        "active", "following", "position_ms", "offset_ms", "source_offset_ms", "word_lanes", "voice_slots",
                        "word_timed", "state", "attribution", "plain", "ticket")}
                    if device_timing and device_timing.get("precise") and lyrics.get("state") == "timed":
                        projected["frameClock"] = lyrics.get("frameClock")
                        projected["cueWindow"] = lyrics.get("cueWindow")
                    matches = lyrics.get("matches")
                    # Button positions must stay aligned with the host's one-based choices.
                    if isinstance(matches, list) and all(isinstance(row, dict) for row in matches[:6]):
                        projected["matches"] = [
                            {key: row.get(key) for key in ("title", "artist", "timed", "current", "wordTimed")}
                            for row in matches[:6]
                        ]
                    reply["lyrics"] = projected
                return 200, reply
            if route == "recall":
                if not self._recall_allowed():
                    return 403, {"error": "Paired history requires session approval, shared output and library access."}
                action = data.get("action", "status")
                if action not in ("status", "clear", "on", "off"):
                    return 400, {"error": "Use recall status, on, off or clear."}
                history = self._browser_history()
                message = history.manage(action, paired=True)
                return 200, {"lines": history.get_strings(), "message": message}
            if route == "revoke":
                return 200, {"session": self._change_policy(False)}
            if route == "browser-ack":
                key, error = data.get("id"), data.get("error", "")
                if (not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{16}", key)
                        or not isinstance(error, str) or len(error) > 200):
                    return 400, {"error": "Invalid browser action acknowledgement."}
                self._expire_action()
                if self.browser_action and self.browser_action["id"] == key:
                    self.browser_result = "Browser could not apply the action." if error else "Browser acknowledged the action."
                    self.browser_action = None
                return 200, {"acknowledged": True}
            if route == "homepage-media" and self.homepage_media:
                if set(data) != {"id"}:
                    return 400, {"error": "Choose a current story."}
                return 200, self.homepage_media(data["id"])
            if route == "homepage" and self.homepage:
                return 200, self.homepage(self.share_library)
            if route == "collections" and self.collections:
                if not self.share_library:
                    return 403, {"error": "Native collections were not enabled at pairing."}
                try:
                    return 200, self.collections.read(data, self.token)
                except ValueError as error:
                    return 400, {"error": str(error)}
            if route == "stream-times":
                if not self.share_library or self.stream_page is None:
                    return 403, {"error": "Enable library sharing to view stream history."}
                if not data.get("media_id") or data.get("media_id") != self.playback.get("media_id"):
                    return 409, {"error": "Current recording changed."}
                try:
                    return 200, self.stream_page(data["media_id"], data.get("offset", 0))
                except (ValueError, OSError):
                    return 400, {"error": "Listening time is unavailable."}
            if route == "history":
                if not self.share_library or self.history_page is None:
                    return 403, {"error": "Enable library sharing to view listening history."}
                try:
                    return 200, self.history_page(data.get("mode"), data.get("offset"))
                except (ValueError, OSError):
                    return 400, {"error": "Listening history is unavailable."}
            if route == "library":
                if not self.share_library:
                    return 403, {"error": "Library browsing was not enabled at pairing."}
                try:
                    return 200, self.library_page(data)
                except ValueError as error:
                    return 400, {"error": str(error)}
            if route == "assist":
                try:
                    return 200, assist_command(data)
                except ValueError as error:
                    return 400, {"error": str(error)}
            if route == "close":
                self._change_policy(False)
                self.closed = True
                self.wake.set()
                return 200, {"closed": True}
            if route not in {"command", "control"} or (route == "control" and not self.controls):
                return 404, {"error": "Unknown action."}
            if self.job and self.job["state"] != "done":
                return 409, {"error": "Finish the current command before starting another."}
            intent = binding = None
            try:
                if route == "control":
                    intent = prepare_control(data, self.playback)
                    if intent.action in {"download-art", "download-audio"} and not self.share_library:
                        raise ValueError("Enable library sharing before requesting a download.")
                cmd = intent.label if intent else clean_command(data.get("command"))
                if (not self.share_library and not intent and
                        split_command(cmd)[0].casefold() in {"recent", "recents", "hist", "history"}):
                    raise ValueError("Enable library sharing before replaying history.")
                binding = data.get("collectionAction") if not intent else None
                if binding is not None and (not self.share_library or not self.collections
                                            or self.collections.command(binding, self.token) != cmd):
                    raise ValueError("The collection changed. Refresh and select the item again.")
            except ValueError as error:
                return 400, {"error": str(error)}
            request = None
            key = data.get("libraryKey")
            if key is not None:
                if binding is not None or intent is not None:
                    return 400, {"error": "Choose one recording target."}
                action = re.fullmatch(r"(?:play|queue add) ([1-9][0-9]{0,9})", cmd)
                if not (self.share_library and action and isinstance(key,str) and re.fullmatch(r"[0-9a-f]{64}", key)):
                    return 400, {"error": "Invalid library selection."}
                number = int(action[1])
                if not self.library_matches(number, key):
                    return 409, {"error": "The library changed. Refresh the results before trying again."}
                request = number, key
            self.lyrics_target = self.lyrics_ticket = None
            if not intent and cmd.split()[0].casefold() in {"lyrics", "lyr"}:
                if cmd.casefold() in {"lyrics", "lyr"}:
                    cmd = "lyrics current"
                if "occurrence" in data and (not self._recall_allowed() or not self.playback.get("media_id")
                        or not isinstance(data["occurrence"], str) or data["occurrence"] != self.playback.get("occurrence")):
                    return 409, {"error": "The recording or approval changed. Open Lyrics again."}
                if "lyricsTicket" in data:
                    if type(data["lyricsTicket"]) is not int:
                        return 400, {"error": "Invalid lyrics selection."}
                    self.lyrics_ticket = data["lyricsTicket"]
                self.lyrics_target = self.playback.get("occurrence")
            self.library_request = request
            self.collection_request = binding
            self.control_request = intent
            self.recall_requested = (data.get("remember") is True and self._recall_allowed()
                                     and not intent and request is None and binding is None)
            self.job = {"id": secrets.token_hex(8), "state": "queued", "command": cmd, "output": ""}
            self.wake.set()
            return 202, {"id": self.job["id"]}

    def homepage_image_request(self, bearer, data, *, current=False):
        with self.lock:
            if self.expired():
                return 410, {"error": "The connection ended. Run web session in Mariana again."}
            if not self.token or not hmac.compare_digest(bearer, self.token):
                return 403, {"error": "Pair this browser with the running Mariana session."}
            key = data.get("key")
            if set(data) != {"key"} or not isinstance(key, str) or len(key) > 69:
                return 400, {"error": "Invalid homepage artwork request."}
            self.last_contact = self.clock()
        # Reading and validating image bytes must not block playback controls.
        if current:
            with self.lock:
                if not self.share_library or not self.current_cover or key != self.playback.get("cover_key"):
                    return 403, {"error": "Enable library sharing to view the current artwork."}
            thumbnail = self.current_cover(key)
        else:
            thumbnail = self.homepage_image(key) if self.homepage_image else None
        with self.lock:
            if current and (not self.share_library or key != self.playback.get("cover_key") or bearer != self.token):
                return 409, {"error": "The recording changed."}
            if self.expired():
                return 410, {"error": "The connection ended. Run web session in Mariana again."}
        if thumbnail is None:
            return 404, {"error": "Current artwork is unavailable." if current else "Homepage artwork is unavailable."}
        content, mime = thumbnail
        return 200, content, mime

    def job_progress(self, message):
        with self.lock:
            if self.job is not None and self.job["state"] != "done":
                self.job = dict(self.job, state="running", progress=message)

    def offer_videos(self, action, rows):
        """Keep provider URLs on the host and bind the numbered results to this controller."""
        with self.lock:
            if not self._recall_allowed() or self.job is None:
                raise ValueError("Multiple results need an approved tab with library and output sharing.")
            token = secrets.token_hex(8)
            items = tuple((str(row[-2]), str(row[-1])) for row in rows[:50])
            self.search_choice = (token, self.clock() + 300, action, items)
            self.job["videos"] = [
                {"title": "".join(ch for ch in title if ch.isprintable())[:200],
                 "command": f"{action} pick {index} {token}"}
                for index, (title, _) in enumerate(items, 1)
            ]

    def choose_video(self, action, number, ticket):
        with self.lock:
            pending = self.search_choice
            if (not self._recall_allowed() or pending is None or pending[0] != ticket or pending[1] <= self.clock()
                    or pending[2] != action or not number.isascii() or not number.isdigit() or len(number) > 2
                    or not 1 <= int(number) <= len(pending[3])):
                raise ValueError("That choice expired or changed. Search again in this tab.")
            self.search_choice = None
            return pending[3][int(number) - 1]

    def take(self):
        with self.lock:
            if self.expired() or not self.job or self.job["state"] != "queued":
                return None
            direct = self.control_request.direct if self.control_request else self.job["command"] in TRANSPORT
            auto = self.trusted or direct
            self.job = dict(self.job, state="running" if auto else "review")
            return self.job["command"]

    def terminal_result(self, failure):
        with self.lock:
            self.terminal_revision += 1
            self.terminal_error = None
            if self.token and failure:
                self.terminal_error = {"id": self.terminal_revision, "summary": failure.summary,
                                       "details": failure.details if self.share_output else ""}

    def finish(self, text, *, ok=None, styled="", details=""):
        with self.lock:
            if self.job is None:
                return
            self.job = dict(self.job, state="done", output=text)
            if ok is not None:
                self.job["ok"] = ok
            if styled:
                self.job["ansiOutput"] = styled
            if details:
                self.job["details"] = details


def _companion(session, assets: Path, catalog, available, gateway):
    # Read only these trusted app assets, never files named by an HTTP request.
    content = {route: ((assets / name).read_bytes(), mime) for route, (name, mime) in FILES.items()}
    # Test and minimal host bundles may intentionally provide only FILES.
    if (assets / "editorial-flow.js").is_file():
        content.update({"/" + name: value for name, value in browser_surface_assets(assets.parent.parent).items()})

    def handle(self):
        def reply(status, body, mime="application/json"):
            if isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=True, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            self.wfile.write(body)

        def host_ok():
            if gateway is not None:
                hosts = self.headers.get_all("Host", [])
                port = self.server.server_address[1]
                return bool(gateway.origin and gateway.active() and len(hosts) == 1 and hosts[0].lower() in {
                    gateway.origin.removeprefix("https://"), f"127.0.0.1:{port}", f"localhost:{port}",
                })
            return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_address[1]}"]

        if self.command == "GET":
            if not host_ok():
                reply(403, {})
                return
            if gateway is not None and self.path == gateway.health.path:
                reply(200, gateway.health.marker, "text/plain")
                return
            # Query parameters may contain only the cosmetic view preference.
            parts = urlsplit(self.path)
            if parts.path == "/occasion" and not parts.netloc and not parts.scheme:
                from .occasions import device_calendar

                reply(200, device_calendar(parts.query, self.headers))
                return
            if parts.scheme or parts.netloc or parts.path not in content:
                reply(404, {})
                return
            return reply(200, *content[parts.path])

        expected = gateway.origin if gateway is not None else f"http://127.0.0.1:{self.server.server_address[1]}"
        if (not host_ok() or self.headers.get_all("Origin") != [expected]
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
            reply(403, {})
            return
        if (self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1):
            reply(415, {})
            return
        length = self.headers["Content-Length"]
        if not re.fullmatch(r"[0-9]{1,5}", length) or not 0 < int(length) <= 12288:
            reply(413, {})
            return
        authorization = self.headers.get("Authorization", "")
        if len(self.headers.get_all("Authorization", [])) != 1 or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorization):
            reply(403, {})
            return
        if self.path not in STUDIO_PATHS and self.path not in {
                             "/api/programme", "/api/pair", "/api/lyric-timing", "/api/recall", "/api/stream-times", "/api/state", "/api/command", "/api/close", "/api/assist", "/api/library", "/api/history",
                             "/api/browser-ack", "/api/revoke", "/api/control", "/api/homepage", "/api/collections",
                             "/api/similarity", "/api/explore", "/api/homepage-image", "/api/current-image", "/api/homepage-media"}:
            reply(404, {})
            return
        try:
            data = json.loads(self.rfile.read(int(length)))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, RecursionError):
            reply(400, {})
            return
        if not available():
            reply(410, {"error": "Native session closed."})
            return
        receiver = gateway if gateway is not None else session
        response = receiver.request(self.path[5:], authorization[7:], data, catalog)
        if (self.path in STUDIO_PATHS or self.path in {
            "/api/programme", "/api/explore", "/api/similarity", "/api/homepage-image", "/api/current-image",
        }) and not available():
            reply(410, {"error": "Native session closed."})
            return
        reply(*response)

    return handle


def make_server(session, assets: Path, catalog, available=lambda: True, *, gateway=None):
    handle = _companion(session, assets, catalog, available, gateway)

    class Handler(BaseHTTPRequestHandler):
        server: ThreadingHTTPServer

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            handle(self)

        do_POST = do_GET

    if gateway is not None:
        from .live_rooms import _Server
        return _Server(("127.0.0.1", 0), Handler)
    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


def _read_while(message: str | Callable[[], AnyFormattedText], active, prompt=None, draft="", *,
                close_on_interrupt=False, details=None, command_editor=None):
    """Read on the owning terminal and return its draft if the prompt yields."""
    from .terminal_io import current_session

    host = current_session()
    if host is not None:
        from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
        from prompt_toolkit.layout.containers import Float, FloatContainer, HSplit, Window
        from prompt_toolkit.layout.controls import FormattedTextControl
        from prompt_toolkit.layout.menus import CompletionsMenu
        from prompt_toolkit.widgets import TextArea

        from .terminal_prompt import command_key_bindings

        def submit(buffer):
            host.close_view((True, buffer.text) if active() else (False, buffer.text))
            return True

        def label() -> AnyFormattedText:
            if not active():
                host.close_view((False, editor.text))
            return message() if callable(message) else message

        def lines():
            from prompt_toolkit.formatted_text import to_formatted_text
            from prompt_toolkit.formatted_text.utils import split_lines

            return list(split_lines(to_formatted_text(label())))

        def first_line():
            parts = lines()
            return parts[0] if len(parts) > 1 else ""

        def input_prefix():
            return lines()[-1]

        completer, history = command_editor if command_editor else (None, None)
        editor = TextArea(text=draft, multiline=False, height=1, accept_handler=submit,
                          prompt=input_prefix if callable(message) else "",
                          completer=completer, history=history, complete_while_typing=bool(completer))
        editor.buffer.cursor_position = len(draft)
        keys = KeyBindings()

        @keys.add("escape")
        @keys.add("c-c")
        def skip(event):
            host.close_view((None if close_on_interrupt else True, ""))

        contents = [Window(FormattedTextControl(first_line if callable(message) else label),
                           wrap_lines=True, dont_extend_height=True), editor]
        if details:
            contents.insert(0, Window(FormattedTextControl(details), wrap_lines=True, dont_extend_height=True))
        if completer is not None:
            container = FloatContainer(HSplit(contents), floats=[Float(xcursor=True, ycursor=True,
                                                                content=CompletionsMenu(max_height=5))])
            bindings = merge_key_bindings([keys, command_key_bindings(completer)])
        else:
            container = HSplit(contents)
            bindings = keys
        result = host.run_view(container, focus=editor, bindings=bindings, refresh_interval=.20)
        if isinstance(result, tuple):
            if result[0] is None:
                raise KeyboardInterrupt
            return result
        return False, draft

    if prompt is None:
        from prompt_toolkit import PromptSession
        prompt = PromptSession()

    async def watch_session():
        # The supplied session predicate combines several host states and has no event source.
        while active():  # noqa: ASYNC110
            await asyncio.sleep(.15)
        if prompt.app.is_running:
            prompt.app.exit(result=None)

    def start_watcher():
        prompt.app.create_background_task(watch_session())

    result = prompt.prompt(message, default=draft, pre_run=start_watcher, refresh_interval=.45 if callable(message) else 0)
    return (True, result) if isinstance(result, str) else (False, prompt.default_buffer.text)


def review_at_terminal(message, active):
    """Leave the review prompt when the initiating browser disconnects or is restricted."""
    submitted, answer = _read_while(message, active)
    return answer if submitted and active() else ""


def terminal_control(session, line, write):
    """Route browser controls typed by the host. Return False for ordinary Mariana commands."""
    parts = line.split(maxsplit=2)
    if not parts or parts[0].casefold() != "web":
        return False
    verb = parts[1].casefold() if len(parts) > 1 else "help"
    value = parts[2] if len(parts) > 2 else ""
    option = value.casefold()
    try:
        if verb == "status" and not value:
            write(session.status())
        elif verb == "approve" and option in {"", "private", "share"}:
            session.approve(share_output=option == "share")
            write(session.status())
        elif verb == "services":
            write(session.services(option))
        elif verb == "revoke" and not value:
            session.review()
            write(session.status())
        elif verb in {"close", "stop"} and not value:
            with session.lock:
                session.closed = True
        elif verb == "view" and option in BROWSER_VIEWS:
            session.push_browser("view", option)
            write("Browser view change queued.")
        elif verb == "focus" and option in BROWSER_FOCUS:
            session.push_browser("focus", option)
            write("Browser focus change queued.")
        elif verb == "notice" and value and len(value) <= 500 and value.isprintable():
            session.push_browser("notice", value)
            write("Browser notice queued.")
        elif verb == "draft":
            session.push_browser("draft", clean_command(value))
            write("Browser command draft queued.")
        elif verb == "library" and len(value) <= 160 and (not value or value.isprintable()):
            session.push_browser("library", value)
            write("Browser library search queued.")
        elif verb == "clear" and not value:
            session.push_browser("clear")
            write("Browser transcript clear queued.")
        else:
            write("Paired controls: web status | web approve [private|share] | web revoke | "
                  "web services [allow|deny NAME|all] | web view flow|console | web focus command|search|library|now | web library [QUERY] | "
                  "web draft COMMAND | web notice TEXT | web clear | web close")
    except ValueError as error:
        write(str(error))
    return True


def _saved_home_action(command, selection_id):
    words = split_command(command)
    if len(words) < 2 or words[0].casefold() != "home":
        return False
    route = words[1].casefold()
    if route == "picks":
        return True  # The native list now includes saved recordings even when offline.
    if route == "pick" and len(words) >= 3:
        item_id = words[2]
    elif route in {"choices", "versions", "play", "queue", "cancel"}:
        item_id = selection_id()
    else:
        return False
    return isinstance(item_id, str) and item_id.startswith(("local:", "local-summary:"))


def serve_session(*, assets, catalog, project, dispatch, current_cover=None, stream_page=None, available, open_browser, palette=dict, read=None, write=print,
                  view=None, library=None, library_path=None, trusted=False, share_output=False, terminal_read=None,
                  control=None, homepage=None, homepage_image=None, homepage_media=None, collections=None, similarity=None,
                  value_provider=None, dispatch_local=None, history_page=None, lyrics_projection=None,
                  listener_delay=None, timing_store=None, programme_factory=None,
                  home_selection_id=lambda: None, studio_view=None, host_prompt=None, explore=None, public=False):
    from .terminal_io import current_session

    host = current_session()
    dispatch_local = dispatch if dispatch_local is None else dispatch_local

    def running():
        return (host is None or not host.cancelled.is_set()) and available()

    if public and (trusted or share_output):
        raise ValueError("Public sessions require individual host approval.")
    shared_search = threading.Lock()

    def configure():
        session = NativeSession(trusted=public or trusted, share_output=public or share_output)
        if public:
            session.explore_lock = shared_search
        session.lyrics_projection = lyrics_projection
        session.listener_delay = listener_delay
        session.programme = programme_factory() if programme_factory else None
        session.timing_store = timing_store
        session.current_cover = current_cover
        session.studio_view = studio_view
        session.stream_page = stream_page
        session.history_page = history_page
        session.library, session.library_path = library, library_path
        session.explore = explore
        session.homepage, session.homepage_image, session.collections = homepage, homepage_image, collections
        session.homepage_media = homepage_media
        session.similarity = similarity
        session.controls = control is not None
        return session

    gateway = None
    if public:
        from .public_session import PublicSession
        gateway = PublicSession(configure, view)
    session = configure()

    def connected():
        if gateway is not None:
            return gateway.active() and running()
        with session.lock:
            return not session.expired() and running()

    # Browser and native commands both run on the foreground owner. Publish only a
    # compact snapshot after each command for the TUI view's rendering thread.
    latest_terminal_output = ""

    def report(message):
        nonlocal latest_terminal_output
        latest_terminal_output = message
        write(message)

    def host_install_prompt():
        with session.lock:
            revision = session.install_revocations

        def active():
            with session.lock:
                return session.install_revocations == revision and not session.expired() and running()

        def read_install(message):
            # Only the owner sees the prompt, folder names, and typed or selected paths.
            if not active():
                return None
            session.job_progress("Review installation options at the Mariana terminal.")
            try:
                if read:
                    answer = read(message)
                else:
                    submitted, answer = _read_while(message, active, close_on_interrupt=True)
                    if not submitted:
                        return None
            except (EOFError, KeyboardInterrupt):
                return None
            return answer if active() else None

        return InstallPrompt(read_install, install_progress)

    def install_progress(message):
        # Callers supply fixed, user-facing status text. Installer output stays on the host.
        session.job_progress(message)
        report(message)

    def details():
        with session.lock:
            pending_invitation = url if not public and not session.token else ""
        if gateway is not None and gateway.invite and gateway.clock() < gateway.expires and not gateway.health.warning:
            pending_invitation = gateway.link()
        tail = _TERMINAL_CODES.sub("", latest_terminal_output).splitlines()[-8:]
        return "\n".join(filter(None, (pending_invitation, "\n".join(tail)[-2200:])))

    next_update = 0.

    def publish_playback():
        nonlocal next_update
        now = time.monotonic()
        if now < next_update:
            return
        projection = project()
        playback = ({name: projection.get(name) for name in (*PUBLIC_STATE, *PLAYBACK_CONTROLS)}
                    if isinstance(projection, dict)
                    else {name: getattr(projection, name, None) for name in PUBLIC_STATE})
        playback["_sample_time"] = now
        colors = palette()
        playback["palette"] = colors.get("chrome", colors)
        if "terminal" in colors:
            playback["terminalPalette"] = colors["terminal"]
        if gateway is None:
            session.publish_playback(playback)
        else:
            gateway.publish(playback)
        next_update = now + .45

    def idle():
        if not connected():
            return False
        publish_playback()
        return not (gateway.queued() if gateway is not None else session.queued())

    draft = ""
    if terminal_read is None and read is None:
        from .terminal_history import SessionHistory
        from .terminal_prompt import CommandCompleter, TerminalCommandReader

        editor = None
        if host is not None:
            history = SessionHistory()
            editor = (CommandCompleter(value_provider, history=history), history)
        prompt = None if host is not None else TerminalCommandReader(value_provider=value_provider).session
        def paired_label():
            from prompt_toolkit.formatted_text import ANSI

            with session.lock:
                badge = "WS connected" if session.token else "WS waiting"
            if gateway is not None:
                badge = gateway.badge()
            return ANSI(host_prompt(badge) if host_prompt else f"Mariana · {badge} ❱ ")

        def read_paired_terminal(active, text):
            return _read_while(
                paired_label, active, prompt, text,
                close_on_interrupt=True, details=details if host is not None else None, command_editor=editor,
            )

        terminal_read = read_paired_terminal

    server_context = nullcontext() if gateway is not None else make_server(session, assets, catalog, running)
    with server_context as server:
        url = ""
        thread = None
        if server is not None:
            query = "?view=flow" if view == "flow" else ""
            url = f"http://127.0.0.1:{server.server_port}/{query}#pair={session.invite}"
            thread = threading.Thread(target=server.serve_forever, daemon=True, name="Mariana web session")
            thread.start()
        try:
            if gateway is not None:
                report("Checking public HTTPS access. The relay operator can see session traffic.")
                url = gateway.start(_companion(session, assets, catalog, running, gateway))
                write(url)
                report("All includes audio streaming, library, Studio, video, clips and player output. Use Listen here in Flow.")
                report("Share privately. Link valid for 10 minutes. Verify the code on each device.")
                report("web approve CODE all  |  web approve CODE transport  |  web devices  |  web help  |  web close")
            else:
                write("Open this private invitation in a browser on this computer, then choose Connect.")
                write(url)
                write("Approved tabs with library and output sharing can recall previous safe browser commands. "
                      "Your terminal history stays private.")
                write("Type native commands normally here. Use web help for browser controls, web close to disconnect.")
                if trusted:
                    write("The invited tab may dispatch commands until you revoke approval or this session ends."
                          + (" Its printed command output will be shown in that tab." if share_output else " Output stays in this terminal."))
                with suppress(OSError):
                    open_browser(url)
            while connected():
                publish_playback()
                if gateway is None:
                    command = session.take()
                else:
                    selected = gateway.take()
                    command = None
                    if selected:
                        session, command = selected
                if command is None:
                    if terminal_read is None:
                        session.wake.wait(0.5)
                        session.wake.clear()
                        continue
                    submitted, draft = terminal_read(idle, draft)
                    if submitted:
                        line, draft = draft.strip(), ""
                        if line and connected() and gateway is not None and gateway.terminal(line, report):
                            next_update = 0.
                            continue
                        if line and connected() and not terminal_control(session, line, report):
                            with capture_command_failure() as failure:
                                if host is None:
                                    if dispatch_local(line) is False:
                                        return False
                                else:
                                    local_output = _OutputTail(2200)
                                    with redirect_stdout(_PublishedOutput(sys.stdout, local_output)):
                                        if dispatch_local(line) is False:
                                            return False
                                    latest_terminal_output = local_output.text() or "Command finished."
                            if failure.summary and not failure.reported:
                                report(failure.summary)
                            if not public:
                                session.terminal_result(failure if failure.summary else None)
                        next_update = 0.
                    continue
                review, publish = session.browser_policy(command)
                if review:
                    write(f"Browser requests this Mariana command: {command}")
                    question = ("Run once privately [r], run once and share output [s], "
                                "approve this session privately [a], approve and share output [as], or Enter to skip: ")
                    if host is not None:
                        question = f"Browser requests: {command}\n{question}"
                    answer = (read(question) if read else review_at_terminal(question, connected)).strip().lower()
                    if answer not in {"r", "s", "a", "as"}:
                        session.finish("Skipped at the Mariana terminal.")
                        continue
                    publish = answer in {"s", "as"}
                    if answer in {"a", "as"} and connected():
                        try:
                            session.approve(share_output=publish)
                        except ValueError:
                            break
                        report(session.status())
                with session.lock:
                    if session.expired():
                        if public:
                            continue
                        break
                    selection = session.library_request
                    binding = session.collection_request
                    intent = session.control_request
                    if selection is not None and not session.library_matches(*selection):
                        selection = False
                if intent is None and not session.share_library and _saved_home_action(command, home_selection_id):
                    session.finish("Library browsing is required to open saved Home recordings.")
                    continue
                if selection is False:
                    session.finish("The library changed during review. Refresh the results and select the recording again.")
                    continue
                if binding is not None:
                    try:
                        matches = collections is not None and collections.command(binding, session.token) == command
                    except ValueError:
                        matches = False
                    if not matches:
                        session.finish("The collection changed during review. Refresh and select the item again.")
                        continue
                if not connected():
                    break
                if public and session.expired():
                    continue
                output = _OutputTail(32000)

                install_prompt = (InstallPrompt(lambda _message: None, lambda _message: None)
                                  if public else host_install_prompt())

                # Only approved output is shared with the browser.
                stdout_context = redirect_stdout(_PublishedOutput(sys.stdout, output)) if publish else nullcontext()
                result: object = None
                try:
                    with capture_command_failure() as failure, stdout_context:
                        if intent is None:
                            with bind_install_prompt(install_prompt), paired_picture.from_controller(session):
                                result = dispatch(command)
                        elif control is None:
                            result = "Playback control is unavailable."
                        else:
                            with paired_picture.from_controller(session):
                                response = control(intent)
                            if not response.get("ok"):
                                result = str(response.get("error", "Playback control failed."))
                except (KeyboardInterrupt, EOFError):
                    session.finish("Command cancelled in the terminal.")
                    continue
                if install_prompt.result is not None:
                    receipt, ok = install_prompt.result
                    session.finish(receipt, ok=ok)
                    next_update = 0.
                    continue
                if failure.summary:
                    session.finish(failure.summary, ok=False, details=failure.details if publish else "")
                    if not failure.reported:
                        report(failure.summary)
                    next_update = 0.
                    continue
                if result is False:
                    return False
                text = _TERMINAL_CODES.sub("", output.text()).strip()
                if output.trimmed:
                    text = "[Earlier output trimmed.]\n" + text
                next_update = 0.
                publish_playback()
                if intent is not None:
                    session.finish(result if isinstance(result, str) else "Control applied.", ok=not isinstance(result, str))
                else:
                    session.remember_completed()
                    styled = styled_console_output(output.text()).strip() if publish and text else ""
                    session.finish((text or "Command finished.") if publish else "Command finished in the terminal.",
                                   styled=styled if "\x1b[" in styled else "")
        except (KeyboardInterrupt, EOFError):
            pass
        finally:
            if gateway is not None:
                gateway.close()
            with session.lock:
                session.closed = True
            if session.programme:
                session.programme.close()
            if not public and session.picture:
                session.picture.player.close()
            if server is not None and thread is not None:
                server.shutdown()
                thread.join(timeout=2)
            if gateway is not None and gateway.failure:
                report(gateway.failure)
    return None
