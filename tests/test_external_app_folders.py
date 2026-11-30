"""Host-approved package folders and discovery after installation."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import external_app_setup as setup
from mariana import mixxx_windows_installer as msi
from mariana import toolchain
from mariana.paths import RuntimePaths


class ExternalAppFolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.download = self.root / "Package downloads"
        self.install = self.root / "Music apps"
        self.updates = []
        paths = RuntimePaths(self.root, self.root / "listener", profile_root=self.root / "host")
        self.enterContext(patch.object(setup, "runtime_paths", return_value=paths))

    def test_winget_routes_custom_folders_to_pinned_msi_and_remembers_exact_location(self):
        with (patch.object(setup.platform, "system", return_value="Windows"),
              patch.object(setup, "_winget_path", return_value="winget"),
              patch.object(msi, "supports_windows_msi", return_value=True),
              patch.object(msi, "install_windows_msi") as install, patch.object(setup.subprocess, "run") as run,
              patch.object(setup.shutil, "which", return_value=None),
              patch.object(setup, "_mixxx_locations", return_value=[])):
            plan = setup.external_app_install_plan("mixxx")
            self.assertEqual(setup.folder_options(plan), (True, True))
            self.assertIn("MSI", setup.folder_install_description(plan, download_dir=self.download))
            self.assertEqual(setup.folder_install_description(plan), plan.description)

            # Simulate the executable the official MSI actually places in INSTALL_ROOT.
            executable = self.install / "mixxx.exe"

            def write_payload(progress, *, download_dir, install_dir):
                self.assertEqual((download_dir, install_dir), (self.download, self.install))
                self.install.mkdir()
                executable.touch()
                executable.chmod(0o700)

            install.side_effect = write_payload
            self.assertEqual(setup.install_external_app(plan, self.updates.append, download_dir=self.download,
                                                       install_dir=self.install), executable)
            install.assert_called_once()
            run.assert_not_called()
            self.assertIn("Windows Installer", self.updates[0])
            self.assertTrue(all(str(self.root) not in update for update in self.updates))
            self.assertEqual(setup.find_external_app("mixxx"), executable)
            executable.unlink()
            self.assertIsNone(setup.find_external_app("mixxx"))

    def test_explicit_folder_cannot_fall_back_to_some_other_installation(self):
        with (patch.object(setup.platform, "system", return_value="Windows"),
              patch.object(setup, "_winget_path", return_value="winget"),
              patch.object(msi, "supports_windows_msi", return_value=True),
              patch.object(msi, "install_windows_msi"),
              patch.object(setup, "find_external_app", return_value=self.root / "other" / "mixxx.exe") as global_find):
            plan = setup.external_app_install_plan("mixxx")
            with self.assertRaisesRegex(setup.ExternalAppError, "chosen installation folder"):
                setup.install_external_app(plan, self.updates.append, install_dir=self.install)
            global_find.assert_not_called()
            self.assertFalse(setup._mixxx_folder_record().exists())

    def test_brew_receives_cache_and_cask_appdir_without_changing_parent_environment(self):
        plan = setup.InstallPlan("mixxx", "Homebrew", "Use the Homebrew cask.")
        command = ("brew", "install", "--cask", "mixxx")
        executable = self.install / "Mixxx.app" / "Contents" / "MacOS" / "mixxx"
        original = os.environ.get("HOMEBREW_CACHE")

        def fake_brew(argv, **options):
            self.assertEqual(argv, ("brew", "install", "--cask", f"--appdir={self.install}", "mixxx"))
            self.assertEqual(options["env"]["HOMEBREW_CACHE"], str(self.download))
            executable.parent.mkdir(parents=True)
            executable.touch()
            executable.chmod(0o700)
            return Mock(returncode=0)

        with (patch.object(setup, "_install_method", return_value=(plan, command)),
              patch.object(setup.platform, "system", return_value="Darwin"),
              patch.object(setup.subprocess, "run", side_effect=fake_brew) as runner):
            self.assertEqual(setup.folder_options(plan), (True, True))
            self.assertIn("cache", setup.folder_install_description(plan, download_dir=self.download))
            self.assertEqual(setup.install_external_app(plan, self.updates.append, download_dir=self.download,
                                                       install_dir=self.install), executable)
            self.assertEqual(setup.find_external_app("mixxx"), executable)
            runner.assert_called_once()
        self.assertEqual(os.environ.get("HOMEBREW_CACHE"), original)

    def test_directory_validation_and_unsupported_managers_stop_before_install(self):
        for manager, supported in (("WinGet", False), ("APT", False), ("Windows Installer", True)):
            plan = setup.InstallPlan("mixxx", manager, "source")
            with (self.subTest(manager=manager),
                  patch.object(setup, "_install_method", return_value=(plan, ())),
                  patch.object(msi, "supports_windows_msi", return_value=False),
                  patch.object(msi, "install_windows_msi") as install, patch.object(setup.subprocess, "run") as run):
                self.assertEqual(setup.folder_options(plan), (supported, supported))
                with self.assertRaisesRegex(setup.ExternalAppError, "absolute|manages"):
                    setup.install_external_app(plan, self.updates.append, download_dir=Path("relative"))
                if supported:
                    occupied = self.root / "ordinary.txt"
                    occupied.write_text("keep", encoding="utf-8")
                    with self.assertRaisesRegex(setup.ExternalAppError, "folder"):
                        setup.install_external_app(plan, self.updates.append, install_dir=occupied)
                    self.assertEqual(occupied.read_text(encoding="utf-8"), "keep")
                run.assert_not_called()
                install.assert_not_called()

    def test_replaygain_forwards_both_choices_and_returns_only_verified_executable(self):
        plan = setup.InstallPlan("rsgain", "Mariana media tools", "Use the managed component.")
        executable = self.install / "rsgain.exe"
        executable.parent.mkdir()
        executable.touch()
        executable.chmod(0o700)
        with (patch.object(setup, "_install_method", return_value=(plan, ())),
              patch.object(toolchain, "ToolchainManager") as manager):
            manager.return_value.install_missing.return_value = {"rsgain": str(executable)}
            self.assertEqual(setup.folder_options(plan), (True, True))
            self.assertEqual(setup.install_external_app(plan, self.updates.append, download_dir=self.download,
                                                       install_dir=self.install), executable)
            manager.return_value.install_missing.assert_called_once_with({"rsgain"}, download_dir=self.download,
                                                                         install_dir=self.install)

            other = self.root / "elsewhere" / "rsgain.exe"
            other.parent.mkdir()
            other.touch()
            other.chmod(0o700)
            manager.return_value.install_missing.return_value = {"rsgain": str(other)}
            with self.assertRaisesRegex(setup.ExternalAppError, "chosen installation folder"):
                setup.install_external_app(plan, self.updates.append, install_dir=self.install)
