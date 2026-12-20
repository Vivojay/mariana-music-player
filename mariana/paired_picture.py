"""Keep a browser's silent video presentation separate from native windows."""

from __future__ import annotations

import hashlib
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from .captions import MAX_CAPTION_TRACKS, CaptionError
from .models import MediaSource
from .video import LocalVideo, VideoUnavailable, default_presentation
from .video_filters import PRESETS

_origin: ContextVar[Any] = ContextVar("mariana_studio_origin", default=None)


def browser():
    return _origin.get()


@contextmanager
def from_controller(session):
    token = _origin.set(session)
    try:
        yield
    finally:
        _origin.reset(token)


def active(session):
    """Reject a stale or revoked command without falling through to native video."""
    with session.lock:
        picture = session.picture if session._recall_allowed() else None
        revision = session.picture_revision
    if picture is None or not picture.current():
        raise VideoUnavailable("Open video in this controller for the current recording.")
    # current() can wait on a playback snapshot. Permission or the picture
    # may have changed while the session lock was released.
    with session.lock:
        if session.picture is not picture or session.picture_revision != revision or not session._recall_allowed():
            raise VideoUnavailable("The controller picture changed.")
        return picture, revision


def status(session):
    """Read only the state of the picture still owned by this playback occurrence."""
    with session.lock:
        picture = session.picture if session._recall_allowed() else None
        revision = session.picture_revision
    if picture is None or not picture.current():
        return "off"
    state = picture.player.status()["state"]
    if not picture.current():
        return "off"
    with session.lock:
        if session.picture is not picture or session.picture_revision != revision or not session._recall_allowed():
            return "off"
        return state


def caption_choices(state):
    """Return numbered choices without provider labels, host paths or transport IDs."""
    choices = []
    for number, track in enumerate(state.get("tracks", [])[:MAX_CAPTION_TRACKS], 1):
        language = track.get("language")
        source = {"embedded": "Embedded", "sidecar": "Sidecar", "provider": "Provider",
                  "provider-generated": "Auto-generated"}.get(track.get("source"), "Track")
        label = f"{number}. {source}"
        if isinstance(language, str) and re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8})?", language):
            label += f" · {language}"
        if track.get("forced") is True:
            label += " · forced"
        choices.append({"number": number, "label": label, "selected": track["id"] == state.get("selected_id")})
    return choices


def caption_command(session, parameters):
    picture, revision = active(session)
    player, media = picture.player, picture.media
    action = parameters[0].casefold() if parameters else "status"
    state = player.status()["captions"]
    if action == "select" and len(parameters) in (2, 3) and re.fullmatch(r"[0-9]{1,2}", parameters[1]):
        # The Flow selector binds the ordinal to both the presentation and the discovered list.
        if len(parameters) == 3 and parameters[2] != f"@{revision}.{state['revision']}":
            raise CaptionError("The caption list changed. Choose the track again.")
        index = int(parameters[1]) - 1
        if not 0 <= index < len(caption_choices(state)) or state.get("auto_status") == "loading":
            raise CaptionError("Choose a current number from captions tracks when discovery finishes.")
        state = player.select_caption(state["tracks"][index]["id"], state["revision"], expected_media=media)["captions"]
    elif action in {"on", "off", "clear"} and len(parameters) == 1:
        state = player.configure_captions(action, expected_media=media)["captions"]
    elif action in {"offset", "shift"} and len(parameters) == 2 and re.fullmatch(r"[+-]?[0-9]{1,6}", parameters[1]):
        state = player.configure_captions("set-offset" if action == "offset" else "shift", int(parameters[1]),
                                          expected_media=media)["captions"]
    elif action == "auto" and len(parameters) == 1:
        state = player.caption_automatic(expected_media=media)["captions"]
    elif action == "language":
        if len(parameters) > 1:
            state = player.set_caption_languages([] if parameters[1:] == ["auto"] else parameters[1:])["captions"]
    elif action in {"load", "replace"}:
        raise CaptionError("Host file paths are unavailable here. Choose a track with captions tracks.")
    elif action not in {"status", "show", "tracks"} or len(parameters) > 1:
        raise CaptionError("Use captions tracks, select N, auto, language, on, off, clear, offset or shift.")
    current, current_revision = active(session)
    if current is not picture or current_revision != revision:
        raise VideoUnavailable("The controller picture changed.")
    if action == "language":
        return "Controller caption languages · " + (", ".join(state["preferred_languages"]) or "automatic")
    lines = []
    if action == "tracks":
        lines = [("* " if choice["selected"] else "  ") + choice["label"] for choice in caption_choices(state)]
        if not lines:
            lines.append("No caption tracks listed for this controller.")
    if state.get("auto_status") == "loading":
        lines.append("Loading controller captions…")
    elif state.get("auto_status") == "error":
        lines.append("Controller caption selection failed. Check the current track.")
    enabled = "on" if state.get("enabled") else "off"
    lines.append(f"Controller captions · {enabled} · {state['offset_ms']:+d} ms"
                 if state.get("available") else "Controller captions · none loaded")
    return "\n".join(lines)


