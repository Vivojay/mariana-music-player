"""DSP checks for stereo-linked compression, Pulse assignments and saved rack controls."""

import json
import sys
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from mariana.effect_studio import EffectStudio
from mariana.effects import PRESETS, EffectProcessor, Rack, rack_active
from mariana.fx_presets import CONTROLS, PRESET_GROUPS
from mariana.pulse import Pulse, validate_points
from mariana.pulse_rack import configuration
from mariana.studio_view import studio_view


class MultibandTests(unittest.TestCase):
    def setUp(self):
        self.dry = np.random.default_rng(5).uniform(-.4, .4, (7000, 2)).astype(np.float32)
        self.flat = Rack(multiband=100, low_ratio=1, mid_ratio=1, high_ratio=1)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.audio = SimpleNamespace(monitor_effect=None, pulse=Pulse())
        self.studio = EffectStudio(lambda: self.audio, None, Path(directory.name))

    def fx(self, text):
        return self.studio.command(text.split())

    def test_unity_reconstruction_solo_sums_and_stereo_link(self):
        self.assertFalse(rack_active(Rack(band_monitor=3, low_split=250, mid_ratio=8, high_trim=6)))
        for rate in (8000, 44100, 48000, 96000):
            with self.subTest(rate):
                self.assertTrue(np.array_equal(self.dry, EffectProcessor(self.flat, rate).process(self.dry)))
                bands = [EffectProcessor(replace(self.flat, band_monitor=i), rate).process(self.dry)
                         for i in range(1, 4)]
                np.testing.assert_allclose(sum(bands), self.dry, atol=1e-7)
                self.assertTrue(all(np.max(np.abs(band)) > .01 for band in bands))
        mono = self.dry[:, 0]
        pair = np.column_stack((mono, -.25 * mono))
        output = EffectProcessor(PRESETS["parallel-punch"]).process(pair)
        np.testing.assert_allclose(output[:, 0], -4 * output[:, 1], atol=1e-6)

    def test_missing_dsp_dependency_keeps_previous_monitor_active(self):
        self.fx("preset slow-orbit")
        before = self.audio.monitor_effect
        with patch.dict(sys.modules, {"scipy.signal": None}), self.assertRaisesRegex(ValueError, "SciPy"):
            self.fx("preset low-guard")
        self.assertIs(self.audio.monitor_effect, before)
        self.assertEqual(self.studio.layers[0].name, "slow-orbit")

    def test_hard_knee_release_and_band_monitoring(self):
        rack = Rack(multiband=100, band_monitor=1, low_threshold=-30, low_ratio=4,
                    band_knee=0, band_release=250, band_window=1)
        stage = EffectProcessor(rack)
        out = stage.process(np.full((8192, 2), .5, np.float32))
        self.assertFalse(stage.fault)
        expected = (20 * np.log10(.5) + 30) * .75
        self.assertAlmostEqual(out[-1, 0], .5 * 10**(-expected / 20), places=6)
        steady = stage.multiband.reduction.copy()
        np.testing.assert_allclose(steady, [expected, 0, 0], atol=1e-7)
        stage.process(np.zeros((2400, 2), np.float32))
        before = stage.multiband.reduction.copy()
        stage.process(np.zeros((2400, 2), np.float32))
        self.assertAlmostEqual(before[0] - stage.multiband.reduction[0], 2.4, places=6)
        stage.process(np.zeros((30000, 2), np.float32))
        np.testing.assert_array_equal(stage.multiband.reduction, np.zeros(3))

    def test_every_recipe_is_continuous_and_session_changes_reset_state(self):
        self.dry += (.3 * np.sin(np.arange(len(self.dry)) * (2*np.pi*80/48000)))[:, None]
        for name in PRESET_GROUPS["Multiband dynamics"]:
            with self.subTest(name):
                stage = EffectProcessor(PRESETS[name])
                split = np.concatenate([stage.render(chunk, "first") for chunk in np.array_split(self.dry, 37)])
                whole = stage.render(self.dry, "second")
                np.testing.assert_allclose(whole, split, atol=1e-7)
                self.assertFalse(stage.fault)
                self.assertGreater(float(np.max(np.abs(whole-self.dry))), .001)

    def test_registry_grammar_and_saved_rack_agree_with_flow(self):
        self.assertEqual(asdict(Rack()), {name: bounds[2] for name, bounds in CONTROLS.items()})
        commands = json.loads((Path(__file__).parents[1] / "mariana/command_grammar_studio.json").read_bytes())["commands"]
        choices = {row["path"]: row.get("values") for row in commands}
        self.assertCountEqual(choices["fx set <effect>"]["effect"], [key.replace("_", "-") for key in CONTROLS])
        self.assertCountEqual(choices["fx preset <preset>"]["preset"], PRESETS.keys())
        self.assertIn("low-guard", self.fx("presets low-threshold"))
        self.fx("preset bright-tame")
        self.fx("set band-monitor treble")
        self.fx("set high-trim -1.25")
        self.audio.monitor_effect.process(self.dry)
        self.assertIn("gain reduction", self.fx("meters"))
        view = studio_view("fx", self.studio, None)
        self.assertEqual(view["layers"][0]["values"]["high_trim"], -1.25)
        self.assertEqual(view["choices"]["band_monitor"][3], "high")
        for invalid in ("set low-split 801", "set mid-ratio 0", "set band-monitor 4", "set high-split nan"):
            with self.assertRaises(ValueError):
                self.fx(invalid)
        self.fx("save bright")
        self.fx("off")
        self.assertIn("band-monitor high", self.fx("load bright"))
        self.assertGreater(view["meters"]["1"]["output"], 0)
        self.assertEqual(len(view["meters"]["1"]["reduction"]), 3)
        restored = studio_view("fx", self.studio, None)
        self.assertEqual(restored["meters"], {})
        self.assertEqual(view["layers"], restored["layers"])

    def test_duplicate_switch_or_assign_does_not_consume_undo(self):
        self.fx("pulse bank 1")
        original = self.studio.pulse.snapshot()["bank"]
        self.fx("pulse bank 4")
        view = studio_view("pulse", self.studio, None)
        for lane in ("time", "volume"):
            self.assertEqual(len(view["padCurves"][lane]), 36)
            self.assertEqual(view["padCurves"][lane][view["knobs"][lane + "Slot"]], view["curves"][lane])
        self.fx("pulse bank 4")
        self.fx("pulse undo-bank")
        self.assertEqual(self.studio.pulse.snapshot()["bank"], original)
        self.fx("pulse assign time 2 bank-4-pad-31")
        before = self.studio.pulse.revision
        self.fx("pulse assign time 2 bank-4-pad-31")
        self.assertEqual(before, self.studio.pulse.revision)
        self.fx("pulse time 1")
        self.fx("pulse assign time 2 bank-4-pad-31")
        self.assertEqual(self.studio.pulse.knobs["timeSlot"], 1)
        self.fx("pulse undo-bank")
        self.assertEqual(self.studio.pulse.snapshot()["bank"], original)

    def test_hold_transition_declick_and_history_recovery(self):
        stage = Pulse(1000)
        snap = self.studio.pulse.snapshot()
        config = configuration(snap["bank"], snap["knobs"])
        config.update(bpm=120, beats=4, sync="now", timeMix=1, volumeMix=1, attack=0, release=5,
                      dc=False, declick=True, hq=False, time=[[0, 0, "line"], [1, 0, "line"]],
                      volume=[[0, 1, "smooth"], [.25, .9, "in"], [.5, 1, "out"], [1, 1, "line"]])
        self.assertFalse(stage.control({"op": "align"})["enabled"])
        stage.control({"set": config})
        stage.render(np.full((2000, 2), .2, np.float32), "live")
        stage.control({"set": dict(config, hold=True)})
        silence = np.zeros((2000, 2), np.float32)
        held = stage.render(silence, "live")
        self.assertGreater(float(held.min()), .17)
        stage.control({"set": config})
        released = stage.render(silence, "live")
        self.assertGreater(float(released[0, 0]), .17)
        self.assertEqual(float(released[-1, 0]), 0)
        self.assertFalse(stage.status()["fault"])
        stage._ring = None
        np.testing.assert_equal(stage.render(silence, "live"), silence)
        self.assertTrue(stage.status()["fault"])
        stage.control({"set": config})
        self.assertFalse(stage.status()["fault"])

    def test_invalid_controls_and_stale_midi_drain(self):
        fx = self.audio.pulse
        for bad in (None, {"op": "unknown"}, {"set": []}, {"set": {"bpm": 120}}):
            with self.subTest(bad), self.assertRaises(ValueError):
                fx.control(bad)
        for malformed in ([], [[0, 0, "line"], [0, 1, "line"]], [[.2, 0, "line"], [1, 1, "line"]]):
            with self.assertRaises(ValueError):
                validate_points(malformed, 1)
        port = Mock()
        port.get_ports.return_value = ["keys"]
        port.get_message.return_value = ([144, 42, 100], 0)
        with patch.dict(sys.modules, {"rtmidi": SimpleNamespace(MidiIn=lambda: port)}):
            self.assertTrue(fx.control({"midi": 2})["midiError"])
            fx.control({"midi": 0})
            self.assertEqual(fx.control({"op": "keep"})["notes"], [42]*64)
            port.get_message.side_effect = OSError()
            self.assertTrue(fx.control({"op": "status"})["midiError"])
            port.close_port.assert_called_once()
