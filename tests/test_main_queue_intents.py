"""Queue completion, library navigation and playback telemetry at the CLI boundary."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import main
from mariana.librivox import LibrivoxBook, LibrivoxCatalog, LibrivoxError, LibrivoxSection
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState


class QueueIntents(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.song = MediaRef(MediaSource.LOCAL, str(self.root / "song.wav"), title="Moon")
        self.item = SimpleNamespace(media=self.song, queue_id=7, priority=0)
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.song)
        self.enterContext(patch.multiple(
            main, visible=True, vas=Mock(), FOCUS_MODE=Mock(), SETTINGS={}, IPrint=Mock(), tbl=Mock(),
            DESKTOP_CONTROL=Mock(enabled=True), _SESSION_REPLAY_ACTIVE=Event(), SESSIONS=Mock(), STATION=Mock(),
            RECOMMENDER=Mock(), QUEUE=Mock(), ONLINE_PREFETCH=Mock(), LIBRARY=Mock(completed_scan_id=None), LIBRIVOX=Mock(),
            _LOOP_OVERRIDE={"mode": "off", "media_id": None, "title": None}, _autofill_preview=None,
            _is_media_blocked=Mock(return_value=False), _play_queue_item=Mock(), AUTOPLAY_ENABLED=True,
            _set_current_media_state=Mock(), _record_queue_history=Mock(), _record_successful_start=Mock(),
            playback_diagnostics=Mock(), _SESSION_MEDIA={}, _SESSION_ACTIVE_ID=None, _SESSION_MEDIA_LOCK=Lock(),
        ))
        main.vas.controller.snapshot.return_value = self.snapshot
        main.vas.controller.crossfade_seconds = 3
        main.QUEUE.current.return_value = self.item
        main.QUEUE.state.return_value = {"current_id": 7, "autofill": True}
        main.QUEUE.items.return_value = [self.item]
        main.FOCUS_MODE.state.active = False
        main.SESSIONS.status.return_value = {"state": "idle"}
        main.STATION.session.return_value = None

    def test_start_event_updates_listening_timer_even_if_capture_fails(self):
        with patch.multiple(main, PLAYBACK_EVENTS=Mock(), STREAM_TIME=Mock()):
            main.PLAYBACK_EVENTS.capture.side_effect = RuntimeError("disabled")
            event = {"action": "play", "play_kind": "start", "stable_id": self.song.stable_id, "session_id": "take1"}
            self.assertTrue(main._capture_committed_playback_event(**event))
            main.SESSIONS.capture_playback_event.assert_called_once_with(**event)
            main._capture_committed_playback_event(**{**event, "play_kind": "resume"})
            main.STREAM_TIME.submit.assert_called_once_with(self.song.stable_id, "take1", 0)

    def test_session_media_retains_recent_immutable_snapshot_and_rejects_custom_regions(self):
        main._SESSION_MEDIA.update({str(i): self.song for i in range(512)})
        main._remember_session_media(self.song)
        self.assertEqual(len(main._SESSION_MEDIA), 512)
        self.assertNotIn("0", main._SESSION_MEDIA)
        self.song.title = "mutated"
        self.assertEqual(main._SESSION_MEDIA[self.song.stable_id].title, "Moon")
        main.SESSIONS.status.return_value = {"state": "recording"}
        main.QUEUE.export_snapshot.return_value = {"state": {}}
        with patch.multiple(main, PLAY_REGIONS=Mock(), _STEM_SELECTION={"names": []}, _SESSION_LAST_SETTINGS=None):
            main._capture_session_queue()
            main.PLAY_REGIONS.get.assert_called_once_with(self.song)
            main.SESSIONS.mark_unsupported.assert_called_once_with()
            main.SESSIONS.capture_queue_snapshot.assert_not_called()

    def test_autofill_warms_only_unblocked_items_and_reuses_the_prefetched_track(self):
        other = MediaRef(MediaSource.LOCAL, str(self.root / "next.wav"), title="Star")
        item = SimpleNamespace(media=other, queue_id=8)
        main.SETTINGS["playback"] = {"online prefetch": True}
        main.RECOMMENDER.recommend.side_effect = [[], [item]]
        main._is_media_blocked.side_effect = lambda media: media is self.song
        with patch.multiple(main, _lookahead_queue_medias=Mock(return_value=[self.song, other]),
                            _queue_candidate_after=Mock(return_value=None),
                            _indexed_local_playback_media=Mock(return_value=other)):
            main._prefetch_after(self.item)
            main.ONLINE_PREFETCH.warm.assert_called_once_with([other])
            main.vas.controller.prefetch.assert_not_called()
            main._prefetch_after(self.item)
            main.vas.controller.prefetch.assert_called_once_with(other)
            self.assertEqual(main._autofill_preview, (7, other.stable_id))
        main.vas.controller.snapshot.return_value = replace(self.snapshot, state=PlaybackState.CROSSFADING, media=other)
        main.QUEUE.add.return_value = item
        main.QUEUE.items.return_value = [self.item, item]
        with patch.multiple(main, _advance_queue_to_playable=Mock(return_value=None), _prefetch_after=Mock()):
            main._complete_queue_item(self.song)
            main.QUEUE.add.assert_called_once_with(other)
            main.QUEUE.jump.assert_called_once_with(1)
            main._set_current_media_state.assert_called_once_with(other)
            main._prefetch_after.assert_called_once_with(item)
            self.assertEqual(main.RECOMMENDER.recommend.call_count, 2)
            main._play_queue_item.assert_not_called()

    def test_completion_in_focus_does_not_leave_approved_playback(self):
        main.FOCUS_MODE.state.active = True
        with patch.object(main, "_advance_queue_to_playable") as advance:
            main._complete_queue_item(self.song)
        advance.assert_not_called()
        main.RECOMMENDER.retrain_if_due.assert_called_once_with()
        main.RECOMMENDER.recommend.assert_not_called()

    def test_repeat_one_is_owned_by_queue_and_discards_stale_overrides(self):
        with self.assertRaisesRegex(ValueError, "Unknown"):
            main._set_loop_override("forever", self.song)
        with self.assertRaisesRegex(ValueError, "current"):
            main._set_loop_override("once")
        main.QUEUE.state.return_value = {"repeat_mode": "one"}
        self.assertFalse(main._loop_replay_requested(self.song))
        self.assertEqual(main._loop_status()["mode"], "infinite")
        main.ONLINE_PREFETCH.pending_for.return_value = True
        main._replay_completed_media(self.song)
        main.ONLINE_PREFETCH.pending_for.assert_called_once_with(self.song.stable_id)
        main.vas.controller.prefetch.assert_not_called()
        main.QUEUE.state.return_value = {"repeat_mode": "off"}
        main.QUEUE.current.return_value = None
        main._set_loop_override("once", replace(self.song, stable_id="old"))
        self.assertEqual(main._loop_status()["mode"], "off")
        main.ONLINE_PREFETCH.retain.assert_called_with(None)
        with patch.object(main, "_prefetch_after") as warm:
            main._refresh_crossfade_prefetch()
            main._replay_completed_media(self.song)
            warm.assert_not_called()

    def test_nested_playlist_and_queue_project_the_same_title_and_cursor(self):
        group = SimpleNamespace(group_id="g", name="Night", strategy=SimpleNamespace(value="custom"),
                                priority=2, atomic=True, kind="set")
        child = {"type": "item", "item": self.item, "path": "1.1"}
        node = {"type": "group", "path": "1", "group": group, "children": [child]}
        main.QUEUE.tree.return_value = [node]
        main.QUEUE.playback_position.return_value = (1, 1)
        main.QUEUE.playlists.list.return_value = []
        main._emit_queue_desktop_state()
        event, payload = main.DESKTOP_CONTROL.emit.call_args_list[0].args
        self.assertEqual(event, "queue")
        leaf = payload["tree"][0]["children"][0]
        self.assertEqual((leaf["title"], leaf["active"], leaf["path"]), ("Moon", True, "1.1"))
        playlist = {**node, "group": {"name": "Night"}, "children": [{**child, "item": {"media": self.song.to_dict()}}]}
        rows = main._print_queue_tree([playlist], playlist=True)
        self.assertEqual((rows[0][1], rows[1][1]), ("[Night]", "  Moon"))

    def test_queue_and_playlist_reject_invalid_targets_before_mutating(self):
        for args in (["list", "2"], ["jump", "2"], ["previous", "0"], ["repeat"]):
            with self.assertRaises(main.QueueError):
                main.queue_command(args)
        with self.assertRaisesRegex(main.QueueError, "next or previous"):
            main._step_queue_playback("skip")
        with self.assertRaisesRegex(ValueError, "positive"):
            main._one_based_position("0")
        with self.assertRaisesRegex(main.PlaylistError, "positive"):
            main._playlist_insertion("2.0")
        for args in (["export", "x"], ["export", "x", "a.m3u8", "--yes", "--yes"]):
            with self.assertRaises(main.PlaylistError):
                main.playlist_command(args)
        main.QUEUE.jump.assert_not_called()
        main.QUEUE.playlists.export_m3u.assert_not_called()

    def test_library_job_status_and_retry_are_scoped_to_valid_items(self):
        service = Mock()
        service.status.return_value = {
            "files": {"available": 1}, "service": {"paused": True}, "metadata_readers": {"mutagen": 2, "ffprobe": 3},
            "jobs": [],
        }
        with patch.object(main, "LIBRARY_SERVICE", service):
            main.library_command(["status"])
            self.assertIn("FFprobe 3", main.IPrint.call_args.args[0])
            main.LIBRARY.scanned_media.assert_not_called()
        main.LIBRARY.info.return_value = None
        for args in (["jobs"], ["jobs", "missing"], ["info", "missing"], ["unknown"]):
            with self.assertRaises(main.LibraryError):
                main.library_command(args)
        main.library_command(["retry", "all"])
        main.LIBRARY.retry.assert_called_once_with(None)

    def chapter_pair(self):
        main.DESKTOP_CONTROL.enabled = False
        sections = (
            LibrivoxSection("s1", 1, "Beginning", "https://example.test/1.mp3"),
            LibrivoxSection("s2", 2, "Ending", "https://example.test/2.mp3"),
        )
        book = LibrivoxBook("33", "Sky", sections=sections)
        main.LIBRIVOX.resolve.return_value = book
        main.LIBRIVOX.select_sections.return_value = sections
        main.LIBRIVOX.media.side_effect = LibrivoxCatalog.media
        return [SimpleNamespace(media=LibrivoxCatalog.media(book, section), queue_id=section.number)
                for section in sections]

    def test_audiobook_legacy_coordinates_use_selected_queue_position(self):
        first, last = self.chapter_pair()
        first.media.resolver_data.pop("librivox_section_number")
        main.QUEUE.current.return_value = first
        main.QUEUE.items.return_value = [first, last, self.item]
        main.vas.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
        result = main.librivox_command(["current"])
        self.assertEqual((result["chapter"], result["chapter_count"]), (1, 2))
        main.QUEUE.jump.return_value = last
        self.assertIs(main.librivox_command(["next"]), last.media)
        main.QUEUE.jump.assert_called_once_with(1)
        main._play_queue_item.assert_called_once_with(last)
        main.LIBRIVOX.resolve.assert_not_called()
        main.QUEUE.items.return_value = []
        with self.assertRaisesRegex(LibrivoxError, "no longer queued"):
            main._play_librivox_queue_item(last)

    def test_unqueued_legacy_chapter_resolves_the_book_or_reports_removed_section(self):
        first, last = self.chapter_pair()
        active = replace(first.media, resolver_data={"librivox_book_id": "33", "librivox_section_id": "s1"})
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=active)
        main.QUEUE.items.return_value = []
        with (
            patch.object(main, "_queue_librivox_book", return_value=([first, last], [first, last])),
            patch.object(main, "_play_librivox_queue_item", return_value=last.media) as play,
        ):
            self.assertIs(main._navigate_librivox_book("last"), last.media)
            play.assert_called_once_with(last)
            main.LIBRIVOX.resolve.assert_called_with("id:33")
            active.resolver_data["librivox_section_id"] = "gone"
            with self.assertRaisesRegex(LibrivoxError, "no longer in"):
                main._navigate_librivox_book("next")
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=first.media)
            self.assertIs(main._navigate_librivox_book("next"), last.media)

    def test_audiobook_resume_handles_changed_selection_and_missing_media(self):
        first, last = self.chapter_pair()
        with self.assertRaisesRegex(LibrivoxError, "not a LibriVox"):
            main.librivox_command(["current"])
        main.vas.controller.snapshot.return_value = PlaybackSnapshot(PlaybackState.IDLE)
        main.QUEUE.current.return_value = None
        with self.assertRaisesRegex(LibrivoxError, "No LibriVox"):
            main.librivox_command(["current"])
        main.QUEUE.current.return_value = first
        for action in ("resume", "restart"):
            with self.assertRaisesRegex(LibrivoxError, "no longer queued"):
                main.librivox_command([action])
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=first.media)
        self.assertIs(main.librivox_command(["resume"]), first.media)
        main.vas.controller.snapshot.return_value = replace(self.snapshot, media=first.media, state=PlaybackState.IDLE)
        main.QUEUE.items.return_value = [last, first]
        main.QUEUE.jump.return_value = first
        self.assertIs(main.librivox_command(["resume"]), first.media)
        main.QUEUE.jump.assert_called_once_with(1)
        with patch.object(main, "_current_librivox_media", return_value=(self.song, self.snapshot)):
            for operation in (main._print_current_librivox_chapter, lambda: main._navigate_librivox_book("next"),
                              lambda: main._resolve_librivox_reference("current")):
                with self.assertRaisesRegex(LibrivoxError, "identity"):
                    operation()
        self.assertIsNone(main._librivox_media_coordinates(None))

    def test_audiobook_search_and_queue_report_only_successful_additions(self):
        pair = self.chapter_pair()
        for args in (["recent", "1", "2"], ["search"], ["resume", "1"]):
            with self.assertRaisesRegex(LibrivoxError, "Usage"):
                main.librivox_command(args)
        main.LIBRIVOX.search.return_value = []
        self.assertEqual(main.librivox_command(["search", "Moon"]), [])
        main._print_librivox_book(main.LIBRIVOX.resolve.return_value)
        self.assertEqual(main._librivox_duration(None), "")
        main.QUEUE.extend.return_value = pair
        with patch.object(main, "_emit_queue_desktop_state") as emit:
            self.assertEqual(main.librivox_command(["queue", "id:33"]), pair)
            main.QUEUE.extend.assert_called_once_with([item.media for item in pair])
            self.assertEqual(main.RECOMMENDER.record_event.call_count, 2)
            emit.assert_called_once_with()

    def test_station_limit_and_resume_do_not_replay_a_running_recording(self):
        self.assertIsNone(main.station_command(["status"]))
        with patch.multiple(main, _station_seed=Mock(return_value=self.song),
                            _wait_for_station_initial=Mock(side_effect=KeyboardInterrupt)):
            main.station_command(["start", "--limit", "2"])
            main.STATION.start.assert_called_once_with(self.song, scope="hybrid", limit=2)
            main.STATION.stop.assert_called_once_with()
            main.station_command(["resume"])
            main._play_queue_item.assert_not_called()
            with self.assertRaisesRegex(main.StationError, "Usage"):
                main.station_command(["unexpected"])

    def test_loop_commands_validate_identity_and_support_quiet_status(self):
        main.DESKTOP_CONTROL.enabled = False
        with self.assertRaisesRegex(ValueError, "changed"):
            main.loop_command(["off"], expected_id="old")
        self.assertEqual(main.loop_command(["status"], announce=False)["mode"], "off")
        main.IPrint.assert_not_called()

    def test_hotspot_history_refuses_invalid_selection_and_failed_clear(self):
        with patch.object(main, "PLAYBACK_EVENTS") as events:
            events.clear.return_value = False
            with self.assertRaisesRegex(ValueError, "Could not clear"):
                main.hotspots_command(["clear", "--yes"])
            for args in (["current", "1", "linear", "more"], ["unknown"]):
                with self.assertRaisesRegex(ValueError, "Usage"):
                    main.hotspots_command(args)
            main.vas.controller.snapshot.return_value = replace(self.snapshot, media=None)
            with self.assertRaisesRegex(ValueError, "No media"):
                main.hotspots_command(["current"])
            events.aggregate.assert_not_called()

    def test_podbean_reuses_the_same_shelf_without_connecting_for_each_command(self):
        with patch.object(main, "_podbean_shelf", None), patch("mariana.podbean.PodbeanShelf") as shelf:
            for operation in ("help", "list"):
                main.podbean_command([operation])
                shelf.return_value.command.assert_called_with([operation], main._use_spoken_item)
            shelf.assert_called_once_with(main.DATABASE)

    def test_playlist_import_keeps_provider_index_and_configured_browser_reference(self):
        source = "https://www.youtube.com/playlist?list=example"
        main.SETTINGS["sources"] = {"youtube": {"browser profile": "firefox"}}
        with patch("beta.youtube_media.playlist_entries") as entries, patch.object(main, "PlaylistStore") as store:
            entries.return_value = {
                "id": "example", "title": "Testing", "entries": [{
                    "url": "https://www.youtube.com/watch?v=example", "title": "Moon", "id": "example", "playlist_index": 4,
                }],
            }
            main._playlist_import("Test", source)
            entries.assert_called_once_with(source, browser_profile="firefox")
            item, = store.snapshot_from_media.call_args.args[0]
            self.assertEqual(item.resolver_data["playlist_index"], 4)
            self.assertEqual(item.provenance, "youtube-playlist")
            main.QUEUE.playlists.create.assert_called_once_with(
                "Test", description="Snapshot of Testing", tree=store.snapshot_from_media.return_value,
            )

    def test_album_without_resolved_tracks_requires_explicit_partial_selection(self):
        with patch.multiple(main, ALBUMS=Mock(), _album_reference=Mock()):
            main.ALBUMS.select_tracks.return_value = [SimpleNamespace(media=None)]
            with self.assertRaisesRegex(main.AlbumError, "allow-partial"):
                main._album_tracks("reference")
            main.ALBUMS.order_tracks.assert_not_called()

    def test_inactive_sleep_timer_is_a_read_only_query(self):
        with patch.object(main, "SLEEP_TIMER") as timer:
            timer.status.return_value = SimpleNamespace(active=False)
            self.assertFalse(main.sleep_command([]).active)
            main.IPrint.assert_called_once_with("Sleep timer is inactive", visible=True)
            timer.cancel.assert_not_called()
