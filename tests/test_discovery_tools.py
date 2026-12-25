"""Offline regression checks for discovery, local commands and the listening bus."""
from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.request import urlopen

import numpy as np
from prompt_toolkit.document import Document

from mariana import api
from mariana.cli import Worker, _respond, argv_line
from mariana.command_parser import split_command
from mariana.commands import parse_search, search_rows
from mariana.database import MarianaDatabase
from mariana.discovery_schedule import DiscoverySchedule, period
from mariana.effects import PRESETS, EffectChain, EffectLayer
from mariana.live_rooms import LiveRooms, _handler, _Room, _Server
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.paths import RuntimePaths
from mariana.queueing import PersistentQueue
from mariana.room_mix import RoomRack, room_info
from mariana.search_rank import LibrarySearch
from mariana.terminal_history import SessionHistory
from mariana.terminal_prompt import CommandCompleter
from recommendation_engine.engine import RecommendationEngine


class Discovery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.paths = RuntimePaths(self.root, self.root)
        self.db = db = MarianaDatabase(self.paths.database)
        self.addCleanup(db.close)
        self.names = ["Simar radio.wav", "Simar live.wav", "Simar.wav"]
        self.now = datetime(2026, 12, 23, 15, 30).timestamp()
        with db.transaction() as con:
            con.execute("INSERT INTO library_roots(root_id,path,path_key,kind) VALUES ('r','music','root','folder')")
            for i, name in enumerate(self.names, 1):
                con.execute("INSERT INTO library_files(library_id,root_id,canonical_path,path_key,size,mtime_ns,"
                            "extension,metadata_json,updated_at) VALUES (?,'r',?,?,?,0,'.wav',?,0)",
                            (str(i), name, str(i), 4-i, json.dumps({"title": name[:-4], "artist": "Simar"})))
            con.execute("INSERT INTO media_preferences VALUES('2','favorite',5,0)")
            con.execute("INSERT INTO interaction_events(stable_id,event_type,reward,context_json,created_at) "
                        "VALUES('2','start',0,'{}',?),('1','start',0,'{}',?)", (self.now, self.now-90000))

    def test_order_before_limit_and_indexed_play(self):
        index = LibrarySearch(self.names, self.db)

        def matches(line):
            return [n for n, _ in index.find(parse_search(line.split()))]

        self.assertEqual(matches("f simar"), [1, 2, 3])
        self.assertEqual(matches("f simar --sort relevance"), [3, 1, 2])
        self.assertEqual(matches("f simar 2 --sort title --asc"), [3, 2])
        self.assertEqual(matches(".f2 simar --desc"), [3, 2])
        self.assertEqual(matches("f simar --sort rating --order desc 1"), [2])
        self.assertEqual(matches("f simar --sort size"), [3, 2, 1])
        self.assertEqual(matches("lf simar --sort favorite --desc"), [2, 1, 3])
        self.assertEqual(matches("rf --fuzzy simra --sort plays --desc"), [1, 2, 3])
        self.assertEqual(search_rows([(604, "Simar"), (602, "Simar")], parse_search(["f", "Simar", "1"])),
                         [(602, "Simar")])
        for invalid in ("--sort", "--sort nonsense", "--asc --desc", "--order reverse", "--in queue --sort rating"):
            with self.assertRaises(ValueError):
                parse_search(("f abc " + invalid).split())

    def test_preview_reuses_matches_and_refreshes_signals(self):
        index = LibrarySearch(tuple(reversed(self.names)), self.db)

        def search(line):
            return [row[0] for row in index.find(parse_search(line.split()))]

        self.assertEqual(search("f si 2"), [1, 2])
        self.assertEqual(search("f si --desc 2"), [3, 2])
        self.assertEqual(search("f si 0"), [])
        with patch.object(self.db, "fetchall", wraps=self.db.fetchall) as fetch:
            self.assertEqual(search("f simar 2"), [1, 2])
            self.assertEqual(search("f simar --desc"), [3, 2, 1])
            self.assertEqual(search("f simar --sort size"), [1, 2, 3])
            fetch.assert_not_called()
        self.assertEqual(index.scored.cache_info().misses, 1)
        self.assertEqual(search("f simar --sort rating --desc 1"), [2])
        with self.db.transaction() as con:
            con.execute("UPDATE media_preferences SET rating=1 WHERE stable_id='2'")
            con.execute("INSERT INTO media_preferences VALUES('1','favorite',5,0)")
            con.execute("INSERT INTO interaction_events(stable_id,event_type,reward,context_json,created_at) "
                        "VALUES('1','start',0,'{}',?)", (self.now,))
        self.assertEqual(search("f simar --sort rating --desc 1"), [3])
        self.assertEqual(search("f simar --sort plays --desc 1"), [3])
        self.assertEqual(search("f simar --sort relevance"), [1, 3, 2])
        self.assertEqual(search("f simra"), [1, 2, 3])
        self.assertEqual(search("f artist:simar --sort title --desc"), [3, 2, 1])

    def test_cli_search_and_api(self):
        line = "f simar --sort rating --desc 1"
        with patch("mariana.paths.runtime_paths", return_value=self.paths):
            self.assertEqual(api.search(line), [{"index": 2, "title": "Simar live"}])
            self.assertEqual(Worker().execute(line)["data"], api.search(line))
        with patch.dict(os.environ, {"MARIANA_DATA_DIR": str(self.root), "MARIANA_PROFILE": ""}):
            os.environ.pop("MARIANA_WORKSPACE", None)
            self.assertEqual(api.execute(line)["data"], [{"index": 2, "title": "Simar live"}])
        with api.Client() as client:
            self.assertTrue(client.execute("commands find")["ok"])
            self.assertFalse(client.execute("web session --public")["ok"])
            self.assertTrue(client.execute("complete schedule r")["ok"])
        self.assertTrue(any(m["label"] == "rating" for m in api.complete("f simar --sort ")))
        words = ["find", "A'b", "two words", "--desc"]
        self.assertEqual(split_command(argv_line(words)), words)
        for line in ("quit --yes", "fx mic on", "web session", "live start test", "queue clear --yes"):
            self.assertFalse(_respond(Worker(True), line)["ok"])

    def test_history_is_bounded_and_consent_scoped(self):
        db = self.root / "recall.sqlite3"
        history = SessionHistory(db)
        history.append_string("f Simar Drive")
        self.assertFalse(history.suggestions("f ima", 5))
        history.append_string("find Simar studio")
        choices = CommandCompleter(history=history).choices(Document("f simra"))
        self.assertIn("f Simar", [c.apply("f simra")[0] for c in choices])
        self.assertFalse(SessionHistory(db).suggestions("f ima", 5))
        history.manage("searches")
        for _ in range(2):
            history.append_string("f Daft Punk")
            history.append_string("f token private")
        second = SessionHistory(db)
        self.assertTrue(second.suggestions("f aft", 5))
        self.assertFalse(second.suggestions("f priv", 6))
        self.assertFalse(second.suggestions("f aft", 3))
        self.assertTrue(history.clear())
        self.assertFalse(second.suggestions("f aft", 5))

    def test_repeated_queries_with_flags_and_quotes(self):
        history = SessionHistory(self.root / "recall.db")

        def offered(line):
            return [item.apply(line)[0] for item in history.suggestions(line, len(line))]

        history.append_string('find "Simar Drive" --sort rating --desc 5')
        self.assertFalse(offered("f ima"))
        history.append_string("f Simar --sort rating --order asc 15")
        history.append_string("lf --fuzzy Simar --sort artist")
        self.assertEqual(offered("f ima"), ["f Simar"])
        self.assertEqual(offered("f simra"), ["f Simar"])
        self.assertEqual(offered("find --sort rating --desc ima"), ["find --sort rating --desc Simar"])
        self.assertEqual(offered("f radio simra"), ["f radio Simar"])
        for query in ("f rat", "f sor", "f des", "f 15", "f --sort art", "f --in queue ima",
                      "f --regex ima", "f --private ima", "f --exact --fuzzy ima"):
            self.assertFalse(offered(query), query)
        for _ in range(2):
            for line in ('f "token Hollow"', "f --in playlist Hollow other", "f --regex Hollow",
                         "f --other Hollow", 'f "Hollow', "f --sort Hollow track", "f foo@Hollow",
                         'f "Hollow --sort rating"', "artist search --sort Hollow"):
                history.append_string(line)
            history.append_string('/ys "Night Drive" 15')
        self.assertFalse(offered("f hol"))
        self.assertIn("f Night Drive", offered("f nig"))
        self.assertNotIn("f Night Drive 15", offered("f nig"))
        self.assertNotIn("f Night Night Drive", offered("f Night dri"))
        self.assertFalse(SessionHistory(history.path).suggestions("f ima", 5))

    def test_local_completion_requires_explicit_saved_search_access(self):
        with patch("mariana.paths._runtime_paths", self.paths):
            history = SessionHistory()
            history.manage("searches")
            history.append_string("f Simar --desc")
            history.append_string("find --exact Simar")
            history.append_string('f "secret Hidden"')
            self.assertNotIn('f "secret Hidden"', SessionHistory().get_strings())
            self.assertFalse(api.complete("f ima"))
            self.assertEqual([row["line"] for row in api.complete("f ima", history=True)], ["f Simar"])
            self.assertEqual(Worker().execute("complete --history f simra")["output"], "f Simar")
            with patch("mariana.focus_mode.FocusStateStore.load", return_value=SimpleNamespace(active=True)):
                self.assertFalse(_respond(Worker(), "complete --history f ima")["ok"])
            with patch.dict(os.environ, {"MARIANA_DATA_DIR": str(self.root), "MARIANA_PROFILE": ""}):
                os.environ.pop("MARIANA_WORKSPACE", None)
                self.assertEqual(api.execute("complete --history f ima")["output"], "f Simar")
            self.assertTrue(history.clear())
            self.assertFalse(api.complete("f ima", history=True))

    def test_periods_and_consent(self):
        before = datetime(2026, 12, 21, 5, 59).timestamp()
        for job in ("daily", "weekly"):
            self.assertNotEqual(period(job, before), period(job, before+60))
        home = Mock()
        home.snapshot.return_value = {"online_enabled": False}
        scheduler = DiscoverySchedule(self.db, RecommendationEngine(self.db), home, lambda: True, clock=lambda: self.now)
        self.addCleanup(scheduler.close)
        self.assertFalse(scheduler.enabled())
        scheduler.command(["on"], start_worker=False)
        self.assertIn("online discovery off", scheduler.run())
        home.refresh_async.assert_not_called()
        self.assertEqual(scheduler.picks("trending", self.names), [(2, "Simar live")])
        self.assertTrue(scheduler.picks("weekly", self.names))
        self.assertTrue(scheduler.picks("daily", self.names))
        self.assertFalse(self.db.fetchall("SELECT 1 FROM interaction_events WHERE event_type='impression'"))
        self.assertFalse(self.db.fetchall("SELECT 1 FROM queue_items"))
        self.assertIn("No jobs due", scheduler.run())
        home.snapshot.return_value = {"online_enabled": True}
        self.now += 3600
        self.assertIn("refresh requested", scheduler.run())
        home.refresh_async.assert_called_once()
        self.assertIn("No jobs due", scheduler.run())
        scheduler.command(["off"])
        self.assertFalse(scheduler.enabled())
        with self.assertRaises(ValueError):
            scheduler.command(["run", "delete"])

    def test_occurrence_neighbours_and_redaction(self):
        queue = PersistentQueue(self.db)
        songs = [MediaRef(MediaSource.LOCAL, f"private-{i}.wav", title=label, artist="Example")
                 for i, label in enumerate(("Before", "Now", "After"))]
        for track in songs:
            queue.add(track)
        queue.add(songs[1], allow_duplicate=True)
        queue.jump(1)
        snapshot = PlaybackSnapshot(PlaybackState.PAUSED, media=songs[1], position=12.2, duration=61)
        info = room_info(snapshot, self.db)
        self.assertEqual(info["previous"], "Before · Example")
        self.assertEqual(info["next"], "After · Example")
        self.assertEqual(info["position"], 12.2)
        self.assertNotIn("private", json.dumps(info))
        queue.jump(3)
        self.assertNotIn("next", room_info(snapshot, self.db))
        self.assertEqual(queue.playback_position(songs[1].stable_id), (4, 4))
        hidden = MediaRef(MediaSource.URL, "https://private.test", title="C:\\Users\\user", album="token=secret")
        row = room_info(PlaybackSnapshot(PlaybackState.PLAYING, media=hidden), self.db)
        self.assertFalse(any(x in json.dumps(row) for x in ("Users", "private", "secret", "previous", "next")))


