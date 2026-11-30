"""Linux setup offers the native repository or a separately reviewed user package."""
import os
import unittest
from pathlib import Path, PurePosixPath
from unittest.mock import Mock, patch

import mariana.external_app_setup as setup
import mariana.mixxx_linux_packages as linux
from mariana import mixxx_flatpak


class MixxxLinuxPackages(unittest.TestCase):
    def native(self, distribution, binaries, *, root=False, graphical=False, family=""):
        def resolve(name):
            return PurePosixPath("/usr/bin") / name if name in binaries else None

        with (patch.object(linux.platform, "freedesktop_os_release", return_value={"ID": distribution, "ID_LIKE": family}),
              patch.object(linux.Path, "exists", return_value=False),
              patch.object(linux.sys, "platform", "linux"),
              patch.object(os, "geteuid", return_value=int(not root), create=True),
              patch.dict(os.environ, {"DISPLAY": ":0"} if graphical else {}, clear=True)):
            return linux.native_package_plan(resolve)

    def test_each_distribution_prefers_its_manager_on_a_multi_manager_host(self):
        binaries = {"apt-get", "dnf", "pacman"}
        cases = (
            ("ubuntu", "", "APT", ("/usr/bin/apt-get", "-y", "--no-remove", "-o", "Dpkg::Use-Pty=0", "install", "mixxx")),
            ("fedora", "", "DNF", ("/usr/bin/dnf", "-y", "install", "mixxx")),
            ("endeavouros", "arch", "pacman", ("/usr/bin/pacman", "--sync", "--needed", "--noconfirm", "mixxx")),
        )
        for distribution, family, manager, command in cases:
            with self.subTest(distribution=distribution):
                plan, argv = self.native(distribution, binaries, root=True, family=family)
                self.assertEqual((plan.manager, argv), (manager, command))
                self.assertEqual(setup.folder_options(plan), (False, False))

    def test_dnf5_and_elevation_modes(self):
        plan, command = self.native("fedora", {"dnf5", "sudo", "pkexec"}, graphical=True)
        self.assertEqual(plan.manager, "DNF")
        self.assertEqual(command[:3], ("/usr/bin/pkexec", "--disable-internal-agent", "/usr/bin/dnf5"))
        _, command = self.native("arch", {"pacman", "pkexec", "sudo"})
        self.assertEqual(command[:3], ("/usr/bin/sudo", "-n", "/usr/bin/pacman"))
        with self.assertRaisesRegex(setup.ExternalAppError, "administrator approval"):
            self.native("debian", {"apt-get"})

    def test_immutable_or_missing_native_manager_allows_a_user_plan(self):
        self.assertIsNone(self.native("fedora", {"apt-get"}, root=True))
        with patch.object(linux.Path, "exists", return_value=True):
            self.assertIsNone(linux.native_package_plan(Mock(side_effect=AssertionError("system manager probed"))))
        fallback = setup.InstallPlan("mixxx", "Flatpak", "existing user source"), ("flatpak", "install")
        with (patch.object(setup.platform, "system", return_value="Linux"),
              patch.object(linux, "native_package_plan", side_effect=setup.ExternalAppError("requires admin")),
              patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=fallback)):
            self.assertEqual(setup._install_method("mixxx"), fallback)

    def test_exact_package_absence_is_distinct_from_auth_or_dependency_failures(self):
        for manager, msg in (("APT", "e: package 'mixxx' has no installation candidate"),
                             ("DNF", "no match for argument: mixxx"), ("pacman", "error: target not found: mixxx")):
            with self.subTest(manager=manager):
                error = setup._install_failure(manager, 1, msg)
                self.assertIsInstance(error, setup._NativeMixxxPackageMissing)
                self.assertIn(manager, str(error))
        for text in ("no match for argument: mixxx-other", "a password is required", "authentication failed", "download failed"):
            self.assertNotIsInstance(setup._install_failure("DNF", 1, text), setup._NativeMixxxPackageMissing)

    def test_fallback_needs_new_host_consent_and_revalidates_remote(self):
        native = setup.InstallPlan("mixxx", "DNF", "Fedora package")
        flatpak = setup.InstallPlan("mixxx", "Flatpak", "Install stable Mixxx from user Flathub.")
        alternate = (flatpak, ("flatpak", "install", "org.mixxx.Mixxx"))
        error = setup._install_failure("DNF", 1, "no match for argument: mixxx")
        exe = Path.cwd() / "Mixxx"
        for answer in ("yes", "n", None):
            with (self.subTest(answer=answer),
                  patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=alternate),
                  patch.object(setup, "install_external_app", side_effect=[error, exe]) as install):
                read = Mock(return_value=answer)
                result = setup.install_reviewed_app(native, Mock(), read, {})
                self.assertIn(flatpak.description, read.call_args.args[0])
                self.assertEqual(result, exe if answer == "yes" else None)
                self.assertEqual(install.call_count, 2 if answer == "yes" else 1)
        with (patch.object(setup.platform, "system", return_value="Linux"),
              patch.object(setup, "find_external_app", return_value=None),
              patch.object(mixxx_flatpak, "flatpak_install_plan", return_value=None),
              patch.object(setup.subprocess, "run") as run,
              self.assertRaisesRegex(setup.ExternalAppError, "source changed")):
            setup.install_external_app(flatpak, Mock())
        run.assert_not_called()
