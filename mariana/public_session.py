"""Optional HTTPS access to the native companion. The host owns every grant."""
from __future__ import annotations

import re
import secrets
import shutil
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import live_rooms

if TYPE_CHECKING:
    from .web_session import NativeSession

TRANSPORT = frozenset({"playback", "seek", "skip", "volume"})
ALL = TRANSPORT | {"library", "queue", "favorites", "studio", "video", "console", "clips"}
HELP = """web devices                       List pending and approved tabs
web approve CODE view             Now playing only
web approve CODE transport        Play, pause, skip, seek and volume
web approve CODE all              All supported player controls, library and output
web approve CODE playback volume  Choose individual permissions
web permissions ID RIGHTS         Replace permissions and refresh this tab
web revoke ID | web revoke all    Disconnect selected devices
web to ID view flow|console       Target a browser (also focus, notice, library, draft, clear, services)
web invite                        Replace the 10-minute link and cancel pending requests
web close                         End all connections and the tunnel
Rights: playback seek skip volume library queue favorites video studio console clips.
Library includes history and lyrics. Video, clips and Studio require library. Clips can write media on the host.
Console adds player queries and output. Host administration stays local."""
_RELAY = re.compile(rb"https://[a-zA-Z0-9-]+\.tunnelmole\.(?:net|com)(?=[\s/\x1b]|$)")
_CONTROLS = {
    "play": "playback", "pause": "playback", "next": "skip", "previous": "skip",
    "volume": "volume", "mute": "volume", "seek": "seek", "replay": "seek", "speed": "seek",
    "shuffle": "queue", "repeat": "queue", "favorite": "favorites", "rating": "favorites",
    "chapter-like": "favorites", "chapter-unlike": "favorites",
}
_LIBRARY = frozenset({"library", "history", "current-image", "homepage", "homepage-media", "homepage-image",
                      "similarity", "explore", "collections", "stream-times"})
# Match whole, canonical player commands. Never hand an unknown string to the native dispatcher.
_RULES = (
    ("clips", r"clip (?:last|last 30|last 15 m4a|start|save|snap|clear)"),
    ("library favorites", r"artist follow (?:apple:[0-9]{1,16}|[0-9a-f-]{36})"),
    ("playback", r"p"),
    ("skip", r"\.(?:prev|next)"),
    ("volume", r"m|volume (?:100|[0-9]{1,2})"),
    ("seek", r"\.\.|seek [+-]?[0-9]{1,6}(?:\.[0-9]{1,3})?s|speed (?:0\.[5-9]|1(?:\.[0-9])?|2)"),
    ("favorites", r"fav !|rating (?:[1-5]|clear)"),
    ("queue", r"queue (?:repeat (?:off|one|all)|order (?:sequential|shuffle)|remove [1-9][0-9]{0,8}|move [1-9][0-9]{0,8} [1-9][0-9]{0,8})"),
    ("playback queue", r"queue jump [1-9][0-9]{0,8}"),
    ("library playback", r"history play (?:log-[0-9a-f]{32}|[1-9][0-9]{0,17})"),
    ("library playback", r"play [1-9][0-9]{0,8}|\.[1-9][0-9]{0,8}|home play [0-9]+ [0-9]+"),
    ("library queue", r"queue add [1-9][0-9]{0,8}|home queue [0-9]+ [0-9]+"),
    ("library", r"home (?:pick [A-Za-z0-9][A-Za-z0-9_.:-]{0,127}(?: [0-9]+)?|versions [0-9]+ [0-9]+|cancel|refresh)"),
    ("library playback queue", r"album play [a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}(?: --tracks [0-9]{1,4}(?:\.[0-9]{1,4})?)?"),
    ("library queue", r"album queue [a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}(?: --tracks [0-9]{1,4}(?:\.[0-9]{1,4})?)?"),
    ("video", r"video (?:open|close|status|filter (?:[a-z0-9-]+|threshold [0-9]{1,3}))"),
    ("video", r"captions (?:tracks|clear|auto|on|off|select [0-9]{1,2}(?: @[0-9]+\.[0-9]+)?|(?:offset|shift) [+-]?[0-9]{1,6})"),
    ("video", r"avsync (?:reset|shift [+-]?[0-9]{1,6})"),
    ("studio", r"fx (?:off|status|meters|presets|(?:preset|add) [a-z0-9][a-z0-9_-]{0,60}|(?:remove|bypass) [0-9]+|move [0-9]+ [0-9]+|set [a-z0-9-]+ -?[0-9.]+ [0-9]+|tune [A-Za-z0-9#-]+ [a-z-]+ [0-9]+)"),
    ("studio", r"fx pulse (?:on|off|align|undo-bank|meters|bank|time|volume|pair|assign|randomize|hybridize|combine|beats|sync|bpm|set|mix|link|hold|copy|swap|clear|reset|trigger|pad)(?: [a-zA-Z0-9_.+-]+){0,8}"),
    ("studio", r"dj (?:status|mixxx (?:jobs|midi status|crossfader [0-9]{1,3}|(?:play|pause|cue) [a-dA-D]|volume [a-dA-D] [0-9]{1,3}|deck [a-dA-D] (?:sync|hotcue goto [0-9]+)))"),
    ("studio", r"dj mixxx fx (?:mix [1-4] [0-9]{1,3}|route [1-4] [A-Da-d] (?:on|off))"),
    ("studio", r"soundbank (?:list|play [a-zA-Z0-9_-]+ [0-9]{1,4})"),
    ("console", r"now|progress|m\?|volume|theme list|(?:jam|wall|explore) help|help(?: [a-z-]+)?"),
    ("library console", r"(?:f|find) [\w .,'&()-]{1,128}|(?:queue|playlist|album) list|home status"),
)


