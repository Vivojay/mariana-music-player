import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from mariana.catalog_manifest import (
    MANIFEST_LIMIT,
    ManifestError,
    load_manifest,
    parse_manifest,
    preflight,
)


def asset(asset_id, role, content):
    return {
        "asset_id": asset_id,
        "role": role,
        "sha256": hashlib.sha256(content).hexdigest(),
        "byte_length": len(content),
        "duration_ms": 1300,
        "rights": {"grant_ref": "artist-grant-v1", "permissions": ["local_playback", "download"]},
        "anchors": [[0, 100], [750, 850], [1000, 1200]],
    }


def example():
    return {
        "schema_version": 1,
        "recording_id": "demo-recording",
        "edition_id": "studio-mix",
        "duration_ms": 1000,
        "preferred_regions": [[100, 350], [350, 800]],
        "assets": [asset("audio-master", "audio", b"audio"), asset("video-master", "audiovisual", b"video")],
    }


def parse(data):
    return parse_manifest(json.dumps(data).encode())


class CatalogValidation(unittest.TestCase):
    def test_exact_interpolation_partial_coverage_and_region_boundaries(self):
        data = example()
        data["assets"][0]["anchors"][0] = [10, 110]
        item = parse(data)
        self.assertEqual(item.preferred_regions, ((100, 350), (350, 800)))
        a = item.assets[0]
        self.assertIsNone(a.asset_time_ms(9))
        self.assertEqual(a.asset_time_ms(10), 110)
        self.assertEqual(a.asset_time_ms(751), Fraction(4257, 5))
        self.assertEqual(a.asset_time_ms(1000), 1200)
        self.assertIsNone(a.asset_time_ms(1001))

    def test_version_schema_identifiers_limits_and_encoding(self):
        for update in (
            {"schema_version": 2}, {"schema_version": True}, {"duration_ms": 0}, {"duration_ms": 12.4},
            {"recording_id": "https://example.test/private"}, {"edition_id": "../private"},
            {"assets": []}, {"assets": [asset("audio", "audio", b"audio")] * 65}, {"unexpected": "anything"},
            {"preferred_regions": [[0, 0]]}, {"preferred_regions": [[99, 150], [149, 200]]},
            {"preferred_regions": [[0, 1001]]}, {"preferred_regions": [[0, True]]},
        ):
            with self.subTest(keys=list(update)), self.assertRaises(ManifestError):
                parse(example() | update)
        for payload in (
            b'{"schema_version":1,"schema_version":1}', b"\xff", b"[" * 2000 + b"]" * 2000,
            b" " * (MANIFEST_LIMIT + 1), b"42", b"[]",
        ):
            with self.subTest(prefix=payload[:10]), self.assertRaises(ManifestError):
                parse_manifest(payload)

    def test_asset_identity_permissions_and_sync_anchors(self):
        for changes in (
            {"sha256": "0" * 63}, {"byte_length": 0}, {"role": "music"}, {"asset_id": "video-master"},
            {"sha256": hashlib.sha256(b"video").hexdigest()}, {"rights": {}},
            {"rights": {"grant_ref": "x", "permissions": ["download", "download"]}},
            {"rights": {"grant_ref": "x", "permissions": ["admin"]}}, {"anchors": [[0, 0]]},
            {"anchors": [[0, 100], [1, 100]]}, {"anchors": [[1, 10], [0, 12]]},
            {"anchors": [[0, -1], [1000, 1000]]}, {"anchors": [[0, 0], [1001, 1299]]},
            {"anchors": [[0, 0], [200, 1301]]}, {"anchors": [[True, 0], [1000, 1000]]},
        ):
            doc = example()
            doc["assets"][0].update(changes)
            with self.subTest(keys=list(changes)), self.assertRaises(ManifestError):
                parse(doc)


class CatalogPreflight(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.root / "catalog.json"
        self.manifest.write_text(json.dumps(example()), encoding="utf-8")
        self.edition = load_manifest(self.manifest)
        self.audio = self.root / "private-soundtrack.wav"
        self.audio.write_bytes(b"audio")

    def test_same_length_distinct_rendition_and_exact_duplicate(self):
        self.assertEqual(preflight(self.edition, "audio-master", [self.audio]), "already-present")
        self.assertEqual(preflight(self.edition, "video-master", [self.audio]), "no-exact-match")
        video = self.root / "differently-named-local-file"
        video.write_bytes(b"video")
        self.assertEqual(preflight(self.edition, "video-master", [self.root / "absent", video]), "already-present")
        video.write_bytes(b"vide0")
        self.assertEqual(preflight(self.edition, "video-master", [video]), "no-exact-match")
        video.write_bytes(b"longer")
        self.assertEqual(preflight(self.edition, "video-master", [video]), "no-exact-match")
        self.assertEqual(preflight(self.edition, "video-master", [self.root, self.audio]), "inconclusive")

    def test_permission_and_unknown_asset(self):
        data = example()
        data["assets"][0]["rights"]["permissions"] = ["stream"]
        with self.assertRaisesRegex(ManifestError, "permission"):
            preflight(parse(data), "audio-master", [self.audio])
        with self.assertRaisesRegex(ManifestError, "absent"):
            preflight(self.edition, "unregistered", [self.audio])

    def test_replacement_during_hash_is_inconclusive(self):
        real_open = os.open
        replacement = self.root / "other"
        replacement.write_bytes(b"audio")
        seen = 0

        def raced_open(path, *args, **kwargs):
            nonlocal seen
            seen += 1
            if seen == 2:
                path = replacement
            return real_open(path, *args, **kwargs)

        with patch.object(os, "open", raced_open):
            self.assertEqual(preflight(self.edition, "audio-master", [self.audio]), "inconclusive")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO requires POSIX")
    def test_pipe_is_refused_without_blocking(self):
        pipe = self.root / "pipe"
        os.mkfifo(pipe)
        self.assertEqual(preflight(self.edition, "audio-master", [pipe]), "inconclusive")
        with self.assertRaisesRegex(ManifestError, "regular file"):
            load_manifest(pipe)

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "mariana.catalog_manifest", *args],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=10, check=False,
        )

    def test_cli_success_paths_and_private_diagnostics(self):
        valid = self.invoke("validate", self.manifest)
        self.assertEqual(valid.returncode, 0)
        self.assertEqual(json.loads(valid.stdout), {"status": "valid", "asset_count": 2})
        matched = self.invoke("preflight", self.manifest, "audio-master", self.audio)
        self.assertEqual(json.loads(matched.stdout), {"status": "already-present"})
        missing = self.invoke("preflight", self.manifest, "audio-master", self.root / "private-secret")
        self.assertEqual(missing.returncode, 3)
        self.assertEqual(json.loads(missing.stdout), {"status": "inconclusive"})
        for command in (
            ["validate", self.root / "private-secret"], ["preflight", self.manifest, "private-secret", self.audio],
            ["validate", self.manifest, "--private-secret"],
        ):
            result = self.invoke(*command)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("private-secret", result.stdout + result.stderr)
            self.assertNotIn(str(self.root), result.stdout + result.stderr)