def picture_controls(status):
    captions = status.get("captions")
    state = captions if isinstance(captions, dict) else {}
    effect = status.get("filter") or {}
    preset = effect.get("preset", "off")
    return {
        "audioOffsetMs": status.get("audio_offset_ms", 0),
        "captionOffsetMs": state.get("offset_ms", 0),
        "captionRevision": state.get("revision", 0),
        "captionAvailable": state.get("available") is True,
        "captionEnabled": state.get("enabled") is True,
        "captionLoading": state.get("auto_status") == "loading",
        "captionError": state.get("auto_status") == "error",
        "tracks": caption_choices(state),
        "filter": {"preset": preset, "threshold": effect.get("threshold", 50), "spec": PRESETS[preset],
                   "choices": {key: value["label"] for key, value in PRESETS.items()}},
    }


class Presentation:
    def __init__(self, folder, snapshot, executable, media, resolve_video=None):
        self.media = media
        self.occurrence = snapshot().session_id
        self.player = LocalVideo(folder, snapshot, lambda _: None, executable=executable,
                                 windows_only=True, resolve_video=resolve_video)
        self.busy = threading.Lock()

    def current(self):
        active = self.player.snapshot()
        return active.media is self.media and active.session_id == self.occurrence

    def read(self, ticket):
        if not self.busy.acquire(blocking=False):
            raise ValueError("Busy")
        try:
            status = self.player.status()
            if not self.current():
                raise ValueError("Playback changed")
            handle = status.get("handle")
            if not isinstance(handle, str) or status.get("state") != "ready":
                if ticket is not None:
                    raise ValueError("No active window")
                return 200, {"state": status["state"]}
            key = hashlib.sha256(handle.encode()).hexdigest()
            if ticket is None:
                captions = status.get("captions")
                cue = captions.get("text") if isinstance(captions, dict) else None
                return 200, {"state": "ready", "caption": cue[:2048] if isinstance(cue, str) else "", "ticket": key,
                             "offset": status["window_start_seconds"], "end": status.get("window_end_seconds"),
                             "position": status["position_seconds"], "controls": picture_controls(status),
                             "rate": status["playback_rate"], "playing": status["playing"]}
            if ticket != key:
                raise ValueError("Window changed")
            data = self.player.read_window(handle)
            if not self.current() or self.player.status().get("handle") != handle:
                raise ValueError("Window changed")
            return 200, data, "video/mp4"
        finally:
            self.busy.release()


def show(session, folder, snapshot, executable, media, mode, *, resolve_video=None):
    with session.lock:
        if not session._recall_allowed():
            raise VideoUnavailable("Browser video needs session, output and library approval.")
        session.picture_revision += 1
        revision = session.picture_revision
        epoch = session.studio_epoch
    if mode == "audio" or (mode == "auto" and media is not None and default_presentation(media) == "audio"):
        with session.lock:
            if (session.studio_epoch != epoch or session.picture_revision != revision
                    or not session._recall_allowed()):
                raise VideoUnavailable("Browser approval ended.")
            previous, session.picture = session.picture, None
        if previous:
            previous.player.close()
        return {"state": "off"}
    if media is None or (media.source != MediaSource.LOCAL and (
        not resolve_video or media.source not in {MediaSource.YOUTUBE, MediaSource.URL, MediaSource.PODCAST}
    )):
        raise VideoUnavailable("Choose a finite local video or a supported online recording.")
    player = Presentation(folder, snapshot, executable, media, resolve_video)
    try:
        result = player.player.request(mode, expected_media=media)
        with session.lock:
            if (session.studio_epoch != epoch or session.picture_revision != revision
                    or not session._recall_allowed() or not player.current()):
                raise VideoUnavailable("Browser approval ended.")
            previous, session.picture = session.picture, player
    except BaseException:
        player.player.close()
        raise
    if previous:
        previous.player.close()
    return result
