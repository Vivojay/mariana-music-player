"""Native short requests and caption boundaries without a model, microphone or network."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from mariana import speech_capture as capture
from mariana import transcription as speech
from mariana import voice_actions as voice

SAMPLE = {"transcription": [{"offsets": {"from": 0, "to": 500}, "text": "Mariana, skip 5 seconds."}]}
SERVICE = {"results": {"channels": [{"alternatives": [{"words": [{"start": 0, "end": 0.5, "word": "pause"}]}]}]}}


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.device = Mock()
        self.device.read.side_effect = lambda n: (b"\0\0" * n, False)
        self.capture = capture.SpeechCapture(self.root, input_factory=lambda: self.device)
        self.addCleanup(self.capture.close)
        self.clock = Mock(return_value=1.0)
        self.assistant = voice.Assistant(self.clock)
        self.dispatch = Mock()
        self.model = self.root / "model.bin"
        self.model.touch()
        self.enterContext(patch.dict(os.environ, {"MARIANA_WHISPER_MODEL": str(self.model),
                                                  "MARIANA_WHISPER_CLI": sys.executable}))

    def handle(self, action):
        return self.assistant.handle(action, self.capture.take, "first", self.dispatch)

    def finish(self):
        worker = self.assistant.job.thread
        worker.join(10)
        self.assertFalse(worker.is_alive(), f"Voice worker still running ({self.assistant.job.status()})")
        self.assertFalse(self.assistant.job.active())

    def test_whisper_previews_completed_take_once_without_overwriting_drafts(self):
        def recognize(command, *, cwd, timeout, **_):
            self.assertEqual(timeout, 120)
            self.assertEqual(command[command.index("-m") + 1], str(self.model.resolve()))
            self.assertEqual(Path(command[command.index("-f") + 1]), self.capture.take.path.resolve())
            self.assertNotEqual(Path(cwd), self.root)
            (cwd / "draft.json").write_text(json.dumps(SAMPLE), encoding="utf-8")

        original = self.root / "draft.json"
        original.write_bytes(b"saved")
        with patch.object(speech, "_run", side_effect=recognize):
            self.assistant.listen(self.capture, "whisper", "first")
            self.finish()
            self.assertIn("seek +5s", self.handle("review"))
            self.assertEqual(original.read_bytes(), b"saved")
            self.assertFalse(list(self.root.glob("voice-*")))
            view = self.assistant.view(self.capture.take, "first", youtube_configured=True)
            self.assertTrue(view["youtubeConfigured"])
            self.assertEqual(view["reviewSeconds"], 30)
            self.assertEqual(self.assistant.view(None, "other")["reviewSeconds"], 0)
            self.clock.return_value = 30.6
            self.assertEqual(self.assistant.view(None, "first")["reviewSeconds"], 1)
            self.clock.return_value = 31
            self.assertIsNone(self.assistant.view(None, "first")["action"])
            with self.assertRaisesRegex(ValueError, "expired"):
                self.handle("confirm")
            self.dispatch.assert_not_called()
            self.handle("whisper")
            self.finish()
        self.handle("confirm")
        self.handle("confirm")
        self.dispatch.assert_called_once_with("seek +5s")
        self.device.start.assert_called_once()

    def test_preflight_fails_before_microphone_and_cancel_discards_draft(self):
        self.model.unlink()
        try:
            self.assistant.listen(self.capture, "whisper", "first")
        except ValueError as error:
            self.assertIn("WHISPER_MODEL", str(error))
        self.finish()
        self.assertIn("WHISPER_MODEL", self.handle("review"))
        self.device.start.assert_not_called()
        self.model.touch()
        entered, leave = threading.Event(), threading.Event()

        def transcribe(_audio, _frames, _config, cancelled):
            entered.set()
            leave.wait(2)
            self.assertTrue(cancelled())
            raise ValueError("Transcription cancelled.")

        with patch.object(speech, "whisper_voice", transcribe):
            self.assistant.listen(self.capture, "whisper", "first")
            self.assertTrue(entered.wait(2))
            self.assertIn("recognizing", self.handle("review"))
            with self.assertRaisesRegex(ValueError, "Still recognizing"):
                self.handle("whisper")
            self.handle("cancel")
            leave.set()
            self.finish()
        self.assertEqual(self.assistant.job.status(), "finished")
        self.assertIn("No pending", self.handle("review"))

    def test_canary_is_offline_and_rejects_invalid_results(self):
        self.assertIn("pause music", self.handle("actions"))
        with self.assertRaisesRegex(ValueError, "short"):
            self.handle("suggest")
        with patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": "python"}), self.assertRaisesRegex(ValueError, "absolute"):
            voice.canary(self.model)
        response = b'"pause music"'

        def launch(args, **_):
            Path(args[-1]).write_bytes(response)
            return Mock(wait=Mock(return_value=0), poll=Mock(return_value=0))

        run = Mock(side_effect=launch)
        process_api = SimpleNamespace(Popen=run, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired)
        with (
            patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": sys.executable}),
            patch.object(speech, "subprocess", process_api),
        ):
            self.capture.start(max_frames=capture.RATE)
            self.assertTrue(self.capture.take.done.wait(10))
            self.assertEqual(voice.canary(self.capture.take.path), "pause music")
            for flag in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
                self.assertEqual(run.call_args.kwargs["env"][flag], "1")
            for channel in ("stdin", "stdout", "stderr"):
                self.assertEqual(run.call_args.kwargs[channel], subprocess.DEVNULL)
            self.assertEqual(run.call_args.args[0][-2], str(self.capture.take.path.resolve()))
            self.assertFalse(Path(run.call_args.args[0][-1]).exists())
            for response in (b"{}", b"", b"oops", b'"' + b"z" * 4095 + b'"'):
                with self.subTest(response_bytes=len(response)):
                    with self.assertRaisesRegex(ValueError, "cached weights"):
                        voice.canary(self.model)
                    self.assertFalse(list(self.root.glob("voice-*")))
            self.capture.take.cues = [(0, 1, "Host", "show queue")]
            self.assertIn("queue list", self.handle("suggest"))
            self.dispatch.assert_not_called()

    def test_canary_worker_waits_for_result_before_preview(self):
        entered, release = threading.Event(), threading.Event()

        def launch(args, **_):
            entered.set()
            if not release.wait(15):
                raise RuntimeError("Canary test did not release the response")
            Path(args[-1]).write_bytes(b'"pause music"')
            return Mock(wait=Mock(return_value=0), poll=Mock(return_value=0))

        process_api = SimpleNamespace(Popen=launch, DEVNULL=subprocess.DEVNULL, TimeoutExpired=subprocess.TimeoutExpired)
        self.capture.start(max_frames=capture.RATE)
        self.assertTrue(self.capture.take.done.wait(10))
        with (
            patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": sys.executable}),
            patch.object(speech, "subprocess", process_api),
        ):
            self.handle("canary")
            try:
                self.assertTrue(entered.wait(10), "Canary worker failed to reach the local helper")
                self.assertIn("recognizing", self.handle("review"))
                self.dispatch.assert_not_called()
            finally:
                release.set()
                self.finish()
        self.assertEqual(self.assistant.job.status(), "finished")
        self.assertIn("pause", self.handle("review"))
        self.assertFalse(list(self.root.glob("voice-*")))
        self.dispatch.assert_not_called()

    def test_canary_real_helper_cancellation_and_cleanup_without_nemo(self):
        self.enterContext(patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": sys.executable}))
        script = "import sys;from pathlib import Path;Path(sys.argv[2]).write_text('\"pause music\"')"
        with patch.object(voice, "_WORKER", script):
            self.assertEqual(voice.canary(self.model), "pause music")
        with patch.object(voice, "_WORKER", "import time; time.sleep(20)"), \
                self.assertRaisesRegex(ValueError, "cancelled"):
            voice.canary(self.model, cancelled=Mock(side_effect=[False, True, True]))
        self.assertFalse(list(self.root.glob("voice-*")))

    def test_packaged_host_cannot_relaunch_itself_as_canary(self):
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": sys.executable}),
            patch.object(subprocess, "Popen") as start,
            self.assertRaisesRegex(ValueError, "separate interpreter"),
        ):
            voice.canary(self.model)
        start.assert_not_called()

    def test_canary_invalid_executable_does_not_open_mic(self):
        with patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": str(self.root / "missing")}):
            try:
                self.assistant.listen(self.capture, "canary", "first")
            except ValueError as error:
                self.assertIn("interpreter", str(error))
            self.finish()
            self.assertIn("interpreter", self.handle("review"))
            self.device.start.assert_not_called()

    def test_local_model_diagnostics_are_private_and_do_not_capture(self):
        with patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": "relative", "MARIANA_VOSK_MODEL": str(self.root)}):
            with patch.object(voice, "find_spec", return_value=None):
                status = self.assistant.view(None, "first")["engines"]
                self.assertIn("optional vosk", status["Vosk"])
                self.assertIn("absolute", status["Canary"])
                self.assertIn("file found", status["Whisper"])
                self.assertNotIn(str(self.root), self.handle("models"))
            with patch.object(voice, "find_spec", return_value=object()):
                self.assertIn("folder found", self.handle("models"))
            self.model.unlink()
            with patch.object(voice, "find_spec", side_effect=ImportError):
                self.assertIn("MARIANA_WHISPER_MODEL", self.handle("models"))
                self.assertIn("Vosk installation", self.handle("models"))
        self.device.start.assert_not_called()
        self.dispatch.assert_not_called()

    def test_temporary_whisper_and_canary_clean_up_wav_on_success_and_failure(self):
        seen = []

        def inspect(path, *_, **options):
            with wave.open(str(path), "rb") as wav:
                seen.append((wav.getnframes(), path))
            self.assertFalse(self.assistant.view(self.capture.take, "first")["canTranscribe"])
            if "cancelled" in options:
                raise ValueError("Model unavailable")
            return "Jarvis, pause music"

        with (
            patch.object(voice, "canary", inspect), patch.object(speech, "whisper_voice", inspect),
            patch.dict(os.environ, {"MARIANA_CANARY_PYTHON": sys.executable}),
        ):
            for engine in ("whisper", "canary"):
                self.assistant.listen(self.capture, engine, "first", temporary=True)
                self.finish()
                self.assertEqual(seen[-1][0], capture.RATE * voice.LISTEN_SECONDS)
                self.assertFalse(seen[-1][1].exists())
                self.assertFalse(list(self.root.glob("voice-take-*")))
                self.assertIsNone(self.capture.take)
                self.assertIn("pause" if engine == "whisper" else "Model unavailable", self.handle("review"))
        self.assertEqual(len(seen), 2)
        self.dispatch.assert_not_called()

    def test_vosk_model_load_device_denial_and_malformed_samples(self):
        with patch.dict(sys.modules, {"sounddevice": None, "vosk": None}):
            with self.assertRaisesRegex(ValueError, "PortAudio"):
                capture.microphone()
            with self.assertRaisesRegex(ValueError, "optional vosk"):
                capture.local_recognizer(self.root)
        vosk = Mock()
        with patch.dict(sys.modules, {"vosk": vosk, "sounddevice": self.device}):
            self.assertIs(capture.microphone(), self.device.RawInputStream.return_value)
            engine = capture.local_recognizer(self.root)
            engine.SetWords.assert_called_once_with(True)
            vosk.Model.side_effect = OSError()
            with self.assertRaisesRegex(ValueError, "Could not open"):
                capture.local_recognizer(self.root)
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(ValueError, "cancelled"):
            self.capture.start(cancelled=cancelled)
        self.device.read.side_effect = None
        self.device.read.return_value = (b"x", False)
        self.capture.start(max_frames=2)
        self.assertTrue(self.capture.take.done.wait(2))
        self.assertIn("complete samples", self.capture.command([]))
        self.assertIn("No captions", self.capture.command(["text"]))

    def test_caption_bounds_and_stop_failure(self):
        engine = Mock()
        engine.AcceptWaveform.return_value = True
        engine.Result.return_value = '{"text":"pause"}'
        engine.FinalResult.return_value = "invalid"
        take = capture.Take(self.root / "fixture.wav", self.device, engine, max_frames=1600)
        take.result('{"text":""}')
        take.result('{"text":"no audio yet"}')
        self.assertEqual(take.cues, [])
        self.assertIn("Waiting", take.text())
        with self.assertRaisesRegex(ValueError, "label"):
            take.label("   ")
        self.capture.take = take
        with self.assertRaisesRegex(ValueError, "Stop"):
            self.capture.command(["share"])
        take.capture()
        self.assertIn("pause", take.text())
        self.assertIn("finish the captions", take.error)
        self.assertIn("whisper", self.capture.command(["help"]))
        for args in (["export", "bad.csv"], ["share", "bad"], ["bad"]):
            with self.assertRaises(ValueError):
                self.capture.command(args)
        take.cues.clear()
        with self.assertRaisesRegex(ValueError, "no captions"):
            self.capture.command(["share", "txt"])
        with patch.object(take.done, "wait", return_value=False), self.assertRaisesRegex(ValueError, "closing"):
            take.stop()
        self.device.abort.assert_called_once()


class CaptionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.audio = self.root / "audio.wav"
        self.audio.write_bytes(b"local")
        self.cloud = self.enterContext(patch.object(requests, "post"))
        self.response = self.cloud.return_value.__enter__.return_value
        self.response.status_code = 200
        self.response.iter_content.return_value = [json.dumps(SERVICE).encode()]

    def test_arguments_and_caption_limits(self):
        for args in ([], ["--send-audio"], ["song.txt"], ["a.vtt", "--language"], ["a.vtt", "--backend", "other"],
                     ["a.vtt", "--send-audio"]):
            with self.assertRaises(ValueError):
                speech.parse_request(args)
        with patch.object(speech, "MAX_CUES", 0):
            with self.assertRaisesRegex(ValueError, "too many phrases"):
                speech.parse_whisper(SAMPLE, 1)
            with self.assertRaisesRegex(ValueError, "too many words"):
                speech.parse_deepgram(SERVICE, 1)
        self.assertIsNone(speech._times(2, 3, 1))
        self.cloud.assert_not_called()

    def test_process_cancel_timeout_and_exit_status_are_bounded(self):
        def run(cancelled=lambda: False, timeout=10):
            speech._run(["tool"], timeout=timeout, cancelled=cancelled, description="Recognition")

        with patch.object(subprocess, "Popen") as start:
            with self.assertRaisesRegex(ValueError, "cancelled"):
                run(lambda: True)
            start.assert_not_called()
            proc = start.return_value
            proc.wait.side_effect = [subprocess.TimeoutExpired("tool", .2), 0, 1]
            proc.poll.return_value = 0
            run()
            with self.assertRaisesRegex(ValueError, "failed"):
                run()
            proc.wait.side_effect = None
            proc.poll.return_value = None
            with self.assertRaisesRegex(ValueError, "timed out"):
                run(timeout=0)
            with self.assertRaisesRegex(ValueError, "cancelled"):
                run(Mock(side_effect=[False, True]))
            self.assertEqual(proc.kill.call_count, 2)
            start.side_effect = OSError()
            with self.assertRaisesRegex(ValueError, "installation"):
                run()

    def test_extract_and_local_transcript_bounds(self):
        with wave.open(str(self.audio), "wb") as output:
            output.setparams((1, 2, speech.RATE, 0, "NONE", ""))
        with patch.object(speech, "_run"):
            with self.assertRaisesRegex(ValueError, "30 minutes"):
                speech._extract(self.audio, self.audio, "tool", lambda: False)
            config = ("tool", "model")
            with self.assertRaisesRegex(ValueError, "JSON transcript"):
                speech._whisper(self.audio, config, "auto", 5, lambda: False)
            draft = self.root / "draft.json"
            draft.write_bytes(b"{}")
            with patch.object(speech, "MAX_RESPONSE", 1), self.assertRaisesRegex(ValueError, "above 8"):
                speech._whisper(self.audio, config, "auto", 5, lambda: False)

    def test_explicit_cloud_upload_cancellation_redirect_and_size_limits(self):
        def run(cancelled=lambda: False):
            return speech._deepgram(self.audio, "key", "auto", 1, cancelled)

        with self.assertRaisesRegex(ValueError, "cancelled"):
            run(Mock(side_effect=[False, True]))
        self.assertNotIn("language_hint", self.cloud.call_args.kwargs["params"])
        self.response.status_code = 302
        with self.assertRaisesRegex(ValueError, "HTTP 302"):
            run()
        self.assertFalse(self.cloud.call_args.kwargs["allow_redirects"])
        self.response.status_code = 200
        with patch.object(speech, "MAX_RESPONSE", 1), self.assertRaisesRegex(ValueError, "above 8"):
            run()

    def test_cloud_draft_checks_source_before_upload_and_before_publication(self):
        target = self.root / "captions.vtt"
        request = speech.parse_request([str(target), "--backend", "deepgram", "--send-audio"])

        def run(cancelled=lambda: False):
            return speech.transcribe(self.audio, request, ffmpeg="ffmpeg", temporary=self.root, cancelled=cancelled)

        def extract(_source, wav, _ffmpeg, _cancelled):
            wav.write_bytes(b"normalized")
            return 1

        with patch.object(speech.shutil, "which", return_value=None), self.assertRaisesRegex(ValueError, "FFmpeg"):
            run()
        with patch.object(speech.shutil, "which", return_value="ffmpeg"), patch.object(speech, "_extract", extract), \
                patch.dict(os.environ, {"DEEPGRAM_API_KEY": "bad key"}):
            with self.assertRaisesRegex(ValueError, "API_KEY"):
                run()
            os.environ["DEEPGRAM_API_KEY"] = "fixture"
            with patch.object(speech, "_revision", side_effect=[1, 2]), self.assertRaisesRegex(ValueError, "changed"):
                run()
            self.cloud.assert_not_called()
            with patch.object(speech, "_revision", side_effect=[1, 1, 2]), self.assertRaisesRegex(ValueError, "changed"):
                run()
            with self.assertRaisesRegex(ValueError, "cancelled"):
                run(Mock(side_effect=[False, False, True]))
            self.assertFalse(target.exists())
            saved, draft = run()
            self.assertEqual(saved, target.resolve())
            self.assertNotIn("media_sha256", draft)
            self.assertIn("pause", target.read_text(encoding="utf-8"))
            self.audio.unlink()
            with self.assertRaisesRegex(ValueError, "unavailable"):
                run()