class Listener(unittest.TestCase):
    def test_readonly_and_hide(self):
        live = LiveRooms()
        live.room = room = _Room("Test", None)
        room.metadata = {"title": "Music"}
        with _Server(("127.0.0.1", 0), _handler(room)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def state():
                    with urlopen(f"http://127.0.0.1:{server.server_port}{room.prefix}state", timeout=3) as response:
                        return json.load(response)

                self.assertNotIn("media", state())
                live.command(["info", "on"])
                room.metadata = {"title": "Music"}
                self.assertEqual(state()["media"]["title"], "Music")
                live.command(["info", "off"])
                self.assertNotIn("media", state())
            finally:
                server.shutdown()
                thread.join(3)

    def test_layering_hits_encoder_and_toggle(self):
        layers = tuple(EffectLayer(name, PRESETS[name]) for name in ("level-trim", "swap-speakers"))
        dry = np.tile(np.array([[.6, -.1]], np.float32), (1024, 1))
        expected = EffectChain(layers, 48000).render(dry.copy(), 3)
        rack = RoomRack(lambda: (layers, 3, None))
        payload = dry.tobytes()
        self.assertNotEqual(expected.tobytes(), payload)
        self.assertEqual(rack.process(payload, True), expected.tobytes())
        self.assertEqual(rack.process(payload, False), payload)
        room = _Room("Test", Mock(), source=lambda: (layers, 3, None))
        pipe = io.BytesIO()
        room.encoder = SimpleNamespace(stdin=pipe)

        def read(_timeout):
            if pipe.tell():
                room.done.set()
            return payload

        room.ring.read.side_effect = read
        room.feed()
        self.assertEqual(pipe.getvalue(), expected.tobytes())
        self.assertEqual(payload, dry.tobytes())
