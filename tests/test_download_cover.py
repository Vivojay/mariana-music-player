"""Exercise real artwork reads and tag writes with a generated silent WAV. No network."""
import base64
import hashlib
import threading
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from mariana.artwork import ArtworkManager, ArtworkOrigin, ArtworkState, FetchedArtwork, validate_artwork_image
from mariana.cover_files import embed, signature
from mariana.cover_lookup import CoverLookup, editions
from mariana.database import MarianaDatabase
from mariana.identity import IdentificationService
from mariana.models import MediaRef, MediaSource

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
EDITION = {"title": "Test album", "id": "f34f550b-50a0-43ed-a943-6f1ad42778ac"}


class CoverTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.path = self.root / "fixture.wav"
        self.audio = bytes(16000)
        with wave.open(str(self.path), "wb") as output:
            output.setparams((1, 2, 8000, 8000, "NONE", ""))
            output.writeframes(self.audio)
        self.originals = self.root / "originals"

    def test_existing_tags_backup_and_audio(self):
        original = self.path.read_bytes()
        before = signature(self.path)
        image = validate_artwork_image(PNG, "image/png")
        cancel = threading.Event()
        self.assertEqual(embed(self.path, before, image, self.originals, cancel), "embedded")
        expected = self.originals / (hashlib.sha256(original).hexdigest() + ".original")
        self.assertEqual(expected.read_bytes(), original)
        with wave.open(str(self.path), "rb") as result:
            self.assertEqual(result.readframes(8000), self.audio)
        tagged = self.path.read_bytes()
        self.assertEqual(embed(self.path, before, image, self.originals, cancel), "changed")
        self.assertEqual(embed(self.path, signature(self.path), image, self.originals, cancel), "cached")
        self.assertEqual(self.path.read_bytes(), tagged)

    def test_download_requires_current_media_and_explicit_action(self):
        db = MarianaDatabase(self.root / "data.sqlite")
        self.addCleanup(db.close)
        client = Mock()
        client.lyric_recordings.return_value = [{"title":"Fixture", "length":1000,
                                                 "artist-credit":[{"name":"Singer"}], "releases":[EDITION]}]
        resolver = CoverLookup(IdentificationService(db, musicbrainz=client), self.originals)
        fetch = Mock()
        fetch.fetch.return_value = FetchedArtwork(PNG, "image/png")
        player = ArtworkManager(self.root / "cache", fetcher=fetch)
        self.addCleanup(player.close)
        media = MediaRef(MediaSource.LOCAL, str(self.path), title="Fixture", artist="Singer", album="Test album", duration=1)

        def completed():
            projection = player.wait_for_idle(timeout=30)
            self.assertNotEqual(projection.state, ArtworkState.LOADING, "cover worker timeout")
            return projection

        def activate():
            player.activate(media.stable_id, projection_media_id=media.stable_id, local_path=self.path)
            return completed()

        self.assertFalse(activate().available)
        self.assertIsNone(player.download_current(MediaRef(MediaSource.LOCAL, "different.wav"), resolver))
        fetch.fetch.assert_not_called()
        self.assertIsNotNone(player.download_current(media, resolver), "cover request rejected")
        self.assertEqual(completed().save_result, "embedded")
        self.assertEqual(player.current_image().path.read_bytes(), PNG)
        self.assertIsNone(player.download_current(media, resolver))
        self.assertEqual(activate().source, ArtworkOrigin.EMBEDDED)
        self.assertEqual(fetch.fetch.call_count, 1)

    def test_wrong_or_ambiguous_album(self):
        self.assertFalse(editions([EDITION], "Another album"))
        self.assertFalse(editions([EDITION, {**EDITION, "title":"Another album"}], "", require_unique=True))
        self.assertFalse(editions([{"id":"unverified", "title":"Test album"}], "Test album"))
