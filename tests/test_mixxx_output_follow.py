"""Audio repair, device changes and backup recovery with no hardware calls."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_audio as audio

_SAVED = (b'<SoundManagerConfig api="Windows WASAPI" samplerate="44100">'
          b'<SoundDevice name="Local"><output type="Master" index="0" channel="0" channel_count="2"/>'
          b'</SoundDevice></SoundManagerConfig>')


class AudioPlatformTests(TestCase):
    def test_missing_local_profile_never_uses_the_working_directory(self):
        with patch.object(audio, "os", SimpleNamespace(name="nt", environ={})):
            self.assertIsNone(audio._config_path())


class OutputRoutingTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()), "soundconfig.xml")
        self.path.write_bytes(_SAVED)
        self.marker = audio._follow_marker(self.path)
        self.backup = self.path.with_name("soundconfig.xml.mariana-audio-backup")
        self.exe = self.path.with_name("mixxx.exe")
        self.config_path = self.enterContext(patch.object(audio, "_config_path", return_value=self.path))
        self.running = self.enterContext(patch.object(audio.mixxx_setup, "_mixxx_running", return_value=False))
        self.launch = self.enterContext(patch.object(subprocess, "Popen"))
        self.read = Mock(return_value="yes")

    def apply(self, operation):
        return audio.command([operation], executable=self.exe, read=self.read)

    def test_status_does_not_require_an_active_bridge_or_modify_configuration(self):
        with patch.object(audio.mixxx_control, "command", side_effect=[ValueError("bridge offline"), "ready"]):
            status = audio.command([])
            self.assertIn("Windows WASAPI / Main: Local", status)
            self.assertIn("bridge offline", status)
            self.assertIn("Follow Mariana output: off", status)
            self.marker.touch()
            self.assertIn("on at launch", audio.command(["status"]))
        self.assertEqual(self.path.read_bytes(), _SAVED)
        self.launch.assert_not_called()

    def test_invalid_command_platform_and_missing_configuration(self):
        with self.assertRaisesRegex(ValueError, "status, repair"):
            audio.command(["repair", "now"])
        self.config_path.return_value = None
        with self.assertRaisesRegex(ValueError, "Windows"):
            audio.command([])
        self.config_path.return_value = self.path
        with self.assertRaisesRegex(ValueError, "executable"):
            audio.command(["repair"])
        with self.assertRaisesRegex(ValueError, "no previous"):
            self.apply("restore")
        self.path.write_bytes(b"<unrecognized/>")
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            audio.command([])
        self.path.unlink()
        with self.assertRaisesRegex(ValueError, "has not saved"):
            audio.command([])
        self.launch.assert_not_called()

    def test_default_stereo_output_requires_unique_wasapi_name(self):
        selected = SimpleNamespace(index=0, portaudio_name="Local")
        endpoint = {"name": "Local", "default_samplerate": 48000, "hostapi": 3}
        fake = SimpleNamespace(query_devices=Mock(return_value=endpoint), PortAudioError=OSError,
                               query_hostapis=Mock(return_value={"devices": [0, 1]}), check_output_settings=Mock())
        with (
            patch.dict(sys.modules, {"sounddevice": fake}),
            patch.object(audio, "default_output_device", return_value=selected),
        ):
            with self.assertRaisesRegex(ValueError, "Several WASAPI"):
                audio._default_output()
            fake.check_output_settings.assert_not_called()
            fake.query_hostapis.return_value = {"devices": [0]}
            self.assertEqual(audio._default_output(), ("Local", 48000))
            self.assertEqual(audio._default_output(44100), ("Local", 44100))
            fake.check_output_settings.assert_called_with(device=0, channels=2, samplerate=44100)
            fake.check_output_settings.side_effect = OSError("busy")
            with self.assertRaisesRegex(ValueError, "confirmed stereo"):
                audio._default_output()

    def test_follow_tracks_a_rate_change_even_when_the_device_name_is_unchanged(self):
        self.marker.touch()
        with (
            patch.object(audio, "_default_output", return_value=("Local", 48000)),
            patch.object(audio, "_write", wraps=audio._write) as write,
        ):
            for _ in range(2):
                self.assertIn("Local", audio.prepare_followed_launch(self.exe))
            write.assert_called_once()
        self.assertEqual(audio._parse(self.path.read_bytes()).get("samplerate"), "48000")
        self.assertFalse(self.backup.exists())

    def test_extra_routes_keep_their_rate_and_cannot_be_overwritten(self):
        extra = b'<output type="Headphones" channel="2" channel_count="2"/>'
        saved = _SAVED.replace(b"</SoundDevice>", extra + b"</SoundDevice>")
        with self.assertRaisesRegex(ValueError, "already uses channels"):
            audio._route_main(saved.replace(b'channel="2"', b'channel="1"'), "Local", 48000)
        self.assertEqual(audio._route_main(saved, "Local", 48000), saved)
        moved = audio._route_main(saved, "New", 48000)
        with patch.object(audio, "_default_output", return_value=("Local", 44100)) as output:
            restored = audio._parse(audio._followed_route(moved))
            output.assert_called_once_with(44100)
        self.assertEqual(restored.get("samplerate"), "44100")
        self.assertEqual([d.get("name") for d in restored.findall("SoundDevice")], ["Local"])
        self.assertEqual([r.get("type") for r in restored.findall("SoundDevice/output")], ["Headphones", "Master"])

    def test_running_or_reopened_process_protects_saved_output(self):
        self.marker.touch()
        self.running.return_value = True
        self.assertIn("already open", audio.prepare_followed_launch(self.exe))
        self.read.return_value = "no"
        self.assertIn("cancelled", self.apply("repair"))
        self.read.return_value = "yes"
        with self.assertRaisesRegex(ValueError, "still open"):
            self.apply("repair")
        self.running.side_effect = [False, True]
        with patch.object(audio, "_default_output", return_value=("Changed", 48000)):
            self.assertIn("Keeping its saved route", audio.prepare_followed_launch(self.exe))
        self.assertEqual(self.path.read_bytes(), _SAVED)
        self.launch.assert_not_called()

    def test_decline_and_changed_restore_target_leave_files_in_place(self):
        self.backup.write_bytes(_SAVED.replace(b"Local", b"Previous"))
        self.read.return_value = "no"
        self.assertIn("cancelled", self.apply("restore"))

        def edit_backup(_):
            self.backup.write_bytes(_SAVED.replace(b"Local", b"Newer"))
            return "yes"

        self.read.side_effect = edit_backup
        with self.assertRaisesRegex(ValueError, "changed"):
            self.apply("restore")
        self.assertEqual(self.path.read_bytes(), _SAVED)
        self.launch.assert_not_called()

    def test_repeat_repair_keeps_original_restore_point(self):
        progress = Mock()
        self.running.side_effect = [True, False, False, False, False]
        with patch.object(audio, "_default_output", return_value=("Other", 48000)):
            self.apply("repair")
            audio.command(["repair"], executable=self.exe, read=self.read, progress=progress)
        self.assertIn("Other", progress.call_args.args[0])
        self.assertEqual(self.backup.read_bytes(), _SAVED)
        self.assertEqual(self.launch.call_args.kwargs["stdin"], subprocess.DEVNULL)
