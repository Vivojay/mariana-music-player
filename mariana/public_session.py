"""Optional HTTPS access to the native companion. The host owns every grant."""
from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import live_rooms

if TYPE_CHECKING:
    from .web_session import NativeSession

TRANSPORT = frozenset({"playback", "seek", "skip", "volume"})
ALL = TRANSPORT | {"library", "queue", "favorites", "studio", "video", "console", "clips", "organize", "online", "downloads", "listen"}
HELP = """web status | web devices          Check the public route, invite and device contact
web approve CODE view             Now playing only
web approve CODE listen           Hear programme audio in this tab
web approve CODE transport        Play, pause, skip, seek and volume
web approve CODE all              All supported player controls, library and output
web approve CODE transport library --timing phone   Remember timing under a host-chosen name
web approve CODE playback volume  Choose individual permissions
web permissions ID RIGHTS         Replace permissions and refresh this tab
web revoke ID | web revoke all    Disconnect selected devices
web to ID view flow|console       Target a browser (also focus, notice, library, draft, clear, services)
web invite                        Replace the 10-minute link and cancel pending requests
web close                         End the controller and disconnect its devices
Rights: listen playback seek skip volume library queue favorites video studio console clips organize online downloads.
Library includes history and lyrics. Video, clips and Studio require library. Clips can write media on the host.
Organize edits playlists, saved racks and schedules. Online allows YouTube searches.
Downloads requires library and allows saving current audio and artwork on the host, including cover tags.
Console adds player queries and output. Host administration stays local."""
_CONTROLS = {
    "play": "playback", "pause": "playback", "next": "skip", "previous": "skip",
    "volume": "volume", "mute": "volume", "seek": "seek", "replay": "seek", "speed": "seek",
    "shuffle": "queue", "repeat": "queue", "favorite": "favorites", "rating": "favorites",
    "download-art": "downloads", "download-audio": "downloads",
    "chapter-like": "favorites", "chapter-unlike": "favorites",
}
_LIBRARY = frozenset({"library", "history", "current-image", "homepage", "homepage-media", "homepage-image",
                      "similarity", "explore", "collections", "stream-times", "lyric-timing"})
