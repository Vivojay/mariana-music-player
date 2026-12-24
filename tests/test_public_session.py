"""Verify public pairing without starting an external tunnel or a real player."""
import http.client
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana.public_session import PublicSession, _catalog_entry, _families, allowed, permissions
from mariana.web_session import NativeSession, make_server, serve_session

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

    def test_http_bound_to_relay_and_real_companion(self):
        with make_server(None, ASSETS, [], gateway=self.hub) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                port = server.server_port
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

        def start(hub, port):
            store.update(port=port, hub=hub)
            hub.origin = ORIGIN
            return hub.link()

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

        with patch.object(PublicSession, "start", start):
            serve_session(assets=ASSETS, catalog=[], project=lambda: {"title": "Track"}, dispatch=calls.append,
                          available=lambda: True, public=True, open_browser=self.fail, terminal_read=terminal_read,
                          write=logs.append)
        self.assertFalse(store["hub"].active())
        self.assertTrue(any("?view=flow&public=1#pair=" in entry for entry in logs))

    def test_relay_unavailable_or_exited(self):
        with patch("mariana.public_session.shutil.which", return_value=None), self.assertRaises(ValueError):
            self.hub.start(9090)
        self.hub.origin = ""
        self.hub._watch([b"https://example.tunnelmole.net.other.invalid/\n", b"https://example.tunnelmole.net/\n"])
        self.assertEqual(self.hub.origin, ORIGIN)
        self.assertFalse(self.hub.active())
        with self.assertRaises(ValueError):
            serve_session(assets=ASSETS, catalog=[], project=dict, dispatch=Mock(), available=lambda: True,
                          public=True, trusted=True, open_browser=self.fail, terminal_read=Mock())
