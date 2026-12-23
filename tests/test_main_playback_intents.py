"""Selection, profile and playback invariants across native and desktop commands."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, call, patch

import main
from mariana.models import IdentityStatus, MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.navigation import NavigationEntry, NavigationScope
from mariana.preferences import PreferenceEntry, PreferenceState


class PlaybackIntents(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.song = MediaRef(MediaSource.LOCAL, str(self.root / "moon.wav"), title="Moon", duration=80)
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.song)
        self.enterContext(patch.multiple(
            main, visible=True, vas=Mock(), CLI_VIDEO=Mock(is_open=False), VIDEO=Mock(), IPrint=Mock(), tbl=Mock(),
            PREFERENCES=Mock(), LIBRARY=Mock(completed_scan_id=None), QUEUE=Mock(), DESKTOP_CONTROL=Mock(enabled=False),
            _preference_media=Mock(side_effect=lambda media: media), _is_media_blocked=Mock(return_value=False),
            _library_media=Mock(return_value=self.song), _sound_files=[self.song.original_uri],
            _media_listing_fields=Mock(return_value=("", "WAV")), _active_media_marker=Mock(return_value=""),
            _emit_queue_desktop_state=Mock(), DATABASE=Mock(), IDENTITY=Mock(),
        ))
        main.vas.controller.snapshot.return_value = self.snapshot

    def test_local_picture_checks_generation_and_closes_only_the_window_it_opened(self):
        generation = object()
        controller = main.vas.controller
        with patch.multiple(main, _PRESENTATION_OBSERVER_GENERATION=generation, _cli_video_allowed=Mock(return_value=True)):
            main._open_default_local_picture(controller, self.song, object())
            main.DESKTOP_CONTROL.enabled = True
            main._open_default_local_picture(controller, self.song, generation)
            main.CLI_VIDEO.open.assert_not_called()
            main.DESKTOP_CONTROL.enabled = False
            main._open_default_local_picture(controller, self.song, generation)
            main.VIDEO.request.assert_called_once_with("auto", expected_media=self.song)
            for is_open in (False, True):
                main.CLI_VIDEO.is_open = is_open
                controller.snapshot.side_effect = [self.snapshot, replace(self.snapshot, media=None)]
                main._open_default_local_picture(controller, self.song, generation)
            main.CLI_VIDEO.close.assert_called_once_with()
            main.VIDEO.request.assert_called_once()

    def test_home_cards_bind_local_choices_without_publishing_paths(self):
        song = self.song
        entry = SimpleNamespace(stable_id=song.stable_id, source=MediaSource.LOCAL, label="Moon")
        main.PREFERENCES.list.return_value = [entry]
        main.PREFERENCES.list_rated.return_value = [entry]
        main.PREFERENCES.media.return_value = None
        main.LIBRARY.info.return_value = {"state": "missing"}
        main.LIBRARY.media_refs.return_value = [song]
        main.QUEUE.items.return_value = []
        main.QUEUE.playlists.list.return_value = []
        with patch.object(main, "_indexed_local_playback_media", side_effect=lambda media: media):
            self.assertIsNone(main._home_saved_media(entry))
            main.LIBRARY.info.return_value = {"state": "available", "canonical_path": song.original_uri}
            home = main._homepage_local_content()
            self.assertNotIn(song.original_uri, str(home))
            self.assertEqual([row["kind"] for row in home["items"]], ["current", "favorite"])
            card = home["items"][1]["card_id"]
            for identifier in (card, "local-summary:favorites"):
                self.assertEqual(main._home_local_target(identifier), (identifier, identifier))
                bound, = main._catalogue_choices(identifier, lambda: False)
                self.assertEqual(bound.stable_id, song.stable_id)
                self.assertTrue(bound.resolver_data["_bound_home_recording"])
            self.assertFalse(song.resolver_data)
            self.assertIsNone(main._home_local_target("invalid"))
            self.assertEqual(main._catalogue_choices(card, lambda: True), [])
            main.PREFERENCES.media.return_value = song
            self.assertIs(main._home_saved_media(entry), song)
            main.PREFERENCES.list.return_value = []
            self.assertIsNone(main._home_local_target(card))

    def test_catalogue_station_resolves_provider_only_without_a_direct_endpoint(self):
        station = SimpleNamespace(native=True, kind="station", endpoint="", station_id="fm", title="Radio",
                                  publisher="Studio", id="station")
        with patch.object(main, "ENTERTAINMENT_ENTRIES", {"station": station}), patch.object(main, "RADIO") as radio:
            radio.endpoints.return_value = ["https://example.test/fm"]
            live, = main._catalogue_choices("station", lambda: False)
            self.assertTrue(live.capabilities.live)
            self.assertEqual(live.resolver_data["catalogue_id"], "station")
            station.endpoint = "https://example.test/direct"
            direct, = main._catalogue_choices("station", lambda: False)
            self.assertEqual(direct.original_uri, station.endpoint)
            radio.get.assert_called_once_with("fm")

    def test_rated_filter_applies_limit_after_inclusive_range_and_preserves_original_index(self):
        entry = PreferenceEntry(self.song.stable_id, PreferenceState.NEUTRAL, "Moon", self.song.original_uri,
                                0, MediaSource.LOCAL, "available", 4)
        main.PREFERENCES.media.return_value = None
        main.PREFERENCES.list_rated.return_value = [
            replace(entry, rating=3), entry, replace(entry, rating=5), replace(entry, rating=4),
        ]
        with patch.object(main, "_favorite_marker", return_value=""):
            for args in (["--stars", "6"], ["--stars", "5-3"], ["--stars", "2", "--stars", "3"]):
                with self.assertRaisesRegex(ValueError, "stars|rating"):
                    main.list_preferences(PreferenceState.FAVORITE, args, rated=True)
            result = main.list_preferences(PreferenceState.FAVORITE, ["2", "--stars", "4-5"], rated=True)
            self.assertEqual([item.rating for item in result], [4, 5])
            main.PREFERENCES.list_rated.assert_called_once_with(None)
            rows = main.tbl.call_args.args[0]
            self.assertEqual([row[0] for row in rows], [2, 3])
            self.assertEqual(rows[0][5], "Library #1")
            self.assertNotIn(self.song.original_uri, str(rows))

    def test_rating_checks_target_before_writing(self):
        with patch.object(main, "_favorite_status_projection") as projection:
            for args in (["show", "0"], ["bad", "3"], ["4", "5", "6"]):
                with self.assertRaisesRegex(ValueError, "Usage"):
                    main.rating_command(args)
            with self.assertRaisesRegex(ValueError, "rated-index"):
                main.rating_command(["-1"], play=True)
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            for args in ([], ["current", "2"]):
                with self.assertRaisesRegex(ValueError, "No current"):
                    main.rating_command(args)
            main.vas.controller.snapshot.return_value = self.snapshot
            projection.return_value = SimpleNamespace(available=False, unavailable_reason="not indexed")
            with self.assertRaisesRegex(ValueError, "not indexed"):
                main.rating_command(["current", "4"])
            main.PREFERENCES.set_rating.assert_not_called()
            projection.return_value = SimpleNamespace(available=True, toggle_enabled=True)
            self.assertEqual(main.rating_command(["current", "clear"]), 0)
            main.PREFERENCES.set_rating.assert_called_once_with(self.song, 0)

    def test_spoken_items_reuse_the_same_queue_occurrence_and_resume_paused_audio(self):
        entry = SimpleNamespace(media=self.song, queue_id=4)
        main.QUEUE.items.side_effect = [[], [entry], [entry], [entry], [entry]]
        main.QUEUE.add.return_value = entry
        main.QUEUE.jump.return_value = entry
        with patch.multiple(main, RECOMMENDER=Mock(), _play_queue_item=Mock(), _set_current_media_state=Mock()):
            main._use_spoken_item(self.song, False)
            main.QUEUE.jump.assert_not_called()
            main._use_spoken_item(self.song, True)
            main._play_queue_item.assert_not_called()
            main.vas.controller.snapshot.return_value = replace(self.snapshot, state=PlaybackState.PAUSED)
            main._use_spoken_item(self.song, True)
            main.vas.controller.resume.assert_called_once_with(origin="cli")
            main._set_current_media_state.assert_called_once_with(self.song)
            main.vas.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
            main._use_spoken_item(self.song, True)
            main._play_queue_item.assert_called_once_with(entry)
            main.QUEUE.add.assert_called_once_with(self.song)
            main.RECOMMENDER.record_event.assert_called_once()
            self.assertEqual(main._emit_queue_desktop_state.call_count, 4)

    def test_tag_results_recheck_missing_changed_and_online_items(self):
        entry = NavigationEntry(self.song, self.song.stable_id, 1, "Moon", NavigationScope.RESULTS)
        with patch.multiple(main, TagCommandService=Mock(), TagStore=Mock(), _LAST_TAG_CONTEXT=None,
                            _library_song_index=Mock(return_value=1), _play_navigation_entry=Mock(),
                            _remember_navigation_context=Mock(), _preference_markers=Mock(return_value=("", ""))):
            service = main.TagCommandService.return_value
            result = SimpleNamespace(message="ok", operation="find", entries=(), tags=(), groups=(), media_tags=())
            service.execute.return_value = result
            main.tag_command(["find", "none"])
            result.entries = (entry,)
            main.tag_command(["find", "night"])
            service.resolve_result.return_value = replace(entry, media=None)
            with self.assertRaisesRegex(main.TagError, "unavailable"):
                main.tag_command(["play", "1"])
            service.resolve_result.return_value = entry
            main._library_media.return_value = replace(self.song, stable_id="other")
            with self.assertRaisesRegex(main.TagError, "identity changed"):
                main.tag_command(["play", "1"])
            online = MediaRef(MediaSource.URL, "https://example.test/stream")
            resolved = replace(entry, media=online, stable_id=online.stable_id)
            service.resolve_result.return_value = resolved
            main.tag_command(["play", "1"])
            main._play_navigation_entry.assert_called_once_with(resolved)
            tag = SimpleNamespace(name="Night", description="Calm")
            result.operation = "list"
            result.groups = [tag]
            result.tags = [tag]
            main.tag_command(["list"])
            self.assertEqual(main.tbl.call_args.kwargs["headers"], ("Group", "Description"))
            result.groups = []
            result.media_tags = [SimpleNamespace(tag=tag, assignment_source="manual")]
            main.tag_command(["show", "1"])
            self.assertEqual(main.tbl.call_args.args[0], [("Night", "manual", "Calm")])

    def test_failed_stream_url_and_identifier_keys_require_native_host(self):
        main.vas.controller.last_failed_stream_url.return_value = "https://example.test/stream"
        with patch.object(main, "getpass") as secret:
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.media_command(["stream-url", "extra"])
            main.media_command(["stream-url"])
            main.vas.controller.last_failed_stream_url.assert_not_called()
            main.media_command(["stream-url"], native_terminal=True)
            main.IPrint.assert_called_with("https://example.test/stream", visible=True)
            main.media_command(["identify", "key", "extra"], native_terminal=True)
            main.media_command(["identify", "key"])
            secret.assert_not_called()
            secret.side_effect = ["", "space here", "test_value"]
            main.media_command(["identify", "key"], native_terminal=True)
            with self.assertRaisesRegex(ValueError, "Invalid"):
                main.media_command(["identify", "key"], native_terminal=True)
            main.media_command(["identify", "key"], native_terminal=True)
            self.assertEqual(main.IDENTITY.acoustid.api_key, "test_value")
            self.assertNotIn("test_value", str(main.IPrint.call_args_list))

    def test_video_cache_reports_stats_and_album_lookup_uses_snapshot(self):
        with patch.object(main, "lookup_album", return_value="Night") as album:
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.media_command(["video-cache"])
            main.VIDEO.cache_status.return_value = {
                "cached_bytes": 1, "limit_bytes": 20, "downloaded_bytes": 3, "prefetched_bytes": 4, "reused_bytes": 0,
            }
            self.assertEqual(main.media_command(["video-cache", "clear"])["cached_bytes"], 1)
            main.VIDEO.cache_status.assert_called_once_with(clear=True)
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.media_command(["album", "3"])
            self.assertEqual(main.media_command(["album", "current"]), "Night")
            album.assert_called_once_with(main.DATABASE, self.song)

    def test_acoustid_candidate_lookup_skips_tool_when_fingerprint_is_saved(self):
        with patch.multiple(main, _media_info=Mock(return_value=(self.song, {})), _prepare_fingerprint_tool=Mock()):
            identify = ["identify", "--candidates"]
            main.IDENTITY.acoustid.api_key = None
            with self.assertRaisesRegex(ValueError, "key"):
                main.media_command(identify)
            main.IDENTITY.acoustid.api_key = "example"
            main._prepare_fingerprint_tool.return_value = False
            self.assertIsNone(main.media_command(identify))
            main._prepare_fingerprint_tool.return_value = True
            main.IDENTITY.calculate_fingerprint.return_value = (80, "generated")
            main.IDENTITY.acoustid.lookup_candidates.return_value = [{"id": "a", "score": 0.95}]
            self.assertEqual(main.media_command(identify)[0][0], "0.950")
            main.IDENTITY.acoustid.lookup_candidates.assert_called_with(80, "generated")
            main._media_info.return_value = self.song, {"fingerprint": "saved"}
            main.media_command(identify)
            main.IDENTITY.acoustid.lookup_candidates.assert_called_with(80, "saved")
            main.IDENTITY.calculate_fingerprint.assert_called_once_with(self.song, pcm=None)
            identity = main.IDENTITY.identify_fingerprint.return_value
            identity.to_dict.return_value = {"status": "ambiguous"}
            identity.status = IdentityStatus.AMBIGUOUS
            main.media_command(["identify"])
            self.assertIn("--candidates", main.IPrint.call_args.args[0])

    def test_focus_monitor_is_singleton_and_only_publishes_new_countdowns(self):
        with patch.multiple(main, _FOCUS_MONITOR_THREAD=None, _FOCUS_MONITOR_LOCK=Lock(), threading=Mock(),
                            FOCUS_MODE=Mock(), time=Mock()):
            focus = main.FOCUS_MODE
            focus.state.active = True
            focus.state.unlock_stage = "pending"
            focus.poll_unlock.side_effect = [main.FocusModeError("offline"), False, False, True]
            countdown = {"unlock_stage": "countdown", "countdown_seconds": 2}
            focus.status.side_effect = [countdown, countdown, {"unlock_stage": None}]
            thread = main._start_focus_unlock_monitor()
            self.assertIs(main._start_focus_unlock_monitor(), thread)
            thread.start.assert_called_once_with()
            worker = main.threading.Thread.call_args.kwargs["target"]
            worker()
            self.assertEqual(main.time.sleep.call_args_list, [call(2), call(0.5), call(0.5)])
            self.assertEqual(main.DESKTOP_CONTROL.emit.call_count, 2)
            main.DESKTOP_CONTROL.emit.assert_called_with("desktop-notice", {"message": "Focus mode OFF"})
            focus.poll_unlock.side_effect = main.FocusModeError("stale")
            focus.state.unlock_stage = None
            worker()
            focus.state.active = False
            worker()
            self.assertEqual(main.DESKTOP_CONTROL.emit.call_count, 2)

    def test_waveform_requires_active_control_and_acknowledgement(self):
        with patch.object(main, "_playback_status_projection") as projection:
            with self.assertRaisesRegex(ValueError, "Usage"):
                main.waveform_command(["extra"])
            with self.assertRaisesRegex(ValueError, "requires"):
                main.waveform_command([])
            main.DESKTOP_CONTROL.enabled = True
            projection.return_value = SimpleNamespace(media_id="item", seekable=True, live=False, finite=True,
                                                      duration_seconds=90)
            main.DESKTOP_CONTROL.emit.return_value = False
            with self.assertRaisesRegex(ValueError, "unavailable"):
                main.waveform_command([])
            main.DESKTOP_CONTROL.emit.assert_called_once_with("desktop-open", {"panel": "waveform", "media_id": "item"})

    def test_tui_history_advances_by_returned_rows_and_hides_nonplayable_commands(self):
        with patch.object(main, "_listening_page") as page:
            row = {"title": "Moon", "key": "a", "detail": "Artist", "playable": True}
            page.side_effect = [
                {"rows": [row, {**row, "playable": False}], "more": True}, {"rows": [], "more": False},
            ]
            self.assertEqual(list(main._tui_history_rows("archive")), [
                ("Moon", "Artist", "history play a", "a"), ("Moon", "Artist", "", "a"),
            ])
            self.assertEqual(page.call_args_list, [call("archive", 0), call("archive", 2)])

    def test_closing_stale_cli_video_does_not_disable_a_new_window(self):
        main.CLI_VIDEO.is_open = True
        main._cli_picture_closed()
        main.CLI_VIDEO.is_open = False
        main.DESKTOP_CONTROL.enabled = True
        main._cli_picture_closed()
        main.VIDEO.request.assert_not_called()
        main.DESKTOP_CONTROL.enabled = False
        main._cli_picture_closed()
        main.VIDEO.request.assert_called_once_with("audio")

    def test_region_targets_resolve_missing_durations_and_moved_library_media(self):
        for args in ([], ["show"]):
            with self.assertRaisesRegex(main.PlayRegionError, "Usage"):
                main.region_command(args)
        with self.assertRaisesRegex(main.PlayRegionError, "Usage"):
            main.regions_command(["extra"])
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
        for value in ("current", "-1"):
            with self.assertRaises(main.PlayRegionError):
                main._region_target(value)
        self.song.duration = None
        main.LIBRARY.info.return_value = {"metadata": {"duration": "90.5"}}
        media, seconds, number = main._region_target("1")
        self.assertEqual((media.duration, seconds, number), (90.5, 90.5, 1))
        with patch.object(main, "PLAY_REGIONS") as regions:
            regions.list.return_value = [SimpleNamespace(stable_id=key, active=False) for key in ("a", "b", "c")]
            main.PREFERENCES.media.side_effect = [self.song, None, None]
            main.LIBRARY.info.side_effect = [{"metadata": {}}, None]
            self.assertEqual([row[1] for row in main.regions_command([])], ["Moon", "Local media", "Saved media"])

    def test_preview_limits_scopes_and_random_selection_respects_blocks(self):
        main.DATABASE.fetchall.return_value = []
        entries = [{"position": 2, "media": self.song, "stable_id": self.song.stable_id, "label": "Moon", "search": "Moon"}]
        main._find_preview_rows.cache_clear()
        self.addCleanup(main._find_preview_rows.cache_clear)
        with patch.multiple(main, _scoped_search_entries=Mock(return_value=entries),
                            _find_library_matches=Mock(return_value=[(1, "Moon")]), FOCUS_MODE=Mock(),
                            _remember_navigation_context=Mock(), _preference_markers=Mock(return_value=("", "")),
                            _play_favorite_selection=Mock(), _favorite_selection=Mock(return_value=(self.song, None))):
            main.FOCUS_MODE.allows_command.return_value = False
            self.assertEqual(main._preview_find(["find", "moon"]), ())
            main.FOCUS_MODE.allows_command.return_value = True
            self.assertEqual(main._preview_find(["find", "moon"]), ("#1 Moon",))
            self.assertEqual(main._preview_find(["find", "moon", "--fuzzy", "--in", "queue"]), ("#2 Moon",))
            self.assertEqual(main._find_library_matches.call_args.args[0].limit, 3)
            self.assertEqual(main._search_scope_description(main.parse_search(["find", "moon"])), "library")
            main.advanced_search_command(["/find", "moon", "--in", "favs"])
            main._play_favorite_selection.assert_called_once_with(2, self.song, None)
            main._is_media_blocked.return_value = True
            for tokens in (["/find", "moon"], ["/find", "moon", "--in", "queue"]):
                with self.assertRaisesRegex(ValueError, "No playable"):
                    main.advanced_search_command(tokens)
            with self.assertRaisesRegex(ValueError, "result 3"):
                main.advanced_search_command([".find3", "moon"])

    def test_destructive_selection_revalidates_library_index_and_rejects_ambiguous_flags(self):
        with patch.multiple(main, MEDIA_REMOVAL=Mock(), _confirm_action=Mock(return_value=False)):
            main.MEDIA_REMOVAL.resolve.return_value = SimpleNamespace(display_index=2)
            for args in (["--yes"], ["0"], ["1"]):
                with self.assertRaises(main.MediaRemovalError):
                    main.recycle_library_media(args)
            for args in (["short", "--what"], ["short", "1", "--dry-run", "--yes"]):
                with self.assertRaises(ValueError):
                    main.rename_command(args)
            main._confirm_action.assert_not_called()
            main.MEDIA_REMOVAL.remove.assert_not_called()
            main.LIBRARY.bind_rename.assert_not_called()
        with self.assertRaisesRegex(ValueError, "filter"):
            main._list_filter(["--filter"])

    def test_home_queue_drops_private_selection_marker_and_keeps_provider_metadata(self):
        self.song.resolver_data = {"_bound_home_recording": True, "label": "ordinary"}
        with patch.object(main, "_discovery_unavailable", return_value=None):
            main._apply_selected_media(self.song, "queue", origin="cli")
        self.assertEqual(main.QUEUE.add.call_args.args[0].resolver_data, {"label": "ordinary"})
        self.assertTrue(self.song.resolver_data["_bound_home_recording"])

    def test_saved_favorite_without_online_identity_is_readable_but_cannot_be_readded(self):
        online = MediaRef(MediaSource.URL, "https://example.test/audio")
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=online)
        main.PREFERENCES.get.return_value = PreferenceState.FAVORITE
        self.assertEqual(main.preference_command([], PreferenceState.FAVORITE), PreferenceState.FAVORITE)
        with self.assertRaisesRegex(ValueError, "durable"):
            main.preference_command(["+"], PreferenceState.FAVORITE)
        main.PREFERENCES.list.return_value = [online]
        main.PREFERENCES.media.return_value = None
        with self.assertRaisesRegex(ValueError, "unavailable"):
            main._favorite_selection(1)
        self.assertFalse(main._discovery_unavailable(replace(online, resolver_data={"_bound_home_recording": True})))
        main._preference_media.side_effect = None
        main._preference_media.return_value = None
        self.assertFalse(main._favorite_status_projection(online).available)
        main.PREFERENCES.set.assert_not_called()

    def test_transfer_requires_indexed_local_identity_and_duplicate_hints_omit_paths(self):
        self.song.provenance = "library"
        main.PREFERENCES.rating.return_value = 0
        main.PREFERENCES.get.return_value = PreferenceState.FAVORITE
        main.PREFERENCES.is_blocked.return_value = False
        with patch.object(main, "find_duplicate_favorites", return_value=[(2, "Alternate", "Local")]):
            media, reason = main._bind_transfer_favourite(self.song)
            self.assertEqual((media, reason), (self.song, None))
            main.preference_command(["+"], PreferenceState.FAVORITE)
            self.assertIn("also favorited as #2", str(main.IPrint.call_args_list))
        self.song.title = None
        self.song.resolver_data["library_display_title"] = "Untitled mix"
        with patch.object(main, "_remove_blocked_dj_source") as remove:
            self.assertTrue(main.block_command(["current"]))
            remove.assert_called_once_with(self.song)
            self.assertIn("Untitled mix", main.IPrint.call_args.args[0])
        self.assertNotIn(self.song.original_uri, str(main.IPrint.call_args_list))

    def test_library_match_is_rechecked_after_file_removal_and_concurrent_hint(self):
        online = MediaRef(MediaSource.URL, "https://example.test/audio", duration=180)
        match = SimpleNamespace(status=main.LocalMatchStatus.MATCHED, library_id=None)
        with patch.object(main, "LOCAL_MATCHER") as matcher:
            matcher.match.return_value = match
            self.assertEqual(main._local_match_in_library_view(online).status, main.LocalMatchStatus.NO_MATCH)
            main.DATABASE.fetchone.assert_not_called()
            match.library_id = "missing"
            main.DATABASE.fetchone.return_value = None
            self.assertEqual(main._local_match_in_library_view(online).status, main.LocalMatchStatus.NO_MATCH)
        published = set()

        def publish_during_lookup(media):
            published.add(media.stable_id)
            return match

        with patch.multiple(main, _LOCAL_COPY_HINTED_MEDIA_IDS=published,
                            _local_match_in_library_view=Mock(side_effect=publish_during_lookup)):
            self.assertIs(main._show_local_copy_hint(online), match)
            main.IPrint.assert_not_called()

    def test_identification_reuses_saved_fingerprint_and_explains_ambiguous_results(self):
        main.LIBRARY.info.return_value = {"fingerprint": "saved"}
        self.assertEqual(main._media_info([]), (self.song, {"fingerprint": "saved"}))
        main.IDENTITY.saved_fingerprint.return_value = None
        with patch.object(main, "_prepare_fingerprint_tool", return_value=False):
            self.assertIsNone(main._media_fingerprint(self.song, {}))
            main.IDENTITY.calculate_fingerprint.assert_not_called()
        result = main.IDENTITY.identify_fingerprint.return_value
        result.to_dict.return_value = {"status": "no_match"}
        result.status = IdentityStatus.NO_MATCH
        main.media_command(["identify"])
        self.assertNotIn("--candidates", str(main.IPrint.call_args_list))
        with self.assertRaises(ValueError):
            main.media_command(["advisory", "set", "partial"])

    def test_adhoc_identification_only_publishes_final_result(self):
        status = SimpleNamespace(phase="pending", captured_seconds=2, target_seconds=5,
                                 captured_start_seconds=None, captured_end_seconds=None, reason=None, result=Mock())
        status.result.to_dict.return_value = {"title": "Moon", "artist": None}
        main._adhoc_identification_update(status)
        main.IPrint.assert_not_called()
        status.phase = main.CapturePhase.COMPLETE
        main._adhoc_identification_update(status)
        self.assertEqual(main.tbl.call_args.args[0], [("Title", "Moon")])