# Match whole, canonical player commands. Never hand an unknown string to the native dispatcher.
_RULES = (
    ("clips", r"clip (?:help|status|link|clear|(?:start|end|snap)(?: [0-9]{1,5}(?:\.[0-9]{1,3})?)?|range [0-9]{1,5}(?:\.[0-9]{1,3})? [0-9]{1,5}(?:\.[0-9]{1,3})?|(?:last(?: [1-9][0-9]{0,2})?|save)(?: (?:mp3|mp4|m4a|wav|auto))?)"),
    ("library", r"lyrics(?: (?:status|current(?: --refresh)?|hide|pick [1-6]|offset [+-]?[0-9]{1,6}|search [\w .,'\"&()@-]{1,128}))?"),
    ("library favorites", r"artist unfollow (?:apple:[0-9]{1,16}|[0-9a-f-]{36})"),
    ("library console", r"count|library status|recent|history|home sources|artist (?:list|news|discover)|schedule (?:help|status)|recommend(?:ations)? (?:daily|weekly|trending)|similar scan --limit (?:[1-9]|[1-4][0-9]|50)"),
    ("organize", r"schedule (?:on|off|run(?: (?:home|daily|weekly|trending))?)"),
    ("organize online", r"home online (?:enable|disable)"),
    ("organize studio", r"fx (?:save|create|update|restore) [a-z0-9][a-z0-9-]{0,39}"),
    ("organize studio", r"fx (?:rename|copy) [a-z0-9][a-z0-9-]{0,39} [a-z0-9][a-z0-9-]{0,39}"),
    ("organize studio", r"fx delete [a-z0-9][a-z0-9-]{0,39} confirm"),
    ("studio", r"fx (?:load|inspect) [a-z0-9][a-z0-9-]{0,39}"),
    ("studio", r"fx (?:racks|undo|duplicate [1-4]|(?:label|replace) [1-4] [a-z0-9][a-z0-9-]{0,39})"),
    ("library console", r"home (?:current|choices|details [a-z0-9_-]{1,80}|(?:search|picks)(?: [\w .,\x27\"&()@:-]{1,128})?)|artist inbox"),
    ("online console", r"artist (?:search [\w .,\x27\"&()@-]{1,128}|emerging(?: [\w .-]{1,80})?|(?:releases|tracks)(?: (?:apple:[0-9]{1,16}|[0-9a-f-]{36}))?)"),
    ("organize online", r"artist refresh(?: (?:apple:[0-9]{1,16}|[0-9a-f-]{36}))?"),
    ("studio", r"fx pulse (?:point|remove|steps|transform) (?:time|volume) (?:[1-9]|[12][0-9]|3[0-6]) v-[0-9a-f]{16}(?: [a-zA-Z0-9_.+-]{1,20}){1,32}"),
    ("studio", r"dj mixxx deck [a-dA-D] (?:loop (?:off|1|2|4|8|16|32)|seek [0-9]{1,6}|(?:mute|pfl|keylock|quantize|slip) (?:on|off)|(?:gain|rate|pitch|eq (?:low|mid|high)) -?[0-4](?:\.[0-9]{1,3})?)"),
    ("studio", r"dj mixxx mixer (?:(?:main|headphone)-gain [0-5](?:\.[0-9]{1,3})?|(?:crossfader|headphone-mix) (?:100|[0-9]{1,2}))"),
    ("playback", r"sleep (?:status|cancel|[1-9][0-9]{0,2}[smh]?(?: pause| stop)?(?: fade [1-9][0-9]{0,2}[smh]?)?)|crossfade (?:off|on|status|[0-9]{1,2}(?:\.[0-9]{1,2})?)"),
    ("library favorites", r"artist follow (?:apple:[0-9]{1,16}|[0-9a-f-]{36})"),
    ("playback", r"p|pause|stop"),
    ("seek", r"reset|restart"),
    ("library console", r"(?:prev|next)(?: [1-9][0-9]{0,3})?|queue (?:tree|status)|(?:streams (?:xp|artists))"),
    ("studio", r"dj mixxx (?:status|state(?: json)?)"),
    ("skip", r"\.(?:prev|next)(?: [1-9][0-9]{0,3})?"),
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
    ("studio", r"fx (?:help|controls|off|status|meters|presets(?: [a-zA-Z0-9_-]{1,40})?|(?:preset|add) [a-z0-9][a-z0-9_-]{0,60}|(?:remove|bypass) [0-9]+|move [0-9]+ [0-9]+|set [a-z0-9-]+ -?[0-9.]+ [0-9]+|tune [A-Za-z0-9#-]+ [a-z-]+ [0-9]+)"),
    ("studio", r"fx pulse (?:help|status|presets|curve|on|off|align|undo-bank|meters|bank|time|volume|pair|assign|randomize|hybridize|combine|beats|sync|bpm|set|mix|link|hold|copy|swap|clear|reset|trigger|pad)(?: [a-zA-Z0-9_.+-]+){0,8}"),
    ("studio", r"dj (?:status|mixxx (?:jobs|midi status|crossfader [0-9]{1,3}|(?:play|pause|cue) [a-dA-D]|volume [a-dA-D] [0-9]{1,3}|deck [a-dA-D] (?:sync|hotcue goto [0-9]+)))"),
    ("studio", r"dj mixxx fx (?:mix [1-4] [0-9]{1,3}|route [1-4] [A-Da-d] (?:on|off))"),
    ("studio", r"soundbank (?:list|play [a-zA-Z0-9_-]+ [0-9]{1,4})"),
    ("console", r"now|progress|m\?|volume|theme list|(?:jam|wall|explore) help|help(?: [a-z-]+)?"),
    ("library console", r"(?:queue|playlist|album) list|home status"),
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
    if {"video", "studio", "clips", "online", "organize", "downloads"} & rights and "library" not in rights:
        raise ValueError("Include library to enable video, clips, studio, online, downloads or organize.")
    return frozenset(rights)


def _command_rights(data):
    from .command_parser import split_command
    from .commands import normalize_command, parse_search
    from .web_session import clean_command

    try:
        command = normalize_command(clean_command(data.get("command")))
        words = split_command(command)
    except ValueError:
        return None
    if len(command) > 320:
        return None
    if words and words[0] == "eq":
        from .equalizer import command_intent

        try:
            intent = command_intent(words[1:])
        except (OverflowError, ValueError):
            return None
        if intent and intent["operation"].startswith("preset-"):
            if intent["operation"] == "preset-delete" or not re.fullmatch(r"[\w][\w .'-]{0,63}", intent["name"]):
                return None
            if intent["operation"] == "preset-save":
                return "studio organize"
        return "studio"
    if command.startswith("lyr ") or command == "lyr":
        command = "lyrics" + command[3:]
    if (
        command.startswith(("f ", "find "))
        and re.fullmatch(r"[\w .,\x27\"&()@-]{1,160}", command)
        and not any(word.casefold() in {"--regex", "--re"} for word in words)
    ):
        try:
            parse_search(words)
        except ValueError:
            return None
        return "library console"
    if command.startswith(("playlist create ", "playlist rename ", "playlist add ")):
        if len(words) < 3 or not re.fullmatch(r"[\w][\w .,&'-]{0,63}", words[2]):
            return None
        if (
            (words[1] == "create" and len(words) == 3)
            or (words[1] == "rename" and len(words) == 4 and re.fullmatch(r"[\w][\w .,&'-]{0,63}", words[3]))
            or (
                words[1] == "add"
                and len(words) >= 5
                and words[3] == "media"
                and all(re.fullmatch(r"[1-9][0-9]{0,8}", n) for n in words[4:])
            )
        ):
            return "organize"
        return None
    if command.startswith(("/ys ", "/youtube-search ", "queue ys ", "queue youtube ")):
        queue = words[0] == "queue"
        args = words[2:] if queue else words[1:]
        if not args or not re.fullmatch(r"[\w .,\x27&()@+-]{1,144}", " ".join(args)):
            return None
        if args[0] == "pick" and len(args) == 3:
            if not re.fullmatch(r"[0-9a-f]{16}", args[2]) or not re.fullmatch(r"[1-9]|[1-4][0-9]|50", args[1]):
                return None
            return "online queue" if queue else "online playback"
        if len(args) > 1 and args[-1].isdecimal() and not 1 <= int(args[-1]) <= 50:
            return None
        return "online queue" if queue else "online playback"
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


def _families(rights):
    # These are discovery hints. Every complete submission still goes through allowed().
    heads = {"recall"}
    for right, families in (
        ("playback", "p pause stop sleep crossfade"), ("seek", "reset restart seek .. speed"),
        ("skip", ".next .prev"), ("volume", "m volume"), ("queue", "queue"),
        ("library", "home f find explore lyrics lyr history playlist album radio"),
        ("favorites", "fav rating artist"), ("clips", "clip"),
        ("studio", "fx eq dj soundbank"), ("video", "video captions avsync"),
        ("console", "help now progress m? volume theme jam wall"),
        ("online", "/ys /youtube-search /ysq"),
        ("organize", "schedule playlist"),
    ):
        if right in rights:
            heads.update(families.split())
    if {"library", "console"} <= rights:
        heads.update([
            "count", "library", "recent", "artist", "schedule", "recommend",
            "recommendations", "similar", "next", "prev", "streams",
        ])
    return heads


def _catalog_entry(name, families, rights):
    if not name or name.split(" ", 1)[0] not in families:
        return False
    if " " not in name:
        return True
    # Check incomplete command names with a representative, inert operand.
    example = {
        "home pick": " local:sample", "home versions": " 1 1", "home details": " wfmu",
        "home play": " 1 1", "home queue": " 1 1", "similar scan": " --limit 1",
        "artist follow": " apple:1", "artist unfollow": " apple:1", "artist search": " music",
        "lyrics pick": " 1", "lyrics search": " title", "queue ys": " music", "dj mixxx": " status",
        "eq band": " 1000 -1", "eq deesser": " off", "eq preamp": " 0",
        "eq preset apply": " example", "eq preset save": " example",
    }
    needed = _command_rights({"command": name + example.get(name, "")})
    return bool(needed and set(needed.split()) <= rights)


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
    if route == "programme":
        return "listen" in rights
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
    last_audio: float = -10.
    last_art: float = -10.
    timing_name: str = ""

    def contact_age(self):
        session = self.session
        return max(0, int(session.clock() - session.last_contact)) if session else 0

    def quiet(self):
        return self.contact_age() >= 15

    def label(self):
        grants = "waiting for code" if self.rights is None else " ".join(sorted(self.rights)) or "view"
        timing = f" · timing {self.timing_name}" if self.timing_name else ""
        contact = f" · no contact for {self.contact_age()}s" if self.quiet() else ""
        return f"{self.number} · {self.name} · {grants}{timing}{contact}"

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
        self.origin = ""
        self.health = live_rooms.RelayHealth()
        self.failure = ""
        self.tunnel: Any = None
        self.done = threading.Event()
        self.handle: Any = None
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

    def start(self, handle):
        self.handle = handle
        live_rooms.PUBLIC_ROUTES.attach("web", self)
        return self.rotate()

    def active(self):
        return not self.done.is_set()

    def close(self):
        self.done.set()
        with self.lock:
            for device in self.devices.values():
                device.retire()
            self.devices.clear()
        if self.tunnel is not None:
            live_rooms.PUBLIC_ROUTES.detach("web", self)

    def _prune(self):
        for key, device in list(self.devices.items()):
            session = device.session
            if (session.expired() if session else self.clock() >= device.deadline):
                self.devices.pop(key).retire()

    def badge(self):
        with self.lock:
            self._prune()
            paired = [d for d in self.devices.values() if d.session is not None]
            quiet = sum(d.quiet() for d in paired)
            waiting = f" · {quiet} silent" if quiet else ""
            warning = " · CHECK WEB LINK" if self.health.warning else ""
            return f"WS public · {len(paired) - quiet} connected{waiting} · {len(self.devices) - len(paired)} pending{warning}"

    def status(self):
        remaining = int(self.expires - self.clock()) if self.invite else 0
        invite = f"Invitation · {remaining}s left." if remaining > 0 else "Invitation inactive. Use web invite."
        lines = [self.badge(), self.health.describe(), invite, "Approved devices keep access until disconnected, revoked or closed."]
        if self.health.warning:
            lines.append("Check live status if a room is open. If both links fail, stop both before restarting.")
        lines.extend(device.label() for device in self.devices.values())
        return "\n".join(lines)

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
                    write("Web session closed.")
                elif words in (["status"], ["devices"]):
                    write(self.status())
                elif words == ["invite"]:
                    if self.tunnel:
                        self.health.verify(self.origin, self.tunnel.ended, self.done)
                    write(self.rotate())
                elif words == ["revoke", "all"]:
                    for device in self.devices.values():
                        device.retire()
                    self.devices.clear()
                    self.invite = ""
                    write("Disconnected all devices. Use web invite for a new link.")
                elif words and words[0] == "approve" and len(words) >= 2:
                    fields = words[2:]
                    timing_name = ""
                    if len(fields) >= 2 and fields[-2] == "--timing":
                        timing_name = fields[-1]
                        fields = fields[:-2]
                        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,23}", timing_name):
                            raise ValueError("Use a short timing name like phone or tablet.")
                        if any(d.timing_name == timing_name for d in self.devices.values()):
                            raise ValueError("Timing name is already in use. Pick another or revoke the old device.")
                    rights = permissions(fields)
                    if timing_name and "library" not in rights:
                        raise ValueError("A saved timing profile requires library access.")
                    device = next((d for d in self.devices.values() if d.code and d.code == words[1]), None)
                    if device is None:
                        raise ValueError("No pending browser matches that code. Check web devices.")
                    device.timing_name = timing_name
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
        reload_tab = data == {"reload": True}
        if reload_tab or data == {"waiting": True}:
            for device in self.devices.values():
                active = device.session
                ticket = (active.reload_ticket if active else None) if reload_tab else device.ticket
                if not ticket or not secrets.compare_digest(ticket, bearer):
                    continue
                if device.rights is None:
                    return 200, {"pending": True}
                if reload_tab and active:
                    session = active
                    status, response = session.request("pair", bearer, data, catalog)
                else:
                    session = self.configure()
                    session.host_managed = True
                    session.output_granted = "listen" in device.rights
                    session.picture_granted = "video" in device.rights
                    if device.timing_name and "library" in device.rights:
                        session.timing_name = device.timing_name
                    status, response = session.request("pair", session.invite, {"library": "library" in device.rights}, catalog)
                if status != 200:
                    return status, response
                session.publish_playback(self.playback.copy())
                device.ticket, device.previous, device.session = "", None, session
                families = _families(device.rights)
                response["catalog"] = [entry for entry in catalog if not isinstance(entry, dict)
                                       or _catalog_entry(entry.get("canonical", ""), families, device.rights)]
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
                needed = _command_rights(data) if route == "command" else None
                if needed and rights is not None:
                    missing = ", ".join(sorted(set(needed.split()) - rights))
                    return 403, {"error": f"Device {device.number} needs {missing}. Ask the host to update web permissions."}
                return 403, {"error": "Outside this device’s permissions. Manage host-only actions on the computer."}
            if route in {"control", "command", "lyric-timing"}:
                now = self.clock()
                if now - device.last_submit < .08:
                    return 429, {"error": "Wait a moment before the next command."}
                if route == "command" and data["command"].strip().startswith(("clip snap", "clip save", "clip last")):
                    if now - device.last_export < 5:
                        return 429, {"error": "Wait five seconds between clip exports."}
                    device.last_export = now
                if route == "control" and data.get("action") in {"download-art", "download-audio"}:
                    last = device.last_audio if data["action"] == "download-audio" else device.last_art
                    if now - last < 5:
                        return 429, {"error": "Wait five seconds before repeating this download."}
                    if data["action"] == "download-audio":
                        device.last_audio = now
                    else:
                        device.last_art = now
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
        if route == "assist" and reply[0] == 200:
            families = _families(rights)
            if " " not in data["line"].strip():
                reply[1]["suggestions"] = [
                    row for row in reply[1]["suggestions"]
                    if row["value"].split(" ", 1)[0] in families
                ]
        if route == "state" and reply[0] == 200:
            state = reply[1]
            if "studio" not in rights:
                state["studio"] = False
            if "library" not in rights:
                state["playback"] = {k: v for k, v in state["playback"].items()
                                     if k not in {"chapter_markers", "library_index", "cover_key", "cover_state", "audio_downloadable", "advisories", "region"}}
            if "favorites" not in rights:
                state["playback"] = {k: v for k, v in state["playback"].items() if k != "favorite"}
            if state.get("job"):
                job = dict(state["job"])
                job.pop("details", None)
                if "console" not in rights or job.get("ok") is False:
                    job.pop("ansiOutput", None)
                    job["output"] = "Command failed. Check the host terminal for details." if job.get("ok") is False else ""
                if job["command"].startswith(("clip last", "clip save", "clip snap")):
                    job.pop("ansiOutput", None)
                    if job["state"] == "done" and job.get("ok") is not False:
                        job["output"] = "Clip request finished. Check the host for the result."
                state["job"] = job
        return reply
