"""Continue a reviewed Mixxx installation on the host after download routes are unavailable."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import external_app_setup as setup
from mariana import mixxx_windows_installer as msi


class LocalMixxxRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.root.resolve()
        self.folder = self.root / "chosen DJ folder"
        self.folder.mkdir()
        self.locations = {"download_dir": self.folder, "install_dir": self.folder}
        self.plan = setup.InstallPlan("mixxx", "Windows Installer", "Use the verified publisher MSI")
        self.exe = self.folder / "mixxx.exe"
        self.updates = []
        self.enterContext(patch.object(setup, "_install_method", return_value=(self.plan, ())))
        self.enterContext(patch.object(setup, "_remember_mixxx"))
        self.enterContext(patch.object(setup, "_custom_mixxx", return_value=self.exe))
        self.install_msi = self.enterContext(patch.object(msi, "install_windows_msi"))
        self.unavailable = msi.MixxxDownloadUnavailable("Mixxx download returned HTTP 403.")

    def run_review(self, read, locations=None):
        return setup.install_reviewed_app(self.plan, self.updates.append, read,
                                          self.locations if locations is None else locations)

    def test_enter_continues_with_verified_file_in_both_reviewed_folders(self):
        self.install_msi.side_effect = [self.unavailable, None]
        source = self.folder / msi.MSI_FILENAME

        def read(question):
            self.assertIn(str(source), question)
            self.assertIn(msi.MSI_SHA256, question)
            self.assertIn("https://mixxx.org/download/", question)
            unlocked = setup._INSTALL_LOCK.acquire(blocking=False)
            self.assertTrue(unlocked)
            setup._INSTALL_LOCK.release()
            source.write_bytes(b"test source")
            return ""

        self.assertEqual(self.run_review(read), self.exe)
        self.assertEqual(self.install_msi.call_count, 2)
        self.assertEqual(self.install_msi.call_args.kwargs, {**self.locations, "local_msi": source})
        self.assertNotIn(str(self.folder), "\n".join(self.updates))

    def test_install_only_can_take_quoted_local_path_with_spaces(self):
        self.install_msi.side_effect = [self.unavailable, None]
        source = self.root / "Saved elsewhere (1).msi"
        source.touch()
        read = Mock(side_effect=["relative.msi", str(self.root / "missing.msi"), f'"{source}"'])
        self.assertEqual(self.run_review(read, {"install_dir": self.folder}), self.exe)
        self.assertEqual(self.install_msi.call_args.kwargs,
                         {"download_dir": None, "install_dir": self.folder, "local_msi": source})
        self.assertIn("could not find", read.call_args.args[0])
        self.assertNotIn(str(self.root), "\n".join(self.updates))

    def test_cancel_and_revoked_host_question_do_not_run_installer_again(self):
        self.install_msi.side_effect = self.unavailable
        for reply in ("cancel", None):
            with self.subTest(reply=reply):
                self.install_msi.reset_mock()
                self.assertIsNone(self.run_review(Mock(return_value=reply)))
                self.install_msi.assert_called_once()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_invalid_paths_are_bounded(self):
        self.install_msi.side_effect = self.unavailable
        read = Mock(return_value="missing")
        with self.assertRaisesRegex(setup.ExternalAppError, "usable local installer"):
            self.run_review(read)
        self.assertEqual(read.call_count, 3)
        self.install_msi.assert_called_once()

    def test_integrity_failure_does_not_offer_another_package(self):
        self.install_msi.side_effect = msi.WindowsInstallerError("SHA-256 verification failed.")
        read = Mock()
        with self.assertRaisesRegex(setup.ExternalAppError, "SHA-256"):
            self.run_review(read)
        read.assert_not_called()
        self.install_msi.assert_called_once()
