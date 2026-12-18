import json
import os
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from mariana import mixxx_live_load


class LiveMixxxLoadTests(TestCase):
    def exchange(self, result):
        with TemporaryDirectory() as folder, socket.socket() as server, ThreadPoolExecutor() as pool:
            settings = Path(folder)
            track = settings / "Lolo Zouaï.mp3"
            track.touch()
            token = "1593f096-57f0-4b26-af03-57ae7f56baba"
            server.bind(("127.0.0.1", 0))
            server.settimeout(3)
            server.listen()
            address = settings / "mariana-live-load.json"
            address.write_text(json.dumps({
                "version": 1, "port": server.getsockname()[1], "token": token,
            }), encoding="utf-8")
            address.chmod(0o600)

            def reply():
                with server.accept()[0] as conn, conn.makefile("rb") as incoming:
                    request = json.loads(incoming.readline())
                    self.assertEqual(request, {"deck": 2, "path": str(track.resolve()), "token": token})
                    data = {"deck": 2, "path": str(track.resolve()), "title": "Holding On"}
                    data.update(result)
                    conn.sendall(json.dumps(data).encode() + b"\n")

            response = pool.submit(reply)
            try:
                with patch.object(mixxx_live_load, "_settings_directory", return_value=settings):
                    return mixxx_live_load.load("B", track)
            finally:
                response.result(timeout=3)

    def test_confirms_exact_path_deck_and_title(self):
        self.assertEqual(self.exchange({}), "Mixxx deck B loaded and paused: Holding On")

    def test_does_not_accept_confirmation_from_other_deck(self):
        with self.assertRaisesRegex(ValueError, "did not confirm the requested file"):
            self.exchange({"deck": 1})

    def test_surfaces_native_playing_deck_rejection(self):
        with self.assertRaisesRegex(ValueError, "deck is playing"):
            self.exchange({"error": "The target Mixxx deck is playing. Pause it before loading."})

    def test_missing_native_loader_is_reported(self):
        with TemporaryDirectory() as folder:
            settings = Path(folder)
            track = settings / "track.mp3"
            track.touch()
            with (
                patch.object(mixxx_live_load, "_settings_directory", return_value=settings),
                self.assertRaisesRegex(ValueError, "native live loader is unavailable"),
            ):
                mixxx_live_load.load("A", track)


    def test_platform_settings_paths_and_override(self):
        with TemporaryDirectory() as folder:
            home = Path(folder)
            with patch.object(Path, "home", return_value=home), patch.dict(os.environ, {}, clear=True):
                for platform, tail in (
                    ("linux", ".mixxx"),
                    ("darwin", "Library/Application Support/Mariana Decks"),
                ):
                    with self.subTest(platform=platform), patch.object(mixxx_live_load.sys, "platform", platform):
                        self.assertEqual(mixxx_live_load._settings_directory(), home / tail)
                with patch.object(mixxx_live_load.sys, "platform", "win32"), patch.dict(
                    os.environ, {"LOCALAPPDATA": folder}
                ):
                    self.assertEqual(mixxx_live_load._settings_directory(), home / "Mixxx")
                with patch.dict(os.environ, {"MARIANA_MIXXX_SETTINGS_PATH": folder}):
                    self.assertEqual(mixxx_live_load._settings_directory(), home.resolve())

    @skipUnless(os.name == "posix", "Unix file permissions apply to this test")
    def test_refuses_an_endpoint_token_readable_by_other_users(self):
        with TemporaryDirectory() as folder:
            settings = Path(folder)
            address = settings / "mariana-live-load.json"
            address.write_text("{}", encoding="utf-8")
            address.chmod(0o644)
            with (
                patch.object(mixxx_live_load, "_settings_directory", return_value=settings),
                self.assertRaisesRegex(ValueError, "private"),
            ):
                mixxx_live_load.request({"operation": "state"})
