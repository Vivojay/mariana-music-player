"""Offline acceptance checks. This test never opens a public room or records audio."""
from __future__ import annotations

import http.client
import io
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import numpy as np
import requests

from mariana import live_rooms
from mariana.albums import AlbumCatalog
from mariana.artist_catalogues import catalogue_error, retry_delay
from mariana.clips import ClipSession, save_frame, source_for
from mariana.explore import Explorer
from mariana.identity import MusicBrainzClient
from mariana.live_rooms import CHUNK, SCRIPT, TARGET, LiveRooms, _Room
from mariana.mic_duck import MicDuck, _linux
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.web_session import NativeSession, clean_command, serve_session

TOOLS = shutil.which("ffmpeg") and shutil.which("ffprobe")
ART = "a1230000-0000-4000-8000-aaaaaaaaaaaa"
GROUP = "b1230000-0000-4000-8000-bbbbbbbbbbbb"
EDITION = "c1230000-0000-4000-8000-cccccccccccc"


class TestRooms(unittest.TestCase):
    def test_late_audio_callback_does_not_inject_silence(self):
        ring = Mock()
        room = _Room("Jitter test", ring)
        output = Mock()
        room.encoder = SimpleNamespace(stdin=output)
        # 1024 frames at 48 kHz take just over 21 ms. A 30 ms callback
        # interval is normal scheduling jitter, not an idle device.
        arrivals = iter(((.020, b"first"), (.030, b"late"), (.015, b"next")))

        def read(timeout):
            pair = next(arrivals, None)
            if pair is None:
                room.done.set()
                return None
            interval, samples = pair
            return samples if interval <= timeout else None

        ring.read.side_effect = read
        room.feed()
        self.assertEqual([args.args[0] for args in output.write.call_args_list], [b"first", b"late", b"next"])

    @unittest.skipUnless(TOOLS and shutil.which("node"), "Requires FFmpeg, FFprobe and Node")
    def test_browser_mp3_joins_and_late_download(self):
        harness = Path(__file__).with_name("live_room_listener.cjs")
        subprocess.run(["node", str(harness)], input=SCRIPT, check=True, timeout=75)

    def test_transport_cuts_do_not_leak_private_ids_or_old_packets(self):
        room = _Room("Room", None, clock=Mock())
        live = LiveRooms()
        self.assertIsNone(live.listener_target())
        live.room = room
        room.audio.extend([b"a", b"b", b"c"])
        room.seq = 3
        self.assertEqual(room.packets(2, None), (200, b"b"))
        self.assertEqual(room.packets(2, 0), (200, b"bc"))
        self.assertEqual(room.packets(9, 0), (404, b""))
        self.assertEqual(live.listener_target()["delay"], TARGET)

        def observe(position, clock="secret", state=PlaybackState.PLAYING, key="private", rate=1.0):
            room.frames_in += 4800
            return room.observe(PlaybackSnapshot(state, position=position, duration=80, session_id=key,
                                                 audio_clock_id=clock, playback_rate=rate))

        self.assertTrue(observe(0))
        self.assertFalse(observe(.1))
        self.assertTrue(observe(.2, clock="seek"))
        self.assertEqual(room.packets(2, 0)[0], 409)
        self.assertTrue(observe(37, clock="seek"))
        self.assertTrue(observe(37, clock="seek", state=PlaybackState.PAUSED))
        self.assertFalse(observe(37, clock="seek", state=PlaybackState.PAUSED))
        self.assertTrue(observe(37, clock="seek"))
        self.assertTrue(observe(0, key="repeat"))
        self.assertTrue(observe(.1, key="repeat", rate=2))
        self.assertFalse(observe(.3, key="repeat", rate=2))
        state = room.state()
        self.assertEqual(state["sync"]["revision"], 6)
        self.assertLess(state["sync"]["cut"], state["sync"]["head"])
        self.assertEqual(set(state), {"first", "last", "name", "sync"})
        self.assertNotIn("private", json.dumps(state))
        self.assertNotIn("secret", json.dumps(state))
        self.assertNotIn("repeat", json.dumps(state))
        room.done.set()
        self.assertIsNone(live.listener_target())

    def test_brief_decoder_buffering_keeps_the_audio_revision(self):
        room = _Room("Test", None)
        for i in range(40):
            phase = PlaybackState.PLAYING if i % 2 == 0 else PlaybackState.BUFFERING
            room.frames_in += 3840
            snapshot = PlaybackSnapshot(phase, session_id="one", audio_clock_id="a", position=i * .08)
            self.assertTrue(room.observe(snapshot))
        self.assertEqual(room.revision, 0)
        room.observe(PlaybackSnapshot(PlaybackState.PLAYING, session_id="one", audio_clock_id="b", position=80))
        self.assertEqual(room.revision, 1)

    def test_encoder_lag_is_not_a_seek_but_a_new_clock_is(self):
        room = _Room("Timing", None)
        for i in range(80):
            room.frames_in += 4800
            # A late programme callback and its catch-up can look like two
            # jumps without any change of decoder or playback occurrence.
            point = 4 * (i // 40) + (1.2 if i % 40 >= 12 else 0) + (2.8 if i % 40 >= 39 else 0)
            room.observe(PlaybackSnapshot(PlaybackState.PLAYING, session_id="one",
                                          audio_clock_id="a", position=point))
        self.assertEqual(room.revision, 0)
        room.observe(PlaybackSnapshot(PlaybackState.PLAYING, session_id="one", audio_clock_id="b", position=8.01))
        self.assertEqual(room.revision, 1)
        self.assertEqual(room.packets(1, 0)[0], 409)

    def test_adaptive_buffer_still_has_the_previous_title_and_progress(self):
        current = PlaybackSnapshot(PlaybackState.PLAYING, session_id="current", position=2, duration=80)
        room = _Room("Test", None, info=True, clock=Mock(return_value=current))
        room.frames_in = 10 * 48000
        room.markers.extend([
            {"at": 0., "media": {"title": "Expired"}},
            {"at": 2., "media": {"title": "Previous", "position": 42}},
        ])

        def publish(snapshot):
            room.done.set()
            return {"title": "Current", "position": snapshot.position}

        room.projection = publish
        room.refresh_info()
        timeline = room.state()["timeline"]
        self.assertEqual([row["media"]["title"] for row in timeline], ["Previous", "Current"])
        self.assertEqual(timeline[0]["media"]["position"], 42)
        room.set_info(False)
        self.assertNotIn("timeline", room.state())

    def test_natural_end_keeps_the_buffered_tail_and_info_off_drops_all_markers(self):
        song = PlaybackSnapshot(PlaybackState.PLAYING, session_id="first", position=9.91, duration=10)
        room = _Room("Room", None, info=True, clock=Mock(return_value=song))

        def projection(snapshot):
            room.done.set()
            return {"title": "First", "position": snapshot.position}

        room.projection = projection
        room.refresh_info()
        room.frames_in = 4800
        room.observe(PlaybackSnapshot(PlaybackState.IDLE))
        room.frames_in += 4800
        room.observe(PlaybackSnapshot(PlaybackState.PLAYING, session_id="second", position=.01))
        self.assertEqual(room.revision, 0)
        self.assertEqual(room.state()["timeline"][0]["media"]["title"], "First")
        room.set_info(False)
        self.assertNotIn("timeline", room.state())
        room.set_info(True)
        self.assertNotIn("timeline", room.state())
        self.assertNotIn("media", room.state())

    def test_listener_clock_is_ephemeral_and_bound_to_the_room_and_revision(self):
        room = _Room("Room", None, clock=Mock())
        live = LiveRooms()
        live.room = room
        with patch("mariana.live_rooms.time.monotonic", return_value=10) as now:
            room.note_delay("11223344-abcdef0123456789-5800", 0)
            room.note_delay("11223344-eeeeee0123456789-1500", 0)
            room.note_delay("11223344-abcdef0123456789-40000", 0)
            room.note_delay("11223344-abcdef0123456789-2000", 1)
            self.assertEqual(live.listener_delay("11223344"), 5800)
            self.assertNotIn("11223344", json.dumps(room.state()))
            now.return_value = 15.1
            self.assertIsNone(live.listener_delay("11223344"))
            room.note_delay("11223344-abcdef0123456789-0", 0)
            self.assertEqual(live.listener_delay("11223344"), 0)
            room.observe(PlaybackSnapshot(PlaybackState.PLAYING))
            room.observe(PlaybackSnapshot(PlaybackState.PAUSED))
            self.assertIsNone(live.listener_delay("11223344"))

    def test_browser_cannot_publish(self):
        with self.assertRaises(ValueError):
            clean_command("Live start")

    def test_host_prompt_keeps_playback_and_badge(self):
        from prompt_toolkit.input import create_pipe_input
        from prompt_toolkit.output import DummyOutput

        from mariana.terminal_prompt import TerminalCommandReader

        labels = []
        commands = []
        with create_pipe_input() as pipe:
            def prompt(badge):
                labels.append(badge)
                return "Title\nPlaying · " + badge + " ❱ "

            def open_tab(url):
                parts = urlsplit(url)
                c = http.client.HTTPConnection("127.0.0.1", parts.port, timeout=3)
                try:
                    c.request("POST", "/api/pair", "{}", {"Origin": f"http://{parts.netloc}",
                              "Content-Type": "application/json", "Authorization": "Bearer " + parts.fragment[5:]})
                    self.assertEqual(c.getresponse().status, 200)
                finally:
                    c.close()
                pipe.send_text("now\r")

            reader = TerminalCommandReader(input=pipe, output=DummyOutput())
            with patch("mariana.terminal_prompt.TerminalCommandReader", return_value=reader):
                serve_session(assets=Path(__file__).resolve().parents[1] / "web/player", catalog=[],
                              project=dict, dispatch=lambda command: commands.append(command) or False,
                              available=lambda: True, open_browser=open_tab, host_prompt=prompt, write=lambda _: None)
        self.assertIn("WS connected", labels)
        self.assertEqual(commands, ["now"])

    def test_check_is_routed_without_invites_and_never_follows_redirects(self):
        room = _Room("Test", Mock())
        probe = room.health
        with patch("mariana.live_rooms.http.client.HTTPSConnection") as https:
            self.assertIn("unexpected", probe.check("example.tunnelmole.net.invalid"))
            https.assert_not_called()
            client = https.return_value
            response = client.getresponse.return_value
            response.status = 302
            self.assertEqual(probe.check("example.tunnelmole.net"), "HTTP 302")
            client.request.assert_called_once_with("GET", probe.path, headers={"Cache-Control": "no-cache"})
            self.assertNotIn(room.prefix, probe.path)
            response.read.assert_not_called()
            response.status = 200
            response.read.return_value = b"No matching domain"
            self.assertIn("unexpected", probe.check("example.tunnelmole.net"))
            response.read.return_value = probe.marker
            self.assertEqual(probe.check("example.tunnelmole.net"), "OK")
            client.request.side_effect = TimeoutError
            self.assertEqual(probe.check("example.tunnelmole.net"), "no response")
            self.assertEqual(client.close.call_count, 4)
            done = Mock()
            done.is_set.return_value = False
            done.wait.return_value = True
            with patch("mariana.live_rooms.threading.Thread") as launch:
                probe.start("https://example.tunnelmole.net" + room.prefix, done)
                launch.call_args.kwargs["target"]()
                done.wait.assert_called_once_with(30)
                self.assertTrue(probe.warning)
                self.assertIn("no response", probe.describe())
                client.request.assert_called_with("GET", probe.path, headers={"Cache-Control": "no-cache"})

    def test_live_relay_exit_preserves_reason_until_acknowledged(self):
        manager = LiveRooms()
        room = _Room("Test", Mock())
        link = live_rooms._Tunnel("tmole")
        self.addCleanup(link.close)
        manager.room = room
        link.routes["live"] = room
        link.confirmed.add("live")
        link.read(io.BytesIO(b"https://example.tunnelmole.net/ "))
        self.assertTrue(room.done.is_set())
        self.assertIn("relay disconnected", manager.command(["status"]))
        self.assertIn("relay disconnected", manager.command(["status"]))
        self.assertIsNone(manager.room)
        manager.command(["stop"])
        self.assertEqual(manager.failure, "")

    def test_absent_tunnel_stays_private(self):
        room = LiveRooms()
        with (patch.dict("os.environ", {"MARIANA_LIVE_ORIGIN": "", "MARIANA_RELAY": "tmole"}),
              patch("mariana.live_rooms.find_tool_executable", return_value="ffmpeg"),
              patch("mariana.live_rooms.shutil.which", return_value=None),
              self.assertRaisesRegex(ValueError, "Tunnelmole")):
            room.command(["start"])
        self.assertIsNone(room.room)

    @unittest.skipUnless(TOOLS, "Requires FFmpeg and FFprobe")
    def test_anonymous_loopback_audio_and_stop(self):
        room = LiveRooms()
        self.addCleanup(room.close)
        url = urlsplit(room.command(["local", "Test Room"]).splitlines()[-1])

        def fetch(path, method="GET", **headers):
            connection = http.client.HTTPConnection(url.hostname, url.port, timeout=3)
            try:
                connection.request(method, path, headers=headers)
                reply = connection.getresponse()
                return reply.status, reply.read()
            finally:
                connection.close()

        self.assertEqual(url.hostname, "127.0.0.1")
        probe = room.room.health
        self.assertEqual(fetch(probe.path)[0], 404)
        with patch.object(room.room, "tunnel", Mock()):
            self.assertEqual(fetch(probe.path), (200, probe.marker))
            probe.result = "HTTP 404"
            self.assertIn("HTTP 404", room.command(["status"]))
        page = fetch(url.path)[1]
        self.assertIn(b"Tune in", page)
        # The record rotates inside a stationary shadow.
        frame = page.split(b"figure{", 1)[1].split(b"}", 1)[0]
        record = page.split(b"figure::before{", 1)[1].split(b"}", 1)[0]
        self.assertIn(b"box-shadow:", frame)
        self.assertNotIn(b"animation:", frame)
        self.assertIn(b"animation:spin", record)
        self.assertNotIn(b"box-shadow:", record)
        self.assertIn(b"prefers-reduced-motion:reduce", page)
        self.assertIn(b"decodeAudioData", fetch(url.path+"listen.js")[1])
        self.assertEqual(fetch("/api/state")[0], 404)
        self.assertEqual(fetch(url.path+"api/command", "POST")[0], 501)
        self.assertEqual(fetch(url.path+"../main.py")[0], 404)
        self.assertEqual(fetch(url.path+"999999.mp3")[0], 404)
        with self.assertRaises(ValueError):
            room.command(["local"])
        state = json.loads(fetch(url.path+"state")[1])
        self.assertEqual(set(state), {"name", "first", "last", "sync"})
        self.assertEqual(set(state["sync"]), {"head", "cut", "revision", "target"})
        self.assertEqual(fetch(url.path+"1.mp3?v=123456")[0], 409)
        self.assertEqual(fetch(url.path+"1.mp3?v=unknown")[0], 400)
        self.assertEqual(state["name"], "Test Room")
        self.assertEqual(fetch(url.path+"1.mp3?v=0", **{"X-Mariana-Timing": "12123434-0123456789abcdef-5800"})[0], 200)
        self.assertEqual(room.room.delay_for("12123434"), 5800)
        block = np.sin(np.arange(1024)*2*np.pi*440/48000).astype("float32")
        stereo = np.column_stack((block, block))
        start = state["last"]
        deadline = time.monotonic()+7
        while state["last"] < start+2 and time.monotonic() < deadline:
            for _ in range(10):
                room.offer(stereo, 1024)
            time.sleep(.08)
            state = json.loads(fetch(url.path+"state")[1])
        self.assertGreaterEqual(state["last"], start+2)
        mp3 = fetch(url.path+str(state["last"])+".mp3")[1]
        self.assertEqual(len(mp3), CHUNK)
        decoded = subprocess.run(["ffmpeg", "-v", "error", "-f", "mp3", "-i", "pipe:0",
                                  "-f", "f32le", "pipe:1"], input=mp3, capture_output=True, check=True, timeout=10)
        self.assertGreater(np.max(np.abs(np.frombuffer(decoded.stdout, np.float32))), .1)
        room.command(["stop"])
        with self.assertRaises(OSError):
            fetch(url.path)
        self.assertIsNone(room.room)


class TestCatalogueRecovery(unittest.TestCase):
    @staticmethod
    def busy(delay="1", status=503):
        response = requests.Response()
        response.status_code = status
        response.headers["Retry-After"] = delay
        return requests.HTTPError(response=response)

    def test_retry_hint_and_date(self):
        error = self.busy()
        self.assertIn("at least 1 second before", catalogue_error("MusicBrainz", error))
        with patch("mariana.artist_catalogues.time.time", return_value=0):
            self.assertEqual(retry_delay(self.busy("Thu, 01 Jan 1970 00:00:12 GMT").response), 12)
        self.assertIsNone(retry_delay(self.busy("invalid").response))

    def test_short_outage_recovers_once(self):
        client = MusicBrainzClient(session=Mock())
        success = Mock()
        success.json.return_value = {"artists": []}
        client.session.get.side_effect = [self.busy(), success]
        with patch("mariana.identity.time.monotonic", return_value=100), patch("mariana.identity.time.sleep") as sleep:
            self.assertEqual(client.explore("artist/"), {"artists": []})
            sleep.assert_called_once_with(2)
        self.assertEqual(client.session.get.call_count, 2)

    def test_long_delay_and_rate_limit_return_immediately(self):
        for status in (429, 503):
            client = MusicBrainzClient(session=Mock())
            client.session.get.side_effect = self.busy("12", status)
            with patch("mariana.identity.time.monotonic", return_value=100), patch("mariana.identity.time.sleep") as sleep:
                for _ in range(2):
                    with self.assertRaisesRegex(ValueError, f"HTTP {status} .*12 seconds"):
                        client.explore("artist/")
                sleep.assert_not_called()
            self.assertEqual(client.session.get.call_count, 1)

    def test_repeated_outage_keeps_row_numbers_and_offers_apple(self):
        client = MusicBrainzClient(session=Mock())
        albums = Mock()
        albums.local_albums.return_value = []
        explorer = Explorer(albums, client)
        artist = Mock()
        artist.json.return_value = {"artists": [{"name": "Daft Punk", "id": ART}], "count": 1}
        groups = Mock()
        groups.json.return_value = {"release-groups": [], "count": 0}
        client.session.get.side_effect = [artist, groups, self.busy(), self.busy(), self.busy(), self.busy()]
        with patch("mariana.identity.time.monotonic", return_value=100) as clock, \
                patch("mariana.identity.time.sleep"), patch("mariana.explore.apple_rows") as apple:
            listing = explorer.command(["Daft", "Punk"])
            self.assertIn("Recording search incomplete", listing)
            self.assertIn("explore apple Daft Punk", listing)
            clock.return_value = 110
            with self.assertRaisesRegex(ValueError, "explore apple Daft Punk"):
                explorer.command(["open", "1"])
            self.assertEqual(client.session.get.call_count, 6)
            self.assertEqual(len(explorer.history), 1)
            self.assertEqual(explorer.history[0]["rows"][0]["target"]["key"], ART)
            apple.assert_not_called()
            apple.return_value = [{"wrapperType":"artist","artistId":1,"artistName":"Daft Punk"}]
            self.assertIn("Daft Punk", explorer.command(["apple", "Daft", "Punk"]))
            apple.assert_called_once()


class TestExplore(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.albums = AlbumCatalog(Mock(), musicbrainz=self.client)
        self.albums.local_albums = Mock(return_value=[])
        self.explorer = Explorer(self.albums, self.client)
        self.artist = {"name": "Echo", "id": ART, "country": "IN"}
        self.group = {"title": "Four", "id": GROUP, "primary-type": "Album"}
        self.edition = {"title": "Four", "id": EDITION, "artist-credit": [{"artist": self.artist}],
                        "media": [{"position": 1, "tracks": [{"position": 1, "title": "One", "length": 165000}]}]}

    def test_end_to_end_pages(self):
        self.client.explore.side_effect = [
            {"artists": [self.artist], "count": 1}, {"release-groups": [], "count": 0}, {"recordings": []},
            self.artist, {"release-groups": [self.group], "release-group-count": 45},
            self.group, {"releases": [self.edition], "release-count": 1}, self.edition,
        ]
        self.assertIn("Echo", self.explorer.command(["Echo"]))
        self.assertIn("explore next", self.explorer.command(["open", "1"]))
        self.assertIn("Edition", self.explorer.command(["open", "1"]))
        self.assertIn("2:45", self.explorer.command(["open", "1"]))
        self.assertIn("--tracks 1", self.explorer.command(["open", "2"]))
        self.assertIn("Edition", self.explorer.command(["back"]))

    def test_short_edition_page_never_skips_a_release(self):
        self.client.explore.side_effect = [self.group, {"release-count": 42, "releases": [self.edition]}]
        page = self.explorer.page({"view": "group", "key": GROUP, "offset": 5})
        self.assertTrue(page["more"])
        self.assertEqual(page["nextOffset"], 6)

    def test_storefront_release_kinds_and_tracks(self):
        rows = [
            {
                "wrapperType": "collection",
                "collectionType": "Album",
                "artistId": 1,
                "collectionId": i,
                "collectionName": title,
                "artistName": "Daft Punk",
            }
            for i, title in enumerate(["Discovery", "One More Time - Single", "Digital Love - EP"], 1)
        ]
        with patch("mariana.explore.apple_rows", return_value=rows):
            page = self.explorer.page({"view":"apple-artist","key":"apple:1"})
        self.assertEqual([row["kind"] for row in page["rows"]], ["Album", "Single", "EP"])
        self.assertEqual(page["rows"][2]["target"], {"view":"apple-album","key":"apple:3"})

    def test_offline_search_preserves_library(self):
        album = SimpleNamespace(album_id="album-id", title="Morning", album_artist="Écho", tracks=[], date="2020")
        self.albums.local_albums.return_value = [album]
        self.client.explore.side_effect = ValueError("Offline")
        result = self.explorer.page({"key": "echo"})
        self.assertEqual(len(result["rows"]), 2)
        self.assertEqual(result["notice"], "Offline")
        self.assertIn("Morning", self.explorer.command(["local", "echo"]))
        self.assertEqual(self.client.explore.call_count, 1)

    def test_no_arbitrary_requests(self):
        for request in [{"key": "https://example.org", "view": "artist"}, {"key": "x", "offset": -1},
                        {"view": "artist", "key": ART, "type": "bogus"}, {"key": "x", "url": "x"}]:
            with self.assertRaises(ValueError):
                self.explorer.page(request)
        self.client.explore.assert_not_called()

    def test_session_approval_and_revoke_during_search(self):
        session = NativeSession()
        session.library = list
        session.explore = lambda _: {"rows": []}
        _, pair = session.request("pair", session.invite, {"library": True}, [])
        token = pair["token"]
        self.assertEqual(session.request("explore", token, {}, [])[0], 403)
        session.approve(share_output=True)
        self.assertEqual(session.request("explore", "wrong", {}, [])[0], 403)
        self.assertEqual(session.request("explore", token, {}, [])[0], 200)
        session.explore = lambda _: session.review() or {"rows": ["discard"]}
        self.assertEqual(session.request("explore", token, {}, [])[0], 403)


class TestDuck(unittest.TestCase):
    def test_fade_reversal_and_manual_off(self):
        duck = MicDuck()
        duck.active = True
        a = np.ones((3360, 2), dtype=np.float32)
        duck.apply(a, len(a), 48000)
        self.assertAlmostEqual(a[-1, 0], .625)
        self.assertTrue((np.diff(a[:, 0]) < 0).all())
        duck.command(["off"])
        b = bytearray(np.ones((24000, 2), dtype=np.float32).tobytes())
        duck.apply(b, 24000, 48000)
        restored = np.frombuffer(b, np.float32)[::2]
        self.assertLess(abs(restored[0]-a[-1, 0]), .001)
        self.assertTrue((np.diff(restored) >= 0).all())
        self.assertEqual(restored[-1], 1.)

    def test_no_speech_needed_and_original_programme_unchanged(self):
        duck = MicDuck(probe=lambda: True)
        self.addCleanup(duck.close)
        duck.start()
        for _ in range(50):
            if duck.active:
                break
            time.sleep(.01)
        self.assertTrue(duck.active)
        programme = np.ones((7200, 2), np.float32)
        speakers = programme.copy()
        duck.apply(speakers, len(speakers), 48000)
        self.assertEqual(speakers[-1, 0], .25)
        self.assertEqual(programme[-1, 0], 1.)

    def test_linux_excludes_monitor_and_idle(self):
        with patch("mariana.mic_duck.shutil.which", return_value="pactl"), patch("mariana.mic_duck.subprocess.run") as run:
            run.return_value.stdout = b'[{"name":"stereo.monitor","state":"RUNNING"},{"name":"mic","state":"IDLE"}]'
            self.assertFalse(_linux())
            run.return_value.stdout = b'[{"name":"mic","state":"RUNNING"}]'
            self.assertTrue(_linux())


@unittest.skipUnless(TOOLS, "Requires FFmpeg and FFprobe")
class TestCapture(unittest.TestCase):
    def test_snapshot_errors_are_private_and_leave_no_file(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            path = folder / "private.mp4"
            path.write_bytes(b"placeholder")
            snap = PlaybackSnapshot(PlaybackState.PAUSED, position=1.5, duration=2.,
                                    media=MediaRef(MediaSource.LOCAL, str(path), title="Demo"))
            source = source_for(snap)
            with patch("mariana.clips._probe", return_value=(True, True, 2.)), \
                    patch("mariana.clips.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 1, b"", b"Unknown encoder 'png' https://secret/")
                with self.assertRaisesRegex(ValueError, "missing the requested encoder") as caught:
                    save_frame(source, 1.5, folder)
                self.assertNotIn("secret", str(caught.exception))
                self.assertIn("exit 1", str(caught.exception))
                run.return_value = subprocess.CompletedProcess([], 0, b"\x89PNG\r\n\x1a\n", b"")
                with self.assertRaisesRegex(ValueError, "incomplete PNG"):
                    save_frame(source, 1.5, folder)
                self.assertEqual(list(folder.iterdir()), [path])

    def test_save_last_and_video_frame(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            source = folder / "Input clip.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=25",
                            "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac",
                            str(source)], check=True, timeout=15)
            snap = PlaybackSnapshot(PlaybackState.PAUSED, position=1.5, duration=2.,
                                    media=MediaRef(MediaSource.LOCAL, str(source), title="Demo"))
            clips = ClipSession()
            clips.command(["start", "0.5"], snap, folder)
            clips.command(["last", "1", "wav"], snap, folder)
            clips.command(["snap"], snap, folder)
            clips.command(["save"], snap, folder)
            self.assertEqual(clips.start, .5)
            self.assertEqual(len(list(folder.glob("*.mp4"))), 2)
            # Independently decode by frame number. At 25 fps, 1.5 seconds
            # falls between pictures 37 and 38. The paused picture is 37.
            def pixels(path, index):
                return subprocess.check_output(
                    ["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-vf", f"select=eq(n\\,{index})",
                     "-frames:v", "1", "-threads:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
                    timeout=15)

            current = next(folder.glob("*.png"))
            for at, index in ((1.5, 37), (0, 0), (1.52, 38), (2, 49)):
                with self.subTest(at=at):
                    picture = current if at == 1.5 else save_frame(source_for(snap), at, folder)
                    self.assertTrue(picture.read_bytes().startswith(b"\x89PNG"))
                    expected = pixels(source, index)
                    self.assertEqual(len(expected), 160 * 90 * 3)
                    self.assertTrue(pixels(picture, 0) == expected, f"Expected video frame {index}")
            self.assertGreater(next(folder.glob("*.wav")).stat().st_size, 4096)
            self.assertTrue(source.is_file())


if __name__ == "__main__":
    unittest.main()
