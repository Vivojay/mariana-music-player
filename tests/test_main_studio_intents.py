"""Exercise the host-side Studio CLI with no audio devices, browsers or network."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import main
from mariana import wavetables
from mariana.install_prompt_context import InstallPrompt, bind_install_prompt
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


class StudioCommands(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.song = MediaRef(MediaSource.LOCAL, str(self.root / "sample clip.wav"))
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.song, session_id="track4")
        self.enterContext(patch.multiple(
            main, IPrint=Mock(), visible=True, vas=Mock(), _is_media_blocked=Mock(return_value=False),
            _ensure_media_playable=Mock(), MEDIA_TOOLS={"ffmpeg bin": "ffmpeg"}, RUNTIME_PATHS=Mock(),
            paired_picture=Mock(), SETTINGS={}, COMMAND_BUSY=Event(), _WEB_SESSION_GATE=Lock(),
            process=Mock(), DESKTOP_CONTROL=Mock(), STREAM_TIME=Mock(), play_local_default_player=Mock(),
        ))
        main.vas.controller.snapshot.return_value = self.snapshot
        main.paired_picture.browser.return_value = None
        main.RUNTIME_PATHS.state.side_effect = self.root.joinpath
        main.RUNTIME_PATHS.resources = self.root
        main.RUNTIME_PATHS.temporary = self.root

    def test_stream_windows_show_listener_and_artist_scores(self):
        week = {"seconds": 3600, "xp": 60, "collaborationPlays": 2, "collaborationSeconds": 1800,
                "artistCount": 2, "identifiedArtistCount": 1, "artists": [{"name": "Duet", "seconds": 300, "xp": 5}]}
        with patch.object(main.listening_xp, "totals", return_value={"periods": {"1d": week, "7d": week, "30d": week}}) as fetch:
            main.streams_command(["artists", "1d"])
            self.assertIn("24 hours", str(main.IPrint.call_args_list))
            self.assertIn("Top 1 of 2 artists · 1 identified", str(main.IPrint.call_args_list))
            self.assertIn("Collaborations · 2 plays · 0.50 h", str(main.IPrint.call_args_list))
            main.streams_command(["artists", "7d"])
            self.assertIn("Duet", str(main.IPrint.call_args_list))
            main.streams_command(["xp", "30d"])
            self.assertIn("60 XP", str(main.IPrint.call_args))
            with self.assertRaises(ValueError):
                main.streams_command(["xp", "8d"])
            self.assertEqual(fetch.call_count, 3)

    def test_paired_service_callbacks_do_not_forward_broadcast_details(self):
        from mariana.broadcast import BroadcastSnapshot, BroadcastState
        from mariana.sleep_timer import SleepStatus

        status = BroadcastSnapshot(BroadcastState.LIVE, "PRIVATE", "opus", 96, 1, 2, "PRIVATE", "PRIVATE")
        main.vas.controller.crossfade_seconds = 2.5
        with (patch.object(main.BROADCASTER, "snapshot", return_value=status),
              patch.object(main.SLEEP_TIMER, "status", return_value=SleepStatus(True, 30, 60, 2)),
              patch.object(main.studio_view, "studio_view", return_value={"meters": {}}) as view):
            self.assertEqual(main._paired_studio_view("broadcast"), {
                "state": "live", "codec": "opus", "bitrate_kbps": 96, "reconnects": 1, "dropped_blocks": 2})
            self.assertEqual(main._paired_studio_view("sleep")["remaining_seconds"], 30)
            self.assertEqual(main._paired_studio_view("crossfade")["seconds"], 2.5)
            self.assertEqual(main._paired_studio_view("fx"), {"meters": {}})
            view.assert_called_once_with("fx", main.FX, main.STREAM_TIME)

    def test_soundbank_export_sample_round_trip_and_preview_lifetime(self):
        table = wavetables.names()[0]
        sample = self.root / "sample.wav"
        pack = self.root / "samples.zip"
        self.assertIn("soundbank sample help", main.help_command(["soundbank"]))
        self.assertIn(table, main.soundbank_command(["list"]))
        self.assertIn("Saved", main.soundbank_command(["export", table, str(sample)]))
        self.assertEqual(sample.read_bytes()[:4], b"RIFF")
        with self.assertRaises(FileExistsError):
            main.soundbank_command(["export", table, str(sample)])
        with patch.object(wavetables, "export_bank") as export:
            bank = self.root / "tables.zip"
            main.soundbank_command(["export-all", str(bank)])
            export.assert_called_once_with(bank)
        self.assertIn("sample add", main.soundbank_command(["sample", "help"]))
        result = main.soundbank_command(["sample", "add", "sfx", "Riser", str(sample), "bright"])
        sample_id = result.split()[-1]
        self.assertIn(sample_id, main.soundbank_command(["sample", "list", "bright"]))
        self.assertIn("Saved 1", main.soundbank_command(["sample", "export", str(pack), sample_id]))
        main.RUNTIME_PATHS.state.side_effect = (self.root / "other").joinpath
        self.assertIn("No studio", main.soundbank_command(["sample", "list"]))
        self.assertIn("1 samples", main.soundbank_command(["sample", "import", str(pack)]))
        with patch.object(main, "_TONE_SESSION", None):
            try:
                track = main.soundbank_command(["sample", "play", sample_id])
                self.assertEqual(track.provenance, "studio-sample")
                self.assertEqual(Path(track.original_uri).read_bytes(), sample.read_bytes())
                with patch.object(wavetables, "preview_wav", return_value=sample.read_bytes()) as preview:
                    tone = main.soundbank_command(["play", table, "330"])
                    preview.assert_called_once_with(table, 330.0)
                self.assertEqual(Path(track.original_uri).parent, Path(tone.original_uri).parent)
                self.assertFalse(tone.capabilities.downloadable)
                main.play_local_default_player.assert_called_with(tone.original_uri, _songindex=None, media=tone,
                                                                  ephemeral=True)
            finally:
                if main._TONE_SESSION:
                    main._TONE_SESSION.cleanup()
        for args in (["play"], ["sample", "export"]):
            with self.assertRaises(ValueError):
                main.soundbank_command(args)

    def test_cli_topics_route_to_their_own_help(self):
        with patch.object(main, "FX") as effects:
            main.help_command(["FX"])
            effects.command.assert_called_once_with(["help"])
        for topic in ("profile", "accounts", "speech", "dj", "clip"):
            with patch.object(main, topic + "_command", return_value="help") as handler:
                self.assertEqual(main.help_command([topic]), "help")
                handler.assert_called_once_with(["help"])
        with patch.multiple(main, HELP_GROUPS=(("Studio", "dj"),), HELP_EXAMPLES={}, HELP_TOPIC_ALIASES={}, tbl=Mock(return_value="dj")):
            self.assertEqual(main.help_command(["studio"]), (("Studio", "dj"),))

    def test_speech_binds_confirmation_to_occurrence_and_disallows_remote_microphone(self):
        with patch.multiple(main, SPEECH=Mock(), voice_actions=Mock()):
            assistant = main.voice_actions.assistant
            main.paired_picture.browser.return_value = "paired"
            for op in ("start", "listen", "confirm", "whisper", "canary", "models", "preview"):
                with self.assertRaisesRegex(ValueError, "native host"):
                    main.speech_command([op])
            self.assertFalse(assistant.mock_calls)
            main.paired_picture.browser.return_value = None
            main.speech_command(["record"])
            assistant.handle.assert_called_once_with("cancel", None, None, None)
            main.SPEECH.command.assert_called_once_with(["record"])
            with self.assertRaisesRegex(ValueError, "speech listen"):
                main.speech_command(["listen"])
            main.speech_command(["listen", "Whisper"])
            assistant.listen.assert_called_once_with(main.SPEECH, "whisper", "track4")
            main.speech_command(["listen", "Canary", "--temporary"])
            assistant.listen.assert_called_with(main.SPEECH, "canary", "track4", temporary=True)
            with self.assertRaisesRegex(ValueError, "temporary"):
                main.speech_command(["listen", "vosk", "--share"])
            main.speech_command(["actions", "go", "to"])
            main.voice_actions.search_actions.assert_called_once_with("go to")
            main.speech_command(["models"])
            assistant.handle.assert_called_with("models", main.SPEECH.take, "track4", main.process)
            main.speech_command(["preview", "go", "to", "chapter", "7"])
            assistant.preview.assert_called_once_with("go to chapter 7", "track4")
            main.speech_command(["review"])
            assistant.handle.assert_called_with("review", main.SPEECH.take, "track4", main.process)
            main.speech_command(["confirm", "preview-8"])
            assistant.handle.assert_called_with("confirm", main.SPEECH.take, "track4", main.process, preview_id="preview-8")
            main.process.assert_not_called()

    def test_transcription_enforces_consent_and_reports_local_review_draft(self):
        with (
            patch("mariana.terminal_io.current_session", return_value=None),
            patch("mariana.transcription.transcribe") as transcribe,
        ):
            with main._WEB_SESSION_GATE, self.assertRaisesRegex(ValueError, "consent"):
                main.speech_command(["transcribe", "draft.vtt", "--backend", "deepgram", "--send-audio"])
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            with self.assertRaisesRegex(ValueError, "local audio"):
                main.speech_command(["transcribe", "draft.vtt"])
            transcribe.assert_not_called()
            main.vas.controller.snapshot.return_value = self.snapshot
            transcribe.return_value = ("draft.vtt", {"languages": ["en", "hi"], "segments": [{}, {}]})
            result = main.speech_command(["transcribe", "draft.vtt"])
            self.assertIn("en, hi · 2 cues · Review required", result)
            self.assertEqual(transcribe.call_args.args[0], self.song.original_uri)
            self.assertFalse(transcribe.call_args.args[1].send_audio)
            self.assertFalse(transcribe.call_args.kwargs["cancelled"]())

    def test_speech_live_requires_interactive_unpaired_host(self):
        with patch("mariana.terminal_io.current_session", return_value=Mock()), patch.object(main, "show_live") as live:
            with main._WEB_SESSION_GATE, self.assertRaisesRegex(ValueError, "interactive"):
                main.speech_command(["live"])
            main.speech_command(["live"])
            live.assert_called_once_with(main.SPEECH.take, {})

    def test_private_artist_totals_and_explicit_sharing(self):
        with patch.object(main, "listening_xp") as ledger:
            ledger.totals.return_value = {
                "seconds": 5400, "xp": 90, "artists": [{"name": "Lun\na", "xp": 10, "seconds": 900}],
            }
            main.streams_command(["xp"])
            main.IPrint.assert_called_once_with("Profile · 1.50 h · 90 XP", visible=True)
            main.streams_command(["artists"])
            main.IPrint.assert_called_with("Luna · 0.25 h · 10 XP", visible=True)
            ledger.totals.return_value["artists"][0].update(plays=3, collaborationPlays=2)
            main.streams_command(["artists"])
            main.IPrint.assert_called_with("Luna · 0.25 h · 10 XP · 3 plays (2 with other artists)", visible=True)
            main.paired_picture.browser.return_value = "remote"
            for op in ("export-xp", "share-xp", "withdraw-xp", "leaders", "share-plays", "shared-xp", "preview-plays"):
                with self.assertRaisesRegex(ValueError, "host"):
                    main.streams_command([op])
            main.paired_picture.browser.return_value = None
            with self.assertRaisesRegex(ValueError, "confirm"):
                main.streams_command(["share-xp"])
            with self.assertRaisesRegex(ValueError, "confirm"):
                main.streams_command(["share-plays"])
            with main._WEB_SESSION_GATE, self.assertRaisesRegex(ValueError, "host"):
                main.streams_command(["share-plays", "confirm"])
            main.streams_command(["preview-plays"])
            ledger.preview_plays.assert_called_once_with(main.STREAM_TIME)
            ledger.share_plays.assert_not_called()
            main.streams_command(["share-plays", "confirm"])
            ledger.share_plays.assert_called_once_with(main.STREAM_TIME)
            main.streams_command(["shared-xp"])
            ledger.shared_xp.assert_called_once_with()
            ledger.contribute.assert_not_called()
            ledger.export_xp.assert_not_called()
            main.streams_command(["export-xp"])
            ledger.export_xp.assert_called_once_with(main.STREAM_TIME, self.root / "artist-xp")
            ledger.contribute.assert_not_called()
            main.streams_command(["share-xp", "confirm"])
            ledger.contribute.assert_called_once_with(main.STREAM_TIME)
            main.streams_command(["global", "artist-id"])
            ledger.artist_total.assert_called_once_with("artist-id")
            main.streams_command(["withdraw-xp", "confirm"])
            ledger.withdraw.assert_called_once_with()
        with patch.object(main, "describe_streams", return_value=["Today", "1h"]) as describe:
            main.streams_command([])
            describe.assert_called_once_with(main.STREAM_TIME, [], self.song, main._library_media)
            main.IPrint.assert_called_with("1h", visible=True)

    def test_social_composer_encodes_link_and_never_opens_for_blocked_media(self):
        page = self.root / "web/player/share-link.html"
        page.parent.mkdir(parents=True)
        with (
            patch.object(main, "CLIPS") as clips,
            patch.object(main, "webbrowser") as browser,
            patch.object(main, "sys", SimpleNamespace(_MEIPASS=self.root)),
        ):
            with self.assertRaisesRegex(ValueError, "missing"):
                main.clip_command(["social"])
            page.touch()
            main._is_media_blocked.return_value = True
            with self.assertRaisesRegex(ValueError, "blocked"):
                main.clip_command(["social"])
            main.clip_command(["help"])
            clips.command.assert_called_once_with(["help"], self.snapshot, self.root / "clips", "ffmpeg")
            browser.open.assert_not_called()
            main._is_media_blocked.return_value = False
            clips.link.return_value = "https://example.test/#song"
            self.assertIn("opened", main.clip_command(["social"]))
            browser.open.assert_called_once_with(page.resolve().as_uri() + "#https%3A%2F%2Fexample.test%2F%23song")
            clips.link.side_effect = ValueError
            browser.open.return_value = False
            with self.assertRaisesRegex(ValueError, "Could not open"):
                main.clip_command(["social"])
            browser.open.assert_called_with(page.resolve().as_uri())

    def test_crossfade_reverts_failed_writes_and_prefetches_only_on_enable(self):
        controller = main.vas.controller
        controller.crossfade_seconds = 0

        def set_duration(value):
            controller.crossfade_seconds = value

        controller.set_crossfade_seconds.side_effect = set_duration
        with patch.multiple(main, save_user_settings=Mock(), _refresh_crossfade_prefetch=Mock()):
            self.assertFalse(main.crossfade_command([])["enabled"])
            for value in (False, "bad", float("nan"), 31):
                with self.assertRaisesRegex(ValueError, "0 to 30"):
                    main._set_crossfade_seconds(value)
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.crossfade_command(["off", "2"])
            main.save_user_settings.side_effect = OSError
            with self.assertRaises(OSError):
                main.crossfade_command(["on"])
            self.assertNotIn("crossfade seconds", main.SETTINGS["playback"])
            self.assertEqual(controller.crossfade_seconds, 0)
            main._refresh_crossfade_prefetch.assert_not_called()
            main.save_user_settings.side_effect = None
            self.assertTrue(main.crossfade_command(["on"])["enabled"])
            self.assertEqual(main.crossfade_command(["2.5"])["seconds"], 2.5)
            main._refresh_crossfade_prefetch.assert_called_once_with()
            main.save_user_settings.side_effect = OSError
            with self.assertRaises(OSError):
                main.crossfade_command(["off"])
            self.assertEqual(main.SETTINGS["playback"]["crossfade seconds"], 2.5)
            self.assertEqual(controller.crossfade_seconds, 2.5)
            main.save_user_settings.side_effect = None
            self.assertFalse(main.crossfade_command(["off"])["enabled"])

    def test_restart_checks_expected_id_and_preserves_legacy_region_semantics(self):
        with patch.multiple(main, PLAY_REGIONS=Mock(), song_seek=Mock(), _sync_legacy_playback_state=Mock(),
                            currentsong_length=-1):
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.restart_command(["bad"])
            with self.assertRaisesRegex(ValueError, "changed"):
                main.restart_command([], expected_media_id="old")
            main.PLAY_REGIONS.get.return_value = SimpleNamespace(start_seconds=7)
            self.assertEqual(main.restart_command([], expected_media_id=self.song.stable_id), 7)
            main.song_seek.assert_called_once_with(timeval=7, start_playing=False, respect_region_start=False)
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            with self.assertRaisesRegex(ValueError, "finite"):
                main.restart_command([])
            main.currentsong_length = 10
            main.song_seek.return_value = False
            with self.assertRaisesRegex(ValueError, "rejected"):
                main.restart_command([], start_playing=True)
            main.song_seek.assert_called_with(timeval=0, start_playing=True, respect_region_start=True)
            main._sync_legacy_playback_state.assert_called_once_with()

    def test_mixxx_submits_reviewed_installation_then_resumes_once(self):
        prompt = InstallPrompt(Mock(), Mock())
        with (
            bind_install_prompt(prompt),
            patch.object(main, "studio_jobs") as jobs,
            patch("mariana.external_app_setup.external_app_install_plan") as plan,
            patch("mariana.external_app_setup.install_reviewed_app") as install,
            patch("mariana.install_prompt_context.review_install", return_value=["target"]),
            patch("mariana.terminal_io.current_session", return_value=None),
        ):
            resume = Mock(return_value="opened")
            jobs.mixxx.start.return_value = "queued"
            self.assertEqual(main._install_and_resume("mixxx", "Mixxx", resume), "queued")
            install.assert_not_called()
            resume.assert_not_called()
            self.assertEqual(prompt.result, ("Mixxx setup submitted. Check dj mixxx jobs.", True))
            worker, = jobs.mixxx.start.call_args.args
            install.return_value = None
            self.assertIn("cancelled", worker())
            resume.assert_not_called()
            install.assert_called_with(plan.return_value, jobs.mixxx.progress, jobs.mixxx.ask, ["target"])
            main._install_and_resume("mixxx", "Mixxx", resume)
            worker, = jobs.mixxx.start.call_args.args
            install.return_value = self.root / "mixxx.exe"
            self.assertEqual(worker(), "opened")
            resume.assert_called_once_with(install.return_value)
            self.assertEqual(jobs.mixxx.checkpoint.call_count, 4)

    def test_foreground_review_restores_context_and_reports_receipt(self):
        prompt = InstallPrompt(Mock(), Mock())
        resume = Mock(return_value="ready")
        with (
            patch.multiple(main, studio_jobs=Mock(), _DJ_SESSION=Mock()),
            patch("mariana.external_app_setup.external_app_install_plan"),
            patch("mariana.external_app_setup.install_reviewed_app", return_value="app") as install,
            patch("mariana.install_prompt_context.review_install", return_value=["target"]),
            patch("mariana.terminal_io.current_session", return_value=Mock()),
            patch("builtins.print") as output,
        ):
            main.studio_jobs.mixxx.active.return_value = False
            main._DJ_SESSION.open_external_mixxx.side_effect = lambda: main._install_and_resume("mixxx", "Mixxx", resume)
            self.assertEqual(main.dj_command(["mixxx", "external", "foreground"], native_terminal=True), "ready")
            self.assertFalse(main._MIX_FOREGROUND.get())
            output.assert_called_once()
            with bind_install_prompt(prompt):
                main.dj_command(["mixxx", "external", "foreground"], native_terminal=True)
                self.assertTrue(prompt.result[1])
                prompt.progress.assert_called_once()
                install.side_effect = OSError("private detail")
                with self.assertRaises(OSError):
                    main.dj_command(["mixxx", "external", "foreground"], native_terminal=True)
                self.assertFalse(prompt.result[1])
                self.assertNotIn("private detail", prompt.result[0])
                self.assertFalse(main._MIX_FOREGROUND.get())
            main.studio_jobs.mixxx.start.assert_not_called()

    def test_mixxx_deck_transfer_checks_source_and_uses_ready_companion(self):
        with (
            patch.multiple(main, studio_jobs=Mock(), _DJ_SESSION=None, _media_from_argument=Mock(return_value=self.song)),
            patch("mariana.dj.DJSession") as session,
            patch("mariana.mixxx_companion.ensure_ready") as ready,
            patch("mariana.mixxx_companion.connect") as connect,
            patch("mariana.mixxx_live_load.load", return_value="loaded") as load,
            patch("mariana.mixxx_deck_controls.loaded_path", return_value=self.song.original_uri),
            patch("mariana.mixxx_control.command", return_value="state") as control,
        ):
            main.studio_jobs.mixxx.active.return_value = False
            for args in (["receive", "A", "D"], ["load", "E", "current"]):
                with self.assertRaisesRegex(ValueError, "Use dj"):
                    main.dj_command(["mixxx", *args])
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            for args in (["load", "A", "current"], ["mixxx", "load", "D", "current"]):
                with self.assertRaisesRegex(ValueError, "local audio"):
                    main.dj_command(args)
            ready.assert_not_called()
            main.vas.controller.snapshot.return_value = self.snapshot
            self.assertEqual(main.dj_command(["mixxx", "load", "D", "current"]), "loaded")
            load.assert_called_once_with("D", Path(self.song.original_uri))
            main.dj_command(["mixxx", "receive", "C", "B"])
            session.return_value.command.assert_called_once_with(["load", "B", self.song.original_uri])
            self.assertEqual(main.dj_command(["mixxx", "state"]), "state")
            self.assertEqual(ready.call_count, 3)
            control.assert_called_once_with(["state"])
            connect.assert_not_called()
            main.dj_command(["mixxx"])
            main.studio_jobs.mixxx.start.assert_called_once_with(session.return_value.open_mixxx)
            main._remove_blocked_dj_source(self.song)
            session.return_value.unload_source.assert_called_once_with(self.song.original_uri)
            main._close_dj()
            session.return_value.close.assert_called_once_with()

    def test_mixxx_audio_repair_selects_the_host_reader(self):
        with (
            patch.multiple(main, studio_jobs=Mock(), sys=Mock()),
            patch("mariana.mixxx_companion.require_companion", return_value="mixxx"),
            patch("mariana.mixxx_control.command") as command,
            patch("mariana.terminal_io.current_session", return_value=None),
            patch("mariana.install_prompt_context.current_install_prompt", return_value=None) as current,
        ):
            main.studio_jobs.mixxx.active.return_value = False
            main.sys.stdin.isatty.return_value = True
            main.dj_command(["mixxx", "audio", "repair"])
            self.assertIs(command.call_args.kwargs["read"], input)
            current.return_value = InstallPrompt(Mock(), Mock())
            main.dj_command(["mixxx", "audio", "restore"])
            command.assert_called_with(["audio", "restore"], executable="mixxx", read=current.return_value.read,
                                       progress=current.return_value.progress)

    def test_external_background_setup_is_native_only_and_respects_active_job(self):
        args = ["mixxx", "external", "background"]
        with patch.multiple(main, studio_jobs=Mock(), _DJ_SESSION=Mock()):
            job = main.studio_jobs.mixxx
            job.active.return_value = False
            session = main._DJ_SESSION
            with self.assertRaisesRegex(ValueError, "native terminal"):
                main.dj_command(args)
            main.paired_picture.browser.return_value = "paired"
            with self.assertRaisesRegex(ValueError, "native terminal"):
                main.dj_command(args, native_terminal=True)
            main.paired_picture.browser.return_value = None
            main.visible = False
            with self.assertRaisesRegex(ValueError, "native terminal"):
                main.dj_command(args, native_terminal=True)
            main.visible = True
            job.active.return_value = True
            self.assertIn("running", main.dj_command(args, native_terminal=True))
            session.open_external_background.assert_not_called()
            job.active.return_value = False
            session.open_external_background.return_value = "scheduled"
            self.assertEqual(main.dj_command(args, native_terminal=True), "scheduled")
            session.open_external_background.assert_called_once_with()
            session.open_external_mixxx.assert_not_called()
            session.command.assert_not_called()

    def test_tone_voice_selection_uses_active_output_and_separates_procedure_text(self):
        main.vas.controller.active_output_device = SimpleNamespace(index=4)
        with patch.multiple(main, tone_keys=Mock(), tone_procedures=Mock(FAMILIES={"sequence"}),
                            _TONE_SESSION=SimpleNamespace(name=str(self.root)), render_tone=Mock()):
            with self.assertRaisesRegex(ValueError, "tone keys"):
                main.tone_command(["keys", "voice", "extra"])
            main.tone_command(["keys"])
            main.tone_keys.open_keys.assert_called_once_with("felt-keys", 4)
            main.tone_procedures.command.return_value = "saved"
            self.assertEqual(main.tone_command(["sequence", "list"]), "saved")
            main.play_local_default_player.assert_not_called()
            main.tone_procedures.command.return_value = SimpleNamespace(title="Chime", seconds=2, level=30)
            main.render_tone.return_value = self.root / "chime.wav"
            media = main.tone_command(["sequence", "play"])
            self.assertEqual((media.title, media.provenance), ("Chime", "tone-generator"))
            self.assertFalse(media.capabilities.fingerprintable)

    def test_strudel_preview_rejects_unbound_or_changed_audio(self):
        import wave

        project = SimpleNamespace(project_id="one", revision=3, preview_seconds=1)
        filename = "a" * 32 + "-" + "1" * 64 + ".wav"
        args = {"project_id": "one", "revision": 3, "artifact_name": filename}
        with patch.object(main, "STRUDEL_PROJECTS") as projects:
            projects.get.return_value = project
            for payload in ({}, {**args, "revision": True}, {**args, "artifact_name": "../file.wav"}, args):
                with self.assertRaises(main.StrudelProjectError):
                    main._play_strudel_preview(payload)
            path = self.root / "strudel" / filename
            path.parent.mkdir()
            with wave.open(str(path), "wb") as audio:
                audio.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                audio.writeframes(bytes(4 * 48000))
            with self.assertRaisesRegex(main.StrudelProjectError, "integrity"):
                main._play_strudel_preview(args)
            main.play_local_default_player.assert_not_called()

    def test_auto_next_only_prefetches_on_transition_from_disabled(self):
        with patch.multiple(main, AUTOPLAY_ENABLED=False, save_user_settings=Mock(), _refresh_crossfade_prefetch=Mock()):
            self.assertTrue(main.autoplay_command(["on"]))
            self.assertTrue(main.autoplay_command(["on"]))
            self.assertFalse(main.autoplay_command(["off"]))
            main._refresh_crossfade_prefetch.assert_called_once_with()
            main.vas.controller.clear_prefetch.assert_called_once_with()
            self.assertFalse(main.SETTINGS["playback"]["autoplay"])
            self.assertEqual(main._configured_crossfade_seconds({"playback": "bad"}), main.CROSSFADE_DEFAULT_SECONDS)
            self.assertEqual(main._configured_crossfade_seconds({"playback": {"crossfade seconds": True}}), 0)

    def test_stem_failure_status_includes_reason_and_blocks_empty_clear(self):
        with patch.object(main, "STEMS") as stems:
            stems.status.return_value = Mock(media_id=None, available_stems=(), progress=0, error="out of space")
            main.vas.controller.stem_monitor_status.return_value = {"active": False, "transitioning": False}
            main.stems_command(["help"])
            main.stems_command(["status"])
            self.assertIn("out of space", main.IPrint.call_args.args[0])
            with self.assertRaisesRegex(main.StemError, "No prepared"):
                main.stems_command(["clear"])
            stems.clear.assert_not_called()
