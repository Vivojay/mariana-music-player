"""Verify public pairing without starting an external tunnel or a real player."""
import http.client
import json
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mariana import live_rooms
from mariana.public_session import PublicSession, _catalog_entry, _families, allowed, permissions
from mariana.web_session import NativeSession, _companion, make_server, serve_session
from mariana.web_transport import apply, prepare

ASSETS = Path(__file__).resolve().parents[1] / "web/player"
ORIGIN = "https://example.tunnelmole.net"


def native():
    session = NativeSession(trusted=True, share_output=True)
    session.controls = True
    session.library = lambda: [("Discovery", "Artist", "", "/private/a.flac")]
    session.library_path = lambda _index: "/private/a.flac"
    session.explore = lambda _data: {"title": "Discovery"}
    session.homepage = lambda _share: {"title": "Home"}
    session.studio_view = lambda name: {"name": name}
    return session


def request_http(port, path, token="", data=None, *, origin=ORIGIN, host=None):
    client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        headers = {"Origin": origin, "Host": host or f"127.0.0.1:{port}"}
        if token:
            headers.update({"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            client.request("POST", "/api/" + path, json.dumps(data or {}), headers)
        else:
            client.request("GET", path, headers=headers)
        res = client.getresponse()
        body = res.read()
        return res.status, json.loads(body) if token else body
    finally:
        client.close()


@contextmanager
def simulated_relay():
    """Route HTTPS probes through the real loopback HTTP handler, without a public service."""
    calls = []
    ended = threading.Event()

    def output():
        yield (ORIGIN + "/\n").encode()
        ended.wait(45)

    def launch(args, *, reader):
        ended.clear()
        calls.append(int(args[-1]))
        return SimpleNamespace(stdout=output())

    def connect(host, *, timeout):
        return http.client.HTTPConnection("127.0.0.1", calls[-1], timeout=timeout)

    routes = live_rooms._PublicRoutes()
    with (
        patch.object(live_rooms, "PUBLIC_ROUTES", routes),
        patch.object(live_rooms, "_providers", return_value=[("tmole", "tmole")]),
        patch.object(live_rooms, "_spawn", side_effect=launch),
        patch.object(live_rooms, "_kill", side_effect=lambda process: process is not None and ended.set()),
        patch.object(http.client, "HTTPSConnection", side_effect=connect),
    ):
        try:
            yield calls, ended
        finally:
            if routes.tunnel:
                routes.tunnel.close()
            ended.set()


class TestPublicSession(unittest.TestCase):
    def setUp(self):
        self.now = 42.
        self.hub = PublicSession(native, "flow", clock=lambda: self.now)
        self.hub.origin = ORIGIN
        self.hub.publish({"title": "Private title", "occurrence": "a", "media_id": "b", "cover_key": "art"})
        self.addCleanup(self.hub.close)
        self.messages = []

    def send(self, path, token, **data):
        return self.hub.request(path, token, data, ["catalog"])

    def manage(self, line):
        self.assertTrue(self.hub.terminal("web " + line, self.messages.append))

    def connect(self, grants="all"):
        status, request = self.send("pair", self.hub.invite, name="Phone")
        self.assertEqual(status, 200)
        self.assertEqual(set(request), {"device", "code", "ticket", "pending"})
        key = request["ticket"]
        self.assertEqual(self.send("pair", key, waiting=True), (200, {"pending": True}))
        self.assertNotEqual(self.send("state", key)[0], 200)
        self.manage("approve " + request["code"] + " " + grants)
        status, answer = self.send("pair", key, waiting=True)
        self.assertEqual(status, 200)
        self.assertEqual(answer["catalog"], ["catalog"])
        self.assertEqual(self.send("pair", key, waiting=True)[0], 410)
        return answer["token"]

    def test_rack_writes_need_studio_and_organize(self):
        basic = permissions(["library", "studio"])
        manage = permissions(["library", "studio", "organize"])
        for cmd in ("fx duplicate 1", "fx label 1 lead", "fx replace 2 choir", "fx undo", "fx inspect a", "fx racks"):
            self.assertTrue(allowed("command", {"command": cmd}, basic), cmd)
            self.assertFalse(allowed("command", {"command": cmd}, permissions(["listen"])))
        for cmd in ("fx create a", "fx update a", "fx copy a b", "fx rename a b", "fx delete a confirm", "fx restore a"):
            self.assertTrue(allowed("command", {"command": cmd}, manage), cmd)
            self.assertFalse(allowed("command", {"command": cmd}, basic))
            self.assertFalse(allowed("command", {"command": cmd}, permissions(["library", "organize"])))
        for cmd in ("fx delete a", "fx restore ..", "fx rename a ../b", "fx delete a confirm extra"):
            self.assertFalse(allowed("command", {"command": cmd}, permissions(["all"])))

    def test_listening_is_a_separate_grant(self):
        for grant in ("transport", "view", "library"):
            restricted = self.connect(grant)
            self.assertEqual(self.send("programme", restricted, stop=True)[0], 403)
        token = self.connect("listen")
        session = self.hub.sessions()[-1]
        output = Mock()
        session.programme = output
        output.read.return_value = 200, b"content", "application/octet-stream"
        self.assertTrue(self.send("state", token)[1].get("programme"))
        self.assertEqual(self.send("programme", token), output.read.return_value)
        output.read.assert_called_once_with({}, None)
        self.assertEqual(self.send("control", token, action="pause")[0], 403)
        self.assertEqual(self.send("video-window", token)[0], 403)
        self.manage("revoke 4")
        output.close.assert_called_once()
        self.assertEqual(self.send("programme", token)[0], 410)

    def test_reload_rotates_keys_preserves_device_and_does_not_replay(self):
        token = self.connect("transport library")
        session, = self.hub.sessions()
        ticket, start = session.reload_ticket, session.started
        self.assertEqual(self.send("state", ticket)[0], 410)
        self.assertEqual(self.send("pair", token, reload=True)[0], 410)
        self.assertEqual(self.send("command", token, command="p")[0], 202)
        self.assertEqual(self.hub.take()[1], "p")
        session.finish("ok", ok=True)
        status, result = self.send("pair", ticket, reload=True)
        self.assertEqual(status, 200)
        self.assertEqual(result["device"], 1)
        self.assertEqual(self.hub.sessions(), [session])
        self.assertEqual(session.started, start)
        self.assertEqual(set(result["rights"]), permissions(["transport", "library"]))
        self.assertNotEqual(result["reloadTicket"], ticket)
        self.assertNotEqual(result["token"], token)
        self.assertEqual(self.send("state", token)[0], 410)
        self.assertEqual(self.send("state", result["token"])[0], 200)
        self.assertEqual(self.send("pair", ticket, reload=True)[0], 410)
        self.assertIsNone(self.hub.take())
        self.manage("revoke 1")
        self.assertEqual(self.send("pair", result["reloadTicket"], reload=True)[0], 410)

    def test_reload_never_restores_replaced_expired_or_disconnected_access(self):
        token = self.connect()
        ticket = self.hub.sessions()[0].reload_ticket
        self.manage("permissions 1 view")
        self.assertEqual(self.send("pair", ticket, reload=True)[0], 410)
        renewal = self.send("state", token)[1]["renew"]
        view = self.send("pair", renewal, waiting=True)[1]
        result = self.send("pair", view["reloadTicket"], reload=True)[1]
        self.assertEqual(result["rights"], [])
        self.assertFalse(result["library"])
        self.assertEqual(self.send("close", result["token"])[0], 200)
        self.assertEqual(self.send("pair", result["reloadTicket"], reload=True)[0], 410)
        self.connect()
        session, = self.hub.sessions()
        session.closed = True
        self.assertEqual(self.send("pair", session.reload_ticket, reload=True)[0], 410)
        self.assertFalse(self.hub.sessions())

    def test_local_reload_preserves_review_and_library_consent(self):
        session = NativeSession()
        session.library = list
        result = session.request("pair", session.invite, {}, [])[1]
        status, next_page = session.request("pair", result["reloadTicket"], {"reload": True}, [])
        self.assertEqual(status, 200)
        self.assertFalse(next_page["library"])
        self.assertEqual(next_page["session"]["mode"], "review")
        self.assertEqual(session.request("state", result["token"], {}, [])[0], 403)
        self.assertEqual(session.request("pair", result["reloadTicket"], {"reload": True}, [])[0], 410)

    def test_download_rights_targets_and_desktop_actions(self):
        with self.assertRaises(ValueError):
            permissions(["downloads"])
        full, limited = self.connect(), self.connect("library online")
        self.hub.publish({"media_id": "m", "occurrence": "a", "cover_state": "disabled", "audio_downloadable": True})
        snap = SimpleNamespace(session_id="a", media=SimpleNamespace(stable_id="m"))
        host = Mock(return_value={"ok": True})
        for action, intent, payload in (
            ("download-art", "artwork.download", {"media_id": "m"}),
            ("download-audio", "download.current", {"media_id": "m", "format": "mp3"}),
        ):
            data = {"action": action, "occurrence": "a"}
            self.assertEqual(self.send("control", limited, **data)[0], 403)
            for extra in ({"url": "private"}, {"value": "file"}, {"occurrence": "stale"}, {"format": "mp4"}):
                with self.assertRaises(ValueError):
                    prepare({**data, **extra}, self.hub.playback)
            self.now += 1
            self.assertEqual(self.send("control", full, **data)[0], 202)
            owner, _ = self.hub.take()
            operation = owner.control_request
            self.assertFalse(operation.direct)
            snap.session_id = "b"
            self.assertFalse(apply(operation, snap=lambda: snap, dispatch=None, control=host)["ok"])
            host.assert_not_called()
            snap.session_id = "a"
            self.assertTrue(apply(operation, snap=lambda: snap, dispatch=None, control=host)["ok"])
            host.assert_called_once_with(intent, payload)
            host.reset_mock()
            owner.finish("ok", ok=True)
            self.now += .2
            self.assertEqual(self.send("control", full, **data)[0], 429)
        with self.assertRaises(ValueError):
            prepare({"action": "download-art", "occurrence": "a"}, {**self.hub.playback, "cover_key": "ready"})
        with self.assertRaises(ValueError):
            prepare({"action": "download-audio", "occurrence": "a"}, {**self.hub.playback, "live": True})
        with self.assertRaises(ValueError):
            prepare({"action": "download-audio", "occurrence": "a"}, {"occurrence": "a", "media_id": "m"})

    def test_automatic_clock_is_per_device_validated_and_does_not_save_a_delay(self):
        phone = self.connect("library transport")
        tablet = self.connect("library")
        room = {"delay": 1.8, "age": 12, "timingRoom": "u" * 22}
        self.hub.publish({"occurrence": "one", "media_id": "recording", "listener_target": room})

        def timing(token, **changes):
            data = {"follow": True, "occurrence": "one", "autoRoom": "u" * 22, "autoLag": 5800, **changes}
            return self.send("state", token, timing=data)[1]["deviceTiming"]

        self.assertEqual(timing(phone)["lagMs"], 5800)
        self.assertEqual(timing(phone)["source"], "browser")
        self.assertEqual(timing(tablet, autoLag=2100)["lagMs"], 2100)
        for value in (True, -1, 30001, 20.5, "5800", None):
            self.assertEqual(timing(phone, autoLag=value)["lagMs"], 1800)
        self.assertEqual(timing(phone, occurrence="old")["lagMs"], 1800)
        self.assertEqual(timing(phone, autoRoom="other")["lagMs"], 1800)
        self.assertEqual(timing(phone, baseMs=2300)["lagMs"], 2300)
        self.assertTrue(timing(phone, autoLag=0)["buffering"])
        self.assertFalse(timing(phone, follow=False)["following"])
        self.assertIsNone(self.hub.take())

    def test_short_lyric_window_requires_approval_and_an_open_lyrics_request(self):
        token = self.connect("library")
        guest = self.connect("view")
        self.hub.publish({"occurrence": "one", "media_id": "recording"})
        session = self.hub.devices[1].session
        projection = Mock(return_value={"visible": True, "media_id": "recording", "state": "timed",
                                        "cueWindow": [{"start_ms": 3000, "text": "Test"}],
                                        "frameClock": {"positionMs": 3020}})
        session.lyrics_projection = projection
        timing = {"precise": True, "occurrence": "one"}
        self.assertNotIn("lyrics", self.send("state", guest, lyrics=True, timing=timing)[1])
        self.assertNotIn("lyrics", self.send("state", token, timing=timing)[1])
        projection.assert_not_called()
        self.assertNotIn("cueWindow", self.send("state", token, lyrics=True, timing={})[1]["lyrics"])
        response = self.send("state", token, lyrics=True, timing=timing)[1]["lyrics"]
        self.assertTrue(projection.call_args.kwargs["device_timing"]["precise"])
        self.assertEqual(response["frameClock"]["positionMs"], 3020)
        self.assertEqual(response["cueWindow"][0]["text"], "Test")

    def test_silent_browser_recovers_without_resetting_approval(self):
        token = self.connect("view")
        session = self.hub.devices[1].session
        session.started = session.last_contact = self.now
        session.clock = lambda: self.now
        self.now += 14
        self.assertIn("1 connected", self.hub.badge())
        self.now += 1
        self.manage("devices")
        self.assertIn("0 connected · 1 silent", self.messages[-1])
        self.assertIn("no contact for 15s", self.messages[-1])
        self.assertEqual(self.send("state", token)[0], 200)
        self.assertIn("1 connected", self.hub.badge())
        self.now += 24 * 3600
        self.assertIn("1 silent", self.hub.badge())
        self.assertEqual(self.send("state", token)[0], 200)
        status, restored = self.send("pair", session.reload_ticket, reload=True)
        self.assertEqual(status, 200)
        self.assertIsNone(restored["session"]["expirySeconds"])
        self.assertEqual(self.send("state", token)[0], 410)
        self.manage("revoke 1")
        self.assertEqual(self.send("state", restored["token"])[0], 410)
        self.assertTrue(self.hub.active())

    def test_link_diagnostic_is_independent_of_invites_and_approval(self):
        token = self.connect("transport")
        self.hub.health.result = "HTTP 404"
        self.now += 601
        self.manage("status")
        self.assertIn("CHECK WEB LINK", self.messages[-1])
        self.assertIn("Invitation inactive", self.messages[-1])
        self.assertIn("HTTP 404", self.messages[-1])
        self.assertNotIn(self.hub.invite, self.messages[-1])
        self.assertNotIn(token, self.messages[-1])
        self.assertTrue(self.hub.active())
        self.hub.health.result = "OK"
        self.assertNotIn("CHECK WEB LINK", self.hub.badge())
        self.assertEqual(self.send("state", token)[0], 200)
        self.manage("close")
        self.assertFalse(self.hub.active())
        self.assertIn("closed", self.messages[-1])
        tunnel = live_rooms._Tunnel("tmole")
        self.addCleanup(tunnel.close)
        tunnel.routes["web"] = self.hub
        tunnel.confirmed.add("web")
        tunnel.read([])
        self.assertEqual(self.hub.failure, "")

    def test_web_tunnel_exit_is_reported_at_the_host(self):
        logs = []

        def lost(hub, handle):
            hub.origin = ORIGIN
            tunnel = live_rooms._Tunnel("tmole")
            self.addCleanup(tunnel.close)
            tunnel.routes["web"] = hub
            tunnel.confirmed.add("web")
            tunnel.read([])
            return hub.link()

        with patch.object(PublicSession, "start", lost):
            serve_session(assets=ASSETS, catalog=[], project=dict, dispatch=self.fail, available=lambda: True,
                          public=True, open_browser=self.fail, terminal_read=self.fail, write=logs.append)
        self.assertIn("Web relay disconnected", logs[-1])
        self.assertIn("web session --public", logs[-1])

    def test_http_bound_to_relay_and_real_companion(self):
        with make_server(None, ASSETS, [], gateway=self.hub) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                port = server.server_port
                probe = self.hub.health
                self.assertEqual(request_http(port, probe.path), (200, probe.marker))
                self.assertEqual(request_http(port, probe.path, host="other.example")[0], 403)
                self.assertFalse(self.hub.devices)
                status, body = request_http(port, "/?view=flow&public=1")
                self.assertEqual(status, 200)
                self.assertIn(b"native-console", body)
                self.assertIn(b"native-flow-nav", body)
                self.assertIn(b"native-studio-desk", body)
                self.assertNotIn(b"Private title", body)
                self.assertIn(b"public-code", request_http(port, "/companion.js")[1])
                self.assertEqual(request_http(port, "/remote.js")[0], 404)
                self.assertEqual(request_http(port, "/", host="other.example")[0], 403)
                self.assertEqual(request_http(port, "pair", self.hub.invite, {"library": True})[0], 400)
                for origin in ("null", "https://other.example", f"http://127.0.0.1:{port}"):
                    self.assertEqual(request_http(port, "pair", self.hub.invite, {"name": "PC"}, origin=origin)[0], 403)
                status, data = request_http(port, "pair", self.hub.invite, {"name": "PC"}, host="example.tunnelmole.net")
                self.assertEqual(status, 200)
                self.assertNotIn("token", data)
                self.assertNotIn("catalog", data)
            finally:
                server.shutdown()
                worker.join(2)

    def test_one_browser_cannot_escalate_or_read_another(self):
        full, guest = self.connect(), self.connect("playback")
        self.assertEqual(self.send("state", guest)[1]["playback"]["title"], "Private title")
        self.assertNotIn("cover_key", self.send("state", guest)[1]["playback"])
        for path in ("library", "history", "collections", "explore", "similarity", "current-image",
                     "stream-times", "homepage", "homepage-media", "video-window", "studio-fx", "studio/v1/transport"):
            self.assertEqual(self.send(path, guest)[0], 403, path)
        for path in ("library", "explore", "homepage", "studio-fx"):
            self.assertEqual(self.send(path, full)[0], 200, path)
        self.assertEqual(self.send("recall", full, action="clear")[0], 403)
        key = self.send("library", full)[1]["rows"][0]["key"]
        self.assertEqual(self.send("command", guest, command="play 1", libraryKey=key)[0], 403)
        self.assertEqual(self.send("control", guest, action="volume", value=100)[0], 403)
        self.assertEqual(self.send("command", guest, command="volume 100")[0], 403)
        self.assertEqual(self.send("command", full, command="play 1", libraryKey=key, remember=True)[0], 202)
        self.assertIsNone(self.send("state", guest)[1]["job"])
        self.assertEqual(self.send("control", guest, action="pause", occurrence="a")[0], 202)
        self.assertTrue(self.hub.queued())
        owner, cmd = self.hub.take()
        self.assertEqual(cmd, "play 1")
        self.assertFalse(owner.recall_requested)
        self.assertEqual(self.hub.take()[1], "pause")
        self.assertIsNone(self.hub.take())
        self.manage("revoke 1")
        self.assertTrue(owner.closed)
        self.assertEqual(self.send("state", full)[0], 410)
        self.assertEqual(self.send("state", guest)[0], 200)
        self.assertEqual(self.send("close", guest)[0], 200)
        self.assertTrue(self.hub.active())

    def test_change_drops_queued_actions_and_revokes_old_bearer(self):
        token = self.connect()
        self.assertEqual(self.send("command", token, command="video open")[0], 202)
        self.manage("permissions 1 view")
        self.assertFalse(self.hub.queued())
        self.assertEqual(self.send("command", token, command="p")[0], 410)
        renewal = self.send("state", token)[1]["renew"]
        self.assertEqual(self.send("state", token)[0], 410)
        result = self.send("pair", renewal, waiting=True)[1]
        self.assertNotEqual(result["token"], token)
        self.assertEqual(result["rights"], [])
        self.assertFalse(result["library"])
        self.assertEqual(self.send("command", result["token"], command="p")[0], 403)
        self.manage("revoke all")
        self.assertFalse(self.hub.invite)
        self.assertEqual(self.send("state", result["token"])[0], 410)

    def test_late_search_result_discarded(self):
        token = self.connect()
        self.hub.sessions()[0].explore = lambda _: self.manage("revoke 1") or {"title": "Late result"}
        self.assertEqual(self.send("explore", token)[0], 410)

    def test_rotation_expiry_and_targeted_browser_actions(self):
        token = self.connect("transport")
        self.manage("to 1 view console")
        self.assertEqual(self.send("state", token)[1]["browserAction"]["value"], "console")
        self.manage("devices")
        self.assertIn("Phone", self.messages[-1])
        link = self.hub.invite
        pending = self.send("pair", link, name="Phone")[1]
        self.manage("invite")
        self.assertEqual(self.send("pair", pending["ticket"], waiting=True)[0], 410)
        self.assertEqual(self.send("pair", link, name="PC")[0], 403)
        self.assertEqual(self.send("state", token)[0], 200)
        pending = self.send("pair", self.hub.invite, name="Phone")[1]
        self.now += 181
        self.manage("approve " + pending["code"] + " all")
        self.assertIn("No pending", self.messages[-1])
        self.now += 450
        self.assertEqual(self.send("pair", self.hub.invite, name="PC")[0], 403)
        self.now += 14400
        self.assertEqual(self.send("state", token)[0], 200)
        self.hub.close()
        self.assertEqual(self.send("state", token)[0], 410)

    def test_catalogue_matches_approved_operations(self):
        rights = permissions(["library", "studio", "console"])
        heads = _families(rights)
        for name in ("lyrics pick", "eq band", "eq preset apply", "home details"):
            self.assertTrue(_catalog_entry(name, heads, rights), name)
        for name in ("home play", "library clean --missing", "eq preset delete", "eq preset save",
                     "dj mixxx external", "playlist delete", "artist refresh", "streams share-xp"):
            self.assertFalse(_catalog_entry(name, heads, rights), name)

    def test_public_player_grants_match_ui_commands(self):
        full = permissions(["all"])
        for cmd, right in (
            ("eq band 1000 -2", "studio"), ("eq deesser gentle", "studio"), ("eq preamp -6", "studio"),
            ('eq preset apply "My mix"', "studio"), ('eq preset save "My mix"', "organize"),
            ("artist search Daft Punk", "online"), ("home search language:de", "console"),
            ("lyrics", "library"), ("lyrics offset +250", "library"), ("lyrics pick 3", "library"),
            ('f "simar" --sort rating --desc 5', "console"), ("count", "console"),
            ('/ys "@yeatmusical" 15', "online"), ("queue ys Daft Punk 5", "queue"),
            ('playlist create "New music"', "organize"), ('playlist add "New music" media 4 7', "organize"),
            ('playlist rename "New music" "This week"', "organize"), ("fx save current", "organize"),
            ("dj mixxx deck A loop 4", "studio"), ("dj mixxx deck B eq mid 1.25", "studio"),
            ("dj mixxx mixer headphone-mix 20", "studio"), ("dj mixxx deck D slip off", "studio"),
            ("fx pulse steps time 4 v-0123456789abcdef 0 0.5 0 1", "studio"),
            ("schedule run daily", "organize"), ("recommend weekly", "console"),
            ("home online enable", "online"), ("clip last 10 wav", "clips"),
        ):
            self.assertTrue(allowed("command", {"command": cmd}, full), cmd)
            self.assertFalse(allowed("command", {"command": cmd}, full - {right}), cmd)
        for cmd in ("eq preset delete old", "eq band 33 2", "eq preset save ../demo", "playlist clear X", "playlist add X file 1", "playlist create ../X", "f --regex test",
                    "/ys https://invalid.example", "/ys test 999", "clip snap ../folder", "lyrics edit yes",
                    "fx save ../outside", "dj mixxx setup", "schedule run arbitrary", "lyrics current\nquit"):
            self.assertFalse(allowed("command", {"command": cmd}, full), cmd)
        restricted = self.connect("library")
        status, response = self.send("command", restricted, command="fx save rain")
        self.assertEqual(status, 403)
        self.assertIn("organize", response["error"])
        token = self.connect()
        self.assertEqual(self.send("command", token, command="clip last 10 wav")[0], 202)
        self.hub.take()[0].finish("Saved file /home/example")
        self.assertNotIn("/home", str(self.send("state", token)))
        self.now += .2
        self.assertEqual(self.send("command", token, command="clip snap 2")[0], 429)

    def test_device_delay_profiles_are_host_assigned_and_bound_to_the_current_song(self):
        db = Mock()
        saved = {}
        db.get_state.side_effect = saved.get
        db.set_state.side_effect = saved.__setitem__

        def configured():
            session = native()
            session.timing_store = db
            return session

        self.hub.configure = configured
        self.hub.publish({"media_id": "song", "occurrence": "one", "listener_target": {"age": 14, "delay": 1.8}})
        phone = self.connect("transport library --timing phone")
        tablet = self.connect("library --timing tablet")
        guest = self.connect("view")
        values = {"baseMs": 5800, "trimMs": -200, "occurrence": "one"}
        self.assertEqual(self.send("lyric-timing", guest, **values)[0], 403)
        self.assertNotIn("deviceTiming", self.send("state", guest, timing={})[1])
        self.assertEqual(self.send("lyric-timing", phone, **values)[0], 200)
        self.assertEqual(saved, {"web.timing.v1.phone": {"baseMs": 5800, "songs": [["song", -200]]}})

        def timing(token):
            return self.send("state", token, timing={"follow": True, "baseMs": 999, "trimMs": 3000})[1]["deviceTiming"]

        self.assertEqual(timing(phone)["lagMs"], 5800)
        self.assertEqual(timing(phone)["trimMs"], -200)
        self.assertEqual(timing(tablet)["lagMs"], 1800)
        self.assertEqual(timing(tablet)["trimMs"], 0)
        self.hub.publish({"media_id": "another", "occurrence": "two", "listener_target": {"age": 3, "delay": 1.8}})
        self.assertEqual(timing(phone)["trimMs"], 0)
        self.assertEqual(timing(phone)["lagMs"], 5800)
        self.now += .2
        self.assertEqual(self.send("lyric-timing", phone, **values)[0], 409)
        self.manage("revoke 1")
        self.assertEqual(self.send("lyric-timing", phone, **values)[0], 410)
        restored = self.connect("library --timing phone")
        self.hub.publish({"media_id": "song", "occurrence": "three", "listener_target": {"age": 7, "delay": 1.8}})
        self.assertEqual(timing(restored)["trimMs"], -200)
        self.assertEqual(timing(restored)["lagMs"], 5800)
        for change in ({"baseMs": 0}, {"trimMs": True}, {"trimMs": -60001}, {"name": "tablet"}):
            self.now += .2
            bad = {**values, "occurrence": "three", **change}
            self.assertEqual(self.send("lyric-timing", restored, **bad)[0], 400)

    def test_linked_delay_is_per_browser_and_does_not_enqueue_commands(self):
        self.hub.publish({"media_id": "song", "occurrence": "one", "listener_target": {"age": 14, "delay": 1.8}})
        phone, tablet = self.connect("library"), self.connect("library")
        clock = {"11223344": 5800, "22334455": 1850}
        reader = Mock(return_value={"media_id": "song", "visible": True, "state": "timed"})
        for session in self.hub.sessions():
            session.listener_delay = clock.get
            session.lyrics_projection = reader

        def check(token, code, **prefs):
            timing = {"follow": True, "occurrence": "one", "code": code, **prefs}
            result = self.send("state", token, timing=timing, lyrics=True)[1]
            self.assertEqual(reader.call_args.kwargs["device_timing"], result["deviceTiming"])
            self.assertNotIn(code, str(result["playback"]))
            return result["deviceTiming"]

        self.assertEqual(check(phone, "11223344", trimMs=120)["lagMs"], 5800)
        self.assertEqual(check(tablet, "22334455")["lagMs"], 1850)
        self.assertEqual(check(phone, "11223344", baseMs=3000)["lagMs"], 3000)
        self.assertEqual(check(phone, "99999999")["source"], "target")
        self.assertEqual(check(phone, "11223344", trimMs=120, occurrence="old")["trimMs"], 0)
        self.assertFalse(check(phone, "11223344", follow=False)["following"])
        self.assertEqual(self.send("lyric-timing", phone, occurrence="one", baseMs=3000, trimMs=0)[0], 403)
        self.assertIsNone(self.hub.take())

    def test_sample_age_and_following_are_scoped_to_approved_views(self):
        self.hub.publish({"_sample_time": 11.25, "listener_target": {"delay": 1.8, "age": 3},
                          "media_id": "song", "occurrence": "first"})
        full, guest = self.connect("library"), self.connect("view")
        reader = Mock(return_value={"media_id": "song", "visible": True, "state": "timed"})
        for session in self.hub.sessions():
            session.lyrics_projection = reader
        with patch("mariana.web_session.time.monotonic", return_value=11.5):
            report = self.send("state", guest, followListener=True, lyrics=True)[1]
        self.assertNotIn("lyrics", report)
        self.assertNotIn("_sample_time", report["playback"])
        self.assertEqual(report["sampleAge"], .25)
        reader.assert_not_called()
        self.send("state", full, lyrics=True, followListener=True)
        reader.assert_called_once_with(follow_listener=True)
        self.send("state", full, lyrics=True)
        reader.assert_called_with()

    def test_lyrics_on_demand_and_track_binding(self):
        token = self.connect("library")
        self.assertEqual(self.send("command", token, command="lyrics current", occurrence="old")[0], 409)
        self.now += .1
        self.assertEqual(self.send("command", token, command="lyrics", occurrence="a")[0], 202)
        owner, command = self.hub.take()
        self.assertEqual(command, "lyrics current")
        self.assertEqual(owner.lyrics_target, "a")
        owner.finish("Loading")
        owner.lyrics_projection = lambda: {
            "visible": True, "media_id": "b", "state": "timed", "active": {"text": "One"},
            "ticket": 9, "matches": [{"title": "Song", "hidden": "PRIVATE"}],
        }
        self.assertNotIn("lyrics", self.send("state", token)[1])
        result = self.send("state", token, lyrics=True)[1]["lyrics"]
        self.assertEqual(result["active"]["text"], "One")
        self.assertNotIn("PRIVATE", str(result))
        self.now += 1
        self.assertEqual(self.send("command", token, command="lyrics pick 1", occurrence="a", lyricsTicket=9)[0], 202)
        self.assertEqual(self.hub.take()[0].lyrics_ticket, 9)
        self.hub.publish({"occurrence": "z", "media_id": "different"})
        self.assertNotIn("lyrics", self.send("state", token, lyrics=True)[1])

    def test_lyrics_choices_are_bounded_and_only_share_public_fields(self):
        token = self.connect("library")
        self.assertEqual(self.send("command", token, command="lyrics", occurrence="a")[0], 202)
        owner, _ = self.hub.take()
        owner.finish("Loading")
        projection = {"visible": True, "media_id": "b", "ticket": 1}
        owner.lyrics_projection = lambda: projection
        for invalid in (None, "PRIVATE", {"title": "PRIVATE"}):
            projection["matches"] = invalid
            self.assertNotIn("matches", self.send("state", token, lyrics=True)[1]["lyrics"])
        projection["matches"] = [{"title": str(i), "secret": "PRIVATE"} for i in range(10)]
        result = self.send("state", token, lyrics=True)[1]["lyrics"]["matches"]
        self.assertEqual([row["title"] for row in result], list("012345"))
        self.assertNotIn("PRIVATE", str(result))
        projection["matches"] = [None, {"title": "A"}, "PRIVATE"]
        self.assertNotIn("matches", self.send("state", token, lyrics=True)[1]["lyrics"])

    def test_youtube_choice_is_single_use_and_bound_to_device_and_action(self):
        first, second = self.connect(), self.connect()
        self.assertEqual(self.send("command", first, command="/ys artist 2")[0], 202)
        owner, _ = self.hub.take()
        rows = [(1, "A", "private-url"), (2, "B", "private-url2")]
        owner.offer_videos("/ys", rows)
        owner.finish("OK")
        job = self.send("state", first)[1]["job"]
        self.assertNotIn("private-url", str(job))
        command = job["videos"][1]["command"]
        _, _, n, ticket = command.split()
        self.assertTrue(allowed("command", {"command": command}, permissions(["all"])))
        other = self.hub.sessions()[1]
        self.assertRaises(ValueError, other.choose_video, "/ys", n, ticket)
        self.assertRaises(ValueError, owner.choose_video, "queue ys", n, ticket)
        self.assertEqual(owner.choose_video("/ys", n, ticket), ("B", "private-url2"))
        self.assertRaises(ValueError, owner.choose_video, "/ys", n, ticket)
        self.assertIsNone(self.send("state", second)[1]["job"])
        owner.clock = lambda: self.now
        owner.offer_videos("queue ys", rows)
        ticket = owner.job["videos"][0]["command"].split()[-1]
        self.now += 301
        owner.last_contact = self.now
        self.assertRaises(ValueError, owner.choose_video, "queue ys", "1", ticket)

    def test_grants_and_host_only_actions(self):
        full = permissions(["all"])
        for text in ("p", "seek -10s", "queue add 2", "video open", "captions select 1 @1.2",
                     "home pick local:abcd", "fx pulse pair 1 2", "clip snap", "volume 30", "now"):
            self.assertTrue(allowed("command", {"command": text}, full), text)
        for text in ("web approve 123456 all", "web session --public", "live start", "accounts list",
                     "play https://example.invalid", "play C:/private", "quit", "tools setup",
                     "fx mic on", "dj mixxx setup", "clip social", "volume 101", "p\nquit"):
            self.assertFalse(allowed("command", {"command": text}, full), text)
        for invalid in ([], ["unknown"], ["studio"], ["all", "view"]):
            with self.assertRaises(ValueError):
                permissions(invalid)

    def test_host_loop_and_real_native_dispatch(self):
        calls, logs, store = [], [], {}
        steps = iter(("join", "approve", "queue", "check", "close"))

        original = PublicSession.start

        def start(hub, handle):
            url = original(hub, handle)
            store.update(port=hub.tunnel.server.server_port, hub=hub)
            return url

        def terminal_read(active, draft):
            step = next(steps)
            hub, port = store["hub"], store["port"]
            if step == "join":
                self.assertTrue(active())
                store.update(request_http(port, "pair", hub.invite, {"name": "PC"})[1])
                return True, "web devices"
            if step == "approve":
                return True, "web approve " + store["code"] + " all"
            if step == "queue":
                token = request_http(port, "pair", store["ticket"], {"waiting": True})[1]["token"]
                store["token"] = token
                self.assertEqual(request_http(port, "command", token, {"command": "p"})[0], 202)
                self.assertFalse(active())
                return False, "host draft"
            if step == "check":
                self.assertEqual(draft, "host draft")
                self.assertEqual(calls, ["p"])
                self.assertEqual(request_http(port, "state", store["token"])[1]["job"]["state"], "done")
                return True, "web revoke 1"
            return True, "web close"

        with simulated_relay(), patch.object(PublicSession, "start", start):
            serve_session(assets=ASSETS, catalog=[], project=lambda: {"title": "Track"}, dispatch=calls.append,
                          available=lambda: True, public=True, open_browser=self.fail, terminal_read=terminal_read,
                          write=logs.append)
        self.assertFalse(store["hub"].active())
        self.assertTrue(any("?view=flow&public=1#pair=" in entry for entry in logs))

    def test_shared_tunnel_both_orders_and_independent_close(self):
        for live_first in (False, True):
            with self.subTest(live_first=live_first), simulated_relay() as (calls, ended):
                hub = PublicSession(native, "flow")
                room = live_rooms._Room("Test", Mock())
                routes = live_rooms.PUBLIC_ROUTES
                handle = _companion(None, ASSETS, [], lambda: True, hub)
                if live_first:
                    routes.attach("live", room)
                    self.assertEqual(request_http(calls[0], "/")[0], 404)
                    hub.start(handle)
                else:
                    hub.start(handle)
                    self.assertEqual(request_http(calls[0], room.prefix)[0], 404)
                    routes.attach("live", room)
                self.assertEqual(len(calls), 1)
                self.assertEqual(hub.origin, room.origin)
                self.assertEqual(hub.health.result, "OK")
                self.assertEqual(room.health.result, "OK")
                port = calls[0]
                self.assertIn(b"Tune in", request_http(port, room.prefix)[1])
                self.assertEqual(request_http(port, room.prefix + "state")[0], 200)
                self.assertEqual(request_http(port, room.prefix + "api/state")[0], 404)
                self.assertEqual(request_http(port, "/", host="wrong.invalid")[0], 403)
                self.assertIn(b"native-console", request_http(port, "/")[1])
                status, body = request_http(port, "pair", hub.invite, {"name": "Phone"})
                self.assertEqual(status, 200)
                self.assertTrue(body["pending"])
                self.assertNotIn("token", body)
                self.assertEqual(request_http(port, "state", hub.invite)[0], 410)
                if live_first:
                    room.close()
                    self.assertEqual(request_http(port, room.prefix)[0], 404)
                    self.assertEqual(request_http(port, "/")[0], 200)
                    self.assertFalse(ended.is_set())
                    hub.close()
                else:
                    hub.close()
                    self.assertEqual(request_http(port, "/")[0], 404)
                    self.assertEqual(request_http(port, room.prefix)[0], 200)
                    self.assertFalse(ended.is_set())
                    room.close()
                self.assertIsNone(routes.tunnel)
                self.assertTrue(ended.is_set())

    def test_failed_second_check_keeps_first_route_and_grants(self):
        with simulated_relay() as (calls, ended):
            self.hub.start(_companion(None, ASSETS, [], lambda: True, self.hub))
            token = self.connect()
            room = live_rooms._Room("Test", Mock())
            with patch.object(room.health, "check", return_value="no response"), self.assertRaisesRegex(ValueError, "no response"):
                live_rooms.PUBLIC_ROUTES.attach("live", room)
            self.assertEqual(len(calls), 1)
            self.assertFalse(ended.is_set())
            self.assertEqual(request_http(calls[0], room.prefix)[0], 404)
            self.assertEqual(request_http(calls[0], "state", token)[0], 200)
            self.hub.close()

    def test_dead_route_never_publishes_a_link_or_retains_process(self):
        with simulated_relay() as (calls, _), patch.object(self.hub.health, "check", return_value="no response"):
            with self.assertRaisesRegex(ValueError, "No verified public link") as reason:
                self.hub.start(self.fail)
            self.assertNotIn(self.hub.invite, str(reason.exception))
            self.assertNotIn(ORIGIN, str(reason.exception))
            self.assertEqual(len(calls), 2)
            self.assertIsNone(live_rooms.PUBLIC_ROUTES.tunnel)
            self.assertFalse(self.hub.origin)

    def test_reject_stale_domain_and_require_two_fresh_checks(self):
        probe = self.hub.health
        old = probe.path
        ended = Mock()
        ended.wait.return_value = False
        checks = []

        def check(host):
            checks.append((probe.path, probe.marker))
            return "HTTP 404" if len(checks) == 2 else "OK"

        with patch.object(probe, "check", side_effect=check):
            probe.verify(ORIGIN, ended, self.hub.done)
        self.assertEqual(len(checks), 4)
        self.assertEqual(len(set(checks)), 4)
        self.assertNotEqual(old, probe.path)
        with patch.object(probe, "check", return_value="unexpected reply (no matching relay domain)"), self.assertRaisesRegex(ValueError, "no matching"):
            probe.verify(ORIGIN, ended, self.hub.done)

    def test_windows_certificate_fallback_requires_exact_marker(self):
        probe = self.hub.health
        with patch.dict("os.environ", {"SYSTEMROOT": "C:\\Windows"}), patch("subprocess.run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = probe.marker + b"200"
            self.assertEqual(probe.windows_check("example.tunnelmole.net"), "OK")
            command = run.call_args.args[0]
            self.assertNotIn("--insecure", command)
            self.assertNotIn("--location", command)
            self.assertEqual(command[-1], ORIGIN + probe.path)
            run.return_value.stdout = probe.marker + b"302"
            self.assertNotEqual(probe.windows_check("example.tunnelmole.net"), "OK")

    def test_active_process_exit_marks_both_services_offline(self):
        with simulated_relay() as (_, ended):
            self.hub.start(_companion(None, ASSETS, [], lambda: True, self.hub))
            room = live_rooms._Room("Test", Mock())
            live_rooms.PUBLIC_ROUTES.attach("live", room)
            ended.set()
            self.assertTrue(room.done.wait(3))
            self.assertTrue(self.hub.done.wait(3))
            self.assertIn("disconnected", self.hub.failure)
            self.assertIn("disconnected", room.error)
            room.close()
            self.hub.close()

    def test_relay_fallback_only_before_publication(self):
        routes = live_rooms._PublicRoutes()
        launched = []

        def launch(tunnel, path):
            launched.append(path)
            tunnel.origin = ORIGIN

        with (
            patch.object(live_rooms, "_providers", return_value=[("cloudflared", "cloudflared"), ("tmole", "tmole")]),
            patch.object(live_rooms._Tunnel, "launch", launch),
            patch.object(self.hub.health, "verify", side_effect=[ValueError("DNS lookup failed"), None]),
            patch.object(self.hub.health, "start"),
        ):
            self.assertEqual(routes.attach("web", self.hub), ORIGIN)
            self.assertEqual(launched, ["cloudflared", "tmole"])
            self.assertEqual(routes.tunnel.name, "tmole")
            routes.detach("web", self.hub)

    def test_provider_selection_and_strict_announcement(self):
        with patch.dict("os.environ", {"MARIANA_RELAY": "auto"}), patch.object(live_rooms.relay_setup, "client", return_value="cloudflared"), patch("shutil.which", side_effect=str):
            self.assertEqual([key for key, path in live_rooms._providers()], ["cloudflared", "tmole"])
        with patch.dict("os.environ", {"MARIANA_RELAY": "bad"}), self.assertRaises(ValueError):
            live_rooms._providers()
        tunnel = live_rooms._Tunnel("cloudflared")
        self.addCleanup(tunnel.close)
        tunnel.read([b"https://example.trycloudflare.com.bad.net/\n", b"| https://real.trycloudflare.com |\n"])
        self.assertEqual(tunnel.origin, "https://real.trycloudflare.com")

    def test_relay_unavailable_or_exited(self):
        with patch("mariana.live_rooms.shutil.which", return_value=None), self.assertRaises(ValueError):
            self.hub.start(self.fail)
        tunnel = live_rooms._Tunnel("tmole")
        self.addCleanup(tunnel.close)
        tunnel.routes["web"] = self.hub
        tunnel.confirmed.add("web")
        tunnel.read([b"https://example.tunnelmole.net.other.invalid/\n", b"https://example.tunnelmole.net/\n"])
        self.assertEqual(tunnel.origin, ORIGIN)
        self.assertFalse(self.hub.active())
        with self.assertRaises(ValueError):
            serve_session(assets=ASSETS, catalog=[], project=dict, dispatch=Mock(), available=lambda: True,
                          public=True, trusted=True, open_browser=self.fail, terminal_read=Mock())
