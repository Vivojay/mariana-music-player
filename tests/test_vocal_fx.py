import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from mariana.effect_studio import EffectStudio
from mariana.effects import EffectProcessor, Rack, rack_active
from mariana.vocal_fx import FormantShifter, scale_target

RATE = 48000


def stereo(mono):
    return np.column_stack((mono, .57 * mono)).astype(np.float32)


def tone(hz, seconds=1):
    stamp = np.arange(round(seconds * RATE))
    return stereo(.25 * np.sin(2 * np.pi * hz * stamp / RATE))


def vowel():
    stamp = np.arange(RATE)
    partials = 110 * np.arange(1, 70)
    weights = (.009 + .20 * np.exp(-.5 * ((partials - 700) / 115)**2)
               + .14 * np.exp(-.5 * ((partials - 1650) / 165)**2))
    phase = np.random.default_rng(12).uniform(0, 2 * np.pi, len(partials))
    signal = np.sin(2 * np.pi * stamp[:, None] * partials / RATE + phase) @ weights
    return stereo(signal * .4 / np.max(abs(signal)))


def band_peak(signal, low, high):
    block = signal[RATE//2:, 0]
    spectrum = abs(np.fft.rfft(block * np.hanning(len(block))))
    frequencies = np.fft.rfftfreq(len(block), 1 / RATE)
    mask = (frequencies >= low) & (frequencies <= high)
    return frequencies[mask][np.argmax(spectrum[mask])]


class VocalFxTests(unittest.TestCase):
    def test_formant_moves_the_spectral_envelope_without_retiming_stereo(self):
        audio = vowel()
        raised = EffectProcessor(Rack(formant=3)).process(audio)
        lowered = EffectProcessor(Rack(formant=-3)).process(audio)
        self.assertGreater(band_peak(raised, 400, 1300), band_peak(audio, 400, 1300))
        self.assertLess(band_peak(lowered, 400, 1300), band_peak(audio, 400, 1300))
        self.assertEqual(band_peak(audio, 95, 125), band_peak(raised, 95, 125))
        self.assertEqual(raised.shape, audio.shape)
        np.testing.assert_allclose(raised[:, 1], .57*raised[:, 0], atol=2e-7)

    def test_pitch_preservation_holds_the_envelope_closer_to_input(self):
        audio = vowel()
        shifted = EffectProcessor(Rack(pitch=5)).process(audio)
        kept = EffectProcessor(Rack(pitch=5, preserve_formants=1)).process(audio)
        dry_peak = band_peak(audio, 400, 1300)
        self.assertLess(abs(band_peak(kept, 400, 1300)-dry_peak),
                        abs(band_peak(shifted, 400, 1300)-dry_peak))
        self.assertAlmostEqual(band_peak(kept, 125, 170), 110 * 2**(5/12), delta=3)

    def test_scale_lock_smoothing_and_unvoiced_gate(self):
        config = Rack(tune=100, tune_scale=1, retune_ms=20)
        # B-flat sits between A and B in C major. The target should not chatter.
        data = tone(466.1638)
        processor = EffectProcessor(config)
        output = processor.process(data)
        self.assertEqual(processor.tuning[1], 69)
        self.assertAlmostEqual(processor.pitch_adjust, -1, delta=.03)
        self.assertAlmostEqual(band_peak(output, 400, 470), 440, delta=1)
        processor.process(np.zeros_like(data))
        self.assertIsNone(processor.tuning)
        self.assertAlmostEqual(processor.pitch_adjust, 0, delta=1e-5)
        self.assertEqual(scale_target(71.6, 0, (0, 2, 4, 5, 7, 9, 11)), 72)

    def test_neutral_delay_reset_and_irregular_callback_sizes(self):
        signal = tone(334)
        shifter = FormantShifter(RATE)
        neutral = shifter.process(signal, 0)
        np.testing.assert_array_equal(neutral[shifter.size:], signal[:-shifter.size])
        config = Rack(tune=80, formant=3, mix=55)
        processor = EffectProcessor(config)
        exact = processor.render(signal, 1)
        uneven = np.concatenate([processor.render(block, 2) for block in np.array_split(signal, 137)])
        np.testing.assert_allclose(uneven, exact, atol=2e-6)
        self.assertFalse(processor.fault)

    def test_existing_commands_saved_racks_controls_and_layer_targeting(self):
        with tempfile.TemporaryDirectory() as folder:
            engine = SimpleNamespace(monitor_effect=None)
            studio = EffectStudio(lambda: engine, lambda: "ffmpeg", folder)
            Path(folder, "old.json").write_text('{"pitch": -2, "tune": 45}', encoding="utf-8")
            studio.command(["load", "old"])
            self.assertEqual(studio.rack, Rack(pitch=-2, tune=45))
            studio.command(["add", "natural-tune"])
            studio.command(["tune", "B♭", "harmonic-minor", "2"])
            studio.command(["set", "formant", "3", "2"])
            studio.command(["set", "retune-ms", "0", "2"])
            studio.command(["set", "preserve-formants", "off", "2"])
            self.assertEqual(studio.rack.tune, 45)
            vocal = studio.layers[1].rack
            self.assertEqual((vocal.tune_key, vocal.tune_scale, vocal.tune), (10, 3, 70))
            with self.assertRaisesRegex(ValueError, "tune-scale"):
                studio.command(["tune", "G", "13", "2"])
            self.assertEqual(studio.layers[1].rack, vocal)
            studio.command(["save", "evening"])
            studio.command(["off"])
            self.assertIsNone(engine.monitor_effect)
            studio.command(["load", "evening"])
            self.assertEqual(studio.layers[1].rack, vocal)
            self.assertIn("formant: -12–12 st", studio.command(["controls"]))
            self.assertIn("retune-ms 0", studio.status())
            engine.monitor_effect.process(tone(442))
            self.assertIn("Hz →", studio.command(["meters"]))
            self.assertFalse(rack_active(Rack(tune_key=3, preserve_formants=1)))


if __name__ == "__main__":
    unittest.main()
