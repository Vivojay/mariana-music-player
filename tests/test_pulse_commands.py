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
from mariana.studio_view import studio_view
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

    def test_copy_and_swap_user_pads_are_atomic_preserve_selection_and_undo(self):
        self.fx("pulse steps time 1 0 1 3 0")
        self.fx("pulse steps volume 1 0 50 75 100")
        self.fx("pulse pair 4 7")
        original = self.editor()["editor"]
        for operation in ("copy", "swap"):
            for scope in ("time", "volume", "both"):
                self.fx(f"pulse {operation} {scope} 1 36")
                changed = self.editor()["editor"]
                self.assertEqual(changed["knobs"], original["knobs"])
                self.assertEqual(changed["enabled"], original["enabled"])
                for lane in LANES:
                    before, after = original["bank"][lane], changed["bank"][lane]
                    if scope in (lane, "both"):
                        self.assertEqual(after[35], before[0])
                        self.assertEqual(after[0], before[35 if operation == "swap" else 0])
                        self.assertEqual(after[1:35], before[1:35])
                    else:
                        self.assertEqual(after, before)
                self.fx("pulse copy both 2 2")
                for bad in ("copy both 0 1", "swap volume 1 37", "copy other 1 3", "swap time 1"):
                    with self.assertRaises(ValueError):
                        self.fx("pulse " + bad)
                self.fx("pulse undo-bank")
                self.assertEqual(self.editor()["editor"]["bank"], original["bank"])

    def test_combine_uses_one_transaction_and_one_undo(self):
        self.fx("pulse bank 15")
        volume = self.editor()["editor"]["bank"]["volume"]
        self.fx("pulse bank 4")
        time = self.editor()["editor"]["bank"]["time"]
        self.fx("pulse bank 8")
        initial = self.editor()["editor"]["bank"]
        self.fx("pulse combine 4 15")
        changed = self.editor()
        self.assertEqual(changed["editor"]["bank"], {"time": time, "volume": volume})
        for bad in ("4 0", "5 16", "02 3", "15", "1 2 time"):
            with self.assertRaises(ValueError):
                self.fx("pulse combine " + bad)
        self.fx("pulse combine 4 15")
        self.assertEqual(self.editor()["revision"], changed["revision"])
        self.fx("pulse undo-bank")
        self.assertEqual(self.editor()["editor"]["bank"], initial)

    def test_edit_points_and_transform_from_cli(self):
        self.fx("pulse transform time 7 flatten")
        self.fx("pulse point time 7 add 25 0.5 smooth")
        self.assertIn("2. 25% · 0.5 beats · smooth", self.fx("pulse curve time 7"))
        self.fx("pulse point time 7 2 50 1 out")
        self.fx("pulse transform time 7 invert")
        points = [[0, 1, "line"], [.5, 0, "out"], [1, 1, "line"]]
        before = self.editor()
        self.assertEqual(before["editor"]["bank"]["time"][6]["points"], points)
        self.assertEqual(before["editor"]["knobs"]["timeSlot"], 6)
        self.assertFalse(before["enabled"])
        self.fx("pulse transform time 7 repeat")
        self.assertEqual(self.editor()["editor"]["bank"]["time"][6]["points"],
                         [[0, 1, "line"], [.25, 0, "out"], [.5, 1, "line"], [.75, 0, "out"], [1, 1, "line"]])
        self.fx("pulse undo-bank")
        self.assertEqual(before["editor"], self.editor()["editor"])
        self.fx("pulse remove time 7 2")
        self.request({"op": "persist"})
        self.audio = SimpleNamespace(pulse=Pulse(), monitor_effect=None)
        cold = EffectStudio(lambda: self.audio, None, self.path)
        restored = cold.pulse_request({"op": "editor"})["editor"]
        self.assertEqual(restored["bank"]["time"][6]["points"], [points[0], points[-1]])

    def test_studio_edits_reject_stale_views_without_mutating_bank(self):
        self.fx("pulse volume 4")
        stamp = studio_view("pulse", self.studio, None)["padVersions"]["volume"]
        self.fx(f"pulse steps volume 4 {stamp} 100 0 50")
        view = studio_view("pulse", self.studio, None)
        self.assertEqual(view["curves"]["volume"][2], [2 / 3, .5, "hold"])
        self.assertNotEqual(view["padVersions"]["volume"], stamp)
        before = self.editor()
        self.fx("pulse steps volume 4 100 0 50")
        self.assertEqual(before, self.editor())
        with self.assertRaisesRegex(ValueError, "Refresh Pulse"):
            self.fx(f"pulse transform volume 4 {stamp} flatten")
        self.assertEqual(self.editor(), before)
        self.fx("pulse volume 2")
        current = view["padVersions"]["volume"]
        with self.assertRaisesRegex(ValueError, "Refresh Pulse"):
            self.fx(f"pulse transform volume 4 {current} invert")

    def test_invalid_pad_operation_preserves_current_state_and_undo(self):
        initial = self.editor()["editor"]["bank"]
        self.fx("pulse steps volume 1 100 0")
        before = self.editor()
        for item in ("steps time 1 -1 0", "steps time 1 0 8.01", "steps volume 1 101 0",
                     "steps volume 1 0", "steps volume 1 " + "0 " * 17, "steps volume 1 nan 0",
                     "point volume 1 add 50 80 line", "point volume 1 2 50 80 other",
                     "point volume 1 1 10 50 line", "remove volume 1 1", "remove volume 1 3",
                     "point volume 1 2 30 inf hold", "transform volume 1 other"):
            with self.subTest(item), self.assertRaises(ValueError):
                self.fx("pulse " + item)
        self.assertEqual(before, self.editor())
        self.fx("pulse undo-bank")
        self.assertEqual(initial, self.editor()["editor"]["bank"])

    def test_custom_volume_pattern_controls_rendered_audio(self):
        for cmd in ("sync now", "set attack 0", "set release 0", "set declick off", "set dc off",
                    "mix time 0", "mix volume 100", "bpm 120", "beats 1", "steps volume 1 100 0", "on"):
            self.fx("pulse " + cmd)
        samples = np.full((24000, 2), .5, dtype=np.float32)
        rendered = self.audio.pulse.render(samples, "record")
        np.testing.assert_allclose(rendered[:12000], .5)
        np.testing.assert_allclose(rendered[12000:], 0)

    def test_discovery_and_recall(self):
        def options(line, surface="native"):
            return [s.label for s in command_suggestions(line, len(line), surface=surface)]
        self.assertIn("pulse", options("fx ")[:8])
        self.assertIn("open", options("fx pulse ")[:8])
        self.assertIn("pulse", options("fx pul"))
        self.assertIn("pulse", options("fx pul", "portable"))
        self.assertIn("bank", options("fx pulse ban", "portable"))
        self.assertIn("15", options("fx pulse bank 1", "portable"))
        self.assertIn("bar", options("fx pulse sync b", "portable"))
        self.assertNotIn("plugin", options("fx plu", "portable"))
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
            self.assertEqual(len(slots), 216)
            self.assertEqual(len({slug(s["name"]) for s in slots}), 216)
            for item in slots:
                validate_points(item["points"], 8 if lane == "time" else 1)
            key = slug(slots[-1]["name"])
            self.assertIn(key, self.fx(f"pulse presets {lane} {key}"))
            self.fx(f"pulse assign {lane} 7 {key}")
            self.assertEqual(self.editor()["editor"]["bank"][lane][6], slots[-1])

    def test_reference_banks_are_complete_and_valid(self):
        for i in range(1, 16):
            self.fx(f"pulse bank {i}")
            bank = self.editor()["editor"]["bank"]
            for lane in LANES:
                self.assertEqual(len(bank[lane]), 36)
                for slot in bank[lane]:
                    validate_points(slot["points"], 8 if lane == "time" else 1)
            if i == 2:
                self.assertEqual(bank["time"][7]["name"], "WishWash 2")
                self.assertEqual(bank["time"][8]["name"], "Slot 9")
            if i == 4:
                self.assertEqual(bank["time"][30]["name"], "1/2 Speed")

    def test_every_bank_renders_both_lanes_at_three_tempos(self):
        # Low-rate DSP smoke test. Fill the eight-beat history before checking
        # one complete four-beat cycle. This does not grade reference fidelity.
        processor = Pulse(1000)
        plans = []
        for number in range(1, 16):
            self.fx(f"pulse bank {number}")
            state = self.editor()["editor"]
            for lane in LANES:
                for slot in state["bank"][lane]:
                    config = dict(state["knobs"], hold=False, scratch=0, time=[[0, 0, "line"], [1, 0, "line"]],
                                  volume=[[0, 1, "line"], [1, 1, "line"]])
                    config[lane] = slot["points"]
                    plans.append(config)
        self.assertEqual(len(plans), 1080)
        for bpm in (75, 120, 180):
            frames = 12 * 60000 // bpm
            t = np.arange(frames) / processor.rate
            signal = np.column_stack((.25 * np.sin(2 * np.pi * 89 * t), .2 * np.cos(2 * np.pi * 187 * t)))
            signal[::71] += .4
            signal = signal.astype(np.float32)
            for index, config in enumerate(plans):
                processor.control({"set": dict(config, bpm=bpm)})
                output = processor.render(signal, (bpm, index))
                detail = (bpm, index // 72 + 1, LANES[index % 72 // 36], index % 36 + 1)
                self.assertFalse(processor.status()["fault"], detail)
                self.assertEqual(output.shape, signal.shape, detail)
                self.assertTrue(np.isfinite(output).all(), detail)
                self.assertLessEqual(np.max(np.abs(output)), .651, detail)

    def test_bank_wide_search_and_single_pad_copy(self):
        before = self.editor()["editor"]["bank"]
        self.assertIn("bank-4-pad-31", self.fx("pulse find time 1/2 speed"))
        self.fx("pulse assign time 2 bank-4-pad-31")
        after = self.editor()["editor"]["bank"]
        self.assertEqual(after["time"][1]["name"], "1/2 Speed")
        before["time"][1] = after["time"][1]
        self.assertEqual(after, before)
        self.fx("pulse assign volume 5 bank-15-pad-36")
        self.assertEqual(self.editor()["editor"]["bank"]["volume"][4], list(presets("volume"))[-1])
        with self.assertRaises(ValueError):
            self.fx("pulse assign volume 5 bank-16-pad-1")

    def test_linked_triggers_and_scoped_bank_edits(self):
        self.fx("pulse pair 36 1")
        before = self.editor()["editor"]
        self.assertEqual((before["knobs"]["timeSlot"], before["knobs"]["volumeSlot"]), (35, 0))
        for invalid in ("pair 2 37", "pair -1 4", "randomize all", "hybridize time volume"):
            with self.assertRaises(ValueError):
                self.fx("pulse " + invalid)
            self.assertEqual(before, self.editor()["editor"])
        self.fx("pulse hybridize volume")
        new = self.editor()["editor"]
        self.assertFalse(new["enabled"])
        self.assertEqual(new["bank"]["time"], before["bank"]["time"])
        self.assertEqual(new["bank"]["volume"][::2], before["bank"]["volume"][::2])
        self.assertEqual(len({s["name"] for s in new["bank"]["volume"][1::2]}), 18)
        self.fx("pulse undo-bank")
        self.assertEqual(before, self.editor()["editor"])
        self.fx("pulse randomize")
        for slots in self.editor()["editor"]["bank"].values():
            self.assertEqual(len({s["name"] for s in slots}), 36)
        self.fx("pulse undo-bank")
        self.assertEqual(before, self.editor()["editor"])

    def test_switch_banks_without_enabling_or_losing_other_lane(self):
        before = self.editor()["editor"]
        self.assertIn("15. After hours", self.fx("pulse banks"))
        self.fx("pulse bank 15 time")
        changed = self.editor()
        self.assertFalse(changed["enabled"])
        self.assertEqual(changed["editor"]["knobs"], before["knobs"])
        self.assertEqual(changed["editor"]["bank"]["volume"], before["bank"]["volume"])
        self.assertEqual(changed["editor"]["bank"]["time"], list(presets("time"))[-36:])
        self.fx("pulse undo-bank")
        self.assertEqual(self.editor()["editor"], before)
        for bad in ("0", "16", "1 invalid"):
            with self.assertRaises(ValueError):
                self.fx("pulse bank " + bad)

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
