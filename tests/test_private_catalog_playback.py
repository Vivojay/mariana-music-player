"""Private catalog identities use the native resolver and the paired command path."""
import hashlib
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import urlopen

from mariana.catalog_playback import catalog_media
from mariana.command_catalog import serialize_command_catalog
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.playback import DecoderSession, probe_media
from mariana.playback_status import project_playback_status
from mariana.private_catalog import PrivateCatalog
from mariana.sources import MediaFailure, ResolverRegistry


class CatalogPlayback(unittest.TestCase):
    def test_resolve_persist_restore_then_withdraw(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            wav = root / "tone.wav"
            with wave.open(str(wav), "wb") as writer:
                writer.setparams((1, 2, 8000, 0, "NONE", ""))
                writer.writeframes(b"\x00\x10" * 800)
            original = wav.read_bytes()
            asset = {
                "asset_id": "audio", "role": "audio", "duration_ms": 100,
                "sha256": hashlib.sha256(original).hexdigest(), "byte_length": len(original),
                "rights": {"grant_ref": "test", "permissions": ["local_playback", "stream"]},
                "anchors": [[0, 0], [100, 100]],
            }
            manifest = root / "edition.json"
            manifest.write_text(json.dumps({"schema_version": 1, "recording_id": "demo", "edition_id": "mix",
                                            "duration_ms": 100, "preferred_regions": [], "assets": [asset]}))
            store = PrivateCatalog(root / "private")
            store.ingest(manifest, "audio", wav)
            registry = ResolverRegistry()
            self.addCleanup(registry.close)
            with patch("mariana.catalog_playback.runtime_paths") as paths:
                paths.return_value.state.return_value = store.root
                media = catalog_media("demo/mix")
                resolved = registry.resolve(media)
                paths.return_value.state.assert_called_once_with("data", "private-catalog")
                self.assertEqual(media.duration, .1)
                self.assertTrue(resolved.capabilities.seekable)
                self.assertFalse(resolved.capabilities.downloadable)
                with urlopen(resolved.playback_uri, timeout=3) as audio:
                    self.assertEqual(audio.read(), original)
                serialized = json.dumps(media.to_dict())
                self.assertNotIn(str(root), serialized)
                self.assertNotIn(resolved.playback_uri, serialized)
                restored = MediaRef.from_dict(json.loads(serialized))
                self.assertEqual(restored.stable_id, media.stable_id)
                self.assertEqual(registry.resolve(restored).canonical_uri, "demo/mix")
                store.withdraw("demo", "mix")
                with self.assertRaisesRegex(MediaFailure, "unavailable"):
                    registry.resolve(restored)
                registry.close()

    def test_private_decoder_errors_and_status_do_not_expose_transport(self):
        media = catalog_media("demo/mix")
        transport = "http://127.0.0.1:1234/private-secret/audio.wav"
        with patch("mariana.playback.find_executable", return_value="ffmpeg"):
            session = DecoderSession(media)
        session.process = Mock(stderr=io.BytesIO(transport.encode()), stdout=io.BytesIO(bytes(1024)))
        session._read_loop()
        self.assertEqual(session.fingerprint_pcm, b"")
        session._stderr_loop()
        self.assertTrue(session.error)
        self.assertNotIn("private-secret", session.error)
        with patch("mariana.playback.subprocess.run") as runner:
            self.assertIs(probe_media(media, source=transport), media)
            runner.assert_not_called()
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media)
        projected = project_playback_status(snapshot).to_dict()
        self.assertEqual(projected["source"], "catalog")
        self.assertEqual(projected["title"], "mix")
        self.assertNotIn("private-secret", repr(projected))

    def test_command_dispatches_only_the_play_action(self):
        import main
        from mariana.web_session import clean_command

        names = [spec["canonical"] for spec in serialize_command_catalog()]
        self.assertIn("catalog play", names)
        self.assertNotIn("catalog withdraw", names)
        with (patch.object(main.vas.supervisor, "play") as start,
              patch.object(main, "_ensure_media_playable", side_effect=lambda media: media),
              patch.object(main, "_set_current_media_state"),
              patch.object(main, "_record_successful_start"),
              patch.object(main, "IPrint")):
            main.process(clean_command("catalog play demo/mix"))
            media = start.call_args.args[0]
            self.assertEqual((media.source, media.original_uri), (MediaSource.CATALOG, "demo/mix"))
            self.assertEqual(start.call_args.kwargs, {"probe": False, "origin": "cli"})
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.catalog_command(["withdraw", "demo/mix"])
            start.assert_called_once()
        for target in ("mix", "../mix", "https://example.test/asset", "demo/mix/else", "/mix"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                catalog_media(target)
