"""Exercise the Windows fallback without fetching a binary or installing software."""
import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import mixxx_windows_installer as installer


class FakeDownload(io.BytesIO):
    status = 200

    def geturl(self):
        return installer._MSI_URL


class MixxxWindowsInstallerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.msiexec = Path(self.directory.name) / "System32" / "msiexec.exe"
        self.msiexec.parent.mkdir()
        self.msiexec.touch()
        self.package = b"installer fixture"
        self.progress = []

    def mock_install(self, code=0, **options):
        downloaded = FakeDownload(self.package)
        network = Mock()
        network.open.return_value = downloaded
        if url := options.get("url"):
            downloaded.geturl = lambda: url
        files = []

        def start(argv, *, check):
            executable, action, path, restart = argv
            self.assertEqual((executable, action, restart, check), (str(self.msiexec), "/i", "/norestart", False))
            files.append(Path(path))
            self.assertEqual(files[0].read_bytes(), self.package)
            return subprocess.CompletedProcess(argv, code)

        executor = Mock(side_effect=start)
        try:
            with (patch.object(installer, "_system_installer", return_value=self.msiexec),
                  patch.object(installer, "build_opener", return_value=network),
                  patch.object(installer.subprocess, "run", executor),
                  patch.object(installer, "_MSI_SHA256", options.get("digest", hashlib.sha256(self.package).hexdigest())),
                  patch.object(installer, "_MAX_BYTES", options.get("limit", 1000))):
                installer.install_windows_msi(self.progress.append)
        finally:
            network.open.assert_called_once_with(installer._MSI_URL, timeout=30)
            self.assertTrue(downloaded.closed)
            self.assertEqual(executor.call_count, 0 if options else 1)
            self.assertTrue(all(not path.exists() for path in files))

    def test_installs_verified_package_and_removes_temporary_copy(self):
        self.mock_install()
        self.assertTrue(any("verified" in message for message in self.progress))

    def test_restart_condition_allows_immediate_rediscovery(self):
        for code in (1641, 3010):
            with self.subTest(code=code):
                self.mock_install(code)
                self.assertIn("Checking whether Mixxx can launch now", self.progress[-1])

    def test_cancel_failure_and_busy_exit_cleanup(self):
        for code, message in ((1602, "cancelled"), (1618, "busy"), (1603, "1603")):
            with self.subTest(code=code), self.assertRaisesRegex(installer.WindowsInstallerError, message):
                self.mock_install(code)

    def test_unverified_and_oversize_downloads_do_not_launch(self):
        for options, message in (({"digest": "0" * 64}, "SHA-256"), ({"limit": 2}, "size"),
                                 ({"url": "https://example.org/"}, "destination")):
            with self.subTest(options=options), self.assertRaisesRegex(installer.WindowsInstallerError, message):
                self.mock_install(**options)

    def test_keeps_installer_on_cancel_and_reuses_verified_download(self):
        downloads = Path(self.directory.name) / "DJ downloads"
        cached = downloads / installer._MSI_FILENAME
        network = Mock()
        network.open.return_value = FakeDownload(self.package)
        with (patch.object(installer, "_system_installer", return_value=self.msiexec),
              patch.object(installer, "build_opener", return_value=network),
              patch.object(installer, "_MSI_SHA256", hashlib.sha256(self.package).hexdigest()),
              patch.object(installer.subprocess, "run") as start):
            start.return_value.returncode = 1602
            with self.assertRaisesRegex(installer.WindowsInstallerError, "cancelled"):
                installer.install_windows_msi(self.progress.append, download_dir=downloads)
            self.assertEqual(cached.read_bytes(), self.package)
            start.return_value.returncode = 0
            installer.install_windows_msi(self.progress.append, download_dir=downloads)
            self.assertEqual(cached.read_bytes(), self.package)
            network.open.assert_called_once()
            self.assertEqual(start.call_count, 2)
            launched = Path(start.call_args.args[0][2])
            self.assertEqual(launched.parent.parent, downloads)
            self.assertEqual(launched.name, cached.name)
            self.assertFalse(launched.exists())

    def test_passes_selected_install_folder_with_spaces_to_windows_installer(self):
        downloads = Path(self.directory.name) / "My downloads"
        selected = Path(self.directory.name) / "DJ & studio" / "Mixxx"
        network = Mock()
        network.open.return_value = FakeDownload(self.package)
        with (patch.object(installer, "_system_installer", return_value=self.msiexec),
              patch.object(installer, "build_opener", return_value=network),
              patch.object(installer, "_MSI_SHA256", hashlib.sha256(self.package).hexdigest()),
              patch.object(installer.subprocess, "run") as start):
            start.return_value.returncode = 0
            installer.install_windows_msi(self.progress.append, download_dir=downloads, install_dir=selected)
        start.assert_called_once()
        self.assertEqual(start.call_args.kwargs, {"executable": str(self.msiexec), "check": False})
        command = start.call_args.args[0]
        self.assertTrue(command.startswith(subprocess.list2cmdline([str(self.msiexec), "/i"]) + " "))
        self.assertTrue(command.endswith(f'/norestart /qb INSTALL_ROOT="{selected}"'))
        self.assertIn(str(downloads), command)
        self.assertIn(installer._MSI_FILENAME, command)

    def test_wrong_file_at_chosen_location_is_preserved_and_never_executed(self):
        downloads = Path(self.directory.name)
        cached = downloads / installer._MSI_FILENAME
        cached.write_bytes(b"personal file")
        with (patch.object(installer, "_system_installer", return_value=self.msiexec),
              patch.object(installer, "build_opener") as network, patch.object(installer.subprocess, "run") as start,
              self.assertRaises(installer.WindowsInstallerError)):
            installer.install_windows_msi(self.progress.append, download_dir=downloads)
        network.assert_not_called()
        start.assert_not_called()
        self.assertEqual(cached.read_bytes(), b"personal file")

    def test_cache_replacement_after_verification_stops_before_elevation(self):
        downloads = Path(self.directory.name)
        old = downloads / installer._MSI_FILENAME
        old.write_bytes(b"changed after caching")
        with (patch.object(installer, "_system_installer", return_value=self.msiexec),
              patch.object(installer, "retain_package", return_value=old), patch.object(installer.subprocess, "run") as start,
              self.assertRaisesRegex(installer.WindowsInstallerError, "changed")):
            installer.install_windows_msi(self.progress.append, download_dir=downloads)
        self.assertEqual(list(downloads.glob(".mariana-install-*")), [])
        self.assertEqual(old.read_bytes(), b"changed after caching")
        start.assert_not_called()

    def test_invalid_folders_fail_before_downloading_or_installing(self):
        with (patch.object(installer, "_system_installer", return_value=self.msiexec),
              patch.object(installer, "build_opener") as network, patch.object(installer.subprocess, "run") as start):
            for field, folder in (("download_dir", Path("elsewhere")), ("install_dir", Path("elsewhere")),
                                  ("install_dir", Path(self.directory.name) / 'invalid"path')):
                with self.subTest(field=field, folder=folder), self.assertRaisesRegex(installer.WindowsInstallerError, "absolute"):
                    installer.install_windows_msi(self.progress.append, **{field: folder})
        network.assert_not_called()
        start.assert_not_called()

    def test_blocks_foreign_redirect_before_following(self):
        with (patch.object(installer.HTTPRedirectHandler, "redirect_request") as follow,
              self.assertRaisesRegex(installer.WindowsInstallerError, "destination")):
            installer._PublisherRedirect().redirect_request(None, None, 302, "", {}, "https://example.org/file.msi")
        follow.assert_not_called()

    def test_system_installer_requires_native_x64_and_absolute_system_root(self):
        with (patch.object(installer.sys, "platform", "win32"),
              patch.dict(installer.os.environ, {"SystemRoot": self.directory.name, "PROCESSOR_ARCHITEW6432": "AMD64"}),
              patch.object(installer.platform, "machine", return_value="x86")):
            self.assertEqual(installer._system_installer(), self.msiexec)
            with patch.dict(installer.os.environ, {"PROCESSOR_ARCHITEW6432": "ARM64"}):
                self.assertFalse(installer.supports_windows_msi())
            with patch.dict(installer.os.environ, {"SystemRoot": "."}):
                self.assertFalse(installer.supports_windows_msi())
