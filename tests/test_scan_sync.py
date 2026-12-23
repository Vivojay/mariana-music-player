"""Regression coverage for the numbered library and concurrent scanner handoff."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mariana.database import MarianaDatabase
from mariana.library import LibraryCatalog, LibraryError
from mariana.queueing import PersistentQueue


class ScanSync(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.music = self.root / "Music"
        self.music.mkdir()
        self.config = self.root / "lib.lib"
        self.config.write_text(str(self.music), encoding="utf-8")
        self.db = MarianaDatabase(self.root / "library.db")
        self.addCleanup(self.db.close)
        self.catalog = LibraryCatalog(self.db, library_file=self.config)
        self.queue = PersistentQueue(self.db)
        self.first = self.track("First")
        self.track("Second")
        self.initial = self.catalog.scan().scan_id
        self.media = self.catalog.media_refs()
        self.members = tuple((m.stable_id, m.original_uri) for m in self.media)
        self.queue.sync_library_defaults(self.media)

    def track(self, name):
        p = self.music / (name + ".wav")
        p.write_bytes(name.encode())
        return p

    def changes(self):
        return self.catalog.scanned_media(self.initial, self.members)

    def test_other_scanner_cannot_hide_seen_files_or_new_rows(self):
        other_db = MarianaDatabase(self.db.path)
        self.addCleanup(other_db.close)
        other = LibraryCatalog(other_db, library_file=self.config)
        discover = self.catalog._discover_batch

        def interleave(*args):
            changed = discover(*args)
            self.track("Third")
            other.scan()
            return changed

        with patch.object(self.catalog, "_discover_batch", side_effect=interleave):
            self.catalog.scan()
        self.assertEqual(len(self.catalog.paths()), 3)
        self.assertEqual(self.catalog.status()["files"]["missing"], 0)

    def test_removed_and_returning_tracks_with_no_probe_changes(self):
        away = self.root / "away.wav"
        self.first.rename(away)
        result = self.catalog.scan()
        self.assertEqual(result.changed, 0)
        scan, media = self.changes()
        self.assertEqual([m.stable_id for m in media], [self.media[1].stable_id])
        away.rename(self.first)
        self.assertEqual(self.catalog.scan().changed, 0)
        _, returned = self.catalog.scanned_media(scan, tuple((m.stable_id, m.original_uri) for m in media))
        self.assertEqual([m.stable_id for m in returned], [m.stable_id for m in self.media])

    def test_equal_count_rename_updates_numbers_and_preserves_current_identity(self):
        chosen = self.queue.jump(0).media.stable_id
        self.first.rename(self.music / "Zed.wav")
        self.catalog.scan()
        _, media = self.changes()
        self.assertTrue(self.queue.sync_library_defaults(media))
        self.assertEqual(self.queue.playback_position(chosen), (2, 2))

    def test_empty_library_is_a_real_change(self):
        for path in self.music.iterdir():
            path.unlink()
        self.catalog.scan()
        self.assertEqual(self.changes()[1], [])

    def test_no_change_never_builds_media(self):
        current = self.catalog.scan()
        with patch.object(self.catalog, "media_refs", side_effect=AssertionError):
            self.assertEqual(self.changes(), (current.scan_id, None))
            with patch.object(self.db, "fetchall", side_effect=AssertionError):
                self.assertEqual(self.catalog.scanned_media(current.scan_id, self.members), (current.scan_id, None))

    def test_incomplete_scan_waits_for_a_clean_run(self):
        self.track("Third")
        with patch.object(self.catalog, "_walk", side_effect=LibraryError("offline")):
            self.assertEqual(self.catalog.scan().errors, 1)
        self.assertEqual(self.changes(), (self.initial, None))
        self.catalog.scan()
        with self.catalog._scan_lock:
            self.assertEqual(self.changes(), (self.initial, None))
        self.assertEqual(len(self.changes()[1]), 3)

    def test_custom_queue_is_preserved(self):
        self.queue.move(1, 0)
        self.queue.jump(0)
        before = self.queue.export_snapshot()
        self.track("Third")
        self.catalog.scan()
        self.assertFalse(self.queue.sync_library_defaults(self.changes()[1]))
        self.assertEqual(self.queue.export_snapshot(), before)
