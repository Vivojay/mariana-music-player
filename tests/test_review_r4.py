"""Hardware-independent checks for the isolated, portable review."""

import os
import sys
import threading
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import browser_signin, mixxx_companion, mixxx_deck_controls, studio_jobs, voice_actions


class ReviewFourTests(TestCase):
    def test_firefox_registry_and_executable_are_platform_specific(self):
        root = Path.home()
        with patch.object(browser_signin.shutil, "which", return_value=sys.executable):
            for platform, folder in (("linux", ".mozilla/firefox"), ("darwin", "Library/Application Support/Firefox")):
                executable, registry = browser_signin.firefox_locations(platform)
                self.assertTrue(Path(executable).is_absolute())
                self.assertEqual(registry, root / folder)
            with self.assertRaises(ValueError):
                browser_signin.firefox_locations("unknown")

    def test_only_approved_browser_choices_are_visible(self):
        with patch.object(voice_actions, "models", return_value={}):
            for platform in ("win32", "linux", "darwin"):
                with patch.object(voice_actions.sys, "platform", platform), patch.dict(os.environ, {"MARIANA_REVIEW_FIREFOX": "test"}):
                    status = voice_actions.Assistant().view(None, "a")
                    self.assertTrue(status["guidedSignin"])
                    self.assertFalse(status["guidedEdge"])

    def test_longer_queue_phrases_require_confirmation(self):
        voice, dispatch = voice_actions.Assistant(), Mock()
        for text in ("show my play queue", "list upcoming songs", "what songs are next", "show the play queue"):
            dispatch.reset_mock()
            voice.preview(text, "a")
            dispatch.assert_not_called()
            voice.handle("confirm", None, "a", dispatch)
            voice.handle("confirm", None, "a", dispatch)
            dispatch.assert_called_once_with("queue list")
        for text in ("Shou-Q.", "the garden is blue", "the garden’s blue", "show queue then stop"):
            with self.assertRaises(ValueError):
                voice.preview(text, "a")

    def test_canary_distinguishes_an_interpreter_from_a_model_install(self):
        with patch.object(voice_actions, "_canary_python", return_value=sys.executable), patch.object(
            voice_actions, "find_spec", return_value=None
        ):
            self.assertIn("NeMo is missing", voice_actions.models()["Canary"])

    def test_review_launcher_can_cancel_before_the_next_bridge_read(self):
        job = studio_jobs.StudioJob()
        started, release = threading.Event(), threading.Event()

        def start():
            started.set()
            release.wait(4)
            job.checkpoint()

        with patch.object(studio_jobs, "mixxx", job), patch.object(mixxx_companion, "_local_launcher", start), patch.object(
            mixxx_deck_controls, "state", side_effect=ValueError("missing")
        ) as read:
            job.start(mixxx_companion.connect, grace=0, cancellable=True)
            try:
                self.assertTrue(started.wait(3))
                self.assertEqual(job.activity()["phase"], "launch")
                job.respond(None)
            finally:
                release.set()
                job.thread.join(5)
            self.assertEqual(job.status(), "cancelled")
            read.assert_called_once()

    def test_pending_control_never_prompts_a_repeat_or_starts_another_worker(self):
        job = studio_jobs.StudioJob()
        started, release = threading.Event(), threading.Event()

        def control():
            job.phase("control")
            started.set()
            release.wait(4)
            return "acknowledged"

        with patch.object(studio_jobs, "mixxx", job), patch.object(mixxx_companion, "connect") as probe:
            job.start(control, grace=0)
            try:
                self.assertTrue(started.wait(3))
                with self.assertRaisesRegex(ValueError, "Check dj mixxx jobs") as busy:
                    mixxx_companion.ensure_ready()
                self.assertNotIn("repeat", str(busy.exception))
                probe.assert_not_called()
            finally:
                release.set()
                if job.thread:
                    job.thread.join(5)
            self.assertEqual(job.status(private=True), "acknowledged")
