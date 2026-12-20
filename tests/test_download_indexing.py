"""Offline integration checks with real muxed media and a temporary Mariana database."""
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mutagen import File
from mutagen.id3 import TIT2, USLT
from PIL import Image

from mariana.artwork import ArtworkManager, FetchedArtwork, validate_artwork_image
from mariana.cover_files import covers
from mariana.database import MarianaDatabase
from mariana.download import download_media
from mariana.download_jobs import DownloadManager
from mariana.download_tags import finish_tags
from mariana.library import LibraryCatalog
from mariana.models import MediaRef, MediaSource


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg tools")
class DownloadIndexingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.music = self.base / "music"
        self.music.mkdir()
        self.db = MarianaDatabase(self.base / "library.db")
        self.addCleanup(self.db.close)
        roots = self.base / "lib.lib"
        roots.write_text(str(self.music) + "\n", encoding="utf-8")
        self.catalog = LibraryCatalog(self.db, library_file=roots,
                                      supported_extensions=["mp3", "flac", "mp4", "m4a", "wav", "opus"])
        buf = io.BytesIO()
        Image.new("RGB", (24, 24), "#0066cc").save(buf, "PNG")
        self.art = validate_artwork_image(buf.getvalue(), "image/png")
        self.media = MediaRef(MediaSource.URL, "https://source.test/media?token=SECRET",
                              title="दिल की धुन", artist="Artist", album="Record")

    @staticmethod
    def make(path, *options):
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", "sine=duration=2:sample_rate=44100", *options, str(path)],
                       timeout=20, check=True)
        return path

    def index(self, mode="changed"):
        self.catalog.scan(mode)
        self.assertEqual(self.catalog.process_jobs("probe", limit=10), 1)
        self.assertEqual(self.catalog.errors(), [])
        return self.catalog.info("1")["metadata"]

    def test_real_mp3_header_no_process_and_reuse_then_change(self):
        path = self.make(self.music / "a.mp3", "-q:a", "2", "-metadata", "title=Original")
        audio = File(path)
        audio.tags.add(USLT(encoding=3, lang="eng", desc="", text="My sample line"))
        audio.save()
        finish_tags(path, self.media, {"sample_rate": 3000, "acodec": "opus", "duration": 811},
                    lambda *_: self.art)
        with patch.object(self.catalog, "_ffprobe_payload", side_effect=AssertionError("unnecessary FFprobe")):
            row = self.index()
            self.assertEqual(row["metadata_reader"], "mutagen")
            self.assertEqual((row["title"], row["artist"], row["album"]), ("Original", "Artist", "Record"))
            self.assertEqual((row["format"], row["codec"], row["sample_rate"], row["channels"]),
                             ("mp3", "mp3", "44100", 1))
            self.assertAlmostEqual(row["duration"], 2, delta=.1)
            self.assertTrue(row["artwork_embedded"])
            self.assertIn("My sample line", self.db.fetchone("SELECT embedded_lyrics FROM library_files")[0])
            self.assertTrue(any(j["stage"] == "fingerprint" for j in self.catalog.status()["jobs"]))
            self.assertEqual(self.catalog.scan().changed, 0)
            self.assertEqual(self.catalog.process_jobs("probe"), 0)
            self.assertEqual(self.catalog.status()["metadata_readers"], {"mutagen": 1, "ffprobe": 0})
            original_size = path.stat().st_size
            audio = File(path)
            audio.tags.add(TIT2(encoding=3, text=["Retagged"]))
            audio.save()
            self.assertEqual(self.index()["title"], "Retagged")
        full = self.index("full")
        self.assertEqual((full["metadata_reader"], full["title"]), ("ffprobe", "Retagged"))
        self.assertEqual(self.catalog.status()["metadata_readers"], {"mutagen": 2, "ffprobe": 1})
        for key in ("format", "codec", "sample_rate", "channels", "artist", "album", "artwork_embedded"):
            self.assertEqual(row[key], full[key], key)
        # FFprobe versions differ on gapless padding. The Xing header counts encoded frames,
        # while the playable duration excludes delay and padding. Validate both representations.
        frame_seconds = 1152 / int(row["sample_rate"])
        self.assertAlmostEqual(row["duration"] / frame_seconds, round(row["duration"] / frame_seconds), places=5)
        self.assertTrue(any(abs(full["duration"] - duration) < 1e-5 for duration in (2, row["duration"])))
        self.assertLessEqual(abs(row["duration"] - full["duration"]), 2 * frame_seconds)
        for item, size in ((row, original_size), (full, path.stat().st_size)):
            self.assertAlmostEqual(int(item["bit_rate"]), int(size * 8 / item["duration"]), delta=1)

    def test_flac_picture_block_and_full_probe(self):
        path = self.make(self.music / "b.flac")
        finish_tags(path, self.media, {"genre": "Example", "track_number": 7}, lambda *_: self.art)
        row = self.index()
        self.assertEqual(row["metadata_reader"], "mutagen")
        self.assertEqual(row["genre"], "Example")
        self.assertTrue(row["artwork_embedded"])
        self.assertEqual(row["title"], self.media.title)
        full = self.index("full")
        for key in ("title", "artist", "album", "genre", "format", "codec", "duration", "sample_rate",
                    "channels", "bit_rate", "artwork_embedded", "track"):
            self.assertEqual(row[key], full[key], key)

    def test_unverified_mp3_needs_probe(self):
        self.make(self.music / "c.mp3", "-write_xing", "0", "-metadata", "artist=Artist")
        row = self.index()
        self.assertEqual((row["artist"], row["metadata_reader"]), ("Artist", "ffprobe"))

    def test_chaptered_mp3_uses_probe(self):
        path = self.make(self.music / "chapter.mp3")
        finish_tags(path, self.media, {"chapters": [{"start_time": 0, "title": "One"},
                                                     {"start_time": 1, "title": "Two"}]})
        row = self.index()
        self.assertEqual(row["metadata_reader"], "ffprobe")
        self.assertEqual([c["title"] for c in row["chapters"]], ["One", "Two"])

    def test_other_containers_tagged_and_checked_with_ffprobe(self):
        # Use Mariana's actual output codecs. Defaults vary across FFmpeg builds,
        # and the 44.1 kHz test tone needs resampling for Opus.
        codecs = {"m4a": "aac", "opus": "libopus", "wav": "pcm_s16le", "mp4": "aac"}
        for ext, codec in codecs.items():
            with self.subTest(ext=ext, codec=codec):
                rate = "48000" if ext == "opus" else "44100"
                path = self.make(self.music / ("example." + ext), "-map", "0:a:0", "-c:a", codec, "-ar", rate)
                finish_tags(path, self.media, {"genre": "Example", "track_number": 1}, lambda *_: self.art)
                self.assertEqual(covers(File(path)), [self.art.data])
                self.catalog.scan()
                self.assertEqual(self.catalog.process_jobs("probe"), 1)
                self.assertEqual(self.catalog.errors(), [])
                info = self.catalog.info(str(path))["metadata"]
                self.assertEqual(info["metadata_reader"], "ffprobe")
                self.assertEqual(info["codec"], "opus" if ext == "opus" else codec)
                self.assertEqual(info["sample_rate"], rate)
                self.assertTrue(info["artwork_embedded"])
                self.assertEqual(info["title"], self.media.title)
                self.assertEqual(info["artist"], self.media.artist)
                self.assertEqual(info["album"], self.media.album)
                self.assertEqual(self.catalog.scan().changed, 0)
                self.assertEqual(self.catalog.process_jobs("probe"), 0)

    def test_direct_conversion_includes_art_and_excludes_movie(self):
        src = self.make(self.base / "source.mp3")
        finish_tags(src, self.media, lookup=lambda *_: self.art)
        movie = self.make(self.base / "movie.mp4", "-f", "lavfi", "-i", "color=c=green:s=64x64:d=2",
                          "-c:v", "mpeg4", "-c:a", "aac")
        real_run = subprocess.run
        for ext in ("mp3", "m4a", "flac"):
            for source in (src, movie):
                def local_run(cmd, source=source, **kwargs):
                    start = cmd.index("-rw_timeout")
                    return real_run([*cmd[:start], "-i", str(source), *cmd[start + 4:]], **kwargs)
                with self.subTest(ext=ext, source=source.name), patch("mariana.download._uses_extractor", return_value=False), \
                        patch("mariana.download.subprocess.run", side_effect=local_run) as run:
                    path = download_media(self.media.original_uri, self.music / (source.stem + "." + ext),
                                          output_format=ext, media=self.media)
                    self.assertEqual(run.call_count, 1)
                    self.assertEqual(covers(File(path)), [self.art.data] if source == src else [])

    def test_cache_consent_identity_and_preserve_existing_art(self):
        fetcher = Mock()
        fetcher.fetch.return_value = FetchedArtwork(self.art.data, "image/png")
        service = ArtworkManager(self.base / "art", fetcher=fetcher)
        self.addCleanup(service.close)
        url = "https://example.test/cover"
        self.assertIsNone(service.for_download("trackA", url))
        fetcher.fetch.assert_not_called()
        service.set_automatic_online(True)
        self.assertEqual(service.for_download("trackA", url), self.art)
        service.set_automatic_online(False)
        self.assertIsNone(service.for_download("trackB", url))
        self.assertEqual(service.for_download("trackA", url), self.art)
        self.assertEqual(fetcher.fetch.call_count, 1)
        song = self.make(self.music / "tagged.mp3")
        finish_tags(song, self.media, lookup=lambda *_: self.art)
        attempt = Mock()
        finish_tags(song, self.media, lookup=attempt)
        attempt.assert_not_called()
        self.assertEqual(covers(File(song)), [self.art.data])

    def test_extractor_signed_url_omitted_and_thumbnail_failure_optional(self):
        src = self.make(self.base / "source.mp3")
        def factory(opts):
            mock = Mock()
            def extract(url, download):
                shutil.copyfile(src, Path(opts["outtmpl"]).parent / "media.mp3")
                return {"track": "Clean track", "thumbnail": "https://test.invalid/?key=SECRET",
                        "description": "SECRET", "artist": self.media.original_uri, "album": "Album"}
            mock.extract_info.side_effect = extract
            from contextlib import nullcontext
            return nullcontext(mock)
        lookup = Mock(side_effect=OSError("offline"))
        with patch("mariana.download.YoutubeDL", factory), patch("mariana.download._uses_extractor", return_value=True):
            result = download_media(self.media.original_uri, self.music / "test.mp3", media=self.media, artwork_lookup=lookup)
        self.assertNotIn(b"SECRET", result.read_bytes())
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(self.index()["title"], "Clean track")

    def test_queued_source_keeps_download_facts_until_replaced(self):
        src = self.make(self.base / "source.mp3")
        def factory(opts):
            from contextlib import nullcontext
            mock = Mock()
            def extract(url, download):
                shutil.copyfile(src, Path(opts["outtmpl"]).parent / "item-1.mp3")
                return {"title": "Song from source", "artist": "Singer", "duration": 1456,
                        "id": "123456789ab", "thumbnail": "https://example.test/cover"}
            mock.extract_info.side_effect = extract
            return nullcontext(mock)
        manager = DownloadManager(self.db, downloader_factory=factory, autostart=False,
                                  artwork_lookup=lambda *_: self.art)
        self.addCleanup(manager.close)
        media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=123456789ab")
        job = manager.create([media], destination=self.music)
        manager._run_job(job.job_id)
        item = manager.items(job.job_id)[0]
        self.assertIsNone(item.error)
        path = Path(item.output_path)
        row = self.index()
        self.assertEqual(row["metadata_reader"], "mutagen")
        self.assertTrue(row["artwork_embedded"])
        self.assertAlmostEqual(row["duration"], 2, delta=.1)
        self.assertEqual(row["source_title"], "Song from source")
        self.make(path, "-metadata", "title=Replacement")
        self.assertEqual(self.index()["title"], "Replacement")

    def test_unfinished_outputs_are_skipped(self):
        for name in (".mariana-partials/123/temp.mp3", ".test.extract-" + "b" * 32 + "/media.mp3",
                     ".test." + "c" * 32 + ".partial.mp3"):
            tmp = self.music / name
            tmp.parent.mkdir(exist_ok=True, parents=True)
            tmp.write_bytes(b"partial")
        self.assertEqual(self.catalog.scan().discovered, 0)
        self.assertEqual(self.catalog.process_jobs("probe"), 0)

    def test_tag_save_failure_preserves_staged_bytes(self):
        path = self.make(self.music / "original.mp3")
        before = path.read_bytes()
        with (
            patch("mariana.download_tags._fill", side_effect=OSError("disk error")),
            self.assertLogs("mariana.download_tags", level="WARNING"),
        ):
            finish_tags(path, self.media)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(list(self.music.iterdir()), [path])
