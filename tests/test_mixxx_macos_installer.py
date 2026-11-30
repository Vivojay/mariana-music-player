"""Exercise native Mac wizard and authenticated DMG handoff without host installs."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import external_app_setup as setup
from mariana import mixxx_macos_installer as mac


class MacPackageTest(unittest.TestCase):
    def test_selects_the_image_for_this_architecture_and_version(self):
        with patch.object(mac.platform, "mac_ver", return_value=("14.5", (), "")):
            for arch, suffix in (("x86_64", "intel"), ("arm64", "arm")):
                with self.subTest(arch=arch), patch.object(mac.platform, "machine", return_value=arch):
                    filename, digest = mac.mac_package()
                    self.assertEqual(filename, f"mixxx-2.5.6-macos{suffix}.dmg")
                    self.assertEqual(len(bytes.fromhex(digest)), 32)
            with patch.object(mac.platform, "machine", return_value="unknown"), self.assertRaises(mac.MacInstallError):
                mac.mac_package()
        with (patch.object(mac.platform, "mac_ver", return_value=("10.15", (), "")),
              patch.object(mac.platform, "machine", return_value="x86_64"), self.assertRaises(mac.MacInstallError)):
            mac.mac_package()


class MacInstallTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.apps = self.root / "My Music Apps"
        self.cache = self.root / "DJ downloads"
        self.name = "mixxx-2.5.6-macosarm.dmg"
        self.data = b"test image content"
        self.digest = hashlib.sha256(self.data).hexdigest()
        self.package = self.enterContext(patch.object(mac, "mac_package", return_value=(self.name, self.digest)))
        self.enterContext(patch.object(setup.platform, "system", return_value="Darwin"))
        self.enterContext(patch.object(setup, "find_external_app", return_value=None))
        self.enterContext(patch.object(setup, "_mixxx_folder_record", return_value=self.root / "record.txt"))
        self.enterContext(patch.object(setup.shutil, "which", return_value=None))

    def make_app(self):
        executable = self.apps / "Mixxx.app" / "Contents" / "MacOS" / "mixxx"
        executable.parent.mkdir(parents=True)
        executable.touch()
        executable.chmod(0o755)
        return executable

    def test_macos_without_brew_selects_reviewable_custom_folder_plan(self):
        with patch.object(setup, "_executable", return_value=None):
            plan = setup.external_app_install_plan("mixxx")
        self.assertEqual(plan.manager, "Mixxx disk image")
        self.assertEqual(setup.folder_options(plan), (True, True))
        self.assertIn(self.name, plan.description)

    def test_brew_download_failure_offers_dmg_but_policy_or_cancel_stops(self):
        brew = setup.InstallPlan("mixxx", "Homebrew", "Homebrew")
        denied = setup._install_failure("Homebrew", 1, "download failed: checksum mismatch")
        cancelled = setup._install_failure("Homebrew", 1, "user cancelled")
        for error in (denied, cancelled):
            with self.subTest(error=error), patch.object(setup, "install_external_app", side_effect=error):
                read = Mock()
                with self.assertRaises(setup.ExternalAppError):
                    setup.install_reviewed_app(brew, Mock(), read, {})
                read.assert_not_called()
        failure = setup._install_failure("Homebrew", 1, "failed to download resource mixxx")
        with patch.object(setup, "install_external_app", side_effect=failure) as action:
            self.assertIsNone(setup.install_reviewed_app(brew, Mock(), lambda _: "no", {}))
            action.assert_called_once()

    def test_homebrew_network_failure_then_local_dmg_resumes_with_reviewed_folders(self):
        brew = setup.InstallPlan("mixxx", "Homebrew", "Homebrew")
        command = ("brew", "install", "--cask", "mixxx")
        dmg = self.root / "Downloaded elsewhere.dmg"
        dmg.write_bytes(self.data)

        def fail_download(_, **options):
            options["stdout"].write(b"Error: Download failed for Cask 'mixxx'")
            return Mock(returncode=1)

        def copy_verified_app(image, folder):
            self.assertEqual(image.read_bytes(), self.data)
            self.assertNotEqual(image, dmg)
            self.assertEqual(folder, self.apps)
            self.make_app()

        read = Mock(side_effect=["yes", str(dmg)])
        with (patch.object(setup, "_install_method", return_value=(brew, command)),
              patch.object(setup.subprocess, "run", side_effect=fail_download),
              patch.object(mac, "_download", side_effect=mac.DmgDownloadUnavailable("HTTP 403")),
              patch.object(mac, "_install_image", side_effect=copy_verified_app) as install):
            result = setup.install_reviewed_app(brew, Mock(), read, {"download_dir": self.cache, "install_dir": self.apps})
        self.assertEqual(result, self.apps / "Mixxx.app" / "Contents" / "MacOS" / "mixxx")
        self.assertEqual((self.cache / self.name).read_bytes(), self.data)
        self.assertEqual((self.root / "record.txt").read_text(), str(self.apps))
        self.assertIn(self.digest, read.call_args_list[1].args[0])
        install.assert_called_once()

    def test_local_dmg_tampering_stops_before_mount(self):
        supplied = self.root / "local.dmg"
        supplied.write_bytes(b"wrong bytes")
        with (patch.object(mac, "_install_image") as mount,
              self.assertRaisesRegex(mac.MacInstallError, "SHA-256")):
            mac.install_disk_image(Mock(), local_dmg=supplied, install_dir=self.apps)
        mount.assert_not_called()
        self.cache.mkdir()
        (self.cache / self.name).write_bytes(self.data)
        with (patch.object(mac, "_install_image") as mount,
              self.assertRaisesRegex(mac.MacInstallError, "SHA-256")):
            mac.install_disk_image(Mock(), local_dmg=supplied, download_dir=self.cache)
        mount.assert_not_called()

    def test_default_install_and_approved_package_reuse(self):
        self.cache.mkdir()
        (self.cache / self.name).write_bytes(self.data)
        with (patch.object(mac, "_download") as get, patch.object(mac, "_install_image") as install,
              patch.object(Path, "home", return_value=self.root)):
            mac.install_disk_image(Mock(), download_dir=self.cache)
        get.assert_not_called()
        self.assertEqual(install.call_args.args[1], self.root / "Applications")

    def test_mount_ditto_signature_gatekeeper_and_detach(self):
        calls = []

        def run(*argv):
            calls.append(argv)
            if argv[0] == "/usr/bin/ditto":
                exe = Path(argv[2]) / "Contents/MacOS/Mixxx"
                exe.parent.mkdir(parents=True)
                exe.touch()
                exe.chmod(0o755)

        with patch.object(mac, "_run", side_effect=run), patch.object(mac, "_publish", side_effect=os.rename):
            mac._install_image(self.root / "private.dmg", self.apps)
        self.assertEqual([Path(argv[0]).name for argv in calls], ["hdiutil", "ditto", "codesign", "spctl", "hdiutil"])
        self.assertIn("-readonly", calls[0])
        self.assertEqual(calls[-1][1:], ("detach", calls[0][-2]))
        self.assertTrue((self.apps / "Mixxx.app/Contents/MacOS/Mixxx").is_file())
        with patch.object(mac, "_run") as run_it, self.assertRaisesRegex(mac.MacInstallError, "already exists"):
            mac._install_image(self.root / "other.dmg", self.apps)
        run_it.assert_not_called()

    def test_failed_assessment_detaches_and_keeps_destination_clear(self):
        def verify(*argv):
            if argv[0] == "/usr/sbin/spctl":
                raise mac.MacInstallError("Gatekeeper refused")
        with (patch.object(mac, "_run", side_effect=verify) as run, patch.object(mac, "_publish") as publish,
              self.assertRaisesRegex(mac.MacInstallError, "Gatekeeper")):
            mac._install_image(self.root / "private.dmg", self.apps)
        publish.assert_not_called()
        self.assertEqual(run.call_args.args[:2], ("/usr/bin/hdiutil", "detach"))
        self.assertFalse((self.apps / "Mixxx.app").exists())

    def test_only_network_errors_offer_an_alternative(self):
        with (
            patch.object(mac.subprocess, "run", return_value=subprocess.CompletedProcess([], 22)) as curl,
            self.assertRaises(mac.DmgDownloadUnavailable),
        ):
            mac._download(self.root / "partial", self.name)
        argv = curl.call_args.args[0]
        self.assertEqual(argv[0:2], ("/usr/bin/curl", "--disable"))
        self.assertIn("--max-filesize", argv)
        with (patch.object(mac.subprocess, "run", return_value=subprocess.CompletedProcess([], 60)),
              self.assertRaises(mac.MacInstallError) as exc):
            mac._download(self.root / "package", self.name)
        self.assertNotIsInstance(exc.exception, mac.DmgDownloadUnavailable)


@unittest.skipUnless(sys.platform == "darwin" and os.environ.get("MARIANA_TEST_MIXXX_DMG"),
                     "Set MARIANA_TEST_MIXXX_DMG on a Mac for the real disk-image install")
class MacDiskImageAcceptanceTest(unittest.TestCase):
    def test_installs_and_rediscovers_from_reviewed_folders(self):
        source = Path(os.environ["MARIANA_TEST_MIXXX_DMG"]).expanduser().resolve(strict=True)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            apps = root / "My DJ apps"
            cache = root / "Downloads"
            with patch.object(setup, "_mixxx_folder_record", return_value=root / "profile" / "mixxx.txt"):
                plan = setup._mac_disk_image_plan()
                installed = setup.install_external_app(plan, lambda _: None, download_dir=cache,
                                                       install_dir=apps, local_dmg=source)
                self.assertIsInstance(installed, Path)
                self.assertEqual(installed, setup.find_external_app("mixxx"))
                self.assertTrue(installed.is_relative_to(apps.resolve()))
                self.assertTrue((cache / mac.mac_package()[0]).is_file())