def permissions(words):
    if words == ["view"]:
        return frozenset()
    if words == ["all"]:
        return ALL
    rights = set(words)
    if "transport" in rights:
        rights.remove("transport")
        rights.update(TRANSPORT)
    if not rights or not rights <= ALL:
        raise ValueError("Specify permissions. See web help.")
    if {"video", "studio", "clips"} & rights and "library" not in rights:
        raise ValueError("Include library to enable video, clips or studio.")
    return frozenset(rights)


def _command_rights(data):
    from .web_session import clean_command

    try:
        command = clean_command(data.get("command"))
    except ValueError:
        return None
    if len(command) > 320:
        return None
    if data.get("collectionAction") is not None:
        # NativeSession additionally authenticates the signed binding at queue and execution time.
        if command.startswith(("playlist play ", "album play ")):
            return "library playback queue"
        if command.startswith(("radio play ", ".fav ")):
            return "library playback"
        if command.startswith(("playlist queue ", "album queue ")):
            return "library queue"
        if command.startswith("radio favorite "):
            return "library favorites"
    for needed, pattern in _RULES:
        if re.fullmatch(pattern, command):
            return needed
    return None


def allowed(route, data, rights):
    from .web_session import STUDIO_ROUTES

    if route in {"state", "assist", "browser-ack", "close"}:
        return True
    if route == "control":
        action = data.get("action")
        return isinstance(action, str) and _CONTROLS.get(action) in rights
    if route == "command":
        needed = _command_rights(data)
        return bool(needed and set(needed.split()) <= rights)
    if route in _LIBRARY:
        return "library" in rights
    if route == "video-window":
        return "video" in rights
    return route in STUDIO_ROUTES and "studio" in rights


@dataclass
class Device:
    number: int
    name: str
    code: str
    ticket: str
    deadline: float
    rights: frozenset[str] | None = None
    session: NativeSession | None = None
    previous: str | None = None
    last_submit: float = -1.
    last_export: float = -10.

    def label(self):
        grants = "waiting for code" if self.rights is None else " ".join(sorted(self.rights)) or "view"
        return f"{self.number} · {self.name} · {grants}"

    def retire(self):
        session, self.session = self.session, None
        if session:
            with session.lock:
                session.closed = True
                session.job = None
                session._change_policy(False)
                session.wake.set()


