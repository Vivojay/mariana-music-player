"""Host and controller behavior with slow bridge replies and a redacted mixer."""

import json
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from mariana import dj, external_app_setup, mixxx_control, mixxx_live_load, paired_picture, studio_jobs, studio_view
from mariana.web_session import NativeSession


class MixxxProgressTests(TestCase):
    def setUp(self):
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.enterContext(patch.object(studio_view, "_bridge", studio_view._DeckProbe()))
        self.release = threading.Event()
        self.entered = threading.Event()
        self.addCleanup(self.finish)

    def finish(self):
        self.release.set()
        if self.job.thread:
            self.job.thread.join(2)
            self.assertFalse(self.job.thread.is_alive())

    @staticmethod
    def view():
        return studio_view.studio_view("decks", None, None)

    def test_worker_progress_cancellation_and_private_messages(self):
        def install():
            self.job.checkpoint()
            self.job.phase("install")
            self.job.progress("private host path")
            self.entered.set()
            self.release.wait(4)
            self.job.checkpoint()

        with patch.object(studio_jobs, "monotonic", side_effect=[10, 16.4, 17.4, 18.1]):
            self.job.start(install, grace=0)
            self.assertTrue(self.entered.wait(2))
            self.job.phase("launch")
            self.assertEqual(self.view(), {"decks": [], "setup": "running", "phase": "install",
                                           "seconds": 6, "stopping": False})
            self.assertIn("install · 7 s · private host path", self.job.status(private=True))
            with self.assertRaises(ValueError):
                self.job.phase("private host path")
            self.job.respond()
            self.assertTrue(self.view()["stopping"])
            self.finish()
        self.assertEqual(self.job.status(), "cancelled")

    def test_real_single_request_late_acknowledgement_and_busy_guard(self):
        with socket.socket() as listener, ThreadPoolExecutor() as pool:
            listener.bind(("127.0.0.1", 0))
            listener.settimeout(4)
            listener.listen()
            address = {"port": listener.getsockname()[1], "token": "fixture", "controls": 1}

            def bridge():
                with listener.accept()[0] as client, client.makefile("rb") as incoming:
                    client.settimeout(4)
                    request = json.loads(incoming.readline())
                    self.entered.set()
                    self.release.wait(4)
                    client.sendall(b'{"confirmed":true,"observed":0.5}\n')
                    return request

            reply = pool.submit(bridge)
            with (
                patch.object(mixxx_live_load, "_address", return_value=address),
                patch.object(mixxx_live_load, "monotonic", return_value=10),
            ):
                try:
                    result = mixxx_live_load.live_control(["deck", "B", "volume", "50"])
                    self.assertIn("background", result)
                    self.assertTrue(self.entered.wait(2))
                    self.assertEqual(self.view()["phase"], "control")
                    self.assertIn("Already running", mixxx_live_load.live_control(["deck", "B", "play"]))
                finally:
                    self.finish()
            self.assertEqual(reply.result(timeout=2), {
                "operation": "control", "deck": 2, "action": "volume", "value": 0.5, "token": "fixture",
            })
            self.assertIn("50%", self.job.status(private=True))
            self.assertEqual(self.job.status(), "finished")

    def test_slow_connection_drops_stale_writes_and_resets_deadline(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        address = {"port": 12, "token": "fixture", "controls": 1}
        with (
            patch.object(mixxx_live_load, "_address", return_value=address),
            patch.object(mixxx_live_load.socket, "create_connection", return_value=connection),
            patch.object(mixxx_live_load, "monotonic", side_effect=[5, 6]),
        ):
            try:
                mixxx_live_load.live_control(["record", "start"])
            except ValueError as error:
                self.assertIn("No command was sent", str(error))
            self.finish()
            connection.sendall.assert_not_called()
            self.assertEqual(self.job.status(), "failed")
            self.assertIn("No command was sent", self.job.status(private=True))
            self.assertIsNone(mixxx_live_load._SEND_BY.get())

    def test_available_mixer_controls_and_slots_share_the_deck_probe(self):
        data = {
            "main_gain": 1.8, "main_meter": 0.45, "headphone_gain": 0.5, "headphone_mix": -0.1,
            "main_clipping": 1, "crossfader": -0.5, "recording": 2, "output": "private",
            "effects": [{"unit": 2, "mix": 0.25, "decks": [1, 1, None, 0], "device": "private"}],
            "decks": [{"deck": 1, "path": "private", "title": "private",
                       "hotcues": [{"slot": 1, "status": 1, "label": "private", "position": 150},
                                   {"slot": 2, "status": 0}, {"slot": 8, "status": 2}]}, {"deck": 4}],
        }
        with patch.object(studio_view, "state", return_value=data) as read:
            result = self.view()
            if result.get("probing"):
                self.assertTrue(studio_view._bridge.ready.wait(2))
                result = self.view()
            read.assert_called_once()
        self.assertEqual(result["mixer"], {
            "main_gain": 1.8, "main_meter": 0.45, "headphone_gain": 0.5, "headphone_mix": -0.1,
            "main_clipping": True, "crossfader": -0.5, "recording": "active",
            "effects": [{"unit": 2, "mix": 0.25, "routes": {"1": True, "4": False}}],
        })
        self.assertEqual(result["decks"][0]["cueSlots"], [1, 8])
        self.assertNotIn("private", json.dumps(result))

    def test_unavailable_or_out_of_range_controls_are_omitted(self):
        bad = {
            "main_gain": True, "main_meter": float("nan"), "headphone_gain": 6, "headphone_mix": -2,
            "main_clipping": "true", "crossfader": None, "recording": False,
            "effects": [None, {"unit": True}, {"unit": 2, "mix": -1, "decks": [None]}, {"unit": 7}],
            "decks": [{"deck": 1, "hotcues": [None, {"slot": True, "status": 1}, {"slot": 9, "status": 2}]}],
        }
        decks = studio_view._public_decks(bad)
        self.assertNotIn("cueSlots", decks[0])
        self.assertEqual(studio_view._public_mixer(bad, decks), {})
        bad.update(effects="private", recording=1)
        self.assertEqual(studio_view._public_mixer(bad, decks), {"recording": "starting"})

    def test_mix_levels_keep_zero_and_full_wet_at_valid_endpoints(self):
        for value in (0, 0.0, 0.625, 1, 1.0):
            with self.subTest(value=value):
                data = {"effects": [{"unit": 1, "mix": value}]}
                public = studio_view._public_mixer(data, [])
                self.assertEqual(public, data)
                self.assertIs(type(public["effects"][0]["mix"]), type(value))

    def test_missing_or_invalid_mix_keeps_valid_routes(self):
        decks = [{"deck": 1}, {"deck": 3}]
        expected = {"effects": [{"unit": 2, "routes": {"1": False, "3": True}}]}
        invalid = (None, True, False, "0.5", {}, [], -0.01, 1.01, float("nan"), float("inf"), -float("inf"))
        for fields in [{}, *({"mix": v} for v in invalid)]:
            with self.subTest(fields=fields):
                routed = {"unit": 2, "decks": [0, 1, 1], **fields}
                bare = {"unit": 4, **fields}
                public = studio_view._public_mixer({"effects": [routed, bare]}, decks)
                self.assertEqual(public, expected)
                json.dumps(public, allow_nan=False)

    def test_explicit_setup_submits_without_grace_and_enables_cancellation_immediately(self):
        import main

        with (
            patch.multiple(main, visible=True, IPrint=Mock()),
            patch("mariana.mixxx_companion.connect") as connect,
            patch.object(self.job, "start", return_value="queued") as launch,
        ):
            self.assertEqual(main.dj_command(["mixxx", "setup"]), "queued")
            launch.assert_called_once_with(connect, grace=0, cancellable=True)
            connect.assert_not_called()

    def test_native_external_defaults_to_deferred_discovery(self):
        import main

        session = Mock()
        session.open_external_background.return_value = "background"
        with patch.multiple(main, visible=True, IPrint=Mock(), _DJ_SESSION=session):
            self.assertEqual(main.dj_command(["MiXxX", "External"], native_terminal=True), "background")
            session.open_external_background.assert_called_once_with()
            session.open_external_mixxx.assert_not_called()
            main.dj_command(["mixxx", "external", "foreground"], native_terminal=True)
            session.open_external_mixxx.assert_called_once_with()

    def test_native_and_paired_live_commands_use_bounded_exchange(self):
        import main

        with (
            patch.multiple(main, visible=True, IPrint=Mock()),
            patch("mariana.mixxx_companion.ensure_ready") as ready,
            patch.object(mixxx_live_load, "live_control", return_value="sent") as send,
        ):
            self.assertEqual(main.dj_command(["mixxx", "play", "A"], native_terminal=True), "sent")
            send.assert_called_once_with(["play", "A"])
            with paired_picture.from_controller(object()):
                self.assertEqual(main.dj_command(["mixxx", "fx", "mix", "1", "50"]), "sent")
            self.assertEqual(ready.call_count, 2)
            send.assert_called_with(["fx", "mix", "1", "50"])

    def test_slow_midi_feedback_is_read_on_worker_only(self):
        import main

        def read(_words):
            self.entered.set()
            self.release.wait(4)
            return "MIDI levels"

        with (
            patch.multiple(main, visible=True, IPrint=Mock()),
            patch.object(mixxx_control, "midi_command", side_effect=read) as feedback,
        ):
            self.assertIn("background", main.dj_command(["mixxx", "midi", "status"], native_terminal=True))
            self.assertTrue(self.entered.wait(2))
            self.assertEqual(self.view()["phase"], "feedback")
            self.finish()
            self.assertEqual(self.job.status(private=True), "MIDI levels")
            with paired_picture.from_controller(object()), self.assertRaisesRegex(ValueError, "native terminal"):
                main.dj_command(["mixxx", "midi", "status"], native_terminal=True)
            feedback.assert_called_once_with(["status"])

    def test_paired_console_reads_only_the_approved_redacted_view(self):
        import main

        session = NativeSession(clock=lambda: 10, trusted=True, share_output=True)
        session.library = list
        session.studio_view = lambda key: studio_view.studio_view(key, None, None)
        session.request("pair", session.invite, {"library": True}, [])
        data = {"decks": [{"deck": 1, "track_loaded": 1, "title": "private", "path": "private"}]}
        with (
            patch.multiple(main, visible=True, IPrint=Mock()),
            paired_picture.from_controller(session),
            patch.object(studio_view._bridge, "read", return_value={"decks": studio_view._public_decks(data)}),
            patch("mariana.mixxx_companion.ensure_ready") as ready,
        ):
            result = main.dj_command(["mixxx", "state", "json"])
            self.assertNotIn("private", result)
            self.assertEqual(json.loads(result)["setup"], "idle")
            self.assertIn("paused", main.dj_command(["mixxx", "status"]))
            with self.assertRaisesRegex(ValueError, "Use dj"):
                main.dj_command(["mixxx", "state", "extra"])
            session.review()
            with self.assertRaisesRegex(ValueError, "permissions"):
                main.dj_command(["mixxx", "state"])
            ready.assert_not_called()

    def test_background_midi_wizard_defers_even_first_question_and_supports_decline(self):
        import main

        command = ["mixxx", "midi", "setup", "background"]
        platform = SimpleNamespace(platform="linux")
        with (
            patch.multiple(main, visible=True, IPrint=Mock(), sys=platform),
            patch("mariana.mixxx_setup.setup", return_value="ready") as wizard,
            patch.object(external_app_setup, "find_external_app", return_value="app") as find,
            patch("builtins.input", side_effect=AssertionError("worker cannot use input")),
        ):
            with self.assertRaisesRegex(ValueError, "Windows"):
                main.dj_command(command, native_terminal=True)
            platform.platform = "win32"
            for answer in ("no", "yes"):
                self.assertIn("background", main.dj_command(command, native_terminal=True))
                deadline = time.monotonic() + 2
                while self.job.status() != "waiting" and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertEqual(self.view(), {"setup": "waiting", "decks": []})
                find.assert_not_called()
                wizard.assert_not_called()
                self.job.respond(Mock(return_value=answer))
                self.finish()
                if answer == "no":
                    self.assertEqual(self.job.status(), "cancelled")
            wizard.assert_called_once_with("app", self.job.ask, self.job.progress)
            self.assertEqual(self.job.status(), "finished")

    def test_disposable_host_acceptance_uses_background_discovery_and_reviews_once(self):
        import main
        from tools import check_mixxx_host

        root = Path(self.enterContext(TemporaryDirectory()))
        executable = root / "mixxx"
        executable.touch()
        tracks = [root / "Deck A.wav", root / "Deck B.wav"]
        session = dj.DJSession(root)
        session.decks = {k: Mock(source=p) for k, p in zip("AB", tracks, strict=True)}
        owner, child = Mock(), Mock()
        owner.children.side_effect = [[], [child], [child]]
        child.exe.return_value = str(executable)
        child.cmdline.return_value = [str(executable), *map(str, tracks)]
        child.wait.side_effect = [check_mixxx_host.psutil.TimeoutExpired(5), 0]
        plan = external_app_setup.InstallPlan("mixxx", "APT", "Fixture package")
        before = []
        with (
            patch.multiple(main, visible=True, _DJ_SESSION=session, IPrint=Mock(), process=Mock()),
            patch.object(check_mixxx_host.psutil, "Process", return_value=owner),
            patch.object(external_app_setup, "find_external_app", side_effect=[None, executable]),
            patch.object(external_app_setup, "external_app_install_plan", return_value=plan),
            patch.object(external_app_setup, "install_reviewed_app", return_value=executable) as install,
            patch.object(dj, "find_external_app", return_value=None),
            patch.object(dj, "launch_external_mixxx", return_value="launched") as launch,
            patch.object(session, "status", side_effect=lambda: before.append(self.job.status())),
            patch.object(session, "_transport"),
            patch.dict(os.environ, {"MARIANA_ACCEPTANCE_X_DISPLAY": ":fixture"}),
            patch("builtins.print"),
        ):
            check_mixxx_host.run(root, "APT")
            self.assertEqual(os.environ["DISPLAY"], ":fixture")
        self.assertEqual(before, ["waiting"])
        install.assert_called_once_with(plan, self.job.progress, self.job.ask, {})
        launch.assert_called_once_with(tracks, executable)
        child.terminate.assert_called_once()
