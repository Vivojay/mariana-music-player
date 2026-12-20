"""Test nonblocking standalone discovery and native terminal approval end to end."""

import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import dj, external_app_setup, studio_jobs, studio_view


class DeferredExternalTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.binary = self.root / "mixxx.exe"
        self.session = dj.DJSession(self.root)
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.find = self.enterContext(patch.object(dj, "find_external_app", return_value=None))
        self.plan = self.enterContext(patch.object(external_app_setup, "external_app_install_plan", return_value=(
            external_app_setup.InstallPlan("mixxx", "APT", "Private host package source"))))
        self.install = self.enterContext(patch.object(external_app_setup, "install_reviewed_app", return_value=self.binary))
        self.launch = self.enterContext(patch.object(dj, "launch_external_mixxx", return_value="Opened Mixxx"))
        self.addCleanup(self.stop_worker)

    def stop_worker(self):
        if self.job.thread:
            self.job.respond()
            self.job.thread.join(2)
            self.assertFalse(self.job.thread.is_alive())

    def start_and_wait(self):
        self.assertIn("background", self.session.open_external_background())
        end = time.monotonic() + 2
        while time.monotonic() < end and self.job.status() != "waiting":
            time.sleep(0.005)
        self.assertEqual(self.job.status(), "waiting")
        self.assertEqual(studio_view.studio_view("decks", None, None), {"setup": "waiting", "decks": []})
        self.install.assert_not_called()
        self.launch.assert_not_called()

    def test_approval_is_deferred_and_shown_only_once_on_host(self):
        self.start_and_wait()
        self.assertIn("Already running", self.session.open_external_background())
        reader = Mock(return_value="yes")
        self.job.respond(reader)
        self.job.thread.join(2)
        self.job.respond(reader)
        reader.assert_called_once()
        self.assertIn("Private host package source", reader.call_args.args[0])
        self.install.assert_called_once_with(self.plan.return_value, self.job.progress, self.job.ask, {})
        self.launch.assert_called_once_with([], self.binary)
        self.assertEqual(self.job.status(), "finished")

    def test_slow_discovery_shares_one_job_without_holding_the_deck_lock(self):
        release = threading.Event()

        def find(_):
            release.wait(3)
            return self.binary

        self.find.side_effect = find
        try:
            self.assertIn("background", self.session.open_external_background())
            self.assertIn("Already running", self.session.open_external_background())
            self.session.command(["crossfade", "50"])
            self.assertEqual(self.session.crossfader, 0.5)
            self.assertIn("requested", self.job.respond())
        finally:
            release.set()
            self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        self.plan.assert_not_called()
        self.launch.assert_not_called()
        self.session.open_external_background()
        self.job.thread.join(2)
        self.launch.assert_called_once_with([], self.binary)

    def test_declining_default_or_fallback_setup_never_launches(self):
        self.start_and_wait()
        self.job.respond(lambda _: "no")
        self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        self.assertIn("cancelled", self.job.status(private=True))
        self.start_and_wait()
        self.install.return_value = None
        self.job.respond(lambda _: "yes")
        self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        self.assertIn("cancelled", self.job.status(private=True))
        self.launch.assert_not_called()

    def test_local_track_replacement_during_source_review_never_triggers_a_stale_handoff(self):
        self.session.decks["A"] = Mock()
        self.start_and_wait()
        self.session.decks["A"] = Mock()
        self.job.respond(lambda _: "yes")
        self.job.thread.join(2)
        self.assertIn("tracks changed", self.job.status(private=True))
        self.launch.assert_not_called()
        self.session.recording = Mock()
        with self.assertRaisesRegex(ValueError, "recording"):
            self.session.open_external_background()
        self.find.assert_called_once()
