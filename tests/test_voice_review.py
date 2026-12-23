"""Exercise the same preview and confirmation path used for microphone results."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana.voice_actions import Assistant


class VoiceReviewTests(TestCase):
    def setUp(self):
        self.now = 10.
        self.voice = Assistant(clock=lambda: self.now)
        self.execute = Mock()
        self.enterContext(patch("mariana.voice_actions.models", return_value={}))

    def confirm(self, occurrence="first", serial=None):
        return self.voice.handle("confirm", None, occurrence, self.execute, preview_id=serial)

    def test_wake_words_punctuation_and_numeric_phrases_remain_one_use(self):
        for request, action in (
            ("Hey, Jarvis, please select caption track 32!", "captions select 32"),
            ("hey mariana show clip marks", "clip status"),
            ("Jarvis, check microphone ducking", "duck status"),
            ("check youtube profile", "youtube auth status"),
            ("Please enable microphone ducking.", "duck on"),
            ("stop microphone ducking", "duck off"),
            ("Hey Jarvis, what song is this?", "now"),
            ("select caption track twenty-one", "captions select 21"),
        ):
            self.execute.reset_mock()
            self.voice.preview(request, "first")
            view = self.voice.view(None, "first")
            self.assertEqual(view["action"], action)
            self.execute.assert_not_called()
            self.confirm(serial=str(view["previewId"]))
            self.confirm()
            self.execute.assert_called_once_with(action)

    def test_ambiguous_requests_discard_any_previous_preview(self):
        for text in ("hey jarvis please please pause", "hey mariana jarvis pause", "caption track 1 and next",
                     "please youtube auth clear", "select caption track 33", "select caption track zero",
                     "hey jarvis open video; stop", "please forget browser", "open youtube and sign in"):
            self.voice.preview("pause", "first")
            with self.assertRaises(ValueError):
                self.voice.preview(text, "first")
            self.confirm()
        self.execute.assert_not_called()

    def test_stale_or_cancelled_requests_are_never_dispatched(self):
        self.voice.preview("select caption track 1", "first")
        with self.assertRaises(ValueError):
            self.confirm("other")
        self.voice.preview("show video status", "first")
        self.now += 30
        with self.assertRaises(ValueError):
            self.confirm()
        self.voice.preview("please show subtitles", "first")
        self.voice.handle("cancel", None, None, None)
        self.confirm()
        self.execute.assert_not_called()


class YouTubeConsentTests(TestCase):
    def test_visible_sign_in_requires_consent_and_forgetting_restores_anonymous_access(self):
        import main

        root = Path(self.enterContext(TemporaryDirectory()))
        firefox = root / "Mozilla/Firefox"
        folder = firefox / "Profiles/review"
        folder.mkdir(parents=True)
        (firefox / "profiles.ini").write_text(
            "[Profile0]\nName=review\nPath=Profiles/review\nIsRelative=1\nDefault=1\n", encoding="utf-8",
        )
        browser = root / "Mozilla Firefox/firefox.exe"
        browser.parent.mkdir()
        browser.touch()
        launch = Mock()
        resolve = Mock(return_value={"url": "https://private.invalid/temporary", "title": "Sample"})
        confirm = Mock(side_effect=[False, True, False, True, True])
        output = Mock()
        self.enterContext(patch.dict(os.environ, {"APPDATA": str(root), "ProgramFiles": str(root)}))
        self.enterContext(patch.multiple(
            main, sys=SimpleNamespace(platform="win32"), sp=SimpleNamespace(Popen=launch),
            SETTINGS={}, FOCUS_MODE=Mock(), visible=True, YT_query=Mock(), vas=Mock(), IPrint=output,
            save_user_settings=Mock(), resolve_stream=resolve, _confirm_action=confirm,
        ))
        auth = main.youtube_auth_command
        failure = ValueError("Login required")
        url = "https://www.youtube.com/watch?v=abcdefghijk"
        auth(["set", "firefox:review"])
        self.assertFalse(main._offer_youtube_signin(failure, native_terminal=False))
        self.assertFalse(main._offer_youtube_signin(ValueError("429 login required"), native_terminal=True))
        confirm.assert_not_called()
        self.assertFalse(main._offer_youtube_signin(failure, native_terminal=True))
        launch.assert_not_called()
        self.assertFalse(main._offer_youtube_signin(failure, native_terminal=True))
        launch.assert_called_once_with([str(browser), "--profile", str(folder.resolve()), "--new-window",
                                        "https://www.youtube.com/"])
        resolve.assert_not_called()
        self.assertTrue(main._offer_youtube_signin(failure, native_terminal=True))
        self.assertEqual(launch.call_count, 2)
        auth(["test", url])
        resolve.assert_called_once_with(url, browser_profile="firefox:" + str(folder.resolve()))
        auth(["clear"])
        auth(["test", url])
        resolve.assert_called_with(url, browser_profile=None)
        self.assertNotIn("private.invalid", str(output.call_args_list))
        self.assertNotIn(str(folder), str(output.call_args_list))

    def test_guided_firefox_on_posix_uses_only_the_private_review_folder(self):
        import main

        registry = Path(self.enterContext(TemporaryDirectory()))
        private = registry / "Profiles/preview"
        private.mkdir(parents=True)
        second = registry / "Profiles/other"
        second.mkdir()
        (registry / "profiles.ini").write_text(
            "[Profile0]\nName=preview\nPath=Profiles/preview\nIsRelative=1\nDefault=1\n", encoding="utf8",
        )
        self.enterContext(patch.dict(os.environ, {"MARIANA_REVIEW_FIREFOX": str(private)}))
        self.enterContext(patch("mariana.browser_signin.firefox_locations", return_value=("firefox", registry)))
        for system in ("linux", "darwin"):
            launch = Mock()
            with patch.multiple(main, sys=SimpleNamespace(platform=system), sp=SimpleNamespace(Popen=launch)):
                with self.assertRaises(ValueError):
                    main._open_youtube_signin("edge")
                with self.assertRaises(ValueError):
                    main._open_youtube_signin("firefox:" + str(second.absolute()))
                launch.assert_not_called()
                self.assertEqual(main._open_youtube_signin("firefox"), "firefox:" + str(private.resolve()))
                launch.assert_called_once_with(["firefox", "--no-remote", "--profile", str(private.resolve()),
                                                "--new-window", "https://www.youtube.com/"])
