"""The native command suite, saved racks and Electron use a single Pulse insert."""
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from mariana.command_assist import command_suggestions
from mariana.desktop_control import DesktopControl
from mariana.effect_studio import EffectStudio
from mariana.pulse import Pulse, validate_points
from mariana.pulse_rack import LANES, presets, slug
from mariana.terminal_history import _ordinary


class CommandTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "presets"
        self.audio = SimpleNamespace(pulse=Pulse(), monitor_effect=None)
        self.events = []
        self.studio = EffectStudio(lambda: self.audio, None, self.path,
                                   notify=lambda view: self.events.append(view) or True)
        self.request = self.studio.pulse_request

    def fx(self, text):
        return self.studio.command(text.split())

    def editor(self):
        return self.request({"op": "editor"})

    def edit(self, state, **changes):
        patch = {"revision": state["revision"], "knobs": state["editor"]["knobs"],
                     "bank": state["editor"]["bank"], "enabled": True, "hold": False, "scratch": 0}
        patch.update(changes)
        return self.request({"edit": patch})

    def test_discovery_and_recall(self):
        def options(line, surface="native"):
            return [s.label for s in command_suggestions(line, len(line), surface=surface)]
        self.assertIn("pulse", options("fx ")[:8])
        self.assertIn("open", options("fx pulse ")[:8])
        self.assertIn("pulse", options("fx pul"))
        self.assertNotIn("pulse", options("fx pul", "portable"))
        self.assertIn("open", options("fx pulse op"))
        self.assertIn("36", options("fx pulse time 3"))
        self.assertIn("bar", options("fx pulse sync b"))
        self.assertIn("on", options("fx pulse set hq o"))
        for word in ("help", "plugins", "controls", "presets"):
            self.assertIn("fx pulse", self.fx(word))
        self.assertTrue(_ordinary("fx pulse time 3"))
        self.assertTrue(_ordinary("fx pulse mix volume 44"))
        self.assertFalse(_ordinary("fx pulse assign time 1 arbitrary-text"))
        self.assertFalse(self.path.exists())

    def test_ui_and_cli_share_profile_without_enabling_on_restart(self):
        snapshot = self.editor()
        self.assertTrue(snapshot["fresh"])
        snapshot["editor"]["bank"]["volume"][2]["name"] = "User volume"
        snapshot["editor"]["knobs"].update(volumeSlot=2, bpm=132)
        self.assertTrue(self.edit(snapshot)["enabled"])
        self.assertIn("volume 3 User volume", self.fx("status"))
        self.assertIn("132 BPM", self.fx("pulse"))
        self.request({"op": "persist"})
        self.audio = SimpleNamespace(pulse=Pulse(), monitor_effect=None)
        cold = EffectStudio(lambda: self.audio, None, self.path)
        state = cold.pulse_request({"op": "editor"})
        self.assertFalse(state["enabled"])
        self.assertFalse(state["fresh"])
        self.assertEqual(state["editor"]["knobs"]["bpm"], 132)
        self.assertIn("User volume", cold.command(["pulse", "pads"]))

    def test_rack_round_trip_and_validation_before_mutation(self):
        self.fx("preset cassette")
        self.fx("pulse assign time 36 lurch-16")
        self.fx("pulse mix volume 50")
        self.fx("pulse on")
        self.fx("save session")
        expected = self.editor()["editor"]
        self.fx("pulse assign time 36 straight")
        self.fx("off")
        self.assertFalse(self.editor()["enabled"])
        self.fx("load session")
        self.assertEqual(self.editor()["editor"], expected)
        self.assertIsNotNone(self.audio.monitor_effect)
        path = self.path / "session.json"
        rack = json.loads(path.read_text(encoding="utf-8"))
        rack["pulse"]["bank"]["time"][3]["points"][0][1] = -1
        path.write_text(json.dumps(rack), encoding="utf-8")
        self.fx("off")
        self.fx("pulse on")
        before = self.editor()
        with self.assertRaises(ValueError):
            self.fx("load session")
        self.assertEqual(before, self.editor())
        self.assertIsNone(self.audio.monitor_effect)
        path.write_text(json.dumps({"version": 1, "layers": rack["layers"]}), encoding="utf-8")
        self.fx("load session")
        self.assertIsNotNone(self.audio.monitor_effect)
        self.assertFalse(self.editor()["enabled"])

    def test_bypass_cancels_late_edits_and_rebinding_preserves_target(self):
        self.fx("preset cassette")
        self.fx("pulse on")
        state = self.editor()
        self.audio.pulse = Pulse()
        self.studio.restore_processor()
        self.assertTrue(self.audio.pulse.status()["enabled"])
        self.fx("pulse off")
        self.assertIsNotNone(self.audio.monitor_effect)
        self.assertFalse(self.edit(state)["enabled"])
        self.fx("pulse toggle")
        state = self.editor()
        self.fx("off")
        self.assertIsNone(self.audio.monitor_effect)
        self.assertFalse(self.edit(state)["enabled"])
        self.assertIsNone(self.audio.pulse.target)

    def test_editor_open_close_keeps_current_sound(self):
        self.fx("pulse open")
        self.fx("pulse on")
        self.fx("pulse close")
        self.assertEqual(self.events, ["open", "changed", "close"])
        self.assertIsNotNone(self.audio.pulse.target)
        other = EffectStudio(lambda: self.audio, None, self.path)
        self.assertIn("requires Electron", other.command(["pulse", "open"]))

    def test_controls_drive_audio_and_report_peaks(self):
        for command in ("bpm 144", "sync now", "time 1", "volume 3", "beats 2", "mix time 75",
                        "set attack 0", "set release 0", "set tension -22", "set hq on", "on"):
            self.fx("pulse " + command)
        plan = self.audio.pulse.target.values
        self.assertEqual((plan["timeMix"], plan["tension"], plan["hq"]), (.75, -.22, True))
        block = np.ones((1024, 2), dtype=np.float32) * .25
        changed = [self.audio.pulse.render(block, 1) for _ in range(24)]
        self.assertLess(np.min(np.vstack(changed)), .1)
        self.assertIn("peaks", self.fx("meters"))
        self.fx("pulse align")
        self.assertNotEqual(self.editor()["editor"]["knobs"]["phase"], 0)
        self.fx("pulse bypass")
        self.assertTrue(np.array_equal(block, self.audio.pulse.render(block, 1)))

    def test_library_has_unique_assignable_names_and_valid_curves(self):
        for lane in LANES:
            slots = list(presets(lane))
            self.assertEqual(len(slots), 132)
            self.assertEqual(len({slug(s["name"]) for s in slots}), 132)
            for item in slots:
                validate_points(item["points"], 8 if lane == "time" else 1)
            key = slug(slots[-1]["name"])
            self.assertIn(key, self.fx(f"pulse presets {lane} {key}"))
            self.fx(f"pulse assign {lane} 7 {key}")
            self.assertEqual(self.editor()["editor"]["bank"][lane][6], slots[-1])

    def test_reject_invalid_edits_and_old_raw_plan_channel(self):
        self.fx("pulse on")
        before = self.editor()
        for command in ("volume 0", "time 37", "mix volume 101", "bpm nan", "set phase -5",
                        "set tension 101", "set dc yes", "beats 5", "sync later", "assign volume 1 missing"):
            with self.subTest(command), self.assertRaises(ValueError):
                self.fx("pulse " + command)
        with self.assertRaises(ValueError):
            self.request({"set": self.audio.pulse.target.values})
        bad = self.editor()
        bad["editor"]["bank"]["volume"][22]["name"] = "\x1b[2J"
        with self.assertRaises(ValueError):
            self.edit(bad)
        self.assertEqual(before, self.editor())

    def test_full_bank_round_trip_through_desktop_request_socket(self):
        state = self.editor()
        points = [[i / 128, .5, "line"] for i in range(129)]
        for slot in state["editor"]["bank"]["time"]:
            slot["points"] = points
        payload = {"edit": {"revision": state["revision"], "enabled": False, "scratch": 0, "hold": False,
                                "knobs": state["editor"]["knobs"], "bank": state["editor"]["bank"]}}
        line = json.dumps({"action": "playback.pulse", "payload": payload}, separators=(",", ":")).encode()
        self.assertGreater(len(line), 64000)
        sender, reader = socket.socketpair()
        with sender, reader:
            sender.settimeout(3)
            reader.settimeout(3)
            worker = threading.Thread(target=sender.sendall, args=(line + b"\n",))
            worker.start()
            received = DesktopControl()._read_request_line(reader)
            worker.join(4)
        self.assertEqual(received, line)
        self.request(json.loads(received)["payload"])
        self.assertEqual(self.editor()["editor"]["bank"]["time"][13]["points"], points)
