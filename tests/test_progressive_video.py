"""Exercise the original-file, cached-file and extractor entry points with isolated fixtures."""
import http.client
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from beta import youtube_media
from mariana import video, video_cache, video_sources
from mariana.download import DownloadError, _finite_video, download_media
from mariana.extractor_urls import _dedicated_extractors, extractor_key_for_url
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.sources import ResolverRegistry
from mariana.video_cache import VideoByteCache
from mariana.video_sources import LocalFileProxy, VideoSourceError, VideoTrack
from mariana.video_window import Decoder, PictureTiming


def wait_for(get, timeout=6):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = get()
        if value:
            return value
        time.sleep(.01)
    raise AssertionError("Playback did not produce the expected result before the deadline")


@contextmanager
def served_folder(root):
    class QuietFiles(SimpleHTTPRequestHandler):
        def guess_type(self, path):
            # OS file associations should not decide the protocol under test.
            if Path(path).suffix == ".mp4":
                return "video/mp4"
            if Path(path).suffix == ".html":
                return "text/html"
            return super().guess_type(path)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietFiles, directory=str(root)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(3)


class RangeTests(unittest.TestCase):
    def test_read_ahead_tracks_latest_seek_and_reuses_the_source(self):
        cancel = threading.Event()
        body = bytes(range(100))
        requested = []

        def upstream(_track, _method, _cancel, _deadline, *, byte_range):
            first, last = map(int, byte_range[6:].split("-"))
            requested.append((first, last))
            payload = body[first:last + 1]
            response = io.BytesIO(payload)
            response.status = 206
            response.getheader = {"Content-Length": str(len(payload)), "Content-Type": "video/mp4",
                                  "Content-Range": f"bytes {first}-{last}/{len(body)}"}.get
            return Mock(), response

        cache = VideoByteCache()
        with patch.object(video_cache, "BLOCK_BYTES", 4), patch.object(video_cache, "_open_response", upstream):
            cache.bind(VideoTrack("https://example.test/video", container="mp4"), cancel)
            self.assertFalse(cache.prefetch_next(cancel, 100))
            old = cache.focus(0)
            self.assertEqual(cache.block(0, cancel), body[:4])
            while cache.prefetch_next(cancel, 100):
                pass
            self.assertEqual(requested, [(0, 0), (0, 3), (4, 7), (8, 11), (12, 15), (16, 19)])
            self.assertEqual(cache.block(2, cancel), body[8:12])
            self.assertEqual(cache.statistics()["prefetched_bytes"], 16)
            cache.focus(18)
            cache.advance(old, 1)
            self.assertTrue(cache.prefetch_next(cancel, 100))
            self.assertEqual(requested[-1], (76, 79))
            self.assertEqual(len(requested), len(set(requested)))
            cancel.set()
            self.assertFalse(cache.prefetch_next(cancel, 100))
            cache.clear()
            self.assertEqual(cache.size, 0)

    def test_token_ranges_and_revocation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "clip.mkv"
            path.write_bytes(bytes(range(16)))
            stop = threading.Event()
            proxy = LocalFileProxy(path, "video/x-matroska", stop)
            proxy.start()
            try:
                for value, expected in [("bytes=0-3", bytes(range(4))), ("bytes=-3", bytes(range(13, 16)))]:
                    req = urllib.request.Request(proxy.url, headers={"Range": value})
                    with urllib.request.urlopen(req, timeout=2) as result:
                        self.assertEqual((result.status, result.read()), (206, expected))
                for url, headers, status in [(proxy.url.replace(proxy.token, "wrong"), {}, 404),
                                              (proxy.url, {"Range": "bytes=17-"}, 416)]:
                    with self.assertRaises(urllib.error.HTTPError) as rejected:
                        urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=2)
                    self.assertEqual(rejected.exception.code, status)
                    rejected.exception.close()
                stop.set()
                with self.assertRaises(urllib.error.HTTPError) as revoked:
                    urllib.request.urlopen(proxy.url, timeout=2)
                self.assertEqual(revoked.exception.code, 404)
                revoked.exception.close()
            finally:
                proxy.close()
            path.unlink()

    def test_timing_excludes_pauses_startup_and_seeks_from_stalls(self):
        timing = PictureTiming(1.)
        self.assertTrue(timing.sample(1.2, visible=True, advancing=True))
        self.assertEqual(timing.first_ms, 200)
        for now in (2, 3):
            timing.sample(now, visible=False, advancing=False)
        for now in (4, 4.6, 5):
            timing.sample(now, visible=False, advancing=True)
        self.assertEqual(timing.stalls, 1)
        timing.seek(6)
        timing.sample(7, visible=False, advancing=True)
        timing.sample(7.1, visible=True, advancing=True)
        self.assertEqual((timing.seek_ms, timing.stalls), (1100, 1))


