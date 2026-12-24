"""The paired controller delegates to the owning native session with explicit consent."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

import main
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


class HostCommands(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.song = MediaRef(MediaSource.LOCAL, str(self.root / "current.wav"), title="Moon")
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.song, session_id="play01")
        self.enterContext(patch.multiple(
            main, IPrint=Mock(), visible=True, vas=Mock(), FOCUS_MODE=Mock(), SETTINGS={},
            RUNTIME_PATHS=Mock(), sys=Mock(platform="win32", modules={main.__name__: main}), COMMAND_BUSY=Event(),
            _SESSION_REPLAY_ACTIVE=Event(), _WEB_SESSION_GATE=Lock(), process=Mock(), _sound_files=["song.wav"],
            _is_media_blocked=Mock(return_value=False), ARTWORK=Mock(), TIMED_LYRICS=Mock(),
            QUEUE=Mock(), STREAM_TIME=Mock(), PLAYBACK_EVENTS=Mock(), HOMEPAGE=Mock(), DISCOVERY=Mock(),
            save_user_settings=Mock(), MEDIA_TOOLS={"ffmpeg bin": "ffmpeg"}, serialize_command_catalog=Mock(),
            _playback_status_projection=Mock(), DATABASE=Mock(),
        ))
        main.vas.controller.snapshot.return_value = self.snapshot
        main.sys.stdin.isatty.return_value = True
        main.sys.stdout.isatty.return_value = True
        main.FOCUS_MODE.allows_command.return_value = True

    def test_web_entry_rejects_invalid_flags_and_occupied_host(self):
        for args in ([], ["session", "--share-output"], ["session", "--trust", "--trust"], ["session", "bogus"]):
            with self.assertRaisesRegex(ValueError, "Use web session"):
                main.web_session_command(args)
        main.sys.stdin.isatty.return_value = False
        with self.assertRaisesRegex(ValueError, "interactive"):
            main.web_session_command(["session"])
        main.sys.stdin.isatty.return_value = True
        with main._WEB_SESSION_GATE, self.assertRaisesRegex(ValueError, "already open"):
            main.web_session_command(["session"])

    def test_web_origin_and_error_cleanup(self):
        def exercise(**options):
            self.assertTrue(main._WEB_SESSION_GATE.locked())
            self.assertFalse(main.COMMAND_BUSY.is_set())
            self.assertEqual((options["view"], options["trusted"], options["share_output"]), ("flow", True, True))
            self.assertEqual(options["library_path"](1), "song.wav")
            self.assertIsNone(options["library_path"](0))
            options["dispatch"]("video")
            options["dispatch_local"]("video")
            self.assertEqual(main.process.call_args_list, [
                call("video", native_terminal=False), call("video", native_terminal=True),
            ])
            main.process.side_effect = ValueError("rejected")
            with self.assertRaisesRegex(ValueError, "rejected"):
                options["dispatch"]("bad")
            self.assertFalse(main.COMMAND_BUSY.is_set())
            options["control"]("pause")
            self.assertFalse(main.COMMAND_BUSY.is_set())
            self.assertTrue(options["available"]())
            main._SESSION_REPLAY_ACTIVE.set()
            self.assertFalse(options["available"]())
            raise OSError("closed")

        main.COMMAND_BUSY.set()
        with (
            patch("mariana.web_session.serve_session", side_effect=exercise),
            patch("mariana.command_values.make_value_provider"),
            patch("mariana.web_transport.apply") as apply,
            self.assertRaisesRegex(OSError, "closed"),
        ):
            main.web_session_command(["session", "flow", "--trust", "--share-output"])
        apply.assert_called_once_with("pause", snap=main.vas.controller.snapshot, dispatch=main.process,
                                      control=main._desktop_control_request)
        self.assertTrue(main.COMMAND_BUSY.is_set())
        self.assertFalse(main._WEB_SESSION_GATE.locked())

    def test_web_callbacks_revalidate_artwork_lyrics_and_recording_identity(self):
        identity = self.song.stable_id
        image = SimpleNamespace(path=self.root / "cover.png", mime_type="image/png")
        image.path.write_bytes(b"image")
        main.ARTWORK.projection.return_value = SimpleNamespace(available=True, media_id=identity, cache_key="current")
        main.TIMED_LYRICS.projection.return_value = {"media_id": identity}
        main._playback_status_projection.return_value = SimpleNamespace(
            media_id=identity, duration_seconds=480, finite=True, live=False,
        )
        main.PLAYBACK_EVENTS.aggregate.return_value = [{"start_seconds": 476}, {"start_seconds": 480}]
        main.PLAYBACK_EVENTS.status.return_value = {"enabled": True}
        main.STREAM_TIME.page.return_value = {"seconds": 70}
        with (
            patch("mariana.web_session.serve_session", side_effect=lambda **options: options),
            patch("mariana.command_values.make_value_provider"),
            patch("mariana.web_transport.playback_fields", side_effect=lambda *_: {"media_id": identity}),
            patch("mariana.artwork.validate_artwork_image", return_value=image),
            patch("mariana.web_similarity.browser_similarity", return_value=["other"]) as find,
        ):
            callbacks = main.web_session_command(["session", "console"])
            self.assertFalse(main.COMMAND_BUSY.is_set())
            self.assertFalse(callbacks["trusted"])
            self.assertEqual(callbacks["project"]()["cover_key"], "current")
            main.ARTWORK.projection.return_value.available = False
            self.assertNotIn("cover_key", callbacks["project"]())
            get_cover = callbacks["current_cover"]
            self.assertIsNone(get_cover("stale"))
            main.ARTWORK.current_image.side_effect = [None, image, None, image, image]
            self.assertIsNone(get_cover("current"))
            self.assertIsNone(get_cover("current"))
            self.assertEqual(get_cover("current"), (b"image", "image/png"))
            self.assertEqual(callbacks["lyrics_projection"](), {"media_id": identity})
            main._is_media_blocked.return_value = True
            self.assertIsNone(callbacks["lyrics_projection"]())
            main._is_media_blocked.return_value = False
            with self.assertRaisesRegex(ValueError, "changed"):
                callbacks["stream_page"]("stale", 0)
            self.assertEqual(callbacks["stream_page"](identity, 20), {
                "seconds": 70, "capture": True, "bin_seconds": 4.0, "bins": [{"start_seconds": 476}],
            })
            main.STREAM_TIME.page.assert_called_once_with(identity, 20)
            similar = callbacks["similarity"]
            with self.assertRaisesRegex(ValueError, "local recording"):
                similar(None, "previous", "tags", 3, str)
            for path in (None, "song.wav"):
                self.assertEqual(similar(path, "play01", "tags", 3, str), ["other"])
                self.assertEqual(find.call_args.args[1], path or self.song.original_uri)
                self.assertEqual(find.call_args.kwargs["library_paths"](), ("song.wav",))

    def test_youtube_retry_asks_only_for_native_auth_errors_with_explicit_consent(self):
        with (
            patch.object(main, "youtube_browser_profile", return_value=None) as profile,
            patch.object(main, "youtube_auth_command") as signin,
            patch.object(main, "_confirm_action", return_value=False) as confirm,
            patch.object(main, "input", return_value="", create=True) as choose,
        ):
            def offer(reason="login required"):
                return main._offer_youtube_signin(ValueError(reason), native_terminal=True)

            self.assertFalse(offer("429 login required"))
            self.assertFalse(offer("private video"))
            self.assertFalse(offer("network timeout"))
            main.FOCUS_MODE.allows_command.return_value = False
            self.assertFalse(offer())
            main.FOCUS_MODE.allows_command.return_value = True
            choose.assert_not_called()
            self.assertFalse(offer())
            profile.return_value = "unsupported"
            self.assertFalse(offer())
            profile.return_value = "firefox:my-profile"
            self.assertFalse(offer())
            signin.assert_not_called()
            confirm.return_value = True
            self.assertTrue(offer())
            signin.assert_called_once_with(["signin", "firefox:my-profile"], for_retry=True)
            profile.return_value = None
            choose.return_value = "E"
            confirm.return_value = False
            self.assertFalse(offer())
            signin.assert_called_with(["signin", "edge:Default"], for_retry=True)

    def test_firefox_profile_resolution_supports_named_and_install_defaults(self):
        config = self.root / "profiles.ini"
        profile = self.root / "Profiles" / "a.default"
        profile.mkdir(parents=True)
        first = "[Profile0]\nName=Alice\nPath=Profiles/a.default\n"
        second = "[Profile1]\nName=Bob\nPath=Profiles/b.default\n"
        config.write_text(first, encoding="utf-8")
        for requested in ("", "Alice", profile.name, str(profile)):
            self.assertEqual(main._firefox_signin_profile(self.root, requested), profile.resolve())
        config.write_text(first + second, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Choose one"):
            main._firefox_signin_profile(self.root, "")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            main._firefox_signin_profile(self.root, "Bob")
        config.write_text(first + second + "[Install1]\nDefault=Profiles/a.default\n", encoding="utf-8")
        self.assertEqual(main._firefox_signin_profile(self.root, ""), profile.resolve())

    def test_guided_signin_launches_only_the_selected_local_profile(self):
        env = {}
        with (
            patch.object(main, "os", SimpleNamespace(environ=env, getenv=env.get)),
            patch.object(main, "shutil") as files,
            patch.object(main, "sp") as processes,
        ):
            for platform in ("linux", "darwin"):
                main.sys.platform = platform
                with self.assertRaisesRegex(ValueError, "Use Firefox for guided sign-in"):
                    main._open_youtube_signin("edge")
            processes.Popen.assert_not_called()
            main.sys.platform = "win32"
            with self.assertRaisesRegex(ValueError, "Choose Firefox"):
                main._open_youtube_signin("other")
            files.which.return_value = None
            with self.assertRaisesRegex(ValueError, "not found"):
                main._open_youtube_signin("firefox")
            files.which.side_effect = lambda name: name
            for profile, message in [("firefox", "unavailable"), ("edge:../Other", "Choose an Edge"),
                                     ("edge:Default", "does not exist")]:
                with self.assertRaisesRegex(ValueError, message):
                    main._open_youtube_signin(profile)
            processes.Popen.assert_not_called()
            env.update(APPDATA=str(self.root), LOCALAPPDATA=str(self.root))
            (self.root / "Microsoft/Edge/User Data/Profile 2").mkdir(parents=True)
            self.assertEqual(main._open_youtube_signin("edge:Profile 2"), "edge:Profile 2")
            processes.Popen.assert_called_once_with([
                "msedge.exe", "--profile-directory=Profile 2", "--new-window", "https://www.youtube.com/",
            ])
            firefox = f"firefox:{self.root.resolve()}"
            self.assertEqual(main._open_youtube_signin(firefox), firefox)
            processes.Popen.assert_called_with([
                "firefox.exe", "--profile", str(self.root.resolve()), "--new-window", "https://www.youtube.com/",
            ])

    def test_browser_profile_change_is_shared_only_after_save(self):
        with patch.multiple(main, youtube_browser_profile=Mock(return_value=None), parse_browser_profile=Mock(),
                            _open_youtube_signin=Mock(return_value="edge:Default"), YT_query=Mock()):
            main.parse_browser_profile.return_value = None
            with self.assertRaisesRegex(ValueError, "Choose a browser"):
                main.youtube_auth_command(["signin", "invalid"])
            main.parse_browser_profile.return_value = True
            main.save_user_settings.side_effect = OSError
            with self.assertRaises(OSError):
                main.youtube_auth_command(["signin", "edge"])
            self.assertIsNone(main.SETTINGS["sources"]["youtube"]["browser profile"])
            main.YT_query.configure.assert_not_called()
            main.vas.set_youtube_browser_profile.assert_not_called()
            main.save_user_settings.side_effect = None
            self.assertEqual(main.youtube_auth_command(["signin", "edge"], for_retry=True), "edge:Default")
            main.IPrint.assert_not_called()
            main.youtube_auth_command(["signin", "edge"])
            self.assertIn("Finish signing in", main.IPrint.call_args.args[0])
            main.vas.set_youtube_browser_profile.assert_called_with("edge:Default")

    def test_similarity_scan_and_lookup_resolve_only_local_sources(self):
        with (
            patch("mariana.media_similarity.find_similar") as find,
            patch("mariana.media_similarity.scan_library") as scan,
            patch("mariana.terminal_io.current_session", return_value=None),
            patch.multiple(main, _preference_media=Mock(side_effect=lambda media: media),
                           _library_media=Mock(return_value=self.song), find_executable=Mock(return_value="ffmpeg"),
                           _library_song_index=Mock(return_value=8), tbl=Mock()),
        ):
            main.similarity_command(["--help"])
            self.assertIn("similar scan", main.IPrint.call_args.args[0])
            for args in (["scan", "2", "4"], ["2", "3"], ["bad"]):
                with self.assertRaisesRegex(ValueError, "similar"):
                    main.similarity_command(args)
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            with self.assertRaisesRegex(ValueError, "indexed"):
                main.similarity_command([])
            main.vas.controller.snapshot.return_value = self.snapshot
            scan.return_value = SimpleNamespace(stopped=True, analyzed=1, unavailable=0)
            main.similarity_command(["scan", "3", "--retry", "--limit", "1"])
            self.assertEqual(scan.call_args.args, (main.DATABASE, "ffmpeg", 1))
            self.assertTrue(scan.call_args.kwargs["retry"])
            self.assertEqual(scan.call_args.kwargs["library_id"], self.song.stable_id)
            self.assertFalse(scan.call_args.kwargs["cancelled"]())
            find.return_value = (self.song, [])
            main.similarity_command([])
            find.assert_called_once_with(main.DATABASE, self.song.stable_id, "hybrid", 10)
            self.assertIn("No similar", main.IPrint.call_args.args[0])
            other = SimpleNamespace(path="other.wav", title="Star", metadata={"artist": "Nova"})
            find.return_value = (self.song, [SimpleNamespace(track=other, score=0.854, reasons=["genre"])])
            main.similarity_command(["3", "--mode", "tags", "--limit", "4"])
            find.assert_called_with(main.DATABASE, self.song.stable_id, "tags", 4)
            self.assertEqual(main.tbl.call_args.args[0], [(8, "Star", "Nova", "0.85", "genre")])

    def test_station_progress_is_deduplicated_cancellable_and_bounded(self):
        loading = SimpleNamespace(state=SimpleNamespace(value="loading"), progress_message="matching")
        host = Mock()
        with (
            patch("mariana.terminal_io.current_session", return_value=host) as session,
            patch.multiple(main, STATION=Mock(), time=Mock()),
            patch("builtins.print") as output,
        ):
            main.time.monotonic.return_value = 1
            main.STATION.session.side_effect = [loading, loading, None]
            host.cancelled.wait.return_value = False
            main._wait_for_station_initial()
            main.IPrint.assert_called_once_with("Station: matching", visible=True)
            main.STATION.session.side_effect = None
            main.STATION.session.return_value = loading
            host.cancelled.wait.return_value = True
            with self.assertRaises(KeyboardInterrupt):
                main._wait_for_station_initial()
            session.return_value = None
            for visible in (False, True):
                main.visible = visible
                main.time.monotonic.side_effect = [1, 1, 3]
                main._wait_for_station_initial(timeout=1)
            self.assertEqual(output.call_count, 2)
            self.assertEqual(main.STATION.wait_initial.call_args_list, [call(0)] * 3)

    def test_home_directory_filter_and_picker_preserve_cli_origin(self):
        source = {"title": "Moon", "source": "Official", "summary": "Release", "link": "https://example.test"}
        directory = [{"title": "Artists", "items": [source]}, {"title": "Empty", "items": []}]
        main.HOMEPAGE.snapshot.return_value = {
            "state": "ready", "online_enabled": True, "show_on_startup": False, "safe_message": "OK", "sections": directory,
        }
        with (
            patch.object(main, "official_destination_sections", return_value=directory),
            patch.object(main, "_apply_selected_media") as select,
            patch("mariana.terminal_actions.run_release_picker") as picker,
        ):
            main.home_command(["full"])
            self.assertIn(call("  Moon: Release", visible=True), main.IPrint.call_args_list)
            self.assertEqual(main.home_command(["sources", "ARTISTS", "moon"]), [source])
            self.assertEqual(main.home_command(["sources", "absent"]), [])
            main.home_command(["picks"])
            picker.call_args.args[-1](self.song, "play")
            select.assert_called_once_with(self.song, "play", origin="cli")
            main.HOMEPAGE.refresh_async.return_value = False
            with self.assertRaisesRegex(ValueError, "unavailable"):
                main.home_command(["refresh"])

    def test_home_settings_restore_prior_consent_on_save_failure(self):
        with patch.object(main, "_configured_homepage") as previous:
            previous.return_value = SimpleNamespace(show_on_startup=True, online_enabled=False)
            for args in ({"show_on_startup": 1}, {"online_enabled": "true"}):
                with self.assertRaisesRegex(ValueError, "true or false"):
                    main._persist_homepage_configuration(**args)
            main.save_user_settings.side_effect = OSError
            for initial in ({}, {"homepage": {"online content": False}}):
                main.SETTINGS = initial.copy()
                with self.assertRaises(OSError):
                    main.home_command(["online", "on"])
                self.assertEqual(main.SETTINGS, initial)
                main.HOMEPAGE.configure.assert_called_with(show_on_startup=True, online_enabled=False)
            main.HOMEPAGE.refresh_async.assert_not_called()

    def test_workspace_cannot_change_listener_profiles(self):
        main.RUNTIME_PATHS.workspace_id = "private"
        main.RUNTIME_PATHS.workspace_name = "Solo"
        self.assertEqual(main._profile_result([]), "Current workspace: Solo")
        with self.assertRaisesRegex(ValueError, "outside"):
            main._profile_result(["remove", "private"])
        main.RUNTIME_PATHS.workspace_id = None
        main.RUNTIME_PATHS.profile_root = self.root
        with patch("mariana.listener_profiles.ListenerProfiles") as profiles:
            main.profile_command(["list"])
            profiles.assert_called_once_with(self.root)
            profiles.return_value.command.assert_called_once_with(["list"], main.RUNTIME_PATHS.profile_id)
        with patch("mariana.connection_setup.setup") as setup, patch("mariana.connections.command") as command:
            main.accounts_command(["setup", "spotify"])
            setup.assert_called_once_with(["spotify"], main.DATABASE, main.process)
            main.accounts_command(["list"])
            command.assert_called_once_with(["list"], main.DATABASE)

    def test_tui_direct_start_honors_prompt_and_focus_restrictions(self):
        with patch.object(main, "_TUI_GATE", Lock()):
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.tui_command(["unknown"])
            main.sys.stdin.isatty.return_value = False
            with self.assertRaisesRegex(ValueError, "interactive"):
                main.tui_command([])
            main.sys.stdin.isatty.return_value = True
            main.visible = False
            self.assertIsNone(main.tui_command([]))
            main.visible = True
            main.FOCUS_MODE.allows_command.return_value = False
            self.assertIsNone(main.tui_command([]))
            self.assertFalse(main._TUI_GATE.locked())

    def test_startup_preserves_existing_files_and_skips_empty_notices(self):
        saved = self.root / "data" / "existing"
        main.create_required_files_if_not_exist(saved)
        saved.write_bytes(b"previous")
        main.create_required_files_if_not_exist(saved)
        self.assertEqual(saved.read_bytes(), b"previous")
        with patch.object(main, "_START_IN_TUI", False), patch("builtins.print") as output:
            main._boot_notice("fallback", None, "a")
            main._START_IN_TUI = True
            main._boot_progress(1, "loading")
            output.assert_called_once_with("a")

    def test_tool_migration_is_retryable_after_validation_failure(self):
        status = SimpleNamespace(complete=False)
        with (
            patch.multiple(main, discover_media_tools=Mock(return_value=status), install_setup_tools=Mock(),
                           find_javascript_runtime=Mock(return_value=None), _START_IN_TUI=True,
                           _startup_questions=Mock(side_effect=lambda _title, question: question()),
                           os=SimpleNamespace(environ={"MARIANA_E2E": "1"})),
            patch.object(main, "input", side_effect=["maybe", "y", ""], create=True) as ask,
            patch("builtins.print"),
        ):
            main.DATABASE.get_state.return_value = "official-tools-2026.07.1"
            self.assertIsNone(main.ensure_managed_tool_migration())
            main.discover_media_tools.assert_not_called()
            main.DATABASE.get_state.return_value = None
            self.assertIs(main.ensure_managed_tool_migration(), status)
            ask.assert_not_called()
            main.os.environ.clear()
            self.assertIs(main.ensure_managed_tool_migration(), status)
            self.assertEqual(ask.call_count, 3)
            main.install_setup_tools.assert_called_once()
            main.DATABASE.set_state.assert_not_called()

    def test_youtube_download_tracks_each_background_job_until_completion(self):
        with patch.multiple(main, threading=Mock(), YOUTUBE_DOWNLOAD_JOBS=set(),
                            YOUTUBE_DOWNLOAD_JOBS_LOCK=Lock(), media_DL=Mock(), SAY=Mock()):
            for status, expected in ((4, "completed"), (5, None), (1, "No download folder")):
                main.SAY.reset_mock()
                main.media_DL.return_value = status
                main.threading.Thread.return_value = Mock()
                thread = main.start_youtube_download({"typ": 0})
                thread.start.assert_called_once_with()
                self.assertIn(thread, main.YOUTUBE_DOWNLOAD_JOBS)
                main.threading.current_thread.return_value = thread
                main.threading.Thread.call_args.kwargs["target"]()
                self.assertNotIn(thread, main.YOUTUBE_DOWNLOAD_JOBS)
                if expected:
                    self.assertIn(expected, main.SAY.call_args.kwargs["display_message"])
                else:
                    main.SAY.assert_not_called()

    def test_artwork_releases_pending_lookup_and_rolls_back_automatic_download(self):
        with (
            patch.object(main, "_COVER_LOOKUP", create=True) as lookup,
            patch.multiple(main, _remember_session_media=Mock(), _ARTWORK_OBSERVER_REVISION=1, _ARTWORK_SINK_REMOVE=None),
        ):
            main.ARTWORK.projection.return_value = SimpleNamespace(media_id="previous")
            main._artwork_active_media_changed(None, None)
            lookup.retry_after_release.assert_called_once_with(main.ARTWORK, "previous")
            with self.assertRaisesRegex(ValueError, "true or false"):
                main._persist_artwork_configuration(1)
            main.save_user_settings.side_effect = OSError
            with self.assertRaises(OSError):
                main._persist_artwork_configuration(True)
            self.assertNotIn("artwork", main.SETTINGS)
            main._close_artwork_controller()
            main.ARTWORK.close.assert_called_once_with()

    def test_home_media_and_artist_updates_follow_focus_and_follow_state(self):
        with patch.multiple(main, _home_media_service=Mock(), run_artist_command=Mock(return_value=[]),
                            _emit_discovery_event=Mock()):
            main.FOCUS_MODE.allows_command.return_value = False
            self.assertFalse(main._home_media("card")["ok"])
            main._home_media_service.assert_not_called()
            main.FOCUS_MODE.allows_command.return_value = True
            main._home_media("card")
            main._home_media_service.return_value.lookup.assert_called_once_with("card")
            main.artist_command(["follow", "artist"])
            main.HOMEPAGE.refresh_async.assert_called_once_with()
            main._emit_discovery_event.assert_called_once_with("homepage", main.HOMEPAGE.snapshot.return_value)
            main._print_homepage({
                "state": "ready", "show_on_startup": True, "online_enabled": False,
                "sections": [{"title": "Songs", "items": [{"title": "Moon", "source": "Local"}]}],
            })

    def test_saved_theme_colors_print_both_palettes_without_writing(self):
        with patch.object(main, "tbl") as table:
            self.assertEqual(main.theme_command(["colors"]), main.theme_command(["status"]))
            for row, group in zip(table.call_args_list, ("chrome", "terminal"), strict=True):
                self.assertTrue(row.args[0][0][0].startswith(group + "."))
            main.save_user_settings.assert_not_called()
        for args in ([], ["presence"]):
            with self.assertRaisesRegex(ValueError, "discord presence"):
                main.discord_command(args)

    def test_host_companion_is_lazy_and_closes_only_after_creation(self):
        with (
            patch.object(main, "PAIRED_COMPANION", None),
            patch("mariana.paired_companion.PairedCompanion") as companion,
        ):
            self.assertTrue(main._close_paired_companion())
            companion.assert_not_called()
            self.assertIs(main._paired_companion(), main._paired_companion())
            companion.assert_called_once()
            self.assertEqual(companion.call_args.kwargs["snapshot"](), self.snapshot)
            main._close_paired_companion()
            companion.return_value.close.assert_called_once_with()

    def test_jam_cues_validate_title_and_duration_before_applying_seek_and_transport(self):
        with (
            patch("mariana.jams.run") as run,
            patch.object(main, "_desktop_control_request") as control,
        ):
            run.return_value = {"message": "ok"}
            main.jam_command(["send", "group"])
            run.assert_called_once_with(["cue", "group", "play", "0.0", "Moon"])
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            with self.assertRaisesRegex(ValueError, "titled"):
                main.jam_command(["send", "group"])
            main.vas.controller.snapshot.return_value = replace(self.snapshot, duration=30)
            cue = {"title": "wrong", "seconds": 35, "action": "pause"}
            run.return_value = {"message": "paused", "cue": cue}
            with self.assertRaisesRegex(ValueError, "matching"):
                main.jam_command(["apply", "group"])
            cue["title"] = "Moon"
            with self.assertRaisesRegex(ValueError, "cannot seek"):
                main.jam_command(["apply", "group"])
            control.assert_not_called()
            cue["seconds"] = 12
            control.return_value = {"ok": False, "error": "unavailable"}
            with self.assertRaisesRegex(ValueError, "unavailable"):
                main.jam_command(["apply", "group"])
            control.side_effect = [{"ok": True}, {"ok": False, "error": "changed"}]
            with self.assertRaisesRegex(ValueError, "changed"):
                main.jam_command(["apply", "group"])
            target = {"media_id": self.song.stable_id}
            self.assertEqual(control.call_args_list[-2:], [
                call("playback.seek", {**target, "target_seconds": 12, "origin": "cli"}),
                call("playback.pause", target),
            ])
            run.assert_called_with(["current", "group"])

    def test_download_selection_rejects_stale_history_and_duplicate_overwrite_flags(self):
        main.SETTINGS["download"] = {
            "downloads folder": str(self.root), 'make a separate mariana folder within "downloads folder"': False,
        }
        self.assertEqual(main._download_destination(), self.root)
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
        main.DATABASE.fetchone.return_value = {"stable_id": "missing"}
        with patch.multiple(main, PREFERENCES=Mock(), current_media_type=1, currentsong=None, _download_media_link=Mock()):
            main.PREFERENCES.media.return_value = None
            with self.assertRaisesRegex(main.DownloadError, "no longer available"):
                main.download_shortcut_command([])
            with self.assertRaisesRegex(main.DownloadError, "Usage"):
                main.download_shortcut_command(["extra"])
            with self.assertRaisesRegex(main.DownloadError, "only once"):
                main.download_media_link_command(["current", "--yes", "--yes"])
            with self.assertRaisesRegex(main.DownloadJobError, "No media"):
                main._current_youtube_media()
            main._download_media_link.assert_not_called()

    def test_artwork_viewer_rechecks_current_key_before_opening_host_file(self):
        projection = SimpleNamespace(media_id=self.song.stable_id, cache_key="cover", state=main.ArtworkState.LOADING)
        main.ARTWORK.projection.return_value = projection
        main.ARTWORK.wait_for_idle.return_value = projection
        main.ARTWORK.current_image.return_value = SimpleNamespace(cache_key="replacement", path=self.root / "image")
        with patch.object(main, "open_path") as open_image:
            main.vas.controller.snapshot.side_effect = [self.snapshot, replace(self.snapshot, media=None)]
            with self.assertRaisesRegex(ValueError, "changed"):
                main._show_current_artwork(fetch=False, desktop=False)
            main.vas.controller.snapshot.side_effect = None
            with self.assertRaisesRegex(ValueError, "changed"):
                main._show_current_artwork(fetch=False, desktop=False)
            open_image.assert_not_called()
