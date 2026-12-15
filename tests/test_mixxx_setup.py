import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_setup


class MixxxSetupTests(TestCase):
    def test_config_updates_the_dedicated_port_and_preserves_other_devices(self):
        original = (
            "[Soundcard]\r\nSampleRate 44100\r\n"
            "[Controller]\r\nHardware_Deck 1\r\nMariana_Mixxx 0\r\n"
            "[ControllerPreset]\r\nHardware_Deck hardware.xml\r\n"
        )
        with TemporaryDirectory() as folder:
            config = Path(folder) / "mixxx.cfg"
            config.write_bytes(original.encode())
            mapping = Path(folder) / "Mariana-Mixxx.midi.xml"
            mixxx_setup._enable_controller(config, "Mariana Mixxx", mapping)
            updated = config.read_bytes()
            self.assertIn(b"Hardware_Deck hardware.xml\r\n", updated)
            self.assertIn(b"SampleRate 44100\r\n", updated)
            self.assertIn(b"Mariana_Mixxx 1\r\n", updated)
            self.assertIn(f"Mariana_Mixxx {mapping.as_posix()}\r\n".encode(), updated)
            self.assertEqual(config.with_name("mixxx.cfg.mariana-backup").read_bytes(), original.encode())
            mixxx_setup._enable_controller(config, "Mariana Mixxx", mapping)
            self.assertEqual(config.read_bytes(), updated)

    def test_language_and_menu_changes_are_optional_and_idempotent(self):
        original = "[Config]\nLocale hi_IN\nhide_menubar 1\nshow_menubar_hint 1\nScheme Dark\n"
        mapping = Path("controllers/Mariana-Mixxx.midi.xml")
        default = mixxx_setup._controller_config(original, "Mariana Mixxx", mapping)
        self.assertIn(original, default)
        updated = mixxx_setup._controller_config(
            original, "Mariana Mixxx", mapping, english=True, visible_menu=True
        )
        self.assertIn("[Config]\nLocale en_US\nhide_menubar 0\nshow_menubar_hint 0\nScheme Dark\n", updated)
        self.assertEqual(updated, mixxx_setup._controller_config(
            updated, "Mariana Mixxx", mapping, english=True, visible_menu=True
        ))

    def test_windows_port_config_uses_the_native_name_without_the_rtmidi_index(self):
        backend = SimpleNamespace(
            MidiIn=lambda: SimpleNamespace(get_ports=lambda: ["Hardware 0", "Mariana Mixxx 1"]),
            MidiOut=lambda: SimpleNamespace(get_ports=lambda: ["Mariana Mixxx 0"]),
        )
        with patch.dict(sys.modules, {"rtmidi": backend}):
            self.assertEqual(mixxx_setup._ports(), "Mariana Mixxx")

    def test_existing_port_does_not_start_an_installer(self):
        with patch.object(mixxx_setup, "_ports", return_value="Mariana Mixxx"), patch.object(
            mixxx_setup, "_run"
        ) as run:
            self.assertEqual(mixxx_setup._ensure_port(None, Mock()), "Mariana Mixxx")
            run.assert_not_called()

    def test_supported_windows_midi_console_provisions_the_port(self):
        with patch.object(mixxx_setup, "_ports", side_effect=[None, "Mariana Mixxx"]), patch.object(
            mixxx_setup.shutil, "which", return_value="midi.exe"
        ), patch.object(
            mixxx_setup, "_run", return_value=SimpleNamespace(returncode=0, stdout="--save-to-config")
        ) as run:
            self.assertEqual(mixxx_setup._ensure_port(lambda _: "yes", Mock()), "Mariana Mixxx")
            self.assertEqual(run.call_args.args[0], [
                "midi.exe", "basic-loopback", "create", "--name", "Mariana Mixxx",
                "--unique-identifier", "MarianaMixxxBridge", "--save-to-config",
            ])

    def test_setup_can_verify_again_after_guiding_the_user(self):
        with TemporaryDirectory() as folder:
            settings = Path(folder)
            config = settings / "mixxx.cfg"
            config.write_text("[Config]\nLocale hi_IN\n", encoding="utf-8")
            (settings / "mixxx.log").write_text("Found input Mariana Mixxx\n", encoding="utf-8")
            read = Mock(side_effect=["yes", "yes", "yes", "yes"])
            progress = Mock()
            with (
                patch.object(mixxx_setup, "os", SimpleNamespace(
                    name="nt", SEEK_END=os.SEEK_END, replace=os.replace,
                )),
                patch.object(mixxx_setup, "_ensure_backend", return_value=True),
                patch.object(mixxx_setup, "_ensure_port", return_value="Mariana Mixxx"),
                patch.object(mixxx_setup, "_mixxx_running", return_value=False),
                patch.object(mixxx_setup.bridge, "_install_mapping", return_value=settings / "controllers"),
                patch.object(mixxx_setup.bridge, "_exchange", side_effect=ValueError("No reply")),
                patch.object(mixxx_setup, "_wait_for", side_effect=[False, True]) as wait,
                patch.object(mixxx_setup.subprocess, "Popen"),
            ):
                result = mixxx_setup.setup("mixxx.exe", read, progress)
            self.assertIn("connected and responding", result)
            self.assertIn("Locale en_US", config.read_text(encoding="utf-8"))
            self.assertIn("Found input Mariana Mixxx", [call.args[0] for call in progress.call_args_list])
            self.assertEqual([call.args[1] for call in wait.call_args_list], [15, 6])

    def test_working_bridge_does_not_edit_config_or_restart_mixxx(self):
        with patch.object(mixxx_setup, "os", SimpleNamespace(name="nt")), patch.object(
            mixxx_setup, "_ensure_backend", return_value=True
        ), patch.object(mixxx_setup, "_ensure_port", return_value="Mariana Mixxx"), patch.object(
            mixxx_setup.bridge, "_exchange", return_value={20: 1}
        ), patch.object(mixxx_setup.bridge, "_install_mapping") as install:
            self.assertIn("connected and responding", mixxx_setup.setup("mixxx.exe", None, Mock()))
            install.assert_not_called()
