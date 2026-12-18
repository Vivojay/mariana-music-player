from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from mariana import mixxx_audio, output_devices

_ASIO = (b'<SoundManagerConfig api="ASIO" samplerate="44100"><SoundDevice name="ASIO4ALL">'
         b'<output type="Master" index="0" channel="0" channel_count="2"/>'
         b'</SoundDevice></SoundManagerConfig>')


class MixxxAudioTests(TestCase):
    def test_routes_main_to_windows_default_and_is_idempotent(self):
        routed = mixxx_audio._route_main(_ASIO, "Speakers & Headphones", 48000)
        root = mixxx_audio._parse(routed)
        self.assertEqual(root.get("api"), "Windows WASAPI")
        self.assertEqual(root.get("samplerate"), "48000")
        self.assertEqual(root.find("./SoundDevice").get("name"), "Speakers & Headphones")
        self.assertEqual(root.find("./SoundDevice/output").attrib, {
            "type": "Master", "index": "0", "channel": "0", "channel_count": "2",
        })
        self.assertEqual(mixxx_audio._route_main(routed, "Speakers & Headphones", 48000), routed)

    def test_api_switch_preserves_custom_audio_configuration(self):
        config = _ASIO.replace(b"</SoundDevice>", b'<output type="Headphones"/></SoundDevice>')
        with self.assertRaisesRegex(ValueError, "other audio routes"):
            mixxx_audio._route_main(config, "Speakers", 48000)

    def test_repair_and_restore_back_up_and_reopen(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "Mixxx" / "soundconfig.xml"
            path.parent.mkdir()
            path.write_bytes(_ASIO)
            with (
                patch.object(mixxx_audio.os, "name", "nt"),
                patch.dict(mixxx_audio.os.environ, {"LOCALAPPDATA": folder}),
                patch.object(mixxx_audio, "Path", type(path)),
                patch.object(mixxx_audio.mixxx_setup, "_mixxx_running", return_value=False),
                patch.object(mixxx_audio, "_default_output", return_value=("Speakers", 48000)),
                patch.object(mixxx_audio.subprocess, "Popen") as launch,
            ):
                mixxx_audio.command(["repair"], executable="mixxx.exe", read=lambda _: "yes")
                self.assertIn(b"Speakers", path.read_bytes())
                self.assertTrue(mixxx_audio._follow_marker(path).is_file())
                with patch.object(mixxx_audio, "_default_output", return_value=("Headphones", 48000)):
                    result = mixxx_audio.prepare_followed_launch(type(path)("mixxx.exe"))
                self.assertIn("Headphones", result)
                self.assertIn(b"Headphones", path.read_bytes())
                mixxx_audio.command(["restore"], executable="mixxx.exe", read=lambda _: "yes")
                self.assertEqual(path.read_bytes(), _ASIO)
                self.assertFalse(mixxx_audio._follow_marker(path).exists())
                self.assertEqual(launch.call_count, 2)


    def test_shared_resolver_rejects_stale_wasapi_endpoint(self):
        audio = SimpleNamespace(
            query_devices=lambda: [{"name": "Speakers Old", "hostapi": 0, "max_output_channels": 2}],
            query_hostapis=lambda _: {"name": "Windows WASAPI"},
        )
        with (
            patch.object(output_devices, "_windows_default_endpoint", return_value=("new", "Headphones New")),
            self.assertRaises(output_devices.OutputDeviceError),
        ):
            output_devices.default_output_device(audio, required_hostapi="Windows WASAPI")

    def test_shared_resolver_matches_current_endpoint_on_requested_api(self):
        audio = SimpleNamespace(
            query_devices=lambda: [
                {"name": "Speakers Old", "hostapi": 0, "max_output_channels": 2},
                {"name": "Headphones New", "hostapi": 1, "max_output_channels": 2},
                {"name": "Headphones New", "hostapi": 0, "max_output_channels": 2},
            ],
            query_hostapis=lambda index: {"name": ["Windows WASAPI", "Windows DirectSound"][index]},
        )
        with patch.object(output_devices, "_windows_default_endpoint", return_value=("new", "Headphones New")):
            selected = output_devices.default_output_device(audio, required_hostapi="Windows WASAPI")
        self.assertEqual(selected.index, 2)
        self.assertEqual(selected.portaudio_name, "Headphones New")
