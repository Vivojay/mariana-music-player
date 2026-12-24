"""R3 host behavior with real loopback IPC and offline voice fixtures."""
import json
import os
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_companion as companion
from mariana import mixxx_deck_controls as controls
from mariana import mixxx_live_load as link
from mariana import speech_capture as capture
from mariana import studio_jobs, transcription
from mariana.voice_actions import Assistant


class ReadinessTests(TestCase):
    def setUp(self):
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.enterContext(patch.object(link, "_recent", None))
        self.enterContext(patch.object(companion, "_local_launcher", None))
        self.address = {"port": 1, "token": "private", "controls": 1}
        self.enterContext(patch.object(link, "_address", return_value=self.address))
        self.addCleanup(self.finish)

    def finish(self):
        if self.job.thread:
            self.job.thread.join(3)
            self.assertFalse(self.job.active())

    def test_slow_bridge_on_off_and_no_repeated_probe(self):
        with socket.socket() as server, ThreadPoolExecutor() as executor:
            server.bind(("127.0.0.1", 0))
            server.settimeout(2)
            server.listen()
            self.address["port"] = server.getsockname()[1]

            def serve():
                seen = []
                for delay in (.188, .062, .016):
                    with server.accept()[0] as peer, peer.makefile("rb") as stream:
                        peer.settimeout(2)
                        data = json.loads(stream.readline())
                        seen.append(data.get("action", data["operation"]))
                        time.sleep(delay)
                        result = ({"decks": [{"deck": 1}]} if data["operation"] == "state" else
                                  {"confirmed": True, "observed": data["value"]})
                        peer.sendall(json.dumps(result).encode() + b"\n")
                return seen

            task = executor.submit(serve)
            for value in ("on", "off"):
                companion.ensure_ready()
                self.assertEqual(link.live_control(["deck", "A", "pfl", value]), f"Mixxx deck A pfl: {value}")
            self.assertEqual(task.result(3), ["state", "pfl", "pfl"])

    def test_rotation_and_expiry_invalidate_prior_probe(self):
        with patch.object(link, "_exchange", return_value={"decks": [{"deck": 1}]}):
            controls.state()
        self.assertTrue(link.recently_connected())
        self.address["token"] = "new"
        self.assertFalse(link.recently_connected())
        self.address["token"] = "private"
        with patch.object(link, "_recent", (1, "private", time.monotonic() - 35)):
            self.assertFalse(link.recently_connected())

    def test_disconnect_clears_success_and_does_not_retry(self):
        with patch.object(link, "_exchange", side_effect=[{"decks": [{"deck": 1}]}, ValueError("offline")]) as io:
            controls.state()
            with self.assertRaisesRegex(ValueError, "offline"):
                controls.command(["deck", "A", "pfl", "on"])
            self.assertFalse(link.recently_connected())
            self.assertEqual(io.call_count, 2)

    def test_changed_session_never_receives_write(self):
        with patch.object(link, "_exchange") as send:
            with self.assertRaisesRegex(ValueError, "changed"):
                link.live_control(["deck", "A", "pfl", "on"], expected=(1, "old"))
            send.assert_not_called()
            self.assertIsNone(link._EXPECTED.get())

    def test_slow_socket_prevents_a_late_write(self):
        with (
            patch.object(link.socket, "create_connection") as opened,
            patch.object(link, "monotonic", side_effect=[1, 2]),
            self.assertRaisesRegex(ValueError, "No command was sent"),
        ):
            link.live_control(["deck", "A", "pfl", "on"])
        opened.return_value.__enter__.return_value.sendall.assert_not_called()
        self.assertIsNone(link._SEND_BY.get())

    def test_private_relaunch_never_calls_repository_stager(self):
        launcher = Mock()
        companion.set_local_launcher(launcher)
        with (
            patch.object(controls, "state", side_effect=[ValueError("closed"), {"decks": []}]),
            patch.object(companion, "require_companion") as stage,
        ):
            companion.ensure_ready()
            launcher.assert_called_once_with()
            stage.assert_not_called()

    def test_background_start_never_queues_an_action(self):
        with patch.object(self.job, "start", return_value="Running in the background.") as start:
            with self.assertRaisesRegex(ValueError, "setup is running"):
                companion.ensure_ready()
            start.assert_called_once_with(companion.connect, grace=.50, cancellable=True)


