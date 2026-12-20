"""Exercise setup and controller timing without a microphone, installer or socket."""

import subprocess
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_setup, studio_jobs, studio_view
from mariana.dj import DJSession


class BackgroundSetupTests(TestCase):
    def setUp(self):
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.enterContext(patch.object(studio_view, "_bridge", studio_view._DeckProbe()))

    def test_first_automatic_staging_returns_immediately_and_can_be_cancelled(self):
        from mariana import mixxx_companion as companion

        self.enterContext(patch.object(companion, "installed", return_value=None))
        self.enterContext(patch.object(companion.sys, "platform", "win32"))
        self.enterContext(patch.object(companion, "platform_key", return_value="win32-x64"))
        self.enterContext(patch.object(companion, "runtime_paths")).return_value.resource.return_value.is_file.return_value = True
        start = self.enterContext(patch.object(self.job, "start"))
        with self.assertRaisesRegex(ValueError, "setup is running"):
            companion.require_companion()
        start.assert_called_once_with(companion.require_companion, grace=0, cancellable=True)

    def test_cancel_before_first_checkpoint_is_remembered(self):
        release = threading.Event()
        install = Mock()

        def pending():
            release.wait(2)
            self.job.checkpoint()
            install()

        self.assertIn("background", self.job.start(pending, grace=0, cancellable=True))
        self.assertIn("Cancellation requested", self.job.respond(None))
        release.set()
        self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        install.assert_not_called()

    def wait_for_question(self):
        deadline = time.monotonic() + 2
        while self.job.status() != "waiting" and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(self.job.status(), "waiting")

    def test_only_host_reader_receives_prompt_and_can_resume_setup(self):
        def install():
            self.job.progress("private path")
            answer = self.job.ask("Confirm private source? ", timeout=3)
            return "installed" if answer == "yes" else "declined"

        self.assertIn("background", self.job.start(install))
        self.wait_for_question()
        self.assertIn("continue", self.job.status(private=True))
        with patch.object(studio_view, "state") as probe:
            self.assertEqual(studio_view.studio_view("decks", None, None), {"decks": [], "setup": "waiting"})
            probe.assert_not_called()
        self.assertEqual(self.job.start(Mock()), "Already running.")
        reader = Mock(return_value="yes")
        self.job.respond(reader)
        reader.assert_called_once_with("Confirm private source? ")
        self.job.thread.join(2)
        self.assertEqual(self.job.status(private=True), "installed")
        self.assertEqual(self.job.status(), "finished")
        self.job.respond(reader)
        reader.assert_called_once()

    def test_a_completed_question_never_reopens_a_host_prompt(self):
        for reply in ("yes", None):
            with self.subTest(reply=reply):
                job = studio_jobs.StudioJob()
                job.state = "running"
                job._phase = "install"
                job.question = studio_jobs._Question("A private host prompt")
                self.assertEqual(job.activity(), {"setup": "waiting"})
                job.respond((lambda _, value=reply: value) if reply else None)
                self.assertEqual(job.status(), "running")
                self.assertEqual(job.activity()["setup"], job.public_status()["state"])
                self.assertEqual(job.activity()["stopping"], reply is None)
                self.assertNotIn("private", str(job.public_status()))

    def test_cancel_and_expiration_abort_even_optional_steps(self):
        side_effect = Mock()

        def install(timeout):
            self.job.ask("Change language?", timeout=timeout)
            side_effect()

        self.job.start(lambda: install(3))
        self.wait_for_question()
        self.job.respond()
        self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        self.job.start(lambda: install(0))
        self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        side_effect.assert_not_called()
        self.assertEqual(self.job.start(lambda: "retry", grace=2), "retry")

    def test_retry_after_terminal_adapter_error_unblocks_worker(self):
        replies = []
        self.job.start(lambda: replies.append(self.job.ask("private", timeout=2)), grace=0)
        try:
            self.wait_for_question()
            with self.assertRaisesRegex(RuntimeError, "adapter"):
                self.job.respond(Mock(side_effect=RuntimeError("adapter")))
            self.assertEqual(self.job.public_status()["state"], "waiting")
            self.assertIn("Decision sent", self.job.respond(lambda _: "yes"))
        finally:
            self.job.respond()
            self.job.thread.join(3)
        self.assertEqual(replies, ["yes"])
        self.assertEqual(self.job.status(), "finished")

    def test_controller_shows_immediate_stop_before_setup_obtains_its_first_phase(self):
        resume = threading.Event()

        def worker():
            resume.wait(2)
            self.job.checkpoint()

        self.job.start(worker, grace=0, cancellable=True)
        try:
            self.job.respond()
            self.assertEqual(studio_view.studio_view("decks", None, None),
                             {"setup": "running", "stopping": True, "decks": []})
        finally:
            resume.set()
            self.job.thread.join(3)
        self.assertEqual(self.job.status(), "cancelled")

    def test_native_midi_helper_never_uses_console_input(self):
        with patch.object(subprocess, "run") as run:
            mixxx_setup._run(["test"], timeout=2)
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)

    def test_background_probe_shares_slow_reads_and_filters_fields(self):
        release = threading.Event()

        def delayed():
            release.wait(4)
            return {"decks": [{"deck": 3, "bpm": 120, "path": "hidden", "volume": float("nan")}]}

        with patch.object(studio_view, "state", side_effect=delayed) as probe:
            try:
                for _ in range(2):
                    self.assertEqual(studio_view.studio_view("decks", None, None),
                                     {"decks": [], "setup": "idle", "probing": True})
                self.assertEqual(probe.call_count, 1)
            finally:
                release.set()
            self.assertTrue(studio_view._bridge.ready.wait(2))
            rows = studio_view.studio_view("decks", None, None)["decks"]
            self.assertEqual(rows, [{"deck": 3, "bpm": 120, "playing": False,
                                     "track_loaded": False, "loop_enabled": False}])
            self.assertEqual(probe.call_count, 1)

    def test_bad_probe_does_not_latch_or_block_retry(self):
        with patch.object(studio_view, "state", side_effect=[ValueError("secret"), {"decks": [{"deck": 1}]}]):
            self.assertEqual(studio_view.studio_view("decks", None, None)["decks"], [])
            self.assertEqual(studio_view.studio_view("decks", None, None)["decks"][0]["deck"], 1)

    def test_handoff_never_blocks_status_or_queues_stale_edits(self):
        session = DJSession(Path(self.enterContext(TemporaryDirectory())))
        started = threading.Event()
        resume = threading.Event()

        def launch(_sources, _executable):
            started.set()
            resume.wait(3)
            return "ready"

        worker = threading.Thread(target=session._handoff, args=(launch, None))
        worker.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertIn("empty", session.command(["status"]))
            with self.assertRaisesRegex(ValueError, "busy"):
                session.command(["crossfade", "70"])
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        session.command(["crossfade", "70"])
        self.assertEqual(session.crossfader, 0.7)