class ExtractorTests(unittest.TestCase):
    def test_installed_registry_is_used_for_http_pages(self):
        from yt_dlp.extractor import gen_extractor_classes

        installed = {ie.ie_key() for ie in gen_extractor_classes() if ie.IE_NAME.casefold() != "generic"}
        self.assertEqual({ie.ie_key() for ie in _dedicated_extractors()}, installed)
        for url, key in [("https://vimeo.com/76979871", "Vimeo"),
                         ("https://soundcloud.com/artist/track", "Soundcloud"),
                         ("https://example.bandcamp.com/track/track", "Bandcamp"),
                         ("https://www.dailymotion.com/video/x7tgczr", "Dailymotion"),
                         ("https://www.youtube.com/watch?v=abcdefghijk", "Youtube")]:
            with self.subTest(key=key):
                self.assertEqual(extractor_key_for_url(url), key)

    def test_selector_accepts_progressive_and_excludes_segment_manifests(self):
        from yt_dlp import YoutubeDL

        muxed = {"url": "https://cdn.example/one.mp4", "ext": "mp4", "format_id": "1", "protocol": "https",
                 "vcodec": "h264", "acodec": "aac", "height": 720}
        segmented = {**muxed, "format_id": "2", "protocol": "http_dash_segments", "height": 1080}
        with (YoutubeDL({"quiet": True}) as ydl,
              patch.object(youtube_media, "_playback_extract", return_value=muxed) as lookup):
            for native in (False, True):
                selected = youtube_media.resolve_video_tracks("https://example.test/show", native=native)
                self.assertEqual(selected.video.format_id, "1")
                selector = ydl.build_format_selector(lookup.call_args.kwargs["format"])
                result = list(selector({"formats": [muxed, segmented], "incomplete_formats": False,
                                        "has_merged_format": True}))
                self.assertEqual([row["format_id"] for row in result], ["1"])

    def test_generic_html_and_direct_file_take_different_routes(self):
        session = Mock()
        base = "https://media.example/episode"
        session.head.return_value = Mock(url=base, headers={"content-type": "text/html; charset=utf-8"})
        registry = ResolverRegistry(http_session=session)
        self.addCleanup(registry.close)
        item = MediaRef(MediaSource.URL, base)
        with (patch("mariana.sources.is_extractor_page_url", return_value=False),
              patch.object(youtube_media, "resolve_stream", return_value={"url": base + ".aac"}) as audio,
              patch.object(youtube_media, "resolve_video_tracks") as pictures):
            resolved = registry.resolve(item)
            self.assertTrue(resolved.metadata["extractor_page"])
            audio.assert_called_once_with(base, audio_only=True)
            registry.resolve_video(item, resolved)
            pictures.assert_called_once_with(base)
            session.head.return_value.headers["content-type"] = "video/mp4"
            direct = registry.resolve(item)
            self.assertEqual(direct.playback_uri, base)
            self.assertEqual(registry.resolve_video(item, direct).video.container, "mp4")
            self.assertEqual(audio.call_count, 1)
            private = MediaRef(MediaSource.URL, base, resolver_data={"credential_ref": "private"})
            with self.assertRaises(VideoSourceError):
                registry.resolve_video(private, registry.resolve(private))
            self.assertEqual(pictures.call_count, 1)

    def test_each_selected_picture_must_be_unprotected_and_finite(self):
        row = {"vcodec": "avc1", "acodec": "mp4a", "ext": "mp4", "protocol": "https",
               "url": "https://cdn.example/video"}
        self.assertEqual(youtube_media._selected_video_tracks({}, [row]).video.uri, row["url"])
        for info, selected in [({"is_live": True}, row), ({}, {**row, "has_drm": True}),
                               ({}, {**row, "protocol": "m3u8_native"})]:
            with self.assertRaises(VideoSourceError):
                youtube_media._selected_video_tracks(info, [selected])
        for info in ({"is_live": True}, {"live_status": "is_upcoming"}, {"has_drm": True}):
            with self.assertRaises(DownloadError):
                _finite_video(info)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class OriginalFileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "Song ü [abcdefghijk] [video].mkv"
        self.ffmpeg = shutil.which("ffmpeg")
        subprocess.run([self.ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=red:size=64x48:rate=25:duration=1", "-f", "lavfi", "-i",
                        "color=blue:size=64x48:rate=25:duration=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
                        "-filter_complex_threads", "1", "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                        "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-threads", "1", "-c:a", "aac", str(self.path)],
                       check=True, capture_output=True, timeout=20)

    def service(self, item, viewer, resolver=None):
        self.snapshot = PlaybackSnapshot(PlaybackState.PAUSED, media=item, position=.2)
        s = video.LocalVideo(self.root / "cache", lambda: self.snapshot, lambda _: None,
                             local_viewer=lambda: viewer, enabled=lambda: True, executable=shutil.which, download_folder=lambda: self.root,
                             resolve_video=resolver)
        self.addCleanup(s.close)
        s.request("video")
        def ready():
            state = s.host_status()
            if state["state"] == "error":
                raise AssertionError(state["error"])
            return state if state["state"] == "ready" else None
        return s, wait_for(ready)

    def color(self, source, position):
        decoder = Decoder(self.ffmpeg, source, position, (64, 48))
        try:
            _, pixels = wait_for(lambda: decoder.advance(position))
            return pixels[:3]
        finally:
            decoder.close()
            decoder.thread.join(3)
            self.assertFalse(decoder.thread.is_alive())

    def test_terminal_opens_original_and_seeks_using_existing_handle(self):
        item = MediaRef(MediaSource.LOCAL, str(self.path))
        service, state = self.service(item, "cli")
        self.assertEqual(state["transport"], "source")
        red = self.color(state["resource"], .2)
        self.assertGreater(red[0], red[2] + 100)
        self.snapshot = replace(self.snapshot, state=PlaybackState.PLAYING, position=1.3)
        next_state = service.host_status()
        self.assertEqual(next_state["handle"], state["handle"])
        blue = self.color(next_state["resource"], next_state["position_seconds"])
        self.assertGreater(blue[2], blue[0] + 100)
        self.assertNotIn("resource", service.status())
        self.assertFalse(list((self.root / "cache").glob("*.mp4")))

    def test_next_active_item_gets_its_own_picture_and_position(self):
        first = MediaRef(MediaSource.LOCAL, str(self.path))
        service, initial = self.service(first, "cli")
        second_path = self.root / "next.mp4"
        subprocess.run([self.ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=lime:s=64x48:d=2",
                        "-c:v", "libx264", "-threads", "1", str(second_path)], check=True, timeout=10)
        second = MediaRef(MediaSource.LOCAL, str(second_path))
        self.snapshot = replace(self.snapshot, media=second, position=1.)
        service.activate(second, None)
        def switched():
            current = service.host_status()
            return current if current["state"] == "ready" and current["handle"] != initial["handle"] else None
        state = wait_for(switched)
        self.assertNotEqual(initial["media_id"], state["media_id"])
        rgb = self.color(state["resource"], state["position_seconds"])
        self.assertGreater(rgb[1], max(rgb[0], rgb[2]) + 100)
        with self.assertRaises(OSError) as stale:
            urllib.request.urlopen(initial["resource"], timeout=2)
        if isinstance(stale.exception, urllib.error.HTTPError):
            stale.exception.close()

    def test_exact_saved_youtube_video_opens_without_network(self):
        item = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=abcdefghijk", duration=2)
        resolve = Mock(side_effect=AssertionError("a matching saved movie is available"))
        _, state = self.service(item, "cli", resolve)
        with urllib.request.urlopen(state["resource"], timeout=3) as result:
            self.assertEqual(result.read(), self.path.read_bytes())
        resolve.assert_not_called()

    def test_remote_direct_file_is_probed_and_read_through_the_shared_cache(self):
        path = self.root / "muxed.mp4"
        subprocess.run([self.ffmpeg, "-v", "error", "-i", str(self.path), "-c", "copy", "-movflags", "+faststart",
                        str(path)], check=True, capture_output=True, timeout=10)
        upstream = LocalFileProxy(path, "video/mp4", threading.Event())
        upstream.start()
        self.addCleanup(upstream.close)
        address = urlsplit(upstream.url)
        def connection(_uri):
            return http.client.HTTPConnection(address.hostname, address.port, timeout=3), address.path
        item = MediaRef(MediaSource.URL, "https://example.test/muxed.mp4", duration=2)
        tracks = video_sources.VideoTracks(VideoTrack(item.original_uri, container="mp4"))
        with patch.object(video_sources, "_connection", connection), patch.object(video_cache, "BLOCK_BYTES", 2048):
            service, state = self.service(item, "electron", lambda *_: tracks)
            try:
                self.assertEqual(state["transport"], "source")
                req = urllib.request.Request(state["resource"], headers={"Range": "bytes=0-255"})
                with urllib.request.urlopen(req, timeout=3) as result:
                    self.assertEqual(result.read(), path.read_bytes()[:256])
                self.assertEqual(service.cache_status()["prefetched_bytes"], 0)
                service.cache_status(clear=True)
                with urllib.request.urlopen(req, timeout=3) as result:
                    result.read()
                self.snapshot = replace(self.snapshot, state=PlaybackState.PLAYING)
                wait_for(lambda: service.cache_status()["prefetched_bytes"])
                position = 1.3
                self.assertGreater(self.color(state["resource"], position)[2], 200)
            finally:
                service.close()

    def test_generic_html5_provider_can_open_audio_and_picture_without_codec_hints(self):
        subprocess.run([self.ffmpeg, "-v", "error", "-i", str(self.path), "-c", "copy", str(self.root / "clip.mp4")],
                       check=True, capture_output=True, timeout=12)
        (self.root / "episode.html").write_text(
            '<html><title>Episode</title><video controls><source src="clip.mp4" type="video/mp4"></video></html>',
            encoding="utf-8",
        )
        # Retain real loopback HTTP and the normal registry classification.
        # A plain single-source page should not start provider discovery twice.
        bypass = "127.0.0.1,localhost"
        with patch.dict(os.environ, {"NO_PROXY": bypass, "no_proxy": bypass}), served_folder(self.root) as base:
            registry = ResolverRegistry()
            self.addCleanup(registry.close)
            media = MediaRef(MediaSource.URL, base + "/episode.html")
            resolved = registry.resolve(media)
            self.assertEqual(resolved.playback_uri, base + "/clip.mp4")
            self.assertEqual(media.original_uri, base + "/episode.html")
            self.assertTrue(resolved.metadata["html5_page"])
            self.assertEqual(resolved.metadata["title"], "Episode")
            tracks = registry.resolve_video(media, resolved)
            self.assertEqual((tracks.video.uri, tracks.video.container), (resolved.playback_uri, "mp4"))

    def test_offline_segmented_recording_downloads_to_complete_mkv(self):
        # Use yt-dlp's actual HTTP and HLS handlers and its FFmpeg remuxer.
        subprocess.run([self.ffmpeg, "-v", "error", "-i", str(self.path), "-c", "copy", "-f", "hls",
                        "-hls_time", "1", "-hls_playlist_type", "vod", "-hls_segment_filename",
                        str(self.root / "part%03d.ts"), str(self.root / "movie.m3u8")],
                       check=True, capture_output=True, timeout=12)
        with served_folder(self.root) as base:
            result = download_media(f"{base}/movie.m3u8", self.root / "saved.mkv", output_format="mkv")
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(result)],
                               capture_output=True, check=True, timeout=5)
        self.assertEqual({stream["codec_type"] for stream in json.loads(probe.stdout)["streams"]}, {"audio", "video"})
        original = LocalFileProxy(result, "video/x-matroska", threading.Event())
        original.start()
        try:
            blue = self.color(original.url, 1.3)
        finally:
            original.close()
        self.assertGreater(blue[2], blue[0] + 100)
