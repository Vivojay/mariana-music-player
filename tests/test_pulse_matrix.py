"""Exercise every shipped bank position at multiple tempos on reproducible stereo input."""

import unittest

import numpy as np

from mariana.pulse import Pulse
from mariana.pulse_rack import LANES, check_bank, configuration, library, presets


class PulseMatrix(unittest.TestCase):
    def test_all_bank_positions(self):
        data = library()
        banks = list(data["layouts"])
        slots = {lane: list(presets(lane)) for lane in LANES}
        for start in range(0, len(slots["time"]), 36):
            banks.append({lane: values[start:start + 36] for lane, values in slots.items()})
        self.assertEqual(len(banks), len(data["banks"]))
        self.assertEqual(len(banks), 15)
        rate = 2000
        engine = Pulse(rate)
        for index, bank in enumerate(banks):
            check_bank(bank)
            for bpm in (80, 120, 180):
                # Fill two bars of history before measuring a full four-beat cycle.
                frames = round(rate * 60 * 12 / bpm)
                x = np.arange(frames) / rate
                dry = np.column_stack((np.sin(397 * x), np.cos(719 * x))).astype("f") * 0.25
                dry[::251] = 0.8
                for slot in range(36):
                    with self.subTest(bank=index + 1, bpm=bpm, slot=slot + 1):
                        knobs = dict(data["knobs"], bpm=bpm, timeSlot=slot, volumeSlot=slot, sync="now")
                        engine.control({"set": configuration(bank, knobs)})
                        output = engine.render(dry.copy(), (index, bpm, slot))
                        self.assertFalse(engine.status()["fault"])
                        self.assertEqual(output.shape, dry.shape)
                        self.assertTrue(np.isfinite(output).all())
                        self.assertLessEqual(float(np.abs(output).max()), 2.0)
