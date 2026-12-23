"""Exercise the native JSON contract and delayed startup without a running Mixxx."""

import json
import subprocess
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_audio, mixxx_companion, mixxx_control, mixxx_live_load, mixxx_setup, studio_jobs, studio_view
from mariana import mixxx_deck_controls as controls
from mariana.toolchain import ToolchainError


class LiveControlsTests(TestCase):
    def test_recent_standalone_feedback_never_opens_a_port_from_a_dashboard(self):
        current = {20: 127, 22: 64, 23: 0, 25: 127, 26: 32, 99: "private"}
        driver = Mock()
        for port in (driver.MidiIn.return_value, driver.MidiOut.return_value):
            port.get_ports.return_value = [mixxx_control.PORT_NAME]
        clock = SimpleNamespace(monotonic=Mock(return_value=10))
        with (
            patch.object(mixxx_control, "_feedback", None),
            patch.object(mixxx_control, "time", clock),
            patch.object(mixxx_control, "_snapshot", return_value=current),
            patch.object(mixxx_control, "importlib", SimpleNamespace(import_module=lambda _: driver)),
            patch.object(studio_view, "_bridge") as bridge,
            patch.object(studio_jobs, "mixxx", studio_jobs.StudioJob()),
        ):
            bridge.read.return_value = {"decks": []}
            self.assertNotIn("midi", studio_view.studio_view("decks", None, None))
            mixxx_control.midi_command(["status"])
            clock.monotonic.return_value = 19
            self.assertEqual(studio_view.studio_view("decks", None, None)["midi"], {
                "age": 9, "crossfader": 25,
                "decks": [{"playing": True, "volume": 50}, {"playing": False, "volume": 100}],
            })
            bridge.read.return_value = {"decks": [{"deck": 1}]}
            self.assertNotIn("midi", studio_view.studio_view("decks", None, None))
            clock.monotonic.return_value = 40
            bridge.read.return_value = {"decks": []}
            self.assertNotIn("midi", studio_view.studio_view("decks", None, None))
            driver.MidiIn.assert_called_once()
            driver.MidiOut.assert_called_once()
            mixxx_control.midi_command(["play", "a"])
            current[20] = 255
            with self.assertRaisesRegex(ValueError, "invalid feedback"):
                mixxx_control.midi_command(["status"])
            self.assertIsNone(mixxx_control.midi_feedback())

    def test_native_numeric_flags_survive_both_views_and_private_data_does_not(self):
        deck = {"track_loaded": 1.0, "playing": True, "loop_enabled": 1, "deck": 1, "gain": 2,
                "rate": 0.82, "pitch": -2, "eq": [0, 1, 2.2], "mute": 0.0, "keylock": 1, "pfl": None,
                "quantize": "true", "slip": 0}
        with patch.object(studio_view, "state", return_value={"decks": [
            {**deck, "path": "hidden", "title": "hidden", "hotcues": [{"slot": 1}]},
            {"deck": 3, "eq": [True, 2, 3], "rate": float("inf"), "gain": -1, "pitch": 4},
            {"deck": 9}, {"deck": True},
        ]}):
            first, other = studio_view._public_decks()
        self.assertIs(first["track_loaded"], True)
        self.assertIs(first["loop_enabled"], True)
        self.assertIs(first["mute"], False)
        self.assertIs(first["keylock"], True)
        self.assertEqual(first["eq"], deck["eq"])
        self.assertEqual((first["pitch"], first["rate"], first["gain"]), (-2, 0.82, 2))
        self.assertFalse({"path", "title", "hotcues", "pfl", "quantize"} & first.keys())
        self.assertEqual(other, {"deck": 3, "playing": False, "track_loaded": False, "loop_enabled": False})

    def test_confirmed_controls_scale_native_values_and_address_the_correct_target(self):
        cases = [
            ("deck A play", {"action": "play", "deck": 1}, 1, "play: 1"),
            ("deck B volume 68", {"action": "volume", "deck": 2, "value": 0.68}, 0.68, "volume: 68%"),
            ("deck C pfl on", {"action": "pfl", "deck": 3, "value": 1}, 1, "pfl: on"),
            ("deck A mute off", {"action": "mute", "deck": 1, "value": 0}, 0, "mute: off"),
            ("deck D loop off", {"action": "loop", "deck": 4, "value": 0}, 0, "loop: 0"),
            ("deck A loop 0.25", {"action": "loop", "deck": 1, "value": 0.25}, 0.25, "loop: 0.25"),
            ("deck B eq high 1.2", {"action": "eq", "deck": 2, "slot": 3, "value": 1.2}, 1.2, "eq: 1.2"),
            ("mixer main-gain 1.5", {"action": "main-gain", "value": 1.5}, 1.5, "main-gain: 1.5"),
            ("fx mix 4 11", {"action": "fx-mix", "slot": 4, "value": 0.11}, 0.11, "fx-mix: 11%"),
            ("fx route 1 D off", {"action": "fx-route", "slot": 1, "deck": 4, "value": 0}, 0, "fx-route: off"),
        ]
        for text, fields, observed, result in cases:
            with (
                self.subTest(text=text),
                patch.object(controls, "request", return_value={"confirmed": True, "observed": observed}) as request,
            ):
                self.assertIn(result, controls.command(text.split()))
                request.assert_called_once_with({"operation": "control", **fields})

    def test_reject_invalid_values_before_contacting_the_bridge(self):
        with patch.object(controls, "request") as request:
            for text in ("deck A gain invalid", "deck D eq all 1", "deck C gain 1 2", "deck A mute true",
                         "deck B slip", "deck C quantize 3", "deck B loop 0", "deck D seek nan",
                         "deck A pan 1", "deck A sync now", "fx mix 1 101", "fx route 2 B 1", "record delete"):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    controls.command(text.split())
            request.assert_not_called()

    def test_controls_distinguish_requested_from_confirmed_and_report_record_status(self):
        with patch.object(controls, "request", side_effect=[
            {"confirmed": False, "observed": 1}, {}, {"decks": [], "recording": 2}, {"recording": 0}
        ]):
            self.assertIn("requested", controls.command(["deck", "A", "pitch", "-1"]))
            with self.assertRaisesRegex(ValueError, "acknowledge"):
                controls.command(["deck", "A", "pitch", "-1"])
            self.assertIn("active", controls.command(["record", "status"]))
            self.assertIn("stopped", controls.command(["record", "stop"]))

    def test_snapshot_format_and_missing_file(self):
        with TemporaryDirectory() as folder:
            payload = {"decks": [{"deck": 4, "path": str(Path(folder, "gone.wav")), "track_loaded": 1,
                                  "loop_enabled": 1}, {"deck": 3}]}
            with patch.object(controls, "request", return_value=payload):
                self.assertEqual(json.loads(controls.command(["state", "json"])), payload)
                text = controls.command(["state"])
                self.assertIn("gone.wav · paused · 0.0s · loop on", text)
                self.assertIn("Mixxx C: empty · idle", text)
                with self.assertRaisesRegex(ValueError, "unavailable"):
                    controls.loaded_path("d")
        with patch.object(controls, "request", return_value={"decks": [None]}), self.assertRaisesRegex(ValueError, "valid"):
            controls.state()

    def test_aliases_delegate_only_supported_shapes(self):
        with (
            patch.object(controls, "supports_controls", return_value=True),
            patch.object(controls, "command", side_effect=lambda args: " ".join(args)),
        ):
            for user, expected in (("status", "state"), ("crossfader 37", "mixer crossfader 37"),
                                   ("play A", "deck A play"), ("volume B 100", "deck B volume 100"),
                                   ("volume A", None)):
                self.assertEqual(controls.native_alias(user.split()), expected)


class CompanionStartupTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.enterContext(patch.object(mixxx_companion, "_pending", None))
        self.binary = self.root / "mixxx.exe"
        self.platform = self.enterContext(patch.object(mixxx_companion, "platform_key", return_value="win32-x64"))
        self.paths = self.enterContext(patch.object(mixxx_companion, "runtime_paths", return_value=Mock())).return_value
        self.paths.resource.return_value = self.root
        self.state = self.enterContext(patch.object(controls, "state", side_effect=ValueError("offline")))
        self.enable = self.enterContext(patch.object(mixxx_live_load, "enable"))
        self.follow = self.enterContext(patch.object(mixxx_audio, "prepare_followed_launch", return_value="Audio ready"))
        self.running = self.enterContext(patch.object(mixxx_setup, "_mixxx_running", return_value=False))
        self.launch = self.enterContext(patch.object(subprocess, "Popen"))
        self.launch.return_value.poll.return_value = None

    def test_slow_implicit_connection_releases_caller_and_never_replays_an_edit(self):
        gate = threading.Event()

        def probe():
            gate.wait(3)
            return {"decks": []}

        self.state.side_effect = probe
        try:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "repeat the command"):
                    mixxx_companion.ensure_ready()
            self.assertTrue(self.job.active())
        finally:
            gate.set()
            self.job.thread.join(2)
        self.state.assert_called_once()
        self.assertEqual(self.job.status(), "finished")
        self.launch.assert_not_called()
        self.state.side_effect = None
        # A fresh request must use the actual cancellable worker after the
        # blocked one has finished. No queued edit can run on either probe.
        with patch.object(self.job, "start", wraps=self.job.start) as retry:
            mixxx_companion.ensure_ready()
            retry.assert_called_once_with(mixxx_companion.connect, grace=0.50, cancellable=True)
        self.assertEqual(self.state.call_count, 2)
        self.assertFalse(self.job.active())
        self.launch.assert_not_called()
        with self.assertRaisesRegex(ValueError, "already open"):
            mixxx_companion.connect(["old.wav"])

    def test_first_launch_and_retry_never_discard_explicit_track_selection(self):
        self.state.side_effect = [ValueError(), ValueError(), {"decks": []}]
        progress = Mock()
        with (
            patch.object(mixxx_companion, "installed", return_value=self.binary),
            patch.object(mixxx_companion.time, "sleep") as wait,
        ):
            self.assertIn("Connected", mixxx_companion.connect(["track.wav"], progress))
            wait.assert_called_once_with(0.25)
            progress.assert_called_once_with("Audio ready")
            self.enable.assert_called_once()
            self.assertEqual(self.launch.call_args.args[0], [str(self.binary), "track.wav"])
            self.assertEqual(self.launch.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.state.side_effect = ValueError()
            with self.assertRaisesRegex(ValueError, "starting"):
                mixxx_companion.connect(["replacement.wav"])
            self.launch.assert_called_once()

    def test_existing_instance_exit_and_first_run_deadline(self):
        with patch.object(mixxx_companion, "installed", return_value=self.binary):
            self.running.return_value = True
            with self.assertRaisesRegex(ValueError, "without a responding"):
                mixxx_companion.connect()
            self.launch.assert_not_called()
            self.running.return_value = False
            self.launch.return_value.poll.return_value = 1
            with self.assertRaisesRegex(ValueError, "exited"):
                mixxx_companion.connect()
            self.launch.return_value.poll.return_value = None
            with (
                patch.object(mixxx_companion, "time", SimpleNamespace(monotonic=Mock(side_effect=[5, 18]))),
                self.assertRaisesRegex(ValueError, "first-run prompts"),
            ):
                mixxx_companion.connect()
            self.launch.assert_called_once()

    def test_valid_staged_release_and_frozen_bundle(self):
        key = "a" * 64
        (self.root / "active.json").write_text(json.dumps({"sha256": key}), encoding="utf-8")
        for frozen, folder in ((False, self.root / key), (True, self.root / "mariana-decks")):
            folder.mkdir()
            binary = folder / "mixxx.exe"
            binary.touch()
            (folder / "mariana-decks.json").touch()
            system = SimpleNamespace(frozen=frozen, executable=str(self.root / "Mariana.exe"))
            with self.subTest(frozen=frozen), patch.object(mixxx_companion, "sys", system):
                self.assertEqual(mixxx_companion.installed(), binary)

    def test_bad_stage_record_falls_back_to_manager_and_closes_its_session(self):
        (self.root / "active.json").write_text('{"sha256":"../other"}', encoding="utf-8")
        with (
            patch.object(mixxx_companion, "ToolchainManager") as factory,
            patch.object(mixxx_companion, "_paths"),
        ):
            factory.return_value.resolve.return_value = None
            self.assertIsNone(mixxx_companion.installed())
            factory.return_value.session.close.assert_called_once()
            (self.root / "active.json").write_text(json.dumps({"sha256": "a" * 64}), encoding="utf-8")
            factory.return_value.resolve.return_value = str(self.binary)
            self.assertEqual(mixxx_companion.installed(), self.binary)
        self.platform.return_value = "linux-x64"
        self.assertIsNone(mixxx_companion.installed())
        with self.assertRaisesRegex(ValueError, "Windows x64"):
            mixxx_companion.install(None, None)
        self.platform.side_effect = ToolchainError("unknown platform")
        self.assertIsNone(mixxx_companion.installed())
        with self.assertRaisesRegex(ValueError, "unknown platform"):
            mixxx_companion.install(None, None)

    def test_non_worker_background_staging_and_retry_from_source(self):
        script = self.root / "stage.py"
        script.touch()
        self.paths.resource.return_value = script
        system = SimpleNamespace(platform="win32", executable="test-python")
        with (
            patch.object(mixxx_companion, "sys", system),
            patch.object(mixxx_companion, "installed", return_value=None) as installed,
            patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "stage")) as run,
        ):
            with self.assertRaisesRegex(ValueError, "setup is running"):
                mixxx_companion.require_companion()
            self.job.thread.join(2)
            self.assertIn("Could not stage", self.job.status(private=True))
            run.assert_called_once()
            installed.side_effect = [None, self.binary]
            run.side_effect = None
            self.assertEqual(self.job.start(mixxx_companion.require_companion, grace=2), str(self.binary))
            installed.side_effect = None
            script.unlink()
            with self.assertRaisesRegex(ValueError, "unavailable"):
                mixxx_companion.require_companion()

    def test_release_pin_consent_and_failed_install(self):
        for tag, digest in (("../unsafe", "a" * 64), ("decks-release", "short")):
            with self.assertRaises(ValueError):
                mixxx_companion.DecksRelease(tag, digest).manifest()
        release = mixxx_companion.DecksRelease("decks-test", "f" * 64)
        progress = Mock()
        with (
            patch.object(mixxx_companion, "RELEASE", release),
            patch.object(mixxx_companion, "ToolchainManager") as factory,
            patch.object(mixxx_companion, "_paths"),
        ):
            self.assertIsNone(mixxx_companion.install(Mock(return_value="no"), progress))
            factory.assert_not_called()
            factory.return_value.install.side_effect = OSError("full")
            with self.assertRaisesRegex(ValueError, "installation failed"):
                mixxx_companion.install(Mock(return_value="yes"), progress)
            factory.return_value.session.close.assert_called_once()
            progress.assert_called_once()
