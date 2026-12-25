"""Failure paths for native FX and the transferable sample library, with no audio hardware."""

import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
import wave
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile, ZipInfo

from mariana import effect_packages, effect_studio, studio_samples
from mariana.effect_studio import EffectStudio, _plugin_host
from mariana.studio_samples import PACK_FORMAT, StudioSamples


def pcm(rate=8000, length=64):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(bytes(2 * length))
    return buffer.getvalue()


class StudioFixture(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.audio = SimpleNamespace(monitor_effect=None)
        self.fx = EffectStudio(lambda: self.audio, lambda: "stub-ffmpeg", self.root / "fx")
        self.source = self.root / "voice.wav"
        self.source.write_bytes(pcm())
        self.destination = self.root / "new.wav"


class MonitorAndRenderer(StudioFixture):
    def test_stale_layer_references_fail_without_replacing_the_audio_chain(self):
        for cmd in ("preset low-guard", "add smile-eq", "move 1 2", "bypass 1", "remove 1"):
            self.fx.command(cmd.split())
        self.assertEqual([layer.name for layer in self.fx.layers], ["low-guard"])
        for cmd in ("bypass a", "move 2 1", "preset unknown", "set", "remove 0", "missing"):
            with self.subTest(cmd), self.assertRaises(ValueError):
                self.fx.command(cmd.split())
        for _ in range(3):
            self.fx.command(["add", "dry"])
        with self.assertRaisesRegex(ValueError, "4 layers"):
            self.fx.command(["add", "dry"])
        self.audio.monitor_effect.processors[0][1].fault = True
        self.assertIn("faulted", self.fx.command(["status"]))
        self.assertNotIn("Saved:", self.fx.command(["presets", "random"]))
        self.fx.command(["save", "example"])
        self.assertIn("Saved: example", self.fx.command(["presets", "exam"]))

    def test_invalid_and_legacy_racks(self):
        self.fx.directory.mkdir()
        path = self.fx.directory / "rack.json"
        for payload in ({"gain": True}, {"bad": 55}, {"version": 2, "pulse": {}},
                        {"version": 1, "layers": [{"name": "", "rack": {}, "bypass": False}]},
                        {"version": 1, "layers": [{}]}, {"version": 1, "layers": []}):
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.subTest(payload), self.assertRaises(ValueError):
                self.fx.command(["load", "rack"])
        path.write_text('{"gain": -9}', encoding="utf-8")
        self.assertIn("gain -9", self.fx.command(["load", "rack"]))
        path.write_bytes(bytes(524289))
        with self.assertRaisesRegex(ValueError, "Invalid rack"):
            self.fx.command(["load", "rack"])

    def test_rack_size_boundary_and_missing_file_preserve_active_effects(self):
        self.fx.directory.mkdir()
        path = self.fx.directory / "rack.json"
        payload = b'{"gain": -9}'.ljust(512 * 1024, b" ")
        path.write_bytes(payload)
        self.assertIn("gain -9", self.fx.command(["load", "rack"]))
        active = self.audio.monitor_effect
        self.assertIsNotNone(active)
        path.write_bytes(payload + b" ")
        with self.assertRaisesRegex(ValueError, "Invalid rack.*512 KiB"):
            self.fx.command(["load", "rack"])
        self.assertEqual(self.fx.rack_index()["saved"], [])
        with self.assertRaisesRegex(ValueError, "Rack unavailable"):
            self.fx.command(["load", "missing"])
        self.assertIs(self.audio.monitor_effect, active)

    def test_failed_microphone_start_closes_only_an_opened_stream(self):
        stream = Mock()
        stream.start.side_effect = OSError()
        with patch.dict(sys.modules, {"sounddevice": SimpleNamespace(Stream=Mock(return_value=stream))}):
            with self.assertRaisesRegex(ValueError, "microphone"):
                self.fx.command(["mic", "on"])
            stream.close.assert_called_once()
            self.assertIsNone(self.fx.mic)
        sound = SimpleNamespace(Stream=Mock(side_effect=OSError()))
        with patch.dict(sys.modules, {"sounddevice": sound}), self.assertRaisesRegex(ValueError, "microphone"):
            self.fx.command(["mic", "on"])
        self.assertIsNone(self.fx.mic_processor)

    def test_external_host_environment_and_optional_dependency(self):
        exe = str(Path(sys.executable).resolve())
        with patch.dict(os.environ, {"MARIANA_PLUGIN_PYTHON": "", "LD_LIBRARY_PATH": "bundle"}), \
                patch.object(sys, "frozen", False, create=True):
            with patch("importlib.util.find_spec", return_value=None), self.assertRaisesRegex(ValueError, "Pedalboard"):
                _plugin_host()
            with patch("importlib.util.find_spec", return_value=object()):
                self.assertEqual(_plugin_host(), ([sys.executable, "-m", "mariana.effect_plugin"], None))
            sys.frozen = True
            with self.assertRaisesRegex(ValueError, "MARIANA_PLUGIN_PYTHON"):
                _plugin_host()
            os.environ["MARIANA_PLUGIN_PYTHON"] = str(self.root / "missing.exe")
            with self.assertRaisesRegex(ValueError, "installed Python"):
                _plugin_host()
            os.environ["MARIANA_PLUGIN_PYTHON"] = exe
            with patch.object(effect_studio, "__file__", str(self.root / "missing.py")), self.assertRaisesRegex(ValueError, "helper"):
                _plugin_host()
            os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
            helper, env = _plugin_host()
            self.assertEqual(helper[:2], [exe, "-I"])
            self.assertNotIn("LD_LIBRARY_PATH", env)
            os.environ["LD_LIBRARY_PATH_ORIG"] = "before"
            self.assertEqual(_plugin_host()[1]["LD_LIBRARY_PATH"], "before")
            sys.frozen = False
            self.assertEqual(_plugin_host()[1]["LD_LIBRARY_PATH"], "bundle")

    def test_offline_bounce_handles_unsupported_inputs_and_copy_failures(self):
        command = ["tempo", "1.25", str(self.source), str(self.destination)]
        for args in (["tempo", "3", *command[2:]], ["plugin", "missing", *command[2:]],
                     [*command[:-1], "bad.mp3"]):
            with self.subTest(args), self.assertRaises(ValueError):
                self.fx.command(args)

        def render(argv, **options):
            self.assertEqual(options["timeout"], 600)
            Path(argv[-1]).write_bytes(pcm())
            return SimpleNamespace(returncode=0)

        with patch("subprocess.run", return_value=SimpleNamespace(returncode=1)), self.assertRaisesRegex(ValueError, "failed"):
            self.fx.command(command)
        with patch("subprocess.run", side_effect=render), patch("os.link", side_effect=OSError()):
            with patch("shutil.copyfileobj", side_effect=OSError()), self.assertRaisesRegex(ValueError, "write"):
                self.fx.command(command)
            self.assertFalse(self.destination.exists())
            self.fx.command(command)
            self.assertEqual(self.destination.read_bytes(), pcm())
        self.destination.unlink()
        plugin = self.root / "test.vst3"
        plugin.touch()
        with patch.object(effect_studio, "_plugin_host", return_value=(["helper"], None)), \
                patch("subprocess.run", side_effect=subprocess.TimeoutExpired("helper", 600)), \
                self.assertRaisesRegex(ValueError, "timed out"):
            self.fx.command(["plugin", str(plugin), *command[2:]])
        self.assertFalse(self.destination.exists())


class SamplePackTests(StudioFixture):
    def setUp(self):
        super().setUp()
        self.samples = StudioSamples(self.root / "samples.db")
        self.output = self.root / "samples.zip"
        self.other = StudioSamples(self.root / "import.db")

    def test_export_round_trip_and_duplicate_import(self):
        first = self.samples.add(self.source, "Lead", "loop", ["Live", "Clean", "Clean"])
        second = self.samples.add(self.source, "Other", "sfx", [])
        self.assertEqual(self.samples.find("clean"), [first])
        self.assertEqual(first.tags, ("Clean", "Live"))
        self.assertEqual(self.samples.export_pack(self.output, [second.id, first.id, second.id]), 2)
        for _ in range(2):
            self.assertEqual(self.other.import_pack(self.output), 2)
            self.assertEqual(self.other.find(), [first, second])
            self.assertEqual(self.other.get(first.id), (first, pcm()))
        with self.assertRaises(FileExistsError):
            self.samples.export_pack(self.output, [])
        with self.assertRaisesRegex(ValueError, "No studio sample"):
            self.other.get("bad")
        with self.samples._connect() as connection, self.assertRaisesRegex(ValueError, "No studio sample"):
            self.samples._audio(connection, "bad")

    def test_reject_bad_metadata_and_truncated_or_empty_wave(self):
        for name, kind, tags in ((None, "loop", []), ("", "sfx", []), ("Lead", "unknown", []),
                                 ("Lead", "sfx", ["ok"] * 25), ("Lead", "loop", ["bad\nname"])):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.samples.add(self.source, name, kind, tags)
        for raw in (pcm(7000), pcm(length=0), pcm()[:-2], b"invalid"):
            self.source.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.samples.add(self.source, "Lead", "loop", [])
        with patch.object(studio_samples, "MAX_SAMPLE_BYTES", 3), self.assertRaises(ValueError):
            self.samples.add(self.source, "Lead", "loop", [])
        self.assertEqual(self.samples.find(), [])

    def test_limits_do_not_leave_a_partial_archive(self):
        for ids in (["unknown"], []):
            with self.assertRaises(ValueError):
                self.samples.export_pack(self.output, ids)
        self.samples.add(self.source, "Lead", "loop", [])
        for attribute in ("MAX_MANIFEST_BYTES", "MAX_PACK_BYTES"):
            with self.subTest(attribute):
                with patch.object(studio_samples, attribute, 4), self.assertRaises(ValueError):
                    self.samples.export_pack(self.output, [])
                self.assertFalse(self.output.exists())
        self.samples.export_pack(self.output, [])
        for attribute in ("MAX_MANIFEST_BYTES", "MAX_SAMPLE_BYTES"):
            with patch.object(studio_samples, attribute, 4), self.assertRaises(ValueError):
                self.other.import_pack(self.output)
        with patch.multiple(studio_samples, MAX_PACK_BYTES=1, MAX_MANIFEST_BYTES=1), self.assertRaises(ValueError):
            self.other.import_pack(self.output)

    def test_manifest_and_sample_integrity_failure_roll_back_earlier_rows(self):
        first = asdict(self.samples.add(self.source, "Lead", "loop", []))
        second = asdict(self.samples.add(self.source, "Bass", "loop", []))
        files = {f"samples/{row['id']}.wav": pcm() for row in (first, second)}
        for records in ([], [first], [first, first], [first, None], [first, {**second, "id": "0" * 24}],
                        [first, {**second, "name": "Altered"}], [first, {**second, "sha256": "0" * 64}]):
            with ZipFile(self.output, "w") as archive:
                archive.writestr("manifest.json", json.dumps({"format": PACK_FORMAT, "samples": records}))
                for path, data in files.items():
                    archive.writestr(path, data)
            with self.subTest(records=records), self.assertRaises(ValueError):
                self.other.import_pack(self.output)
            self.assertEqual(self.other.find(), [])
        for data in (None, "{}", "[]"):
            with ZipFile(self.output, "w") as archive:
                if data:
                    archive.writestr("manifest.json", data)
            with self.assertRaises(ValueError):
                self.other.import_pack(self.output)


class VendorPackageTests(StudioFixture):
    def setUp(self):
        super().setUp()
        self.zip = self.root / "fixture.zip"
        self.plugins = self.root / "plugins"

    def archive(self, paths):
        with ZipFile(self.zip, "w") as package:
            for name in paths:
                entry = ZipInfo(name)
                entry.external_attr = 0o755 << 16
                package.writestr(entry, b"" if name.endswith("/") else b"fixture")
        return hashlib.sha256(self.zip.read_bytes()).hexdigest()

    def test_verified_bundle_resolution_and_corrupt_registry(self):
        expected = self.archive(["__MACOSX/ghost.vst3", "fx.vst3/", "fx.vst3/Contents/audio"])
        effect_packages.install_package(self.plugins, "demo", str(self.zip), expected)
        folder = self.plugins / "demo"
        self.assertEqual(effect_packages.resolve_package(self.plugins, "demo"), (folder / "files/fx.vst3").resolve())
        self.assertFalse((folder / "files/__MACOSX").exists())
        for name in ("../demo", "missing"):
            self.assertIsNone(effect_packages.resolve_package(self.plugins, name))
        for relative in ("../demo.vst3", "unknown.vst3", "unknown.wav", None):
            (folder / "package.json").write_text(json.dumps({"path": relative}), encoding="utf-8")
            self.assertIsNone(effect_packages.resolve_package(self.plugins, "demo"))
        with patch.object(Path, "is_symlink", return_value=True):
            self.assertIsNone(effect_packages.resolve_package(self.plugins, "demo"))

    def test_installation_limits_and_ambiguous_packages(self):
        for name, digest, pattern in (("Bad name", "0"*64, "plug-in name"), ("cx", "", "digest"),
                                      ("cx", "0"*64, "existing vendor")):
            with self.subTest(name), self.assertRaisesRegex(ValueError, pattern):
                effect_packages.install_package(self.plugins, name, str(self.zip), digest)
        for paths in (["fx.vst3", "FX.vst3"], ["a.vst3", "b.vst3"], ["README.txt"]):
            expected = self.archive(paths)
            with self.subTest(paths), self.assertRaises(ValueError):
                effect_packages.install_package(self.plugins, "demo", str(self.zip), expected)
            self.assertEqual(list(self.plugins.iterdir()), [])
        expected = self.archive(["fx.vst3"])
        for limit in ("PACKAGE_LIMIT", "EXTRACT_LIMIT"):
            with patch.object(effect_packages, limit, 1), self.assertRaisesRegex(ValueError, "limit"):
                effect_packages.install_package(self.plugins, "demo", str(self.zip), expected)
        clock = SimpleNamespace(monotonic=Mock(side_effect=[0, 181]))
        with patch.object(effect_packages, "time", clock), self.assertRaisesRegex(ValueError, "minutes"):
            effect_packages.install_package(self.plugins, "demo", str(self.zip), expected)
        self.assertEqual(list(self.plugins.iterdir()), [])
        uri = "https://vendor.example/fixture.zip"
        with patch.object(effect_packages, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(self.zip.read_bytes())
            effect_packages.install_package(self.plugins, "demo", uri, expected)
            opener.return_value.open.assert_called_once_with(uri, timeout=15)
