"""Offline coverage of the pinned MSI download fallback and verified host import."""
import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from mariana import external_app_setup
from mariana import mixxx_windows_installer as msi


class MixxxDownloadRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.destination = self.root / "both destinations"
        self.package = b"offline MSI fixture"
        self.enterContext(patch.object(msi, "_system_installer", return_value=self.root / "msiexec.exe"))
        self.enterContext(patch.object(msi, "_MSI_SHA256", hashlib.sha256(self.package).hexdigest()))
        self.winget = self.enterContext(patch.object(external_app_setup, "_winget_path", return_value="test-winget.exe"))
        self.network = self.enterContext(patch.object(msi, "_download", side_effect=self.forbidden))
        self.run = self.enterContext(patch.object(msi.subprocess, "run", side_effect=self.install_or_download))
        self.progress = []
        self.launched = 0
        self.winget_code = 0
        self.transfer = lambda target: (target / "Product 2.5.6 (x64).MSI").write_bytes(self.package)

    @staticmethod
    def forbidden(*_args):
        raise HTTPError(msi._MSI_URL, 403, "Forbidden", {}, io.BytesIO(b"server refusal"))

    def install_or_download(self, args, **kwargs):
        if isinstance(args, str):
            self.assertIn(f'INSTALL_ROOT="{self.destination}"', args)
            self.assertEqual(kwargs["executable"], str(self.root / "msiexec.exe"))
            cached = self.destination / msi.MSI_FILENAME
            self.assertEqual(cached.read_bytes(), self.package)
            self.launched += 1
            return subprocess.CompletedProcess(args, 0)
        self.assertEqual(args[:2], ["test-winget.exe", "download"])
        for option, value in (("--id", "Mixxx.Mixxx"), ("--version", "2.5.6"), ("--source", "winget"),
                              ("--architecture", "x64")):
            self.assertEqual(args[args.index(option) + 1], value)
        self.assertIn("--exact", args)
        self.assertIn("--skip-dependencies", args)
        self.assertNotIn("--ignore-security-hash", args)
        target = Path(args[args.index("--download-directory") + 1])
        self.assertTrue(target.is_relative_to(self.destination))
        nested = target / "Product artifacts"
        nested.mkdir()
        self.transfer(nested)
        return subprocess.CompletedProcess(args, self.winget_code)

    def install(self, **kwargs):
        msi.install_windows_msi(self.progress.append, download_dir=self.destination,
                                install_dir=self.destination, **kwargs)

    def test_403_falls_back_once_preserving_folders_and_retained_bytes(self):
        self.install()
        self.assertEqual(self.launched, 1)
        self.assertEqual(self.run.call_count, 2)
        self.assertTrue(any("403" in message and "WinGet" in message for message in self.progress))
        self.assertEqual(list(self.destination.iterdir()), [self.destination / msi.MSI_FILENAME])
        self.install()
        self.network.assert_called_once()
        self.winget.assert_called_once()
        self.assertEqual(self.launched, 2)

    def test_interrupted_direct_download_uses_fresh_winget_staging(self):
        def interrupt(path, _progress):
            path.write_bytes(b"partial bytes")
            raise ConnectionResetError()
        self.network.side_effect = interrupt
        self.install()
        self.assertEqual(self.launched, 1)
        self.assertEqual(list(self.destination.iterdir()), [self.destination / msi.MSI_FILENAME])

    def test_valid_host_msi_uses_no_network_and_stays_in_selected_folder(self):
        existing = self.root / "my file.msi"
        existing.write_bytes(self.package)
        self.install(local_msi=existing)
        self.assertEqual(self.launched, 1)
        self.assertEqual(existing.read_bytes(), self.package)
        self.network.assert_not_called()
        self.winget.assert_not_called()

    def test_wrong_selected_bytes_rejected_even_if_a_good_cache_exists(self):
        self.destination.mkdir()
        cached = self.destination / msi.MSI_FILENAME
        cached.write_bytes(self.package)
        other = self.root / "other.msi"
        other.write_bytes(b"unverified")
        with self.assertRaisesRegex(msi.WindowsInstallerError, "SHA-256") as raised:
            self.install(local_msi=other)
        self.assertNotIsInstance(raised.exception, msi.MixxxDownloadUnavailable)
        self.assertEqual(cached.read_bytes(), self.package)
        self.winget.assert_not_called()
        self.run.assert_not_called()

    def test_direct_integrity_failure_never_tries_a_second_source(self):
        self.network.side_effect = msi.WindowsInstallerError("SHA-256 mismatch")
        with self.assertRaisesRegex(msi.WindowsInstallerError, "SHA-256"):
            self.install()
        self.winget.assert_not_called()
        self.run.assert_not_called()
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_winget_wrong_bytes_stop_before_install(self):
        self.transfer = lambda target: (target / "updated.msi").write_bytes(b"different version")
        with self.assertRaisesRegex(msi.WindowsInstallerError, "SHA-256") as error:
            self.install()
        self.assertNotIsInstance(error.exception, msi.MixxxDownloadUnavailable)
        self.assertEqual(self.launched, 0)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_winget_missing_or_network_failed_is_recoverable(self):
        self.winget.return_value = None
        with self.assertRaisesRegex(msi.MixxxDownloadUnavailable, "403.*unavailable"):
            self.install()
        self.run.assert_not_called()
        self.winget.return_value = "test-winget.exe"
        self.winget_code = 1
        with self.assertRaisesRegex(msi.MixxxDownloadUnavailable, "403.*WinGet"):
            self.install()
        self.assertEqual(self.launched, 0)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_winget_security_checks_stop_before_recovery(self):
        for code in (0x8A150011, 0x8A15003A):
            self.winget_code = code
            with self.subTest(code=code), self.assertRaises(msi.WindowsInstallerError) as error:
                self.install()
            self.assertNotIsInstance(error.exception, msi.MixxxDownloadUnavailable)
        self.assertEqual(self.launched, 0)

    def test_unexpected_winget_layout_is_not_launched(self):
        def duplicate(target):
            for name in ("one.msi", "two.msi"):
                (target / name).write_bytes(self.package)
        self.transfer = duplicate
        with self.assertRaisesRegex(msi.MixxxDownloadUnavailable, "single requested"):
            self.install()
        self.assertEqual(self.launched, 0)

    def test_local_directory_with_msi_name_rejected(self):
        folder = self.root / "folder.msi"
        folder.mkdir()
        with self.assertRaisesRegex(msi.WindowsInstallerError, "ordinary MSI"):
            self.install(local_msi=folder)
        self.network.assert_not_called()
        self.run.assert_not_called()
