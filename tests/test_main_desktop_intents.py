"""Round-trip desktop requests through the CLI's dispatch and validation boundary."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

import main
from mariana.library import path_key
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.preferences import PreferenceState


class DesktopIntents(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "night song.mp3"
        self.path.write_bytes(b"recording")
        self.song = MediaRef(MediaSource.LOCAL, str(self.path.resolve()), artist="Luna")
        self.target = {"media_id": self.song.stable_id}
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, duration=240, media=self.song, session_id="play-4")
        self.status = Mock(**self.target, finite=True, live=False, duration_seconds=240)
        self.status.to_dict.return_value = self.target
        self.enterContext(patch.multiple(
            main,
            vas=Mock(),
            DATABASE=Mock(),
            DESKTOP_CONTROL=Mock(enabled=True),
            FOCUS_MODE=Mock(recovery_required=False),
            COMMAND_BUSY=Event(),
            _SESSION_REPLAY_ACTIVE=Event(),
            _capture_session_queue=Mock(),
            _is_media_blocked=Mock(return_value=False),
            _ensure_media_playable=Mock(),
            _preference_media=Mock(side_effect=lambda media: media),
            _favorite_status_projection=Mock(return_value=SimpleNamespace(toggle_enabled=True, is_favorite=False)),
            _playback_status_projection=Mock(return_value=self.status),
            project_playback_status=Mock(return_value=self.status),
            PREFERENCES=Mock(),
            PLAYBACK_EVENTS=Mock(),
            STREAM_TIME=Mock(),
            FX=Mock(),
            QUEUE=Mock(),
            RUNTIME_PATHS=Mock(),
            MEDIA_TOOLS={"ffmpeg bin": "ffmpeg"},
            _sound_files=[str(self.path)],
            play_local_default_player=Mock(),
        ))
        main.vas.controller.snapshot.return_value = self.snapshot
        main.PREFERENCES.is_blocked.return_value = False
        main.FOCUS_MODE.allows_command.return_value = True

    def request(self, action, **payload):
        return main._desktop_control_request(action, payload)

    def reject(self, action, reason, **payload):
        result = self.request(action, **payload)
        self.assertFalse(result["ok"], result)
        self.assertIn(reason.casefold(), result["error"].casefold())

    def test_stream_time_rejects_stale_selection_and_limits_exposed_errors(self):
        self.reject("playback.streams", "changed", media_id="old", offset=1)
        main.STREAM_TIME.page.assert_not_called()
        main.STREAM_TIME.page.return_value = ["night"]
        main.PLAYBACK_EVENTS.status.return_value = {"enabled": False}
        self.assertEqual(self.request("playback.streams", **self.target, offset=1),
                         {"ok": True, "streams": ["night"], "capture": False})
        main.STREAM_TIME.page.assert_called_once_with(self.song.stable_id, 1)
        main.STREAM_TIME.page.side_effect = ValueError("sensitive location")
        self.reject("playback.streams", "unavailable", **self.target, offset=-1)

    def test_hotspot_bins_end_before_duration_and_live_has_no_bins(self):
        self.reject("playback.hotspots", "invalid", media_id=None)
        self.reject("playback.hotspots", "changed", media_id="old")
        main.DATABASE.fetchone.return_value = {"starts": 4, "finishes": 1}
        main.PLAYBACK_EVENTS.aggregate.return_value = [{"start_seconds": 238}, {"start_seconds": 240}]
        for live, width, bins in [(False, 2, [{"start_seconds": 238}]), (True, 1, [])]:
            self.status.live = live
            self.assertTrue(self.request("playback.hotspots", **self.target)["ok"])
            event, payload = main.DESKTOP_CONTROL.emit.call_args.args
            self.assertEqual(event, "hotspots")
            self.assertEqual(payload["activity"], {"starts": 4, "finishes": 1})
            self.assertEqual((payload["bin_seconds"], payload["bins"]), (width, bins))
        main.PLAYBACK_EVENTS.aggregate.assert_called_once_with(
            self.song.stable_id, bin_seconds=2, scaling="log1p", flush_pending=False, seeks_only=True,
        )

    def test_pulse_off_survives_session_replay_but_new_controls_do_not(self):
        main._SESSION_REPLAY_ACTIVE.set()
        self.reject("playback.pulse", "session replay", op="on")
        main.FX.pulse_request.assert_not_called()
        main.FX.pulse_request.return_value = {"active": False}
        self.assertEqual(self.request("playback.pulse", op="off")["pulse"], {"active": False})
        main._SESSION_REPLAY_ACTIVE.clear()
        main.FX.pulse_request.side_effect = ValueError
        self.reject("playback.pulse", "invalid", op="bogus")
        main._capture_session_queue.assert_not_called()

    def test_studio_view_scopes_voice_to_occurrence_and_handles_missing_data(self):
        with patch.multiple(main, voice_actions=Mock(), SPEECH=Mock(), studio_view=Mock(VIEWS=("xp",)),
                            youtube_browser_profile=Mock(return_value=None)):
            assistant = main.voice_actions.assistant
            assistant.view.return_value = {"stage": "review"}
            self.assertEqual(self.request("studio.read", kind="voice")["studio"], {"stage": "review"})
            assistant.view.assert_called_once_with(main.SPEECH.take, "play-4", youtube_configured=False)
            main.studio_view.studio_view.return_value = {"xp": 19}
            self.assertEqual(self.request("studio.read", kind="xp")["studio"], {"xp": 19})
            main.studio_view.studio_view.assert_called_once_with("xp", main.FX, main.STREAM_TIME)
            main.studio_view.studio_view.side_effect = OSError
            self.reject("studio.read", "unavailable", kind="xp")
            self.reject("studio.read", "unavailable", kind="voice", extra=1)
            assistant.view.assert_called_once()

    def test_library_search_requires_a_current_key_and_resolves_metadata(self):
        paths = [self.path, self.path.with_name("extra.wav"), self.path.with_name("other.wav"),
                 self.path.with_name("new.wav")]
        main._sound_files[:] = [str(path) for path in paths]
        main.DATABASE.fetchall.return_value = [
            (path_key(paths[0]), self.song.stable_id, '{"title":"Moon","artist":"Luna","album":"Sky"}', "favorite", None),
            (path_key(paths[1]), "two", "[]", "neutral", "two"),
            (path_key(paths[2]), "three", "{", None, None),
        ]
        line = "find song"
        matches = list(enumerate(["song"] * 4, 1))
        main._desktop_ranked_library.cache_clear()
        self.addCleanup(main._desktop_ranked_library.cache_clear)
        with patch.multiple(main, _find_library_matches=Mock(return_value=matches),
                            _library_media=Mock(return_value=self.song)):
            page = self.request("find.page", line=line, offset=0)
            self.assertEqual(page["total"], 4)
            first, second, third, last = page["rows"]
            self.assertEqual((first["title"], first["detail"], first["liked"]), ("Moon", "Luna · Sky", True))
            self.assertTrue(second["blocked"])
            self.assertEqual((third["title"], third["detail"]), ("other", "WAV"))
            self.assertFalse(last["canLike"])
            self.assertEqual(self.request("find.page", line=line, offset=4)["rows"], [])
            action = {"line": line, "intent": "play", "key": first["key"], "number": 1}
            self.assertTrue(self.request("find.action", **action)["ok"])
            main.play_local_default_player.assert_called_once_with(str(self.path.resolve()), _songindex=1, media=self.song)
            self.path.unlink()
            self.reject("find.action", "file is unavailable", **action)
            main._library_media.return_value = MediaRef(MediaSource.LOCAL, str(paths[1]))
            self.reject("find.action", "result changed", **action)
            main.play_local_default_player.assert_called_once()
        with patch.multiple(main, _find_library_matches=None, _sound_files_names_enumerated=[(1, "night song")]):
            hits = main._desktop_ranked_library(main._desktop_find_request(line), "alternate", 0)
            self.assertEqual(hits, ((1, "night song"),))

    def test_queue_search_rechecks_capabilities_and_queue_occurrence(self):
        line = "find moon --in queue"
        entry = {"position": 3, "queue_id": 11, "label": "Moon", "search": "moon", "media": self.song}
        with patch.multiple(main, _scoped_search_entries=Mock(return_value=[entry]), _scoped_search_matches=None,
                            _play_scoped_search_entry=Mock(), _remove_blocked_dj_source=Mock()):
            row, = self.request("find.page", line=line, offset=0)["rows"]
            self.assertEqual((row["number"], row["detail"], row["canLike"]), (3, "Luna", True))
            args = {"line": line, "key": row["key"], "number": 3}
            main.COMMAND_BUSY.set()
            self.reject("find.action", "busy", intent="play", **args)
            main.COMMAND_BUSY.clear()
            self.reject("find.action", "unavailable", intent="delete", **args)
            for intent in ("play", "like", "unlike", "block", "unblock"):
                self.assertTrue(self.request("find.action", intent=intent, **args)["ok"])
            main._play_scoped_search_entry.assert_called_once_with(entry, main._desktop_find_request(line))
            self.assertEqual(main.PREFERENCES.set.call_args_list,
                             [call(self.song, PreferenceState.FAVORITE), call(self.song, PreferenceState.NEUTRAL)])
            self.assertEqual(main.PREFERENCES.set_blocked.call_args_list, [call(self.song, True), call(self.song, False)])
            main._remove_blocked_dj_source.assert_called_once_with(self.song)
            main._favorite_status_projection.return_value.toggle_enabled = False
            self.reject("find.action", "cannot be liked", intent="like", **args)
            entry["queue_id"] += 1
            self.reject("find.action", "result changed", intent="play", **args)
            main._play_scoped_search_entry.assert_called_once()

    def test_find_validates_commands_and_page_boundaries_before_reading_data(self):
        self.reject("find.page", "invalid search", line="find moon\nplay 2", offset=0)
        self.reject("find.page", "unavailable", line="play 1", offset=0)
        for offset in (True, -1, 2**31):
            self.reject("find.page", "invalid result page", line="find moon", offset=offset)
        main.DATABASE.fetchall.assert_not_called()

    def test_desktop_library_selection_round_trip(self):
        with patch.multiple(main, _local_library_rows=Mock(return_value=[("Night", "Luna", "", str(self.path))]),
                            _emit_queue_desktop_state=Mock()):
            main.FOCUS_MODE.allows_command.return_value = False
            self.reject("library.page", "focus", query="night", offset=0)
            main.FOCUS_MODE.allows_command.return_value = True
            row, = self.request("library.page", query="night", offset=0)["library"]["rows"]
            args = {"key": row["key"], "number": row["number"]}
            self.reject("library.select", "choose", intent="play", number=True, key=row["key"])
            self.reject("library.select", "changed", intent="play", number=1, key="0" * 64)
            main.COMMAND_BUSY.set()
            self.reject("library.select", "unavailable", intent="play", **args)
            main.COMMAND_BUSY.clear()
            self.assertTrue(self.request("library.select", intent="play", **args)["ok"])
            self.assertTrue(self.request("library.select", intent="queue", **args)["ok"])
            queued = main.QUEUE.add.call_args.args[0]
            self.assertEqual(queued.stable_id, self.song.stable_id)
            main.play_local_default_player.assert_called_once_with(str(self.path), _songindex=1, media=queued)
            main._emit_queue_desktop_state.assert_called_once_with()
            self.path.unlink()
            self.reject("library.select", "no longer available", intent="queue", **args)
            main.QUEUE.add.assert_called_once()

    def test_history_respects_busy_state(self):
        with patch.multiple(main, _listening_page=Mock(return_value={"rows": ["Moon"]}), _play_history=Mock()):
            self.assertEqual(self.request("history.page", mode="recent", offset=0)["rows"], ["Moon"])
            main._listening_page.assert_called_once_with("recent", 0)
            main.COMMAND_BUSY.set()
            self.reject("history.play", "busy", key="a")
            main.COMMAND_BUSY.clear()
            self.assertTrue(self.request("history.play", key="a")["ok"])
            main._play_history.assert_called_once_with("a", "desktop")

    def test_accounts_require_independent_permissions_and_valid_registration(self):
        hub = Mock()
        hub.return_value.run.return_value = {"services": ["spotify"]}
        with (
            patch("mariana.connections.hub", hub),
            patch("mariana.connections.command", return_value="started") as command,
            patch("mariana.account_services.enabled", return_value=True) as enabled,
            patch("mariana.connector_registration.save") as save,
            patch.object(main, "_profile_result", return_value="Alice"),
        ):
            with self.assertRaisesRegex(ValueError, "Invalid account"):
                self.request("accounts.action", args=[2])
            main.FOCUS_MODE.allows_command.return_value = False
            with self.assertRaisesRegex(ValueError, "Account management"):
                self.request("accounts.action", args=["list"])
            main.FOCUS_MODE.allows_command.side_effect = lambda args: args[0] == "accounts"
            with self.assertRaisesRegex(ValueError, "Profile management"):
                self.request("accounts.action", args=["profile"])
            main.FOCUS_MODE.allows_command.side_effect = None
            main.FOCUS_MODE.allows_command.return_value = True
            self.assertEqual(self.request("accounts.action", args=["profile", "current"])["message"], "Alice")
            self.assertEqual(self.request("accounts.action", args=["list"])["services"], ["spotify"])
            configure = ["configure", "spotify"]
            valid = [*configure, "example_client_id"]
            self.assertIn("Client ID", self.request("accounts.action", args=configure)["message"])
            self.assertIn("already", self.request("accounts.action", args=valid)["message"])
            enabled.return_value = False
            main.FOCUS_MODE.allows_command.side_effect = lambda args: "connect" not in args
            self.assertIn("restricted", self.request("accounts.action", args=valid)["message"])
            save.assert_not_called()
            main.FOCUS_MODE.allows_command.side_effect = None
            self.assertEqual(self.request("accounts.action", args=valid)["message"], "started")
            save.assert_called_once_with("spotify", valid[-1])
            command.assert_called_once_with(["connect", "spotify"], main.DATABASE)

    def test_lyrics_validation_preserves_choice_ticket_and_extras(self):
        with patch.object(main, "TIMED_LYRICS") as lyrics:
            self.reject("lyrics.hide", "invalid", extra=True)
            lyrics.update_playback.assert_not_called()
            self.assertTrue(self.request("lyrics.hide")["ok"])
            main.DESKTOP_CONTROL.emit.assert_called_once_with("lyrics", lyrics.hide.return_value)
            self.reject("lyrics.pick", "changed", media_id="old")
            self.reject("lyrics.pick", "selection", **self.target, choice=True, ticket=1)
            self.reject("lyrics.request", "preference", **self.target, refresh=True, extras=1)
            self.reject("lyrics.request", "refresh", **self.target, refresh=1, extras=False)
            lyrics.request.assert_not_called()
            self.assertTrue(self.request("lyrics.search", **self.target, title="Moon", artist="Luna")["ok"])
            self.assertTrue(self.request("lyrics.pick", **self.target, choice=2, ticket=7)["ok"])
            self.assertTrue(self.request("lyrics.request", **self.target, refresh=True, extras=False)["ok"])
            self.assertEqual(lyrics.request.call_args_list, [
                call(**self.target, query=("Moon", "Luna")),
                call(**self.target, choice=2, ticket=7),
                call(**self.target, refresh=True, extras=False),
            ])
            lyrics.update_playback.assert_called_with(self.snapshot, session_id="play-4")

    def test_lyrics_language_is_tied_to_the_current_ticket(self):
        with patch("mariana.lyric_languages.LANGUAGES") as languages:
            self.reject("lyrics.language", "changed", **self.target, start=False, ticket=True)
            languages.request.return_value = {"ok": True, "target": "hi"}
            result = self.request("lyrics.language", **self.target, start=True, ticket=3, target="hi")
            self.assertEqual(result["target"], "hi")
            languages.request.assert_called_once_with(main.TIMED_LYRICS, main.DATABASE, self.song.stable_id, 3, "hi", True)

    def test_stage_cycles_loop_for_the_requested_recording(self):
        with (
            patch("mariana.player_stage.stage_info", return_value={"ok": True}) as info,
            patch.object(main, "_loop_status", return_value={"mode": "once"}),
            patch.object(main, "loop_command", return_value={"mode": "infinite"}) as switch,
        ):
            self.reject("playback.stage", "playable", intent="loop", media_id="old")
            self.assertTrue(self.request("playback.stage", intent="status", **self.target)["ok"])
            switch.assert_not_called()
            self.assertTrue(self.request("playback.stage", intent="loop", **self.target)["ok"])
            switch.assert_called_once_with(["infinite"], announce=False, expected_id=self.song.stable_id)
            self.assertEqual(info.call_args.args[2:4], ("infinite", "loop"))

    def test_chapter_preference_only_publishes_to_active_desktop(self):
        with patch.object(main, "CHAPTER_LIKES") as likes:
            self.reject("chapter.like", "current chapter", **self.target)
            for enabled in (False, True):
                main.DESKTOP_CONTROL.enabled = enabled
                self.assertTrue(self.request("chapter.like", **self.target, start=120, liked=enabled)["ok"])
                likes.set.assert_called_with(self.status, self.song.stable_id, 120, enabled)
            main.DESKTOP_CONTROL.emit.assert_called_once_with("playback", self.target)

    def test_clip_status_checks_policy_but_keeps_existing_jobs_visible(self):
        with patch.object(main, "CLIPS") as clips:
            main.FOCUS_MODE.allows_command.return_value = False
            self.reject("clip.status", "focus")
            main.FOCUS_MODE.allows_command.return_value = True
            main._is_media_blocked.return_value = True
            self.reject("clip.export", "blocked")
            clips.desktop.return_value = {"ok": True, "status": "complete"}
            self.assertEqual(self.request("clip.job", job_id="known")["status"], "complete")
            clips.desktop.assert_called_once_with(
                "clip.job", {"job_id": "known"}, self.snapshot, main.RUNTIME_PATHS.state.return_value, "ffmpeg",
            )

    def test_karaoke_rechecks_recording_after_loading_the_score(self):
        with patch.multiple(main, KARAOKE=Mock(), _karaoke_stage=Mock(return_value=self.target),
                            _karaoke_vocals=Mock(), read_score=Mock()):
            self.reject("karaoke.stage", "no arguments", **self.target)
            self.assertEqual(self.request("karaoke.stage")["media_id"], self.song.stable_id)
            self.reject("karaoke.import", "invalid", path=True, **self.target)
            self.reject("karaoke.import", "changed", path="score", media_id="old")
            main.FOCUS_MODE.allows_command.return_value = False
            self.reject("karaoke.import", "focus", path="score", **self.target)
            main.read_score.assert_not_called()
            main.FOCUS_MODE.allows_command.return_value = True
            self.assertEqual(self.request("karaoke.vocals", mode="off", **self.target)["mode"], "off")
            main._karaoke_vocals.assert_called_once_with(self.snapshot, "off")
            self.assertTrue(self.request("karaoke.import", path="score", **self.target)["ok"])
            main.read_score.assert_called_once_with(Path("score"))
            main.KARAOKE.install.assert_called_once_with(self.snapshot, main.read_score.return_value)
            main._karaoke_stage.return_value = {"media_id": "next"}
            self.reject("karaoke.import", "changed", path="score", **self.target)

    def test_home_and_discovery_disallow_extra_fields_on_release_selection(self):
        with patch.multiple(main, _home_media=Mock(return_value={"ok": True}), DISCOVERY=Mock()):
            self.assertTrue(self.request("homepage.media", item_id="latest")["ok"])
            main._home_media.assert_called_once_with("latest")
            for operation in ("begin", "cancel"):
                self.reject(f"discovery.{operation}", "unavailable", request_id="a" * 32, unexpected=True)
            self.assertFalse(main.DISCOVERY.mock_calls)

    def test_strudel_editor_rejects_bad_ids_and_busy_previews_before_saving(self):
        with patch.multiple(main, STRUDEL_PROJECTS=Mock(), _emit_strudel_projects=Mock()):
            self.reject("strudel.open", "invalid", extra=1)
            self.assertTrue(self.request("strudel.open")["ok"])
            main._emit_strudel_projects.assert_called_once_with(open_requested=True)
            self.reject("strudel.save", "save request", code="")
            self.reject("strudel.save", "identity", project_id=2, name="x", code="", preview_seconds=2, revision=1)
            self.reject("strudel.delete", "deletion", project_id="x")
            main.COMMAND_BUSY.set()
            self.reject("strudel.preview", "active")
            self.assertFalse(main.STRUDEL_PROJECTS.mock_calls)

    def test_artwork_lookup_strips_resolver_data_and_reuses_provider(self):
        self.song.resolver_data["temporary"] = "private"
        with (
            patch.object(main, "_COVER_LOOKUP", None, create=True),
            patch("mariana.cover_lookup.CoverLookup") as constructor,
            patch.object(main, "ARTWORK") as artwork,
        ):
            self.reject("artwork.download", "changed", media_id="old")
            artwork.download_current.side_effect = [None, "started"]
            self.reject("artwork.download", "loading", **self.target)
            self.assertTrue(self.request("artwork.download", **self.target)["ok"])
            constructor.assert_called_once_with(main.IDENTITY, main.RUNTIME_PATHS.state.return_value)
            lookup, provider = artwork.download_current.call_args.args
            self.assertEqual(lookup.duration, 240)
            self.assertFalse(lookup.resolver_data)
            self.assertTrue(self.song.resolver_data)
            self.assertIs(provider, constructor.return_value)

    def test_download_requires_finite_downloadable_current_media(self):
        with patch.object(main, "DESKTOP_DOWNLOADS") as downloads:
            self.reject("download.status", "invalid", extra=1)
            self.assertTrue(self.request("download.status")["ok"])
            main.DESKTOP_CONTROL.emit.assert_called_once_with("desktop-download", {"jobs": downloads.status.return_value})
            self.reject("download.current", "invalid", **self.target, format="exe")
            self.reject("download.current", "changed", media_id="old", format="mp3")
            self.status.live = True
            self.reject("download.current", "live", **self.target, format="mp3")
            self.status.live = False
            caps = replace(self.song.capabilities, downloadable=False)
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=replace(self.song, capabilities=caps))
            self.reject("download.current", "not downloadable", **self.target, format="mp3")
            downloads.start.assert_not_called()
            main.vas.controller.snapshot.return_value = self.snapshot
            self.assertTrue(self.request("download.current", **self.target, format="mp4")["ok"])
            downloads.start.assert_called_once_with(self.song, "mp4")

    def test_video_filter_rejects_boolean_threshold_and_changed_media(self):
        with patch.object(main, "VIDEO") as video:
            self.reject("video.filter", "invalid", **self.target, preset="mono", threshold=True)
            self.reject("video.filter", "changed", media_id="old", preset="mono")
            self.assertTrue(self.request("video.filter", **self.target, preset="mono", threshold=12)["ok"])
            video.configure_filter.assert_called_once_with("mono", 12, expected_media=self.song)
            main.DESKTOP_CONTROL.emit.assert_called_once_with("video", video.host_status.return_value)

    def test_queue_start_requires_idle_and_loads_first_item(self):
        with patch.object(main, "_play_queue_item") as play:
            self.reject("playback.start-queue", "unavailable", index=2)
            self.reject("playback.start-queue", "changed")
            main.vas.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
            main.QUEUE.items.return_value = []
            self.reject("playback.start-queue", "library")
            main.QUEUE.items.return_value = [SimpleNamespace(media=self.song)]
            self.assertTrue(self.request("playback.start-queue")["ok"])
            main._ensure_media_playable.assert_called_once_with(self.song)
            main.QUEUE.jump.assert_called_once_with(0)
            play.assert_called_once_with(main.QUEUE.jump.return_value)

    def test_replay_uses_expected_id_and_never_reports_failed_state_changes_as_success(self):
        with patch.multiple(main, restart_command=Mock(), playpausetoggle=Mock()):
            self.reject("playback.replay", "unavailable")
            self.reject("playback.seek", "unavailable")
            self.reject("playback.crossfade", "invalid", value=1)
            main.FOCUS_MODE.allows_command.return_value = False
            self.reject("playback.replay", "restricted", **self.target)
            main.FOCUS_MODE.allows_command.return_value = True
            self.reject("playback.pause", "could not pause", **self.target, origin="web")
            main.vas.controller.snapshot.return_value = replace(self.snapshot, state=PlaybackState.PAUSED)
            self.reject("playback.play", "could not resume", **self.target, origin="web")
            self.assertEqual(main.playpausetoggle.call_args_list, [call(softtoggle=False, action_origin="web")] * 2)
            main.DESKTOP_CONTROL.emit.assert_not_called()
            self.assertTrue(self.request("playback.replay", **self.target)["ok"])
            main.restart_command.assert_called_once_with([], start_playing=True, expected_media_id=self.song.stable_id)

    def test_ineligible_rating_never_mutates_preferences(self):
        self.reject("favorite.toggle", "unavailable")
        self.reject("favorite.toggle", "invalid", **self.target, rating=5)
        favorite = main._favorite_status_projection.return_value
        favorite.toggle_enabled = False
        favorite.unavailable_reason = "Missing tags"
        self.reject("rating.set", "missing tags", **self.target, rating=4)
        favorite.toggle_enabled = True
        main._preference_media.side_effect = None
        main._preference_media.return_value = None
        self.reject("rating.set", "unavailable", **self.target, rating=4)
        self.assertFalse(main.PREFERENCES.mock_calls)
