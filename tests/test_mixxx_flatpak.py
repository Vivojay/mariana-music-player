import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mariana import dj, external_app_setup
from mariana import mixxx_flatpak as flatpak


class MixxxFlatpakTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.binary = self.root / "host tools" / "flatpak"
        self.binary.parent.mkdir()
        self.enterContext(patch.object(flatpak, "_flatpak_binary", return_value=self.binary))

    def test_explicit_flatpak_launcher_preserves_track_order(self):
        a = self.root / "A Track.mp3"
        b = self.root / "@@u"
        provider = flatpak.FlatpakMixxx(self.binary)
        self.assertEqual(provider.command([a, b]), [str(self.binary), "run", "--file-forwarding", flatpak.STABLE,
                                                 "@@", str(a.resolve()), str(b.resolve()), "@@"])
        self.assertEqual(provider.command([]), [str(self.binary), "run", flatpak.STABLE])

    def test_external_launcher_failure_preserves_playback_until_retry(self):
        session = dj.DJSession(self.root)
        provider = flatpak.FlatpakMixxx(self.binary)
        with (
            patch.object(dj, "find_external_app", return_value=provider),
            patch.object(dj.subprocess, "Popen") as launch,
            patch.object(session, "_transport") as transport,
            patch.object(session, "_close_output") as close,
        ):
            launch.return_value.wait.side_effect = [2, subprocess.TimeoutExpired("flatpak", 0.4)]
            with self.assertRaisesRegex(ValueError, "Flatpak could not open Mixxx"):
                session.command(["mixxx", "external"])
            transport.assert_not_called()
            close.assert_not_called()
            self.assertIn("Opened Mixxx", session.command(["mixxx", "external"]))
            self.assertEqual(launch.call_args.args[0], provider.command([]))
            transport.assert_called_once_with("pause", "ALL")
            close.assert_called_once_with()

    def test_autoconnect_rejects_stock_without_interrupting_mariana_decks(self):
        session = dj.DJSession(self.root)
        with (patch.object(dj.subprocess, "Popen") as launch,
              patch.object(session, "_transport") as transport, patch.object(session, "_close_output") as close):
            with self.assertRaisesRegex(ValueError, "Mariana Decks companion"):
                session.open_mixxx(flatpak.FlatpakMixxx(self.binary))
            launch.assert_not_called()
            transport.assert_not_called()
            close.assert_not_called()

    def test_missing_wrong_or_nonstable_ref_does_not_launch(self):
        for value in (None, "", "runtime/org.mixxx.Mixxx/x86_64/stable", "app/org.mixxx.Mixxx/aarch64/beta",
                      "app/org.mixxx.Mixxx//stable", "app/org.example.Other/aarch64/stable"):
            with self.subTest(value=value), patch.object(flatpak, "_query", return_value=value):
                self.assertIsNone(flatpak.installed_flatpak_mixxx())

    def test_install_plan_requires_active_user_flathub_and_signature_verification(self):
        url = "https://dl.flathub.org/repo/"
        good = f"flathub\t{url}\tuser\n"
        with patch.object(flatpak, "_query", return_value=good) as query:
            plan, command = flatpak.flatpak_install_plan()
            query.assert_called_once_with(self.binary, "remotes", "--user", "--columns=name,url,options")
            self.assertEqual(plan.manager, "Flatpak")
            self.assertIn("unmaintained", plan.description)
            self.assertEqual(command, (str(self.binary), "install", "--user", "--noninteractive", "--assumeyes",
                                       "--app", "flathub", flatpak.STABLE))
        for listing in (None, "", f"flathub-other\t{url}\tuser", good.replace("https:", "http:"),
                        good.replace("/repo/", "/repo/other"), good.replace("user", "user,disabled"),
                        good.replace("user", "user,no-gpg-verify"), good.replace("dl.flathub.org", "example.org")):
            with self.subTest(listing=listing), patch.object(flatpak, "_query", return_value=listing):
                self.assertIsNone(flatpak.flatpak_install_plan())

    def test_native_binary_keeps_priority(self):
        native = self.root / "mixxx"
        native.touch()
        native.chmod(0o700)
        with (patch.object(external_app_setup.platform, "system", return_value="Linux"),
              patch.object(external_app_setup.shutil, "which", return_value=str(native)),
              patch.object(flatpak, "_query") as query):
            self.assertEqual(external_app_setup.find_external_app("mixxx"), native)
            query.assert_not_called()

    def test_broken_or_timed_out_flatpak_does_not_block_setup(self):
        for failure in (FileNotFoundError(), subprocess.TimeoutExpired("flatpak", 5)):
            with self.subTest(failure=failure), patch.object(subprocess, "run", side_effect=failure):
                self.assertIsNone(flatpak.flatpak_install_plan())
                self.assertIsNone(flatpak.installed_flatpak_mixxx())

    @unittest.skipIf(os.name == "nt", "POSIX host-process fixture")
    def test_install_rediscovery_in_same_process(self):
        self.binary.write_text(
            '#!/bin/sh\n'
            'cd "$(dirname "$0")" || exit 1\n'
            'case "$1" in\n'
            '  info) test -f installed || exit 1; echo app/org.mixxx.Mixxx/x86_64/stable ;;\n'
            '  remotes) printf "flathub\\thttps://dl.flathub.org/repo/\\tuser\\n" ;;\n'
            '  install) touch installed ;;\n'
            '  *) exit 2 ;;\n'
            'esac\n', encoding="utf-8")
        self.binary.chmod(0o700)
        with (patch.object(external_app_setup.platform, "system", return_value="Linux"),
              patch.object(external_app_setup.shutil, "which", return_value=None),
              patch.object(external_app_setup, "_mixxx_locations", return_value=())):
            self.assertIsNone(external_app_setup.find_external_app("mixxx"))
            plan, _ = flatpak.flatpak_install_plan()
            updates = []
            result = external_app_setup.install_external_app(plan, updates.append)
            self.assertEqual(result, flatpak.FlatpakMixxx(self.binary))
            self.assertEqual(external_app_setup.find_external_app("mixxx"), result)
            self.assertIn("Checking the new Mixxx executable…", updates)