class PublicSession:
    """Each device has a separate native session. Only the foreground thread drains commands."""

    def __init__(self, configure, view, *, clock=time.monotonic):
        self.configure = configure
        self.view = "console" if view == "console" else "flow"
        self.clock = clock
        self.lock = threading.RLock()
        self.devices: dict[int, Device] = {}
        self.counter = self.cursor = 0
        self.deadline = clock() + 4 * 3600
        self.origin = ""
        self.tunnel: Any = None
        self.ready, self.done = threading.Event(), threading.Event()
        self.playback: dict[str, Any] = {}
        self.rotate()

    def rotate(self):
        self.invite = secrets.token_urlsafe(32)
        self.expires = self.clock() + 600
        for key, device in list(self.devices.items()):
            if device.rights is None:
                self.devices.pop(key)
        return self.link()

    def link(self):
        return f"{self.origin}/?view={self.view}&public=1#pair={self.invite}"

    def _watch(self, pipe):
        try:
            for line in pipe:
                match = _RELAY.search(re.sub(rb"\x1b\[[0-9;]*m", b"", line))
                if match and not self.origin:
                    self.origin = match[0].decode().lower()
                    self.ready.set()
        finally:
            self.done.set()
            self.ready.set()

    def start(self, port):
        tmole = shutil.which("tmole")
        if not tmole:
            raise ValueError("Install Tunnelmole on the host with npm install -g tunnelmole and restart Mariana.")
        self.tunnel = live_rooms._spawn([tmole, str(port)], reader=True)
        threading.Thread(target=self._watch, args=(self.tunnel.stdout,), daemon=True).start()
        if not self.ready.wait(25) or not self.active() or not self.origin:
            raise ValueError("Tunnelmole did not supply a working HTTPS invitation. Check the host connection.")
        return self.rotate()

    def active(self):
        return not self.done.is_set() and self.clock() < self.deadline

    def close(self):
        self.done.set()
        with self.lock:
            for device in self.devices.values():
                device.retire()
            self.devices.clear()
        live_rooms._kill(self.tunnel)

    def _prune(self):
        for key, device in list(self.devices.items()):
            session = device.session
            if (session.expired() if session else self.clock() >= device.deadline):
                self.devices.pop(key).retire()

    def badge(self):
        with self.lock:
            paired = sum(d.session is not None for d in self.devices.values())
            return f"WS public · {paired} connected · {len(self.devices) - paired} pending"

    def terminal(self, line, write):
        from .web_session import terminal_control

        parts = line.split()
        if not parts or parts[0].casefold() != "web":
            return False
        words = [w.casefold() for w in parts[1:]]
        try:
            with self.lock:
                self._prune()
                if words in (["close"], ["stop"]):
                    self.done.set()
                elif words in (["status"], ["devices"]):
                    write("\n".join([self.badge(), *(d.label() for d in self.devices.values())]))
                elif words == ["invite"]:
                    write(self.rotate())
                elif words == ["revoke", "all"]:
                    for device in self.devices.values():
                        device.retire()
                    self.devices.clear()
                    self.invite = ""
                    write("Disconnected all devices. Use web invite for a new link.")
                elif words and words[0] == "approve" and len(words) >= 2:
                    rights = permissions(words[2:])
                    device = next((d for d in self.devices.values() if d.code and d.code == words[1]), None)
                    if device is None:
                        raise ValueError("No pending browser matches that code. Check web devices.")
                    device.code, device.rights = "", rights
                    device.deadline = self.clock() + 60
                    write("Approved " + device.label())
                elif len(words) >= 2 and words[0] in {"revoke", "permissions", "to"}:
                    target = next((d for d in self.devices.values() if str(d.number) == words[1]), None)
                    if not target:
                        raise ValueError("Check the device ID with web devices.")
                    if words[0] == "revoke" and len(words) == 2:
                        self.devices.pop(target.number).retire()
                        write(f"Disconnected device {target.number}.")
                    elif words[0] == "permissions" and target.session:
                        rights = permissions(words[2:])
                        target.previous = target.session.token
                        target.retire()
                        target.rights = rights
                        target.ticket = secrets.token_urlsafe(32)
                        target.deadline = self.clock() + 45
                        write("Updated " + target.label())
                    elif words[0] == "to" and len(words) >= 3 and target.session and words[2] in {
                        "view", "notice", "focus", "library", "draft", "clear", "services",
                    }:
                        terminal_control(target.session, "web " + line.split(maxsplit=3)[3], write)
                    else:
                        write(HELP)
                else:
                    write(HELP)
        except ValueError as error:
            write(str(error))
        return True

    def sessions(self):
        with self.lock:
            self._prune()
            return [d.session for d in self.devices.values() if d.session is not None]

    def publish(self, playback):
        self.playback = playback
        for session in self.sessions():
            session.publish_playback(playback.copy())

    def queued(self):
        return any(s.queued() for s in self.sessions())

    def take(self):
        sessions = self.sessions()
        for i in range(len(sessions)):
            index = (self.cursor + i) % len(sessions)
            session = sessions[index]
            command = session.take()
            if command:
                self.cursor = index + 1
                return session, command
        return None

    def _join(self, bearer, data, catalog):
        now = self.clock()
        if data == {"waiting": True}:
            for device in self.devices.values():
                if not device.ticket or not secrets.compare_digest(device.ticket, bearer):
                    continue
                if device.rights is None:
                    return 200, {"pending": True}
                session = self.configure()
                status, response = session.request("pair", session.invite, {"library": "library" in device.rights}, catalog)
                if status != 200:
                    return status, response
                session.publish_playback(self.playback.copy())
                device.ticket, device.previous, device.session = "", None, session
                response["rights"] = sorted(device.rights)
                response["device"] = device.number
                response["homepage"] = response["homepage"] and response["library"]
                return 200, response
            return 410, {"error": "Request expired or declined."}
        if not self.invite or now >= self.expires or not secrets.compare_digest(self.invite, bearer):
            return 403, {"error": "Ask the host for a fresh web invite."}
        name = data.get("name")
        if set(data) != {"name"} or not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,23}", name):
            return 400, {"error": "Choose a short device name using letters and digits."}
        if len(self.devices) >= 16 or sum(d.rights is None for d in self.devices.values()) >= 8:
            return 429, {"error": "Session full. Ask the host to check web devices."}
        code = str(100000 + secrets.randbelow(900000))
        while any(d.code == code for d in self.devices.values()):
            code = str(100000 + secrets.randbelow(900000))
        self.counter += 1
        device = Device(self.counter, name, code, secrets.token_urlsafe(32), now + 180)
        self.devices[device.number] = device
        return 200, {"pending": True, "ticket": device.ticket, "code": code, "device": device.number}

    def request(self, route, bearer, data, catalog):
        ended = 410, {"error": "Access ended. Ask the host for another invitation."}
        with self.lock:
            if not self.active() or not isinstance(bearer, str) or not bearer.isascii():
                return ended
            self._prune()
            if route == "pair":
                return self._join(bearer, data, catalog)
            for device in self.devices.values():
                if route == "state" and device.previous and secrets.compare_digest(device.previous, bearer):
                    device.previous = None
                    return 200, {"renew": device.ticket}
                session = device.session
                if session and session.token and secrets.compare_digest(session.token, bearer):
                    break
            else:
                return ended
            if route in {"close", "revoke"}:
                self.devices.pop(device.number).retire()
                return 200, {"closed": True}
            rights = device.rights
            if rights is None or not session or not allowed(route, data, rights):
                return 403, {"error": "Outside this device’s permissions. Manage host-only actions on the computer."}
            if route in {"control", "command"}:
                now = self.clock()
                if now - device.last_submit < .08:
                    return 429, {"error": "Wait a moment before the next command."}
                if route == "command" and data["command"].strip() in {"clip snap", "clip save", "clip last", "clip last 30", "clip last 15 m4a"}:
                    if now - device.last_export < 5:
                        return 429, {"error": "Wait five seconds between clip exports."}
                    device.last_export = now
                device.last_submit = now
            if route == "command":
                data = {**data, "remember": False}
        # Never hold the device registry during a catalogue search or video read.
        try:
            reply: Any = session.request(route, bearer, data, catalog)
        except Exception:
            return 400, {"error": "Could not complete this player request."}
        with self.lock:
            if not self.active() or device.session is not session or session.expired():
                return ended
        if route == "state" and reply[0] == 200:
            state = reply[1]
            if "studio" not in rights:
                state["studio"] = False
            state["session"]["expirySeconds"] = max(0, int(self.deadline - self.clock()))
            if "library" not in rights:
                state["playback"] = {k: v for k, v in state["playback"].items()
                                     if k not in {"chapter_markers", "library_index", "cover_key", "advisories", "region"}}
            if "favorites" not in rights:
                state["playback"] = {k: v for k, v in state["playback"].items() if k != "favorite"}
            if state.get("job"):
                job = dict(state["job"])
                job.pop("details", None)
                if "console" not in rights or job.get("ok") is False:
                    job.pop("ansiOutput", None)
                    job["output"] = "Check the host terminal." if job.get("ok") is False else ""
                if job["command"].startswith("clip "):
                    job.pop("ansiOutput", None)
                    if job["state"] == "done" and job.get("ok") is not False:
                        job["output"] = "Clip request finished. Check the host for the result."
                state["job"] = job
        return reply
