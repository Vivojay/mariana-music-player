"""Exercise setup failure, cancellation and retry paths without a native device."""

import os
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_audio, mixxx_companion, mixxx_control, mixxx_deck_controls, mixxx_setup, studio_jobs

PORT = mixxx_control.PORT_NAME


class SetupResumptionTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))

    def test_running_task_cancels_after_step_before_next_side_effect_then_retries(self):
        entered = threading.Event()
        finish = threading.Event()
        launch = Mock()

        def package(*_args, **_kwargs):
            entered.set()
            finish.wait(3)

        def install():
            mixxx_setup._run(["example"], timeout=1)
            launch()

        with patch.object(mixxx_setup.subprocess, "run", side_effect=package):
            self.job.start(install, grace=0)
            try:
                self.assertTrue(entered.wait(2))
                self.assertIn("requested", self.job.respond())
                self.assertIn("requested", self.job.respond())
                self.assertIn("requested", self.job.status(private=True))
                self.assertEqual(self.job.status(), "running")
                self.assertIn("Already running", self.job.start(launch))
            finally:
                finish.set()
                self.job.thread.join(2)
        launch.assert_not_called()
        self.assertEqual(self.job.status(), "cancelled")
        self.assertEqual(self.job.start(lambda: self.job.checkpoint() or "ready", grace=2), "ready")

    def test_cancel_during_poll_never_advances_to_confirmation(self):
        def probe():
            self.job.respond()
            return PORT

        self.job.start(lambda: mixxx_setup._wait_for(probe, 2), grace=2)
        self.assertEqual(self.job.status(), "cancelled")

        def late_prompt():
            self.job.checkpoint()
            self.job.respond()
            self.job.ask("Should not be published", timeout=0.01)

        self.job.start(late_prompt, grace=2)
        self.assertEqual(self.job.status(), "cancelled")
        self.assertIsNone(self.job.question)

    def test_staging_has_a_deadline_and_cannot_steal_input(self):
        script = self.home / "stage.py"
        script.touch()
        paths = Mock()
        paths.resource.return_value = script
        with (
            patch.object(mixxx_companion, "installed", return_value=None),
            patch.object(mixxx_companion, "sys", SimpleNamespace(platform="win32", executable="test-python")),
            patch.object(mixxx_companion, "runtime_paths", return_value=paths),
            patch.object(mixxx_companion, "platform_key", return_value="win32-x64"),
            patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("stage", 900)) as run,
            self.assertRaisesRegex(ValueError, "timed out"),
        ):
            self.job.start(mixxx_companion.require_companion, grace=2)
        self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(run.call_args.kwargs["timeout"], 900)
        self.assertEqual(self.job.status(), "failed")

    def test_cancellation_during_launch_check_keeps_existing_process(self):
        pending = Mock()
        pending.poll.return_value = None

        def decline():
            self.job.respond()
            raise ValueError("offline")

        with (
            patch.object(mixxx_companion, "_pending", pending),
            patch.object(mixxx_companion, "require_companion", return_value=self.home / "mixxx.exe"),
            patch.object(mixxx_deck_controls, "state", side_effect=decline),
            patch.object(subprocess, "Popen") as start,
        ):
            self.job.start(mixxx_companion.connect, grace=2)
        self.assertEqual(self.job.status(), "cancelled")
        pending.terminate.assert_not_called()
        start.assert_not_called()

    def test_mapping_pair_conflict_and_retry(self):
        folder = self.home / "Mixxx" / "controllers"
        folder.mkdir(parents=True)
        custom = folder / "Mariana-Mixxx.js"
        custom.write_bytes(b"my edits")
        with patch.object(mixxx_control, "os", SimpleNamespace(name="nt", environ={"LOCALAPPDATA": str(self.home)})):
            with self.assertRaisesRegex(ValueError, "mapping differs"):
                mixxx_control._install_mapping()
            self.assertEqual(list(folder.iterdir()), [custom])
            self.assertEqual(custom.read_bytes(), b"my edits")
            custom.rename(folder / "saved.js")
            for _ in range(2):
                self.assertEqual(mixxx_control._install_mapping(), folder)
                for name, data in mixxx_control._mapping().items():
                    self.assertEqual((folder / name).read_bytes(), data)

    def test_confirmation_and_process_failure(self):
        with self.assertRaisesRegex(ValueError, "interactive"):
            mixxx_setup._ask(None, "open")
        for err in (EOFError, KeyboardInterrupt):
            self.assertFalse(mixxx_setup._ask(Mock(side_effect=err), "open"))
        with (
            patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("example", 10)),
            self.assertRaisesRegex(ValueError, "timed out"),
        ):
            mixxx_setup._run(["example"], timeout=10, capture=True)

    def test_missing_backend_explicitly_requires_interactive_approval(self):
        for frozen, answer, retry, rc, message in (
            (True, "yes", None, 0, "build"),
            (False, "no", None, 0, None),
            (False, "yes", None, 1, "installation failed"),
            (False, "yes", ImportError, 0, "Restart"),
            (False, "yes", object(), 0, None),
        ):
            read = Mock(return_value=answer)
            importer = Mock(side_effect=[ImportError, retry])
            with (
                self.subTest(frozen=frozen, answer=answer, rc=rc, message=message),
                patch.object(mixxx_setup, "sys", SimpleNamespace(frozen=frozen, executable="py")),
                patch.object(mixxx_setup, "importlib", SimpleNamespace(import_module=importer, invalidate_caches=Mock())),
                patch.object(mixxx_setup, "_run", return_value=SimpleNamespace(returncode=rc)) as run,
            ):
                if message:
                    with self.assertRaisesRegex(ValueError, message):
                        mixxx_setup._ensure_backend(read, Mock())
                else:
                    self.assertEqual(mixxx_setup._ensure_backend(read, Mock()), answer == "yes")
                if frozen or answer == "no":
                    run.assert_not_called()
                else:
                    run.assert_called_once_with(["py", "-m", "pip", "install", "python-rtmidi==1.5.8"], timeout=240)
        with (
            patch.object(mixxx_setup, "importlib", SimpleNamespace(import_module=Mock(side_effect=OSError))),
            self.assertRaisesRegex(ValueError, "Repair"),
        ):
            mixxx_setup._ensure_backend(None, None)

    def test_hardware_without_unique_duplex_port(self):
        backend = SimpleNamespace(
            MidiIn=lambda: SimpleNamespace(get_ports=lambda: [PORT]),
            MidiOut=lambda: SimpleNamespace(get_ports=list),
        )
        with patch.dict(sys.modules, {"rtmidi": backend}):
            self.assertTrue(mixxx_setup._ensure_backend(None, None))
            self.assertIsNone(mixxx_setup._ports())

    def test_discovery_paths(self):
        exe = self.home / "Programs" / "loopMIDI" / "loopMIDI.exe"
        exe.parent.mkdir(parents=True)
        with (
            patch.object(mixxx_setup.shutil, "which", side_effect=[str(exe), None, None]),
            patch.object(mixxx_setup, "os", SimpleNamespace(environ={"LOCALAPPDATA": str(self.home)})),
        ):
            self.assertEqual(mixxx_setup._loopmidi_executable(), exe)
            self.assertIsNone(mixxx_setup._loopmidi_executable())
            exe.touch()
            self.assertEqual(mixxx_setup._loopmidi_executable(), exe)

    def test_windows_port_creation_fallback_requires_approval(self):
        for winget, answer, found, message in (
            (None, "yes", None, "unavailable"),
            ("winget", "no", None, None),
            ("winget", "yes", None, "code 7"),
            ("winget", "yes", PORT, None),
        ):
            with (
                self.subTest(winget=winget, answer=answer, found=found),
                patch.object(mixxx_setup, "_ports", side_effect=[None, found]),
                patch.object(mixxx_setup.shutil, "which", side_effect=["midi", winget]),
                patch.object(mixxx_setup, "_wait_for", return_value=None),
                patch.object(mixxx_setup, "_loopmidi_executable", return_value=None),
                patch.object(mixxx_setup, "_run", side_effect=[
                    SimpleNamespace(returncode=0, stdout="--save-to-config"), SimpleNamespace(returncode=0),
                    SimpleNamespace(returncode=7),
                ]) as run,
            ):
                read = Mock(side_effect=["yes", answer])
                if message:
                    with self.assertRaisesRegex(ValueError, message):
                        mixxx_setup._ensure_port(read, Mock())
                else:
                    self.assertEqual(mixxx_setup._ensure_port(read, Mock()), found)
                self.assertEqual(run.call_count, 3 if winget and answer == "yes" else 2)

    def test_manual_loopmidi_port_retries(self):
        for polls, answer, expected in (([PORT], "", PORT), ([None], "no", None), ([None, PORT], "yes", PORT),
                                        ([None, None], "yes", "fail")):
            with (
                self.subTest(polls=polls, answer=answer),
                patch.object(mixxx_setup, "_ports", return_value=None),
                patch.object(mixxx_setup.shutil, "which", return_value=None),
                patch.object(mixxx_setup, "_loopmidi_executable", return_value=self.home / "loopMIDI.exe"),
                patch.object(mixxx_setup, "_wait_for", side_effect=polls),
                patch.object(subprocess, "Popen") as launch,
            ):
                if expected == "fail":
                    with self.assertRaisesRegex(ValueError, "unique"):
                        mixxx_setup._ensure_port(Mock(return_value=answer), Mock())
                else:
                    self.assertEqual(mixxx_setup._ensure_port(Mock(return_value=answer), Mock()), expected)
                self.assertEqual(launch.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_bridge_polling_and_tasklist(self):
        with patch.object(mixxx_setup.time, "sleep") as sleep:
            self.assertEqual(mixxx_setup._wait_for(Mock(side_effect=[None, PORT]), 5), PORT)
            self.assertFalse(mixxx_setup._wait_for(lambda: False, 0))
            sleep.assert_called_once_with(0.25)
        with patch.object(mixxx_setup, "_run", side_effect=[
            SimpleNamespace(returncode=0, stdout='\n"Other.exe","1"\n"MiXxX.exe","9"'),
            SimpleNamespace(returncode=0, stdout="INFO: nothing"),
            SimpleNamespace(returncode=1),
        ]):
            self.assertTrue(mixxx_setup._mixxx_running(Path("mixxx.exe")))
            self.assertFalse(mixxx_setup._mixxx_running(Path("mixxx.exe")))
            with self.assertRaisesRegex(ValueError, "determine"):
                mixxx_setup._mixxx_running(Path("mixxx.exe"))

    def test_configuration_race_and_repeated_install_preserve_oldest_backup(self):
        config = self.home / "mixxx.cfg"
        mapping = self.home / "mapping.xml"
        config.write_text("[Config]\nLocale hi_IN\n", encoding="utf-8")
        original = config.read_bytes()
        with (
            patch.object(Path, "read_bytes", side_effect=[original, b"user edit"]),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            mixxx_setup._enable_controller(config, PORT, mapping)
        self.assertEqual(list(self.home.iterdir()), [config])
        mixxx_setup._enable_controller(config, PORT, mapping)
        mixxx_setup._enable_controller(config, PORT, mapping, english=True)
        self.assertEqual((self.home / "mixxx.cfg.mariana-backup").read_bytes(), original)
        self.assertIn(b"Locale en_US", config.read_bytes())

    def test_early_platform_and_backend_checks(self):
        with patch.object(mixxx_setup, "os", SimpleNamespace(name="posix")), self.assertRaisesRegex(ValueError, "Windows"):
            mixxx_setup.setup("app", None, None)
        with patch.object(mixxx_setup, "os", SimpleNamespace(name="nt")):
            with self.assertRaisesRegex(ValueError, "installed"):
                mixxx_setup.setup(None, None, None)
            with patch.object(mixxx_setup, "_ensure_backend", return_value=False):
                self.assertIn("paused", mixxx_setup.setup("app", None, None))

    def _wizard(self):
        self.enterContext(patch.object(mixxx_setup, "os", SimpleNamespace(
            name="nt", SEEK_END=os.SEEK_END, replace=os.replace)))
        self.enterContext(patch.object(mixxx_setup, "_ensure_backend", return_value=True))
        self.enterContext(patch.object(mixxx_setup, "_ensure_port", return_value=PORT))
        self.enterContext(patch.object(mixxx_control, "_install_mapping", return_value=self.home / "controllers"))
        self.enterContext(patch.object(mixxx_audio, "prepare_followed_launch", return_value="Ready"))
        self.exchange = self.enterContext(patch.object(mixxx_control, "_exchange", side_effect=ValueError("offline")))
        self.running = self.enterContext(patch.object(mixxx_setup, "_mixxx_running", return_value=False))
        self.launch = self.enterContext(patch.object(subprocess, "Popen"))
        self.config = self.home / "mixxx.cfg"

    def test_first_run_must_finish_before_edit(self):
        self._wizard()
        self.assertIn("paused", mixxx_setup.setup("app", Mock(return_value="no"), Mock()))
        self.launch.assert_not_called()
        self.assertIn("paused", mixxx_setup.setup("app", Mock(side_effect=["yes", "no"]), Mock()))
        self.launch.assert_called_once()
        with self.assertRaisesRegex(ValueError, "must be closed"):
            mixxx_setup.setup("app", Mock(return_value="yes"), Mock())
        self.assertFalse(self.config.exists())

    def test_review_cannot_replace_a_newer_file_or_edit_a_running_instance(self):
        self._wizard()
        self.config.write_bytes(b"initial")
        self.assertIn("paused", mixxx_setup.setup("app", Mock(return_value="no"), Mock()))

        def edit(_):
            self.config.write_bytes(b"latest")
            return "yes"

        with self.assertRaisesRegex(ValueError, "during review"):
            mixxx_setup.setup("app", edit, Mock())
        self.running.side_effect = [False, False, True]
        with self.assertRaisesRegex(ValueError, "during review"):
            mixxx_setup.setup("app", Mock(return_value="yes"), Mock())
        self.assertEqual(self.config.read_bytes(), b"latest")
        self.launch.assert_not_called()

    def test_feedback_success_and_unresponsive_fallback(self):
        self._wizard()
        self.config.write_bytes(b"initial")
        self.exchange.side_effect = [ValueError(), ValueError(), {20: 1}]

        def poll(probe, _):
            self.assertFalse(probe())
            return probe()

        with patch.object(mixxx_setup, "_wait_for", side_effect=poll):
            self.assertIn("connected", mixxx_setup.setup("app", Mock(return_value="yes"), Mock()))
        self.exchange.side_effect = ValueError()
        with patch.object(mixxx_setup, "_wait_for", return_value=False):
            read = Mock(side_effect=["yes", "no", "no", "no"])
            self.assertIn("yet to confirm", mixxx_setup.setup("app", read, Mock()))
