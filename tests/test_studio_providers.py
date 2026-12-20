"""Exercise local completions and the keyboard window lifecycle without opening a display."""

import io
import os
import queue
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from mariana import tone_keys
from mariana.command_values import make_value_provider


class LocalSuggestions(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.runtime = SimpleNamespace(_sound_files=["x", "y"], RUNTIME_PATHS=SimpleNamespace(state=self.root.joinpath))
        self.provide = make_value_provider(self.runtime)

    def test_files_and_partial_references(self):
        (self.root / "list.m3u8").touch()
        (self.root / "audio.flac").touch()
        (self.root / "other").mkdir()
        base = self.root.as_posix() + "/"
        self.assertEqual(self.provide("file", "~", []), ("~" + os.sep,))
        self.assertEqual(self.provide("--to", base, ["dl-ya"]), (base + "other/",))
        self.assertEqual(self.provide("file-or-url", base, ["playlist", "import"]), (base + "list.m3u8", base + "other/"))
        self.assertIn(base + "audio.flac", self.provide("file-or-url", base, ["download"]))
        self.assertEqual(self.provide("current-or-library-index", "", []), ("current", "1", "2"))
        self.assertEqual(self.provide("queue-position", "", []), ())
        self.assertEqual(self.provide("queue-group", "", ["queue"]), ())
        self.assertEqual(self.provide("playlist", "", []), ())
        self.assertEqual(self.provide("find-preview", "", []), ())
        self.assertEqual(self.provide("library-index", "2" * 1025, []), ())
        self.runtime._preview_find = lambda tokens: [*tokens, "broken\n", "A", "A"]
        self.assertEqual(self.provide("find-preview", "a", ["album"]), ("album", "A"))

    def test_queue_and_playlist_tree_filtering(self):
        nodes = [{"path": "1", "type": "group", "children": [{"path": "1.1", "type": "track"}]}]
        self.runtime.QUEUE = SimpleNamespace(tree=lambda: nodes, playback_position=lambda _: (0, 2),
                                            playlists=SimpleNamespace(nodes=lambda _: nodes, revisions=lambda _: [3, 2]))
        self.assertEqual(self.provide("queue-position", "", ["queue", "insert"]), ("1", "2", "3"))
        self.assertEqual(self.provide("queue-position", "", ["queue", "move"]), ("1", "2"))
        self.assertEqual(self.provide("queue-node", "", ["queue"]), ("1", "1.1"))
        self.assertEqual(self.provide("--parent", "", ["queue"]), ("root", "1"))
        restore = ["playlist", "restore", "set"]
        self.assertEqual(self.provide("revision", "", restore), ("3", "2"))
        self.assertEqual(self.provide("--parent", "", restore), ("root", "1"))
        self.assertEqual(self.provide("item-position", "", restore), ("1", "1.1"))
        self.assertEqual(self.provide("revision", "", ["playlist", "list", "set"]), ())

    def test_names_are_profile_local_and_honor_literal_wildcards(self):
        self.assertEqual(self.provide("item-id", "", ["artist", "read"]), ())
        self.assertEqual(self.provide("radio-station", "", ["radio"]), ())
        with closing(sqlite3.connect(":memory:")) as database:
            database.row_factory = sqlite3.Row
            database.executescript("""
                CREATE TABLE tags (name TEXT, name_key TEXT);
                INSERT INTO tags VALUES ('My_%', 'my_%'), ('MyA', 'mya');
                CREATE TABLE tag_groups (name TEXT, name_key TEXT);
                INSERT INTO tag_groups VALUES ('Style', 'style');
                CREATE TABLE radio_stations (slug TEXT, enabled INT);
                INSERT INTO radio_stations VALUES ('live', 1), ('hidden', 0);
                CREATE TABLE artist_inbox (item_id TEXT, is_read INT);
                INSERT INTO artist_inbox VALUES ('latest', 0), ('old', 1);
                CREATE TABLE app_state (key TEXT);
                INSERT INTO app_state VALUES ('artist.follow.id_1'), ('artist.follow.id2'), ('other');
            """)
            self.runtime.DATABASE = SimpleNamespace(fetchall=lambda sql, args: database.execute(sql, args).fetchall())
            self.assertEqual(self.provide("tag-name", "my_", ["tag"]), ("My_%",))
            self.assertEqual(self.provide("--group", "", ["tag"]), ("Style",))
            self.assertTrue(self.provide("--source", "", ["tag"]))
            self.runtime._LAST_TAG_CONTEXT = SimpleNamespace(entries=["a", "b"])
            self.assertEqual(self.provide("tag-result", "", ["tag"]), ("1", "2"))
            self.assertEqual(self.provide("radio-station", "", ["radio"]), ("live",))
            self.assertEqual(self.provide("item-id", "", ["artist", "read"]), ("latest",))
            self.assertEqual(self.provide("artist-id", "id_", ["artist", "unfollow"]), ("id_1",))
            self.assertEqual(self.provide("artist-id", "", ["artist", "follow"]), ())
            self.assertEqual(self.provide("playlist", "", ["playlist"]), ())

    def test_presets_sessions_and_catalogue_lookups(self):
        self.runtime.EQUALIZER = SimpleNamespace(presets=["custom"])
        self.assertEqual(self.provide("eq-preset", "", ["eq", "preset", "delete"]), ("custom",))
        self.assertGreater(len(self.provide("eq-preset", "", ["eq", "preset", "apply"])), 1)
        self.assertEqual(self.provide("eq-preset", "", ["eq", "preset", "save"]), ())
        self.assertIn("aurora", self.provide("theme", "aur", ["theme"]))
        self.assertTrue(self.provide("color-key", "chrome.", ["theme", "color"]))
        self.assertEqual(self.provide("procedure-name", "tw", ["tone"]), ("twinkle",))
        self.assertFalse((self.root / "tone-procedures.sqlite3").exists())
        sessions = self.root / "sessions"
        sessions.mkdir()
        for name in ("set_a", "ignored name"):
            (sessions / (name + ".jsonl")).touch()
        self.assertEqual(self.provide("recipe-name", "", ["session", "play"]), ("set_a",))
        self.assertEqual(self.provide("recipe-name", "", ["session", "record"]), ())
        self.runtime.STRUDEL_PROJECTS = SimpleNamespace(get=lambda _: SimpleNamespace(revision=4))
        self.assertEqual(self.provide("revision", "", ["strudel", "open", "set"]), ("4",))
        self.assertEqual(self.provide("other", "", ["lv"]), ())
        self.assertEqual(self.provide("other", "", ["podbean"]), ())
        self.runtime.KARAOKE = SimpleNamespace(sheet=SimpleNamespace(singers=("Alex", "Sky")))
        self.assertEqual(self.provide("singer", "", ["karaoke"]), ("all", "Alex", "Sky"))
        self.runtime.LIBRIVOX = SimpleNamespace(results=[SimpleNamespace(catalog_id="42", section_count=3)])
        self.assertEqual(self.provide("chapter", "", ["lv", "play", "id:42"]), ("1", "2", "3"))
        self.runtime._podbean_shelf = SimpleNamespace(slug="show", search_results={"other": 1})
        self.runtime.DATABASE = SimpleNamespace(get_state=lambda *_: {"followed": 1})
        self.assertEqual(self.provide("show", "", ["podbean", "unfollow"]), ("followed",))
        self.assertEqual(self.provide("show", "", ["podbean", "play"]), ("followed", "show", "other"))


class KeyboardLifecycle(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(tone_keys, "_process", None))
        self.addCleanup(tone_keys.close_keys)

    def test_process_startup_shutdown_and_stale_child(self):
        with patch("subprocess.Popen") as spawn:
            with self.assertRaisesRegex(ValueError, "melodic voice"):
                tone_keys.open_keys("invalid")
            spawn.assert_not_called()
            child = spawn.return_value
            child.stdout = io.BytesIO(b"ready\n")
            child.wait.side_effect = [subprocess.TimeoutExpired("keys", 2), 0]
            self.assertIn("Keyboard open", tone_keys.open_keys("felt-keys", 3))
            self.assertEqual(spawn.call_args.args[0][-3:], ["--device", "3", "felt-keys"])
            tone_keys.close_keys()
            child.stdin.close.assert_called_once()
            child.kill.assert_called_once()
            self.assertTrue(child.stdout.closed)
            child.stdout = child.stdin = None
            child.wait.side_effect = None
            with self.assertRaisesRegex(ValueError, "read"):
                tone_keys.open_keys("glass")
            child.stdout = io.BytesIO(b"audio unavailable")
            with self.assertRaisesRegex(ValueError, "audio unavailable"):
                tone_keys.open_keys("glass")
            child.stdout = io.BytesIO(b"")
            with patch("queue.SimpleQueue") as ready, patch("threading.Thread"):
                ready.return_value.get.side_effect = queue.Empty
                with self.assertRaisesRegex(ValueError, "timed out"):
                    tone_keys.open_keys("glass")
            self.assertIsNone(tone_keys._process)

    def test_polyphonic_release_is_idempotent(self):
        mixer = tone_keys.KeyboardMixer("felt-keys", 8000)
        for event in ((1, False), (0, True), (4, True), (7, True)):
            mixer.pressed.put(event)
        frames = np.zeros((320, 1))
        mixer.fill(frames)
        self.assertGreater(np.abs(frames).max(), .01)
        for i in (0, 4, 7, 7):
            mixer.pressed.put((i, False))
        mixer.fill(np.zeros((24000, 1)))
        self.assertFalse(mixer.active)

    def test_focus_repeat_pointer_and_parent_exit(self):
        root = Mock()
        buttons, bindings, callbacks, parent = [], {}, [], []
        stream = Mock()
        tk = Mock()
        tk.Tk.return_value = root

        def button(*_args, **_kwargs):
            key = Mock()
            key.events = {}
            key.bind.side_effect = key.events.__setitem__
            buttons.append(key)
            return key

        tk.Button.side_effect = button
        root.bind.side_effect = bindings.__setitem__
        root.after.side_effect = lambda _ms, callback: callbacks.append(callback)
        root.after_idle.side_effect = lambda callback: callback

        def loop():
            self.assertEqual(len(buttons), 13)
            down, up = bindings["<KeyPress>"], bindings["<KeyRelease>"]
            down(SimpleNamespace(keysym="Shift_L"))
            a = SimpleNamespace(keysym="A")
            down(a)
            buttons[0].events["<ButtonPress-1>"](None)
            up(a)
            down(a)
            root.after_cancel.assert_called_once()
            buttons[0].events["<ButtonRelease-1>"](None)
            buttons[0].configure.assert_called_once_with(relief="sunken")
            bindings["<FocusOut>"](None)
            buttons[0].configure.assert_called_with(relief="raised")
            bindings["<FocusOut>"](None)
            callbacks.pop()()
            root.destroy.assert_not_called()
            parent.pop()()
            callbacks.pop()()
            root.destroy.assert_called_once()

        root.mainloop.side_effect = loop
        audio = Mock()
        audio.query_devices.return_value = {"default_samplerate": 44100}
        audio.OutputStream.return_value = stream
        with patch.dict(sys.modules, {"tkinter": tk, "sounddevice": audio}), \
                patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO())), \
                patch("threading.Thread", side_effect=lambda **kw: SimpleNamespace(start=lambda: parent.append(kw["target"]))), \
                redirect_stdout(io.StringIO()) as capture:
            self.assertEqual(tone_keys.main(["--device", "2", "glass"]), 0)
        self.assertEqual(capture.getvalue().strip(), "ready")
        audio.query_devices.assert_called_once_with(2, "output")
        stream.stop.assert_called_once()
        stream.close.assert_called_once()
