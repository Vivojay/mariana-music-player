from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from mariana import mixxx_deck_controls as controls


class NativeMixxxControlTests(TestCase):
    def test_seek_sends_seconds_to_the_native_deck(self):
        with patch.object(controls, "request", return_value={"confirmed": True, "observed": 0.3}) as request:
            self.assertEqual(controls.command(["deck", "D", "seek", "90"]), "Mixxx deck D seek confirmed.")
        request.assert_called_once_with({"operation": "control", "action": "seek", "deck": 4, "value": 90.0})

    def test_mixer_percentage_reports_native_position(self):
        with patch.object(controls, "request", return_value={"confirmed": True, "observed": -0.5}) as request:
            self.assertEqual(controls.command(["mixer", "crossfader", "25"]), "Mixxx crossfader: 25%")
        request.assert_called_once_with({"operation": "control", "action": "crossfader", "value": -0.5})

    def test_invalid_hotcue_never_sends_a_mutation(self):
        with (
            patch.object(controls, "request") as request,
            self.assertRaisesRegex(ValueError, "1 to 8"),
        ):
            controls.command(["deck", "A", "hotcue", "clear", "9"])
        request.assert_not_called()

    def test_momentary_operation_is_reported_as_submitted(self):
        with patch.object(controls, "request", return_value={"submitted": True}) as request:
            result = controls.command(["deck", "A", "hotcue", "goto", "1"])
        self.assertIn("submitted", result)
        request.assert_called_once_with({"operation": "control", "action": "hotcue-goto", "deck": 1, "slot": 1})

    def test_receive_requires_a_confirmed_native_file(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local track.wav"
            path.touch()
            item = {"deck": 2, "track_loaded": 1, "path": str(path)}
            with patch.object(controls, "request", return_value={"decks": [item]}):
                self.assertEqual(controls.loaded_path("B"), path)
                item["track_loaded"] = 0
                with self.assertRaisesRegex(ValueError, "no confirmed loaded track"):
                    controls.loaded_path("B")

    def test_recording_reports_initializing_as_starting(self):
        with patch.object(controls, "request", return_value={"recording": 1}) as request:
            self.assertEqual(controls.command(["record", "start"]), "Mixxx recording: starting")
        request.assert_called_once_with({"operation": "control", "action": "record-start"})

    def test_state_shows_current_native_meter_and_deck(self):
        snapshot = {
            "decks": [{"deck": 1, "title": "Local track", "track_loaded": 1, "playing": True,
                       "duration": 100, "playposition": 0.125, "bpm": 120}],
            "main_meter": 0.25,
            "recording": 2,
        }
        with patch.object(controls, "request", return_value=snapshot):
            result = controls.command(["state"])
        self.assertIn("Local track · playing · 12.5s · 120.0 BPM", result)
        self.assertIn("Main meter: 25.0%", result)
        self.assertIn("Recording: active", result)


    def test_basic_aliases_use_the_native_bridge_when_available(self):
        with patch.object(controls, "supports_controls", return_value=True), patch.object(
            controls, "command", return_value="native reply"
        ) as command:
            self.assertEqual(controls.native_alias(["cue", "B"]), "native reply")
            command.assert_called_once_with(["deck", "B", "cue-button"])
        with patch.object(controls, "supports_controls", return_value=False):
            self.assertIsNone(controls.native_alias(["play", "A"]))
