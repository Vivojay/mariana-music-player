"""Exercise retained downloads on actual filesystems without network or installer processes."""

import hashlib
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from mariana.package_folders import retain_package


class RetainedPackageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "Saved packages"
        self.filename = "verified-setup.zip"
        self.target = self.folder / self.filename
        self.payload = b"archived package"
        self.checksum = hashlib.sha256(self.payload).hexdigest()

    def retain(self, download):
        return retain_package(self.folder, self.filename, self.checksum, download)

    def download(self, path):
        self.assertFalse(path.exists())
        self.assertEqual(path.parent.parent, self.folder)
        with path.open("xb") as stream:
            stream.write(self.payload)

    def test_creates_folder_and_reuses_verified_file(self):
        self.assertEqual(self.retain(self.download), self.target)
        self.assertEqual(self.target.read_bytes(), self.payload)
        self.assertEqual(self.retain(self.fail), self.target)
        self.assertEqual(list(self.folder.iterdir()), [self.target])

    def test_mismatching_existing_and_intervening_files_survive(self):
        self.folder.mkdir()
        self.target.write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.retain(self.fail)
        self.assertEqual(self.target.read_bytes(), b"unrelated")
        self.target.unlink()

        def download(path):
            self.download(path)
            self.target.write_bytes(b"appeared while downloading")

        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.retain(download)
        self.assertEqual(self.target.read_bytes(), b"appeared while downloading")
        self.assertEqual(list(self.folder.iterdir()), [self.target])

    def test_download_failure_cleans_partial_stage(self):
        def fail(path):
            path.write_bytes(b"partial")
            raise TimeoutError("offline")

        with self.assertRaises(TimeoutError):
            self.retain(fail)
        self.assertEqual(list(self.folder.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.retain(lambda path: path.write_bytes(b"changed"))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_ordinary_directory_and_link_destinations_are_rejected(self):
        self.target.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "ordinary file"):
            self.retain(self.fail)
        self.target.rmdir()
        outside = self.folder.parent / "existing"
        outside.write_bytes(self.payload)
        try:
            self.target.symlink_to(outside)
        except OSError:
            self.skipTest("symlinks require host permission")
        with self.assertRaisesRegex(ValueError, "ordinary file"):
            self.retain(self.fail)
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(outside.read_bytes(), self.payload)

    def test_concurrent_downloads_return_one_complete_file(self):
        started = threading.Barrier(2, timeout=10)

        def download(path):
            self.download(path)
            started.wait()

        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(self.retain, download) for _ in range(2)]
            self.assertEqual([f.result(timeout=15) for f in futures], [self.target, self.target])
        self.assertEqual(self.target.read_bytes(), self.payload)
        self.assertEqual(list(self.folder.iterdir()), [self.target])

    def test_invalid_names_and_hashes_leave_no_files(self):
        transfer = Mock()
        for filename in ("../outside", r"..\outside", r"C:\outside", "a:alternate", "NUL", "", ".", ".. ", "setup.zip.", "partial*name"):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                retain_package(self.folder, filename, self.checksum, transfer)
        with self.assertRaises(ValueError):
            retain_package(self.folder, self.filename, "wrong", transfer)
        with self.assertRaises(ValueError):
            retain_package(Path("relative"), self.filename, self.checksum, transfer)
        transfer.assert_not_called()
        self.assertFalse(self.folder.exists())
