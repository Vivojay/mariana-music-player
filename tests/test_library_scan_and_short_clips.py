"""Library scans and transitions that can otherwise surface unplayable test data."""

import shutil
import tempfile
import wave
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

import numpy as np

from mariana.database import MarianaDatabase
from mariana.library import LibraryCatalog
from mariana.models import MediaRef, MediaSource, PlaybackState
from mariana.playback import PlaybackController, PlaybackError
from mariana.sources import ResolvedMedia


class ScanBoundaryTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.music = self.root / "Downloads"
        self.music.mkdir()
        self.roots = self.root / "lib.lib"
        self.roots.write_text(str(self.music), encoding="utf-8")
        db = MarianaDatabase(self.root / "state.sqlite")
        self.addCleanup(db.close)
        self.catalog = LibraryCatalog(db, library_file=self.roots, supported_extensions=["wav"])

    def file(self, name):
        path = self.music / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
        return path

    def test_nested_development_files_are_retired_while_real_music_and_explicit_roots_survive(self):
        keep = self.file("Test Pressings/test-song.wav")
        hidden = [self.file(f"repo/{folder}/Beta.wav") for folder in
                  (".test-tmp-6", "pytest-of-test", ".venv", "node_modules", "Lib/site-packages", "custom-env")]
        (self.music / "repo/custom-env/pyvenv.cfg").touch()
        self.roots.write_text("\n".join(str(path.parent) for path in hidden), encoding="utf-8")
        self.catalog.scan()
        self.assertEqual(set(self.catalog.paths()), {str(path) for path in hidden})
        self.roots.write_text(str(self.music), encoding="utf-8")
        self.catalog.scan()
        self.assertEqual(self.catalog.paths(), [str(keep)])
        self.assertTrue(all(path.exists() for path in hidden))
        self.catalog.scan()
        self.assertEqual(self.catalog.paths(), [str(keep)])

    def test_rescan_hides_previously_indexed_temp_file_in_still_configured_root(self):
        song = self.file("music/test-recording.wav")
        temporary = self.file("repo/.test-tmp-6/case/Gamma.wav")
        with patch.object(self.catalog, "_walk", return_value=[(p, p.stat()) for p in (song, temporary)]):
            self.catalog.scan()
        self.assertIn(str(temporary), self.catalog.paths())
        self.catalog.scan()
        self.assertEqual(self.catalog.paths(), [str(song)])
        self.assertTrue(temporary.is_file())

    def test_replacing_parent_root_with_child_reuses_available_file_identity(self):
        keep = self.file("album/track.wav")
        self.file("other.wav")
        self.catalog.scan()
        key = self.catalog.info(str(keep))["library_id"]
        self.roots.write_text(str(keep.parent), encoding="utf-8")
        self.catalog.scan()
        self.assertEqual(self.catalog.paths(), [str(keep)])
        self.assertEqual(self.catalog.info(str(keep))["library_id"], key)
        self.roots.write_text("", encoding="utf-8")
        self.catalog.scan()
        self.assertEqual(self.catalog.paths(), [])
        self.roots.write_text(str(keep.parent), encoding="utf-8")
        self.catalog.scan()
        self.assertEqual(self.catalog.info(key)["state"], "available")


@skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
class ShortClipTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "short.wav"
        self.player = PlaybackController(resolvers=Mock(), output_factory=Mock(), ffmpeg_bin=shutil.which("ffmpeg"))
        self.addCleanup(self.player.stop)
        self.media = MediaRef(MediaSource.LOCAL, str(self.path))
        self.resolved = ResolvedMedia(self.media, str(self.path), str(self.path), self.media.capabilities)

    def block(self):
        output = np.ones((1024, 2), dtype=np.float32)
        self.player._audio_callback(output, 1024, None, None)
        return output

    def test_audio_callback_during_output_start_preserves_a_ten_millisecond_recording(self):
        with wave.open(str(self.path), "wb") as target:
            target.setparams((1, 2, 48000, 0, "NONE", ""))
            target.writeframes(b"\x00\x20" * 480)

        def opening(**_kwargs):
            self.assertFalse(np.any(self.block()))

        with patch.object(self.player, "_ensure_output", side_effect=opening):
            self.player.play(self.media, probe=False, resolved=self.resolved)
        self.assertTrue(np.any(self.block()))
        self.assertEqual(self.player.snapshot().state, PlaybackState.IDLE)

    def test_failed_decoder_stays_failed_when_output_requests_another_block(self):
        self.path.write_bytes(b"audio")
        with self.assertRaises(PlaybackError):
            self.player.play(self.media, probe=False, resolved=self.resolved)
        self.assertEqual(self.player.snapshot().state, PlaybackState.FAILED)
        self.assertFalse(np.any(self.block()))
        self.assertEqual(self.player.snapshot().state, PlaybackState.FAILED)
