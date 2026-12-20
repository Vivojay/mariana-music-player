"""Offline processor comparisons use original fixtures and preserve source files."""

import io
import json
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from tools import pulse_reference as probe


class PulseReference(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))

    def test_known_delays_signs_and_channel_polarity(self):
        a = np.random.default_rng(17).normal(size=(9600, 2))
        for offset in (-138, 0, 93):
            b = np.roll(a, offset, axis=0)
            if offset > 0:
                b[:offset] = 0
            elif offset < 0:
                b[offset:] = 0
            report = probe.measure(a, b)
            self.assertEqual(report["estimatedLagFrames"], offset)
            np.testing.assert_allclose(report["channelCorrelation"], [1, 1])
            self.assertEqual(report["alignedResidualRms"], 0)
            if offset:
                self.assertGreater(report["rawResidualRms"], 0)
        inverse = probe.measure(a, -a)
        np.testing.assert_allclose(inverse["channelCorrelation"], [-1, -1])
        self.assertGreater(inverse["alignedResidualRms"], 1)

    def test_silence_and_format_errors(self):
        a = np.zeros((120, 2))
        report = probe.measure(a, a)
        self.assertIsNone(report["estimatedLagFrames"])
        self.assertEqual(report["channelCorrelation"], [None, None])
        with self.assertRaises(ValueError):
            probe.measure(a, a[:60])
        for width in (2, 4):
            raw = io.BytesIO()
            with wave.open(raw, "wb") as f:
                f.setparams((2, width, probe.RATE, 0, "NONE", ""))
                f.writeframes(bytes(2 * width * 120))
            np.testing.assert_array_equal(probe.pcm(raw.getvalue(), 120), a)
        data = probe.wav(a)
        for bad in [data[:-1], data[:22] + b"\x01\x00" + data[24:]]:
            with self.assertRaises(ValueError):
                probe.pcm(bad, 120)
        with self.assertRaises(ValueError):
            probe.pcm(data, 123)
        a[1, 0] = np.nan
        with self.assertRaises(ValueError):
            probe.wav(a)
        with self.assertRaises(ValueError):
            probe.measure(a, a)

    def test_reproducible_native_render_and_non_destructive_retry(self):
        for bpm in probe.TEMPOS:
            data = probe.render(self.folder, 4, 31, 0, bpm)
            self.assertEqual(data["frames"], 12 * probe.RATE * 60 // bpm)
            self.assertEqual(data["controls"]["volumeMix"], 0)
            self.assertNotEqual(data["nativeSha256"], data["drySha256"])
        wet = self.folder / "b04-t31-v00-180.wav"
        timestamp = wet.stat().st_mtime_ns
        same = probe.render(self.folder, 4, 31, 0, 180, wet)
        self.assertEqual(same["measurement"]["alignedResidualRms"], 0)
        self.assertEqual(same["nativeSha256"], same["referenceSha256"])
        self.assertEqual(timestamp, wet.stat().st_mtime_ns)
        wet.write_bytes(b"local changes")
        with self.assertRaisesRegex(ValueError, "Preserving"):
            probe.render(self.folder, 4, 31, 0, 180)
        self.assertEqual(wet.read_bytes(), b"local changes")

    def test_24bit_round_trip_bounds_and_cli(self):
        x = np.array([[-1, 1], [0, .125], [-.25, .99]], dtype=np.float32)
        np.testing.assert_allclose(probe.pcm(probe.wav(x), 3), x, atol=2e-7)
        for args in [(0, 1, 1, 120), (1, 37, 1, 120), (1, 1, 1, 200)]:
            with self.assertRaises(ValueError):
                probe.render(self.folder, *args)
        output = io.StringIO()
        args = ["compare", str(self.folder), "--bank", "15", "--volume-pad", "36"]
        with patch("sys.argv", args), redirect_stdout(output):
            probe.main()
        self.assertEqual(json.loads(output.getvalue())["controls"]["timeMix"], 0)
        with patch("sys.argv", [*args, "--reference", "missing.wav"]), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            probe.main()