class RecognitionTests(TestCase):
    def test_grammar_reuses_model_only_and_omits_unsupported_words(self):
        model = Mock()
        model.vosk_model_find_word.side_effect = lambda word: -1 if word == "lyrics" else 10
        vosk = SimpleNamespace(Model=Mock(return_value=model), KaldiRecognizer=Mock(side_effect=lambda *_: Mock()))
        self.addCleanup(capture._command_model.cache_clear)
        with TemporaryDirectory() as folder, patch.dict(sys.modules, {"vosk": vosk}):
            first = capture.local_recognizer(folder, commands=True)
            second = capture.local_recognizer(folder, commands=True)
            self.assertIsNot(first, second)
            self.assertEqual(vosk.Model.call_count, 1)
            grammar = json.loads(vosk.KaldiRecognizer.call_args.args[2])
            self.assertIn("[unk]", grammar)
            self.assertIn("show queue", grammar)
            self.assertNotIn("show lyrics", grammar)
            capture.local_recognizer(folder)
            self.assertEqual(len(vosk.KaldiRecognizer.call_args.args), 2)

    def test_zero_is_a_word_id_but_invalid_ids_never_authorize_phrases(self):
        model = Mock()
        vosk = SimpleNamespace(Model=Mock(return_value=model), KaldiRecognizer=Mock())
        self.addCleanup(capture._command_model.cache_clear)
        with TemporaryDirectory() as folder, patch.dict(sys.modules, {"vosk": vosk}):
            for invalid in (None, False, "1", -1, 1.5):
                with self.subTest(invalid=invalid):
                    model.vosk_model_find_word.side_effect = lambda word, bad=invalid: bad if word == "lyrics" else 0
                    capture.local_recognizer(folder, commands=True)
                    grammar = json.loads(vosk.KaldiRecognizer.call_args.args[2])
                    self.assertIn("show queue", grammar)
                    self.assertNotIn("show lyrics", grammar)
                    self.assertIn("[unk]", grammar)

    def test_whisper_hints_apply_only_to_commands(self):
        def example(cmd, **kwargs):
            out = Path(cmd[cmd.index("-of") + 1]).with_suffix(".json")
            out.write_text('{"transcription":[{"offsets":{"from":0,"to":400},"text":"Show queue."}]}')
        with TemporaryDirectory() as folder, patch.object(transcription, "_run", side_effect=example) as run:
            wav = Path(folder) / "voice.wav"
            cfg = ("whisper-cli", "english.bin")
            transcription.whisper_voice(wav, 16000, cfg, lambda: False)
            self.assertIn("--prompt", run.call_args.args[0])
            self.assertIn("ducking", run.call_args.args[0][-1])
            transcription._whisper(wav, cfg, "en", 1, lambda: False)
            self.assertNotIn("--prompt", run.call_args.args[0])

    def test_local_failure_is_reviewable_without_dispatch_or_public_text(self):
        voice = Assistant()
        dispatch = Mock()
        with patch.dict(os.environ, {"MARIANA_REVIEW_SPEECH": "1"}):
            with self.assertRaises(ValueError):
                voice.preview("boys the music\x1b[0m", "test", voice.revision, timing="123 ms")
            result = voice.handle("review", None, "test", dispatch)
            self.assertIn("boys the music", result)
            self.assertNotIn("\x1b", result)
            self.assertNotIn("boys the music", str(voice.view(None, "test")))
            voice.handle("cancel", None, "test", dispatch)
            self.assertNotIn("boys the music", voice.handle("review", None, "test", dispatch))
            voice.handle("confirm", None, "test", dispatch)
            dispatch.assert_not_called()

    def test_wrong_transcripts_are_never_mapped(self):
        voice = Assistant()
        for text in ("[unk]", "boys the music", "check microphone ducklings", "Shows up titles.", "check microphone.com",
                     "so subtitles show subtitles", "pause next", "the garden is blue"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "No matching"):
                voice.preview(text, "test")
            self.assertIsNone(voice.view(None, "test")["action"])

    def test_diagnostics_expire_with_preview(self):
        now = Mock(return_value=1)
        voice = Assistant(clock=now)
        with patch.dict(os.environ, {"MARIANA_REVIEW_SPEECH": "1"}):
            voice.preview("show queue", "test", voice.revision)
            self.assertIn("Heard", voice.handle("review", None, "test", None))
            now.return_value = 32
            with self.assertRaisesRegex(ValueError, "expired"):
                voice.handle("review", None, "test", None)
            self.assertIsNone(voice._local_heard)
