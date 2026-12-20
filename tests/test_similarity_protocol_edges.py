"""Offline acoustic-index cancellation and similarity ranking against a temporary library."""

import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import numpy as np

from mariana import media_similarity as similarity
from mariana.database import MarianaDatabase


class SimilarityBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.db = MarianaDatabase(self.root / "library.db")
        self.addCleanup(self.db.close)
        with self.db.transaction() as connection:
            connection.execute("INSERT INTO library_roots(root_id,path,path_key,kind) VALUES('r',?,?,'local')",
                               (str(self.root), str(self.root)))
            connection.execute("INSERT INTO tags(tag_id,name,name_key,created_at,updated_at) VALUES('t','Live','live',0,0)")

    def add(self, key, signature=None):
        path = self.root / (key + ".wav")
        path.write_bytes(key.encode())
        info = path.stat()
        meta = {"genre": "folk", "title": "Song " + key, "date": "2024-04", "duration": 0}
        with self.db.transaction() as connection:
            connection.execute(
                "INSERT INTO library_files(library_id,root_id,canonical_path,path_key,size,mtime_ns,"
                "extension,metadata_json,content_signature,updated_at) VALUES(?,'r',?,?,?,?,'.wav',?,?,0)",
                (key, str(path), str(path), info.st_size, info.st_mtime_ns, json.dumps(meta), signature),
            )
            connection.execute(
                "INSERT INTO media_items(stable_id,source,original_uri,capabilities_json,resolver_json,"
                "provenance,updated_at) VALUES(?,'local',?,'{}','{}','fixture',0)", (key, str(path)),
            )
            connection.execute("INSERT INTO media_tags(stable_id,tag_id,assigned_at) VALUES(?,'t',0)", (key,))
        return path

    def test_tags_bounded_ranking_and_sampled_file_match(self):
        with self.assertRaisesRegex(ValueError, "unblocked"):
            similarity.find_similar(self.db, "missing")
        self.add("seed", "same")
        self.add("alpha")
        self.add("beta", "same")
        _, tags = similarity.find_similar(self.db, "seed", "tags", 1)
        self.assertEqual([row.track.library_id for row in tags], ["alpha"])
        self.assertEqual(tags[0].reasons, ("overlapping genre", "shared library tags", "similar title"))
        self.assertAlmostEqual(tags[0].score, 0.18 + 0.12 + 0.06 / 3 + 0.01)
        _, hybrid = similarity.find_similar(self.db, "seed", "hybrid", 1)
        self.assertEqual(hybrid[0].track.library_id, "beta")
        self.assertEqual(hybrid[0].reasons, ("matching sampled file signature",))

    def test_cancellation_before_and_after_analysis_never_commits_a_profile(self):
        path = self.add("track")
        with self.assertRaisesRegex(ValueError, "Scan limit"):
            similarity.scan_library(self.db, "ffmpeg", limit=0)
        with patch.object(similarity, "_decode", return_value=([1], [2])) as decode:
            first = similarity.scan_library(self.db, "ffmpeg", cancelled=lambda: True)
            self.assertTrue(first.stopped)
            decode.assert_not_called()
            second = similarity.scan_library(self.db, "ffmpeg", cancelled=Mock(side_effect=[False, True]))
            self.assertTrue(second.stopped)
            self.assertFalse(self.db.fetchall("SELECT * FROM library_similarity"))
            path.unlink()
            path.mkdir()
            third = similarity.scan_library(self.db, "ffmpeg")
            self.assertEqual(third, similarity.ScanResult(0, 1, False))
            decode.assert_called_once()

    def test_decoder_reaps_cancelled_and_expired_processes_and_discards_partial_pcm(self):
        for timeout, cancelled in ((1, True), (0, False)):
            with patch.object(similarity.subprocess, "Popen") as popen:
                process = popen.return_value.__enter__.return_value
                self.assertIsNone(similarity._decode(self.root, None, "ffmpeg", timeout, Mock(return_value=cancelled)))
                process.kill.assert_called_once()
                process.communicate.assert_called_once_with()
        with patch.object(similarity.subprocess, "Popen") as popen:
            process = popen.return_value.__enter__.return_value
            process.returncode = 0
            process.communicate.side_effect = [subprocess.TimeoutExpired("ffmpeg", 0.2), (b"abc", None)]
            self.assertIsNone(similarity._decode(self.root, 80, "ffmpeg", 30, lambda: False))
            self.assertEqual(process.communicate.call_count, 2)
            process.kill.assert_not_called()

    def test_short_silent_and_single_attack_audio(self):
        self.assertIsNone(similarity.describe_audio(np.zeros(similarity.RATE - 1)))
        self.assertIsNone(similarity.describe_audio(np.zeros(similarity.RATE)))
        samples = np.zeros(similarity.FRAME_SIZE + 47 * similarity.HOP)
        samples[3000] = 1
        timbre, pulses = similarity.describe_audio(samples)
        self.assertAlmostEqual(sum(v * v for v in timbre), 1)
        self.assertEqual(pulses[0], 0)
        self.assertIsNone(similarity._audio_features(json.dumps([timbre, [2] * len(pulses)])))
        left = Mock(audio=(timbre, [1, 0]))
        right = Mock(audio=(timbre, [0, 1]))
        score, reasons = similarity._audio_score(left, right)
        self.assertAlmostEqual(score, 0.8)
        self.assertEqual(reasons, ("similar audio spectrum",))
