"""Rehearse host lookup, approval changes and package recovery without starting installers."""

import os
import subprocess
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from mariana import external_app_setup as setup
from mariana import mixxx_flatpak, mixxx_linux_packages, mixxx_macos_installer, studio_jobs, toolchain


class HostLookupTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()

    def test_windows_registration_and_local_roots_are_checked_in_order(self):
        winreg = SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, OpenKey=MagicMock(), QueryValueEx=Mock())
        user = self.home / "User installation" / "mixxx.exe"
        machine = self.home / "Machine"
        winreg.QueryValueEx.side_effect = [(f'"{user}"', 0), (f'"{machine}";{self.home}', 0), (7, 1), (None, 1)]
        env = {"LOCALAPPDATA": str(self.home), "ProgramFiles": str(machine)}
        with (
            patch.dict(sys.modules, {"winreg": winreg}),
            patch.object(setup, "sys", SimpleNamespace(platform="win32")),
            patch.dict(os.environ, env, clear=True),
        ):
            self.assertEqual(list(setup._mixxx_locations("Windows")), [
                machine / "Mixxx" / "mixxx.exe", self.home / "Programs" / "Mixxx" / "mixxx.exe",
                user, machine / "mixxx.exe", self.home / "mixxx.exe",
            ])
        with patch.object(setup, "sys", SimpleNamespace(platform="darwin")):
            self.assertEqual(list(setup._windows_registered_app()), [])
        self.assertEqual(len(list(setup._mixxx_locations("Darwin"))), 4)
        self.assertEqual(len(list(setup._mixxx_locations("Linux"))), 2)
        self.assertEqual(list(setup._mixxx_locations("Other")), [])

    def test_partial_registry_permissions_do_not_skip_machine_search(self):
        winreg = SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=2, OpenKey=MagicMock(), QueryValueEx=Mock())
        winreg.QueryValueEx.side_effect = [PermissionError(), PermissionError(), (str(self.home), 0), PermissionError()]
        with (
            patch.dict(sys.modules, {"winreg": winreg}),
            patch.object(setup, "sys", SimpleNamespace(platform="win32")),
        ):
            self.assertEqual(list(setup._windows_registered_app()), [self.home])

    def test_winget_search_skips_current_directory_and_relative_entries(self):
        binary = self.home / "winget.exe"
        with (
            patch.dict(os.environ, {"LOCALAPPDATA": ""}),
            patch.object(os, "get_exec_path", return_value=["", "relative", str(Path.cwd()), str(self.home / "old"),
                                                          str(self.home)]),
            patch.object(setup.shutil, "which", side_effect=[None, str(binary)]) as which,
        ):
            self.assertEqual(setup._winget_path(), str(binary))
            self.assertEqual(which.call_count, 2)
            which.assert_called_with(str(binary))

    def test_custom_location_is_preferred_and_bad_records_are_ignored(self):
        record = self.home / "folder.txt"
        executable = self.home / "mixxx.exe"
        executable.touch()
        executable.chmod(0o755)
        with (
            patch.object(setup, "_mixxx_folder_record", return_value=record),
            patch.object(setup.platform, "system", return_value="Windows"),
            patch.object(setup.shutil, "which") as lookup,
        ):
            setup._remember_mixxx(self.home)
            self.assertEqual(setup.find_external_app("mixxx"), executable)
            lookup.assert_not_called()
            self.assertIsNone(setup._custom_mixxx(self.home, "Linux"))
            for value in (b"relative", b"\xff", b"x" * 32769):
                record.write_bytes(value)
                self.assertIsNone(setup._stored_mixxx("Windows"))
        with (
            patch.object(setup.platform, "system", return_value="Linux"),
            patch.object(setup.shutil, "which", return_value=str(executable)),
        ):
            self.assertEqual(setup.find_external_app("mixxx"), executable)

    def test_separate_media_tools_and_flatpak_lookup(self):
        binary = self.home / "rsgain.exe"
        binary.touch()
        binary.chmod(0o755)
        with patch.object(toolchain, "find_tool_executable", return_value=str(binary)):
            self.assertEqual(setup.find_external_app("rsgain"), binary)
        flatpak = mixxx_flatpak.FlatpakMixxx(self.home / "flatpak")
        with (
            patch.object(setup.platform, "system", return_value="Linux"),
            patch.object(setup.shutil, "which", return_value=None),
            patch.object(setup, "_mixxx_locations", return_value=[]),
            patch.object(setup, "installed_flatpak_mixxx", return_value=flatpak),
        ):
            self.assertEqual(setup.find_external_app("mixxx"), flatpak)

    def test_windows_without_a_supported_package_and_mac_without_a_cask(self):
        with (
            patch.object(setup.platform, "system", return_value="Windows"),
            patch.object(setup, "_winget_path", return_value=None),
            patch("mariana.mixxx_windows_installer.supports_windows_msi", return_value=False),
            self.assertRaisesRegex(setup.ExternalAppError, "WinGet is unavailable"),
        ):
            setup.external_app_install_plan("mixxx")
        with (
            patch.object(setup.platform, "system", return_value="Darwin"),
            patch.object(setup.shutil, "which", return_value=None),
            patch.object(setup, "_executable", return_value=None),
            patch.object(mixxx_macos_installer, "mac_package", side_effect=mixxx_macos_installer.MacInstallError("CPU")),
            self.assertRaisesRegex(setup.ExternalAppError, "CPU"),
        ):
            setup.external_app_install_plan("mixxx")

    def test_linux_fallback_requires_a_configured_source(self):
        plan = setup.InstallPlan("mixxx", "Flatpak", "Install reviewed package")
        with (
            patch.object(setup.platform, "system", return_value="Linux"),
            patch.object(mixxx_linux_packages, "native_package_plan", return_value=None) as native,
            patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=(plan, ("flatpak",))) as remote,
        ):
            self.assertEqual(setup.external_app_install_plan("mixxx"), plan)
            remote.return_value = None
            with self.assertRaisesRegex(setup.ExternalAppError, "No supported"):
                setup.external_app_install_plan("mixxx")
            native.side_effect = setup.ExternalAppError("no authority")
            with self.assertRaisesRegex(setup.ExternalAppError, "no authority"):
                setup.external_app_install_plan("mixxx")
            remote.return_value = (plan, ("flatpak",))
            self.assertEqual(setup.external_app_install_plan("mixxx"), plan)
        with patch.object(setup.platform, "system", return_value="other"), self.assertRaises(setup.ExternalAppError):
            setup.external_app_install_plan("mixxx")

    def test_unsupported_rsgain_bundle_always_releases_http_session(self):
        with (
            patch.object(toolchain, "ToolchainManager") as factory,
            patch.object(toolchain, "platform_key", return_value="linux-x64"),
        ):
            manager = factory.return_value
            manager.bootstrap_manifest.return_value = {"platforms": {}}
            manager.artifact.return_value.executables = {}
            with self.assertRaisesRegex(setup.ExternalAppError, "No verified"):
                setup.external_app_install_plan("rsgain")
            manager.session.close.assert_called_once()


class InstallSourceTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job = studio_jobs.StudioJob()
        self.enterContext(patch.object(studio_jobs, "mixxx", self.job))
        self.find = self.enterContext(patch.object(setup, "find_external_app", return_value=None))
        self.run = self.enterContext(patch.object(subprocess, "run"))
        self.progress = Mock()

    def test_cancel_while_rechecking_package_never_starts_the_installer(self):
        plan = setup.InstallPlan("mixxx", "WinGet", "Approved")
        check = threading.Event()
        gate = threading.Event()

        def recheck(_):
            check.set()
            gate.wait(3)
            return plan, ("winget.exe",)

        with patch.object(setup, "_install_method", side_effect=recheck):
            self.job.start(lambda: setup.install_external_app(plan, self.job.progress), grace=0)
            try:
                self.assertTrue(check.wait(2))
                self.assertIn("requested", self.job.respond())
            finally:
                gate.set()
                self.job.thread.join(2)
        self.assertEqual(self.job.status(), "cancelled")
        self.run.assert_not_called()

    def test_cancelling_a_queued_install_does_not_wait_for_the_other_package_manager(self):
        plan = setup.InstallPlan("mixxx", "WinGet", "Approved")
        started = threading.Event()

        def install():
            self.job.checkpoint()
            started.set()
            setup.install_external_app(plan, self.job.progress)

        with setup._INSTALL_LOCK:
            self.job.start(install)
            self.assertTrue(started.wait(2))
            self.assertIn("requested", self.job.respond())
            self.job.thread.join(2)
            self.assertEqual(self.job.status(), "cancelled")
            self.assertTrue(setup._INSTALL_LOCK.locked())
        self.find.assert_not_called()
        self.run.assert_not_called()

    def test_changed_source_incompatible_files_and_locations_refuse_before_execution(self):
        plan = setup.InstallPlan("mixxx", "APT", "Approved")
        with patch.object(setup, "_install_method", return_value=(plan, ("apt",))):
            for options, message in (({"install_dir": self.root}, "own folders"),
                                     ({"local_dmg": self.root / "a.dmg"}, "disk image"),
                                     ({"local_msi": self.root / "a.msi"}, "only for Windows")):
                with self.subTest(options=options), self.assertRaisesRegex(setup.ExternalAppError, message):
                    setup.install_external_app(plan, self.progress, **options)
        with (
            patch.object(setup.platform, "system", return_value="Linux"),
            patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=None),
            self.assertRaisesRegex(setup.ExternalAppError, "source changed"),
        ):
            setup.install_external_app(setup.InstallPlan("mixxx", "Flatpak", "Approved"), self.progress)
        self.run.assert_not_called()

    def test_missing_native_package_without_a_fallback_does_not_prompt(self):
        error = setup._install_failure("APT", 100, "E: unable to locate package mixxx")
        read = Mock()
        with (
            patch.object(setup, "install_external_app", side_effect=error),
            patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=None),
            self.assertRaisesRegex(setup.ExternalAppError, "configured repositories"),
        ):
            setup.install_reviewed_app(setup.InstallPlan("mixxx", "APT", "Approved"), self.progress, read, {})
        read.assert_not_called()
        self.assertIn("Another package", str(setup._install_failure("WinGet", 1618, "")))

    def test_homebrew_enforces_reviewed_folders_and_rejects_empty_commands(self):
        brew = setup.InstallPlan("mixxx", "Homebrew", "Install cask.")
        self.assertIn("cache", setup.folder_install_description(brew, download_dir=self.root))
        self.assertEqual(setup.folder_install_description(brew, install_dir=self.root), brew.description)
        with (
            patch.object(setup, "_install_method", return_value=(brew, ())) as plan,
            patch.object(setup, "_custom_mixxx", return_value=self.root / "Mixxx"),
            patch.object(setup, "_remember_mixxx"),
        ):
            with self.assertRaisesRegex(setup.ExternalAppError, "no command"):
                setup.install_external_app(brew, self.progress)
            plan.return_value = brew, ("brew", "install", "--cask", "mixxx")
            self.run.return_value.returncode = 0
            for opts in ({"install_dir": self.root}, {"download_dir": self.root}):
                self.find.return_value = self.root / "Mixxx"
                self.assertEqual(setup.install_external_app(brew, self.progress, **opts), self.root / "Mixxx")
                self.assertEqual(self.run.call_args.kwargs["stdin"], subprocess.DEVNULL)
                if "install_dir" in opts:
                    self.assertIn(f"--appdir={self.root}", self.run.call_args.args[0])
                else:
                    self.assertEqual(self.run.call_args.kwargs["env"]["HOMEBREW_CACHE"], str(self.root))

    def test_rsgain_component_cannot_escape_reviewed_directory(self):
        plan = setup.InstallPlan("rsgain", "Mariana media tools", "Approved")
        with (
            patch.object(setup, "_install_method", return_value=(plan, ())),
            patch.object(toolchain, "ToolchainManager") as factory,
        ):
            manager = factory.return_value
            manager.install_missing.side_effect = OSError("read only")
            with self.assertRaisesRegex(setup.ExternalAppError, "chosen folders"):
                setup.install_external_app(plan, self.progress, install_dir=self.root)
            with self.assertRaisesRegex(setup.ExternalAppError, "downloaded or verified"):
                setup.install_external_app(plan, self.progress)
            manager.install_missing.side_effect = None
            manager.install_missing.return_value = {}
            with self.assertRaisesRegex(setup.ExternalAppError, "provide an executable"):
                setup.install_external_app(plan, self.progress)
            binary = self.root / "rsgain.exe"
            binary.touch()
            binary.chmod(0o755)
            manager.install_missing.return_value = {"rsgain": str(binary)}
            with self.assertRaisesRegex(setup.ExternalAppError, "missing from"):
                setup.install_external_app(plan, self.progress, install_dir=self.root / "selected")
            self.assertEqual(manager.session.close.call_count, 4)
