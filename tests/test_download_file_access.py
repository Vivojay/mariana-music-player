"""Exercise local file locks using inert fixtures, without a network extractor."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from mariana import download_jobs as jobs
from mariana.database import MarianaDatabase
from mariana.models import DownloadState, MediaRef, MediaSource


def locked():
    error = PermissionError("sharing violation")
    error.winerror = 32
    return error


class FileAccessTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        database = self.enterContext(MarianaDatabase(self.root / "profile.db"))
        self.manager = jobs.DownloadManager(database, autostart=False)
        self.enterContext(patch.object(jobs, "_WINDOWS", True))
        self.enterContext(patch.object(jobs, "integration_options", return_value={}))
        self.media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=fixture0001", title="Fixture")
        self.job = self.manager.create([self.media], destination=self.root / "output")

    def test_file_retry_is_bounded_and_cancellable(self):
        item = self.manager.items(self.job.job_id)[0]
        options = self.manager._options(item, self.root, "best")
        self.assertTrue(options["continuedl"])
        self.assertFalse(options.get("nopart"))
        self.assertNotIn("retries", options)
        retries = options["file_access_retries"]
        wait = options["retry_sleep_functions"]["file_access"]
        with patch.object(self.manager, "_interrupted", return_value=False):
            delays = [wait(n=i) for i in range(retries)]
        self.assertEqual(retries, 10)
        self.assertEqual(sum(delays), 10.875)
        self.assertGreater(min(delays), 0)
        self.assertLessEqual(max(delays), 1.5)
        self.manager.cancel(self.job.job_id)
        with self.assertRaises(jobs.DownloadInterrupted):
            wait(n=0)

    @skipUnless(os.name == "nt", "Requires Windows file sharing semantics")
    def test_windows_staged_rename_with_installed_downloader(self):
        from yt_dlp.downloader.common import FileDownloader

        item = self.manager.items(self.job.job_id)[0]
        options = self.manager._options(item, self.root, "best")
        options["noprogress"] = True
        source, target = self.root / "locked.test.part", self.root / "locked.test"
        source.write_bytes(b"fixture")
        original = options["retry_sleep_functions"]["file_access"]
        calls = []
        with source.open("rb") as held, patch.object(self.manager, "_interrupted", return_value=False):
            def release(n):
                calls.append(n)
                held.close()
                return original(n=n)

            options["retry_sleep_functions"]["file_access"] = release
            sink = Mock()
            sink._allow_colors.out = False
            FileDownloader(sink, options).try_rename(str(source), str(target))
            sink.report_error.assert_not_called()
        self.assertEqual(target.read_bytes(), b"fixture")
        self.assertFalse(source.exists())
        self.assertTrue(calls and calls[0] == 0)

    def test_no_file_wait_override_on_other_systems(self):
        item = self.manager.items(self.job.job_id)[0]
        with patch.object(jobs, "_WINDOWS", False):
            options = self.manager._options(item, self.root, "best")
        self.assertNotIn("file_access_retries", options)
        self.assertNotIn("retry_sleep_functions", options)

    def test_private_move_retries_only_a_sharing_violation(self):
        source = Mock()
        target = self.root / "target.tmp"
        source.replace.side_effect = [locked(), locked(), None]
        with (
            patch.object(self.manager, "_interrupted", return_value=False),
            patch.object(self.manager._closing, "wait") as wait,
        ):
            self.manager._move_staged_file(self.job.job_id, source, target)
            self.assertEqual(wait.call_count, 2)
            self.assertEqual(source.replace.call_count, 3)
            source.replace.side_effect = PermissionError("real permissions")
            with self.assertRaisesRegex(PermissionError, "real permissions"):
                self.manager._move_staged_file(self.job.job_id, source, target)
            self.assertEqual(wait.call_count, 2)

    def test_stopping_during_wait_prevents_a_second_move(self):
        source = Mock()
        source.replace.side_effect = locked()
        with (
            patch.object(self.manager, "_interrupted", side_effect=[False, True]),
            patch.object(self.manager._closing, "wait"),
            self.assertRaises(jobs.DownloadInterrupted),
        ):
            self.manager._move_staged_file(self.job.job_id, source, self.root / "target.tmp")
        source.replace.assert_called_once()

    def test_exhaustion_preserves_partial_and_job_without_exposing_paths(self):
        partial = self.root / "output" / ".mariana-partials" / self.job.job_id / "item-1.webm.part"
        extractor = Mock()

        def fail(*args, **kwargs):
            partial.write_bytes(b"fixture")
            raise RuntimeError(f"Unable to rename file: [WinError 32] locked {partial}")

        extractor.extract_info.side_effect = fail
        self.manager.downloader_factory = Mock()
        self.manager.downloader_factory.return_value.__enter__ = Mock(return_value=extractor)
        self.manager.downloader_factory.return_value.__exit__ = Mock(return_value=False)
        self.manager._run_job(self.job.job_id)
        job = self.manager.job(self.job.job_id)
        self.assertEqual(job.state, DownloadState.FAILED)
        self.assertIn("locked", job.error)
        self.assertNotIn(str(self.root), job.error)
        self.assertEqual(partial.read_bytes(), b"fixture")
        self.assertEqual(len(list(self.root.rglob("*.mp3"))), 0)
        self.assertEqual(self.manager.items(self.job.job_id)[0].attempts, 1)
        extractor.extract_info.assert_called_once()
        self.assertEqual(self.manager.resume(self.job.job_id).state, DownloadState.QUEUED)

    def test_rename_log_redacts_the_private_directory(self):
        with self.assertLogs("file-test", "ERROR") as logs:
            jobs._FileLogger("file-test").error(f"Unable to rename [WinError 32] {self.root}")
        self.assertNotIn(str(self.root), logs.output[0])
        self.assertIn("Windows", logs.output[0])
