"""Native application discovery, fixed package selection and same-process continuation."""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from unittest.mock import patch

from mariana import external_app_setup as setup


class ExternalAppSetup(unittest.TestCase):
    def test_rejects_unregistered_dependency_before_discovery(self):
        for app in ("", "Mixxx; echo test", "unknown", "mixxx --custom"):
            with self.subTest(app=app), self.assertRaises(setup.ExternalAppError):
                setup.external_app_install_plan(app)
        self.assertEqual(setup.MissingExternalApp("mixxx").app, "mixxx")

    def test_permission_description_and_exact_windows_package(self):
        winget = str(Path.cwd() / "winget.exe")
        with (patch.object(setup.platform, "system", return_value="Windows"),
              patch.object(setup, "_winget_path", return_value=winget),
              patch.object(setup.subprocess, "run") as runner):
            plan, argv = setup._install_method("mixxx")
            self.assertIn("terms", plan.description)
            self.assertIn("administrator", plan.description)
            self.assertEqual(argv[:7], (winget, "install", "--id", "Mixxx.Mixxx", "--exact", "--source", "winget"))
            runner.assert_not_called()

    def test_winget_discovery_skips_the_checkout_and_relative_entries(self):
        with tempfile.TemporaryDirectory() as temp:
            preferred = Path(temp) / "Microsoft/WindowsApps/winget.exe"
            preferred.parent.mkdir(parents=True)
            preferred.touch()
            preferred.chmod(0o700)
            with (patch.dict(os.environ, {"PATH": os.pathsep.join((".", str(Path.cwd()))),
                                         "LOCALAPPDATA": temp}, clear=True),
                  patch.object(setup.shutil, "which", side_effect=lambda name: str(preferred) if name == str(preferred) else None) as which):
                self.assertEqual(setup._winget_path(), str(preferred))
                os.environ.pop("LOCALAPPDATA")
                self.assertIsNone(setup._winget_path())
                which.assert_called_once_with(str(preferred))

    def test_windows_without_winget_uses_the_confirmed_msi_source(self):
        from mariana import mixxx_windows_installer as msi

        exe = Path.cwd() / "mixxx.exe"
        with (patch.object(setup.platform, "system", return_value="Windows"),
              patch.object(setup, "_winget_path", return_value=None),
              patch.object(msi, "supports_windows_msi", return_value=True),
              patch.object(msi, "install_windows_msi") as installer,
              patch.object(setup, "find_external_app", side_effect=[None, exe, None])):
            plan = setup.external_app_install_plan("mixxx")
            self.assertEqual(plan.manager, "Windows Installer")
            installer.assert_not_called()
            updates = []
            self.assertEqual(setup.install_external_app(plan, updates.append), exe)
            installer.assert_called_once_with(updates.append)
            installer.side_effect = msi.WindowsInstallerError("Windows Installer was cancelled.")
            with self.assertRaisesRegex(setup.ExternalAppError, "cancelled"):
                setup.install_external_app(plan, updates.append)

    def test_real_process_installs_outside_path_and_then_reuses_the_executable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            installer = root / "install_fixture.py"
            folder = root / "Program Files"
            installer.write_text("""from pathlib import Path
import os
p = Path(os.environ['ProgramFiles']) / 'Mixxx' / 'mixxx.exe'
p.parent.mkdir(parents=True)
p.write_text('fixture')
p.chmod(0o700)
""", encoding="utf-8")
            plan = setup.InstallPlan("mixxx", "WinGet", "Fixture installer")
            progress = []
            with (patch.dict(os.environ, {"PATH": temp, "ProgramFiles": str(folder), "ProgramW6432": "",
                                          "ProgramFiles(x86)": "", "LOCALAPPDATA": ""}),
                  patch.object(setup.platform, "system", return_value="Windows"),
                  patch.object(setup, "_install_method", return_value=(plan, (sys.executable, str(installer)))),
                  patch.object(setup, "_windows_registered_app", return_value=())):
                self.assertIsNone(setup.find_external_app("mixxx"))
                barrier = threading.Barrier(2)

                def install():
                    barrier.wait(timeout=5)
                    return setup.install_external_app(plan, progress.append)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    jobs = [pool.submit(install) for _ in range(2)]
                    for job in jobs:
                        self.assertEqual(job.result(timeout=10), folder / "Mixxx/mixxx.exe")
                self.assertEqual(len(progress), 2)
                self.assertEqual(os.environ["PATH"], temp)

    def test_changed_method_requires_new_consent(self):
        first = setup.InstallPlan("mixxx", "WinGet", "First source")
        second = setup.InstallPlan("mixxx", "Windows Installer", "Different source")
        with (patch.object(setup, "find_external_app", return_value=None),
              patch.object(setup, "_install_method", return_value=(second, ())),
              patch.object(setup.subprocess, "run") as runner,
              self.assertRaisesRegex(setup.ExternalAppError, "changed")):
            setup.install_external_app(first, lambda _: None)
        runner.assert_not_called()

    def test_manager_failure_timeout_and_missing_payload_are_reported(self):
        plan = setup.InstallPlan("mixxx", "WinGet", "source")
        with (patch.object(setup, "find_external_app", return_value=None),
              patch.object(setup, "_install_method", return_value=(plan, ("winget",))),
              patch.object(setup.subprocess, "run") as runner):
            for code, message in [(1602, "cancelled"), (0x8A15010C, "cancelled"), (350, "0x0000015E"), (0, "could not locate")]:
                with self.subTest(code=code), self.assertRaisesRegex(setup.ExternalAppError, message):
                    runner.return_value.returncode = code
                    setup.install_external_app(plan, lambda _: None)
            runner.side_effect = subprocess.TimeoutExpired("winget", 1800)
            with self.assertRaisesRegex(setup.ExternalAppError, "Timed out"):
                setup.install_external_app(plan, lambda _: None)

    def test_winget_already_installed_receipt_requires_a_real_executable(self):
        plan = setup.InstallPlan("mixxx", "WinGet", "source")
        executable = Path.cwd() / "mixxx.exe"
        with (patch.object(setup, "find_external_app", side_effect=[None, executable, None, None]),
              patch.object(setup, "_install_method", return_value=(plan, ("winget",))),
              patch.object(setup.subprocess, "run") as runner):
            runner.return_value.returncode = 0x8A15010D
            self.assertEqual(setup.install_external_app(plan, lambda _: None), executable)
            with self.assertRaisesRegex(setup.ExternalAppError, "could not locate"):
                setup.install_external_app(plan, lambda _: None)

    def test_managed_rsgain_component_uses_exact_selected_executable(self):
        from mariana import toolchain

        with (tempfile.TemporaryDirectory() as temp,
              patch.object(setup, "find_external_app", return_value=None),
              patch.object(toolchain, "platform_key", return_value="win32-x64"),
              patch.object(toolchain, "ToolchainManager", autospec=True) as make_manager):
            manager = make_manager.return_value
            manager.session = unittest.mock.Mock()
            manager.bootstrap_manifest.return_value = {"platforms": {"win32-x64": []}}
            manager.bootstrap_artifacts.return_value = [toolchain.BootstrapArtifact("rsgain", "", "", "zip", ("rsgain",))]
            exe = Path(temp) / "rsgain.exe"
            exe.touch()
            exe.chmod(0o700)
            manager.install_missing.return_value = {"rsgain": str(exe)}
            plan = setup.external_app_install_plan("rsgain")
            manager.install_missing.assert_not_called()
            self.assertEqual(setup.install_external_app(plan, lambda _: None), exe)
            manager.install_missing.assert_called_once_with({"rsgain"})
            manager.bootstrap_artifacts.return_value = []
            with self.assertRaisesRegex(setup.ExternalAppError, "No verified rsgain"):
                setup.external_app_install_plan("rsgain")

    def test_macos_uses_installed_homebrew_cask(self):
        with tempfile.TemporaryDirectory() as temp:
            brew = Path(temp) / "brew"
            brew.touch()
            brew.chmod(0o700)
            with (patch.object(setup.platform, "system", return_value="Darwin"),
                  patch.object(setup.shutil, "which", return_value=str(brew))):
                plan, argv = setup._install_method("mixxx")
                self.assertEqual((plan.manager, argv), ("Homebrew", (str(brew), "install", "--cask", "mixxx")))

    def test_linux_interactive_and_headless_paths_never_read_a_password(self):
        with (patch.object(setup.platform, "system", return_value="Linux"),
              patch.object(setup.sys, "platform", "linux"), patch.object(setup, "Path", PurePosixPath),
              patch.object(setup, "_executable", side_effect=lambda candidates: next(iter(candidates))),
              patch.object(os, "geteuid", return_value=501, create=True), patch.dict(os.environ, {}, clear=True)):
            plan, argv = setup._install_method("mixxx")
            self.assertEqual(plan.manager, "APT")
            self.assertEqual(argv[:3], ("/usr/bin/sudo", "-n", "/usr/bin/apt-get"))
            os.environ["WAYLAND_DISPLAY"] = "wayland-0"
            plan, argv = setup._install_method("mixxx")
            self.assertIn("authentication", plan.description)
            self.assertEqual(argv[:3], ("/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/apt-get"))
            self.assertEqual(argv[-2:], ("install", "mixxx"))
