"""Exercise the real host dispatchers without opening audio, video or a browser."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

import main
from mariana.models import MediaRef, MediaSource


class HostCommandTests(TestCase):
    def setUp(self):
        self.media = MediaRef(MediaSource.LOCAL, "practice.wav")
        self.snapshot = SimpleNamespace(media=self.media, session_id="session")
        self.controller = Mock()
        self.controller.snapshot.return_value = self.snapshot
        self.printer = Mock()
        self.desktop = Mock(enabled=False)
        self.enterContext(patch.multiple(
            main, vas=SimpleNamespace(controller=self.controller), _ensure_media_playable=Mock(),
            DESKTOP_CONTROL=self.desktop, IPrint=self.printer, visible=True,
        ))

    def test_score_handoff_and_invitation_revalidate_before_seek(self):
        session = Mock()
        self.enterContext(patch.multiple(main, KARAOKE=session, read_score=Mock(return_value="score")))
        session.recording.return_value = ("digest", 4000)
        session.stage.return_value = {"available": True, "score": 0.9, "source": "duet"}
        session.active.return_value = (Mock(data={"name": "duet"}, singers=["Lead", "Backing"]), 3000)
        score = session.active.return_value[0]
        score.seek_line.return_value = 2500
        invite = {"start_ms": 2500, "part": "Lead"}
        session.open_invite.return_value = invite
        session.accept_invite.side_effect = lambda _, jump: jump(2.5) or invite
        self.controller.seek.return_value = None
        run = main.karaoke_command
        run(["help"])
        self.printer.assert_called_with(main.KARAOKE_USAGE, visible=True)
        self.assertEqual(run(["import", "duet.json"])["score"], 0.9)
        session.install.assert_called_once_with(self.snapshot, "score")
        with patch("mariana.karaoke_ttml.compare", return_value="combined") as compare:
            run(["compare", "a.ttml", "b.ttml"])
            compare.assert_called_once_with(Path("a.ttml"), Path("b.ttml"), "digest", 4000)
            session.install.assert_called_with(self.snapshot, "combined")
        run(["invite", "practice", "Lead", "two"])
        session.export_invite.assert_called_once_with(self.snapshot, Path("practice"), "Lead two")
        run(["open", "practice"])
        session.open_invite.assert_called_once_with(self.snapshot, Path("practice"))
        for operation in ("accept", "next", "previous"):
            run([operation])
        self.assertEqual(self.controller.seek.call_args_list, [call(2.5, origin="cli")] * 3)
        self.assertEqual(score.seek_line.call_args_list, [call(3000, True), call(3000, False)])
        self.controller.snapshot.side_effect = [self.snapshot, SimpleNamespace(media=None)]
        with self.assertRaisesRegex(ValueError, "recording changed"):
            run(["accept"])
        self.assertEqual(self.controller.seek.call_count, 3)
        self.controller.snapshot.side_effect = None
        with TemporaryDirectory() as folder:
            target = Path(folder) / "practice.json"
            run(["export", str(target)])
            self.assertEqual(json.loads(target.read_bytes()), score.data)
            with self.assertRaises(FileExistsError):
                run(["export", str(target)])
        run(["singers"])
        self.printer.assert_called_with("Lead · Backing", visible=True)
        run(["part", "Singer", "B"])
        session.select.assert_called_once_with(self.snapshot, "Singer B")
        run(["clear"])
        session.forget.assert_called_once_with(self.snapshot)
        run(["stop"])
        session.stop.assert_called_once_with()
        session.stage.return_value = {"available": False, "reason": "waiting"}
        self.assertEqual(run([])["reason"], "waiting")
        with self.assertRaises(ValueError):
            run(["singers", "unknown"])

    def test_vocal_monitor_lease_and_interactive_view_cleanup(self):
        session, stems = Mock(), Mock()
        session.active.return_value = ("duet", 2500)
        selection = {}
        self.enterContext(patch.multiple(
            main, KARAOKE=session, STEMS=stems, _STEM_SELECTION=selection, SETTINGS={},
            parse_stem_selection=Mock(return_value=("music",)),
        ))
        run = main.karaoke_command
        with self.assertRaisesRegex(ValueError, "Usage"):
            run(["vocals", "auto"])
        self.snapshot.media = None
        with self.assertRaisesRegex(ValueError, "recording"):
            run(["vocals", "on"])
        self.snapshot.media = self.media
        stems.manifest.return_value = None
        with self.assertRaisesRegex(ValueError, "Instrumental"):
            run(["vocals", "off"])
        stems.manifest.return_value = SimpleNamespace(stems=["music", "voice"])
        run(["vocals", "off"])
        lease = stems.acquire.return_value
        self.controller.configure_stem_monitor.assert_called_with(self.media.stable_id, lease.paths, lease=lease)
        self.assertEqual(selection["names"], ("music",))
        run(["vocals", "on"])
        self.controller.configure_stem_monitor.assert_called_with(self.media.stable_id, ())
        self.assertIsNone(selection["media_id"])
        with patch("mariana.karaoke_stage.stage_lines", return_value=[("", "Line")]):
            run(["current"])
            self.printer.assert_called_with("Line", visible=True)
        with patch("mariana.terminal_io.current_session", return_value=None), patch.object(main.sys, "stdin", Mock(isatty=lambda: False)), self.assertRaisesRegex(ValueError, "interactive"):
            run(["start"])
        with patch("mariana.terminal_io.current_session", return_value=object()), patch("mariana.karaoke_stage.sing", side_effect=RuntimeError("lost screen")), self.assertRaisesRegex(RuntimeError, "lost screen"):
            run(["start"])
        session.end_stage.assert_called_once_with(session.begin_stage.return_value)

    def test_practice_demo_detects_failed_load_and_selects_singing_surface(self):
        paths = Mock()
        paths.resource.return_value = Path("practice.wav")
        load = Mock()
        session = Mock()
        self.enterContext(patch.multiple(
            main, RUNTIME_PATHS=paths, play_local_default_player=load, read_score=Mock(return_value="demo"),
            KARAOKE=session, SETTINGS={},
        ))
        self.snapshot.media = None
        with self.assertRaisesRegex(ValueError, "could not be loaded"):
            main.karaoke_command(["demo"])
        self.snapshot.media = load.call_args.kwargs["media"]
        with patch("mariana.terminal_io.current_session", return_value=None), patch.object(main.sys, "stdin", Mock(isatty=lambda: False)):
            main.karaoke_command(["demo"])
        session.install.assert_called_once_with(self.snapshot, "demo")
        with patch("mariana.terminal_io.current_session", return_value=object()), patch("mariana.karaoke_stage.sing") as sing:
            main.karaoke_command(["demo"])
            sing.assert_called_once()

    def test_lyric_lookup_ticket_offsets_and_desktop_updates(self):
        service = Mock()
        self.enterContext(patch.object(main, "TIMED_LYRICS", service))
        run = main.timed_lyrics_command
        state = {"state": "loading", "offset_ms": 0, "ticket": "t"}
        for method in (service.projection, service.request, service.set_offset, service.hide):
            method.return_value = state
        self.snapshot.media = None
        for command in (["current"], ["search", "title"], ["pick", "2"], ["offset", "1"]):
            with self.assertRaisesRegex(ValueError, "No media"):
                run(command)
        self.snapshot.media = self.media
        for command in (["offset", "3s"], ["search"], ["pick", "12"], ["search", "--artist", "a"], ["search", "x", "--artist"]):
            with self.assertRaisesRegex(ValueError, "Usage"):
                run(command)
        run(["search", "song", "name", "--artist", "A"])
        service.request.assert_called_with(media_id=self.media.stable_id, query=("song name", "A"))
        run(["current"])
        self.desktop.emit.assert_not_called()
        self.desktop.enabled = True
        run(["pick", "2"])
        service.request.assert_called_with(media_id=self.media.stable_id, choice=2, ticket="t")
        run(["current", "--refresh"])
        service.request.assert_called_with(media_id=self.media.stable_id, refresh=True)
        self.assertEqual(self.desktop.emit.call_count, 2)
        run(["offset", "-300"])
        service.set_offset.assert_called_once_with(self.media.stable_id, -300)
        run(["hide"])
        service.hide.assert_called_once_with()
        state.update(query=["title", "Artist"], plain="plain text", attribution="credit",
                     lookup={"album": "LP", "source": "cache", "musicbrainz": "artist", "http": 1, "hits": 2,
                             "requests": 3, "records": 4, "other": "additional info"},
                     matches=[{"duration": 71, "timed": True, "artist": "A", "title": "T", "album": "LP"}])
        run([])
        text = str(self.printer.call_args_list)
        for fragment in ("MusicBrainz", "LRCLIB", "network calls", "additional info", "1:11", "synced", "credit", "plain text"):
            self.assertIn(fragment, text)
        state.update(active={"text": "at cue"}, lookup={"source": "local"}, query=None, matches=[])
        run(["status"])
        self.printer.assert_any_call("at cue", visible=True)
        state.update(active=None, plain="", unavailable_reason="missing provider")
        run(["status"])
        self.printer.assert_any_call("missing provider", visible=True)
        self.snapshot.media = SimpleNamespace(source=MediaSource.YOUTUBE, chapters=[1, 2], stable_id="a")
        self.snapshot.current_chapter = "two"
        with patch("mariana.chapter_lyrics.chapter_track", side_effect=[None, SimpleNamespace(artist="A", title="B")]):
            run(["current"])
            run(["current"])
            self.printer.assert_any_call("Lyrics for A — B", visible=True)

    def test_native_filters_detector_and_diagnostics(self):
        video, window = Mock(), Mock()
        self.enterContext(patch.multiple(
            main, VIDEO=video, CLI_VIDEO=window, detection_runtime_available=Mock(return_value=False),
            detection_model_path=Mock(return_value=Path("model.onnx")),
        ))
        run = main.video_command
        window.detector_status.return_value = "off"
        self.assertEqual(run(["detect"]), {"detector": "off"})
        self.desktop.enabled = True
        with self.assertRaises(main.VideoUnavailable):
            run(["detect", "off"])
        self.desktop.enabled = False
        with self.assertRaises(main.VideoUnavailable):
            run(["detect", "on", "x"])
        main.detection_runtime_available.return_value = True
        main.detection_model_path.side_effect = [OSError(), Path("model.onnx")]
        with self.assertRaises(main.VideoUnavailable):
            run(["detect", "on", "bad"])
        run(["detect", "on", "x"])
        run(["detect", "off"])
        self.assertEqual(window.configure_detector.call_args_list, [call(Path("model.onnx")), call(None)])
        for bad in (["detect", "unknown"], ["filter", "threshold", "1", "2"], ["unknown"]):
            with self.assertRaises(ValueError):
                run(bad)
        self.assertIn("threshold", run(["filter", "list"]))
        effect = {"preset": "threshold", "threshold": 70}
        video.configure_filter.return_value = {"filter": effect}
        self.assertEqual(run(["filter", "threshold", "70"]), effect)
        video.status.return_value = {"state": "playing", "revision": 3, "filter": effect}
        window.status.return_value = {"state": "visible", "revision": 3, "stalls": 2}
        self.assertEqual(run(["filter"]), effect)
        with patch.object(main.paired_picture, "browser", return_value=None):
            run([])
            self.assertIn("picture stalls 2", self.printer.call_args.args[0])
            window.status.return_value["revision"] = 2
            run(["status"])
            self.assertNotIn("picture stalls", self.printer.call_args.args[0])
            run(["close"])
            window.close.assert_called_once()
            self.desktop.enabled = True
            run(["open"])
            run(["close"])
            self.assertEqual(self.desktop.emit.call_args_list, [
                call("video-window", {"open": True}), call("video-window", {"open": False}),
            ])

    def test_graph_visual_fallback_and_rejected_bindings(self):
        paths = Mock()
        graph = self.enterContext(patch("mariana.forwarding.ForwardGraph.load"))
        run = main.forward_command
        run([])
        with patch.object(main, "_library_media", return_value=SimpleNamespace(provenance="external")), self.assertRaisesRegex(ValueError, "indexed"):
            run(["bind", "track", "1"])
        for command in (["bind", "track", "invalid"], ["viewgraph", "--bad"], ["viewgraph", "a", "b"], ["unknown"]):
            with self.assertRaises(ValueError):
                run(command)
        with patch("mariana.forwarding.edit_graph") as edit:
            run(["unbind", "track"])
            edit.assert_called_once_with(main.DATABASE, "unbind", "track")
        with TemporaryDirectory() as folder, patch.object(main, "RUNTIME_PATHS", paths), patch.object(main.sys, "_MEIPASS", folder, create=True):
            paths.resource.return_value = Path(folder) / "missing"
            paths.temporary = Path(folder)
            with self.assertRaisesRegex(ValueError, "missing"):
                run(["viewgraph", "--visual"])
            script = Path(folder) / "web/player/forward-graph.js"
            script.parent.mkdir(parents=True)
            script.touch()
            with patch("mariana.forward_diagram.write_diagram", return_value=script) as write, patch.object(main.webbrowser, "open", return_value=False):
                run(["viewgraph", "--visual"])
                write.assert_called_once_with(graph.return_value, None, script, Path(folder))
                self.assertIn(str(script), self.printer.call_args.args[0])
