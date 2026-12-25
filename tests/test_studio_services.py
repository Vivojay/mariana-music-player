"""Exercise the paired boundary, including a real offline transcode."""

import http.client
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import paired_picture, studio_api
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.video import VideoUnavailable
from mariana.video_sources import VideoTrack, VideoTracks
from mariana.web_session import NativeSession, make_server, terminal_control


class StudioServices(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        session = NativeSession(clock=lambda: self.now, trusted=True, share_output=True)
        session.library = list
        self.session = session
        self.token = session.request("pair", session.invite, {"library": True}, [])[1]["token"]

    def test_static_deck_and_speech_grants_are_independent_and_do_not_probe_devices(self):
        from mariana import voice_actions

        with patch("mariana.mixxx_deck_controls.request", side_effect=AssertionError), \
             patch.object(voice_actions, "models", side_effect=AssertionError):
            for name in ("mixxx-controls", "speech-engines"):
                route = "studio/v1/" + name
                code, data = self.session.request(route, self.token, {}, [])
                self.assertEqual(code, 200)
                if name == "mixxx-controls":
                    self.assertIn("cue", data["taps"])
                    self.assertIn({"id": "seek", "minimum": 0, "maximum": None}, data["ranges"])
                else:
                    self.assertEqual(data, {"version": 1, "hostOnly": True, "listenSeconds": 7,
                                            "confirmSeconds": 30, "engines": ["vosk", "whisper", "canary"]})
                self.assertEqual(self.session.request(route, self.token, {"execute": True}, [])[0], 400)
                self.session.services("deny " + name)
                self.assertEqual(self.session.request(route, self.token, {}, [])[0], 403)
                schema = self.session.request("studio/v1/schema", self.token, {}, [])[1]
                self.assertNotIn("/api/" + route, schema["responses"])

    def test_audio_reference_services_use_engine_constants_and_separate_permissions(self):
        from mariana import equalizer
        from mariana.loudness import DEFAULT_HEADROOM_DBTP, TARGET_LUFS, ReplayGainMode

        eq, gain = "studio/v1/equalizer-bands", "studio/v1/replaygain"
        for route, expected in (
            (eq, {"frequenciesHz": list(equalizer.FREQUENCIES), "qualityFactor": equalizer.Q,
                  "transitionSeconds": equalizer.TRANSITION_SECONDS, "maxPresets": equalizer.MAX_PRESETS}),
            (gain, {"targetLufs": TARGET_LUFS, "defaultHeadroomDbtp": DEFAULT_HEADROOM_DBTP,
                    "modes": [mode.value for mode in ReplayGainMode]}),
        ):
            code, data = self.session.request(route, self.token, {}, [])
            self.assertEqual((code, data), (200, {"version": 1, **expected}))
            self.assertEqual(self.session.request(route, self.token, {"write": True}, [])[0], 400)
            self.session.services("deny " + route.split("/")[-1])
            self.assertEqual(self.session.request(route, self.token, {}, [])[0], 403)
            schema = self.session.request("studio/v1/schema", self.token, {}, [])[1]
            self.assertNotIn("/api/" + route, schema["responses"])
        self.assertIn(1000, equalizer.FREQUENCIES)

    def test_builtin_podcast_names_exclude_dynamic_urls_and_follow_their_grant(self):
        from beta import podcasts

        route = "studio/v1/podcast-aliases"
        with patch.dict(podcasts.vendors, {"private-feed": "https://example.test/secret"}):
            code, reply = self.session.request(route, self.token, {}, [])
            self.assertEqual(code, 200)
            self.assertEqual(reply, {"version": 1, "aliases": list(podcasts.BUILTIN_ALIASES)})
            self.assertIn("maintenance_phase", reply["aliases"])
            self.assertNotIn("private-feed", reply["aliases"])
            self.assertNotIn("://", str(reply))
            reply["aliases"].clear()
            self.assertTrue(self.session.request(route, self.token, {}, [])[1]["aliases"])
        self.session.service_routes -= {route}
        self.assertEqual(self.session.request(route, self.token, {}, [])[0], 403)
        schema = self.session.request("studio/v1/schema", self.token, {}, [])[1]
        self.assertNotIn("/api/" + route, schema["responses"])

    def test_catalogue_and_pulse_families_are_filtered_and_revocable(self):
        for key in ("catalogue", "pulse-families"):
            route = "studio/v1/" + key
            code, payload = self.session.request(route, self.token, {}, [])
            self.assertEqual(code, 200)
            if key == "catalogue":
                self.assertTrue(payload["entries"])
                for entry in payload["entries"]:
                    self.assertEqual(set(entry), {"id", "title", "kind", "language", "publisher", "category", "native"})
            else:
                for lane in ("time", "volume"):
                    self.assertEqual(sum(g["count"] for g in payload["families"] if g["lane"] == lane), 216)
            self.session.service_routes -= {route}
            self.assertEqual(self.session.request(route, self.token, {}, [])[0], 403)

    def test_factory_envelopes_are_complete_detached_and_independently_revocable(self):
        from mariana.pulse import validate_points
        from mariana.pulse_rack import factory_slots

        for lane in ("time", "volume"):
            route = f"studio/v1/pulse-{lane}-curves"
            code, payload = self.session.request(route, self.token, {}, [])
            self.assertEqual(code, 200)
            self.assertEqual(payload["lane"], lane)
            self.assertEqual([item["number"] for item in payload["banks"]], list(range(1, 16)))
            actual = [(b["name"], pad) for b in payload["banks"] for pad in b["pads"]]
            self.assertEqual(len(actual), 540)
            for (bank, pad), (_, source, slot) in zip(actual, factory_slots(lane), strict=True):
                self.assertEqual((bank, pad["name"], pad["points"]), (source, slot["name"], slot["points"]))
                validate_points(pad["points"], 8 if lane == "time" else 1)
            actual[0][1]["points"][0][0] = 42
            self.assertEqual(self.session.request(route, self.token, {}, [])[1]["banks"][0]["pads"][0]["points"][0][0], 0)
            self.session.services(f"deny pulse-{lane}-curves")
            self.assertEqual(self.session.request(route, self.token, {}, [])[0], 403)
            self.assertNotIn("/api/" + route, self.session.request("studio/v1/schema", self.token, {}, [])[1]["responses"])
        self.assertEqual(self.session.request("studio/v1/pulse-pads", self.token, {}, [])[0], 200)

    def test_all_pad_addresses_and_control_limits_are_static_and_revocable(self):
        from mariana.fx_presets import CHOICES, CONTROLS
        from mariana.pulse_rack import LANES, factory_slots

        def read(name, expected=200):
            code, data = self.session.request("studio/v1/" + name, self.token, {}, [])
            self.assertEqual(code, expected)
            return data

        banks = read("pulse-pads")["banks"]
        self.assertEqual([b["number"] for b in banks], list(range(1, 16)))
        for b in banks:
            self.assertEqual(set(b), {"number", "name", *LANES})
            self.assertEqual([len(b[lane]) for lane in LANES], [36, 36])
        for lane in LANES:
            self.assertEqual([(b["name"], name) for b in banks for name in b[lane]],
                             [(name, slot["name"]) for _, name, slot in factory_slots(lane)])
        controls = read("effect-controls")["controls"]
        self.assertEqual(len(controls), 54)
        self.assertEqual({c["id"]: (c["minimum"], c["maximum"], c["default"]) for c in controls}, CONTROLS)
        for c in controls:
            self.assertEqual(c["choices"], list(CHOICES.get(c["id"], ())))
        banks[0]["time"][0] = "edited client copy"
        self.assertNotEqual(read("pulse-pads")["banks"][0]["time"][0], banks[0]["time"][0])
        for name in ("effect-controls", "pulse-pads"):
            route = "studio/v1/" + name
            self.assertIn("/api/" + route, read("schema")["responses"])
            self.session.service_routes -= {route}
            read(name, 403)
            self.assertNotIn("/api/" + route, read("schema")["responses"])

    def test_job_and_recipe_metadata_are_private_read_only_and_independently_revocable(self):
        from mariana import studio_jobs
        from mariana.fx_presets import PRESET_GROUPS

        session, token = self.session, self.token
        session.studio_view = Mock(side_effect=AssertionError("Service must not start a bridge"))
        jobs, recipes = "studio/v1/mixxx-job", "studio/v1/effect-settings"
        job = studio_jobs.StudioJob()
        ready = threading.Event()

        def wait_for_approval():
            job.phase("install")
            job.progress("private-metadata")
            ready.set()
            job.ask("private-question", timeout=3)

        with patch.object(studio_jobs, "mixxx", job):
            self.assertEqual(session.request(jobs, token, {}, [])[1]["state"], "idle")
            job.start(wait_for_approval, grace=0, cancellable=True)
            try:
                self.assertTrue(ready.wait(1))
                deadline = time.monotonic() + 1
                while job.status() != "waiting" and time.monotonic() < deadline:
                    time.sleep(0.005)
                code, status = session.request(jobs, token, {}, [])
                self.assertEqual((code, status["state"], status["phase"]), (200, "waiting", "install"))
                self.assertNotIn("private", json.dumps(status))
                self.assertEqual(session.request(jobs, token, {"answer": "yes"}, [])[0], 400)
                self.assertEqual(job.status(), "waiting")
            finally:
                job.respond()
                job.thread.join(2)
            self.assertEqual(session.request(jobs, token, {}, [])[1]["state"], "cancelled")
        session.service_routes -= {jobs}
        self.assertEqual(session.request(jobs, token, {}, [])[0], 403)
        code, response = session.request(recipes, token, {}, [])
        self.assertEqual(code, 200)
        self.assertEqual(len(response["recipes"]), 89)
        for row in response["recipes"]:
            values = {v["id"]: v["value"] for v in row["parameters"]}
            self.assertEqual(values, PRESET_GROUPS[row["group"]][row["name"]])
        session.service_routes -= {recipes}
        self.assertEqual(session.request(recipes, token, {}, [])[0], 403)
        session.studio_view.assert_not_called()

    def test_static_catalogs_obey_the_same_per_service_grants(self):
        def read(name):
            code, result = self.session.request("studio/v1/" + name, self.token, {}, [])
            self.assertEqual(code, 200)
            return result

        banks = read("pulse-banks")
        self.assertEqual([row["number"] for row in banks["banks"]], list(range(1, 16)))
        self.assertEqual(banks["padsPerLane"], 36)
        self.assertEqual(banks["lanes"], ["time", "volume"])
        self.assertEqual(sum(len(row["instruments"]) for row in read("wavetables")["families"]), 64)
        self.assertEqual(sum(len(row["recipes"]) for row in read("effect-recipes")["groups"]), 89)
        for key in ("wavetables", "pulse-banks", "effect-recipes"):
            self.session.service_routes -= {"studio/v1/" + key}
            self.assertEqual(self.session.request("studio/v1/" + key, self.token, {}, [])[0], 403)
            self.assertNotIn("/api/studio/v1/" + key, read("schema")["responses"])

    def test_contract_permissions_and_budget(self):
        session = self.session
        for index, route in enumerate(sorted(studio_api.ROUTES)):
            if index and index % studio_api.BURST == 0:
                self.assertEqual(session.request(route, self.token, {}, [])[0], 429)
                self.now += studio_api.PERIOD
            self.assertEqual(session.request(route, "wrong", {}, [])[0], 403)
            self.assertEqual(session.request(route, self.token, {"path": "x"}, [])[0], 400)
            status, data = session.request(route, self.token, {}, [])
            self.assertEqual(status, 200, route)
            self.assertEqual(data["version"], 1)
            self.assertNotIn(self.token, json.dumps(data))
        route = "studio/v1/services"
        for _ in range(-len(studio_api.ROUTES) % studio_api.BURST):
            self.assertEqual(session.request(route, self.token, {}, [])[0], 200)
        self.assertEqual(session.request(route, self.token, {}, [])[0], 429)
        self.now += 1
        with patch.object(studio_api, "describe", side_effect=lambda *a, **k: session.review()):
            self.assertEqual(session.request(route, self.token, {}, [])[0], 403)
        self.assertEqual(session.request(route, self.token, {}, [])[0], 403)

    def test_schema_matches_responses_and_omits_identifiers(self):
        session = self.session
        session.controls = True
        session.playback = {
            "state": "playing", "source": "local", "seekable": True, "media_id": "private-rotation-37ab4e",
            "occurrence": "private-rotation-37ab4e", "position_seconds": 12, "duration_seconds": 50, "playback_rate": 1.5,
            "chapter_markers": [{"title": "private-rotation-37ab4e", "start_time": 5.5, "end_time": 24.0}],
        }
        schema = session.request("studio/v1/schema", self.token, {}, [])[1]
        self.assertEqual(set(schema["responseFields"]), {"/api/" + route for route in studio_api.ROUTES})
        for index, (path, fields) in enumerate(schema["responseFields"].items(), 1):
            if index % studio_api.BURST == 0:
                self.now += studio_api.PERIOD
            code, payload = session.request(path.removeprefix("/api/"), self.token, {}, [])
            self.assertEqual(code, 200)
            self.assertEqual(set(fields), set(payload))
            self.assertNotIn("private-rotation-37ab4e", json.dumps(payload, allow_nan=False))
            if path.endswith("/transport"):
                self.assertTrue(payload["controls"] and payload["seekable"])
                self.assertEqual((payload["positionSeconds"], payload["rate"]), (12, 1.5))
            if path.endswith("/chapters"):
                self.assertEqual(payload["segments"], [{"startSeconds": 5.5, "endSeconds": 24}])

    def test_projection_bounds_and_live_behavior(self):
        data = {"position_seconds": float("nan"), "duration_seconds": 20, "source": "/secret",
                "state": "secret", "playback_rate": True, "live": True, "seekable": True,
                "buffered_seconds": 2**99, "chapter_markers": [None, {}, {"start_time": 5, "end_time": 2},
                {"start_time": -1, "end_time": 5}] + [None] * studio_api.MAX_SEGMENTS}
        result = studio_api.describe("studio/v1/transport", similarity=False, playback=data)
        for key in ("state", "source", "positionSeconds", "durationSeconds", "bufferedSeconds", "rate"):
            self.assertIsNone(result[key])
        self.assertFalse(result["seekable"])
        self.assertEqual(studio_api.describe("studio/v1/chapters", similarity=False, playback=data),
                         {"version": 1, "segments": [], "truncated": True})
        with self.assertRaises(ValueError):
            studio_api.describe("studio/v1/unknown", similarity=False)

    def test_projection_does_not_cross_a_track_change(self):
        session = self.session
        session.playback = {"occurrence": "old"}

        def switch(*_args, **_kwargs):
            session.playback = {"occurrence": "new"}
            return {"version": 1}

        with patch.object(studio_api, "describe", side_effect=switch):
            self.assertEqual(session.request("studio/v1/chapters", self.token, {}, [])[0], 409)
        with session.studio_lock:
            self.assertEqual(session.request("studio/v1/transport", self.token, {}, [])[0], 409)
        self.now += 91
        self.assertEqual(session.request("studio/v1/transport", self.token, {}, [])[0], 403)

    def test_picture_metadata_and_changed_window(self):
        session = self.session
        media = MediaRef(MediaSource.LOCAL, "private.mp4")
        snapshot = PlaybackSnapshot(PlaybackState.PAUSED, media=media, session_id="one")
        with patch.object(paired_picture, "LocalVideo") as local:
            presentation = paired_picture.Presentation(None, lambda: snapshot, None, media)
        session.picture = presentation
        player = local.return_value
        player.snapshot.return_value = snapshot
        status = {"state": "ready", "handle": "private", "captions": False, "window_start_seconds": 1,
                  "window_end_seconds": 10, "position_seconds": 3, "playing": False, "playback_rate": 1}
        player.status.return_value = status

        def request(**kwargs):
            return session.request("video-window", self.token, kwargs, [])

        for invalid in ("1080", 540, True, None):
            self.assertEqual(request(quality=invalid)[0], 400)
        self.assertEqual(request(quality=720, ticket="a" * 64)[0], 400)
        self.assertEqual(session.request("video-window", "invalid", {"quality": 1080}, [])[0], 403)
        for bad in ("x" * 64, "a" * 63, None, 3):
            self.assertEqual(request(ticket=bad)[0], 400)
        self.assertEqual(request(path="private")[0], 400)
        player.status.assert_not_called()
        with session.picture_lock:
            self.assertEqual(request()[0], 409)
        with presentation.busy:
            self.assertEqual(request()[0], 409)
        code, info = request()
        self.assertEqual((code, info["caption"], info["end"]), (200, "", 10))
        self.assertEqual(request(quality=1080)[1]["ticket"], info["ticket"])
        self.assertEqual((session.picture_height, player.viewer_height), (1080, 1080))
        self.assertEqual(request(autoHeight=720)[1]["ticket"], info["ticket"])
        self.assertIsNone(session.picture_height)
        self.assertEqual(player.viewer_height, 720)
        status["captions"] = {"text": "x" * 2200}
        self.assertEqual(request()[1]["caption"], "x" * 2048)
        ticket = info["ticket"]
        player.status.side_effect = [status, dict(status, handle="new")]
        self.assertEqual(request(ticket=ticket)[0], 409)
        player.status.side_effect = None
        player.status.return_value = {"state": "preparing"}
        self.assertEqual(request(), (200, {"state": "preparing"}))
        self.assertEqual(request(ticket=ticket)[0], 409)
        self.assertTrue(session.request("state", self.token, {}, [])[1]["picture"])
        session.review()
        self.assertEqual(request()[0], 403)

    def test_host_controls_do_not_acquire_browser_origin(self):
        session = self.session
        output = []
        self.assertFalse(terminal_control(session, "video open", output.append))
        self.assertIsNone(paired_picture.browser())
        for action in ("view flow", "focus command", "notice hello", "draft video open", "library jazz", "clear"):
            self.assertTrue(terminal_control(session, "web " + action, output.append))
            data = session.request("state", self.token, {}, [])[1]["browserAction"]
            self.assertEqual(data["action"], action.split()[0])
            self.assertEqual(session.request("browser-ack", self.token, {"id": data["id"]}, [])[0], 200)
            self.assertIsNone(session.browser_action)
        for action in ("approve private", "approve share", "status", "revoke", "close"):
            self.assertTrue(terminal_control(session, "web " + action, output.append))
            if action.startswith("approve"):
                self.assertEqual(session.share_output, action.endswith("share"))
        self.assertTrue(session.closed)
        self.assertFalse(session.trusted)

    def test_loopback_server(self):
        assets = Path(__file__).resolve().parents[1] / "web/player"
        with make_server(self.session, assets, [], lambda: True) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_port
                for origin, expected in [(f"http://127.0.0.1:{port}", 200), ("https://example.org", 403)]:
                    client = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
                    try:
                        client.request("POST", "/api/studio/v1/services", "{}", headers={
                            "Authorization": "Bearer " + self.token, "Origin": origin,
                            "Content-Type": "application/json"})
                        reply = client.getresponse()
                        self.assertEqual(reply.status, expected)
                        payload = json.loads(reply.read())
                        if expected == 200:
                            self.assertEqual(payload["paths"], sorted("/api/" + k for k in studio_api.ROUTES))
                    finally:
                        client.close()
            finally:
                server.shutdown()
                thread.join(3)

    def test_superseded_open_cannot_replace_close(self):
        session = self.session
        media = MediaRef(MediaSource.LOCAL, "private.mp4")
        player = Mock()
        def close(*_args, **_kwargs):
            return paired_picture.show(session, None, None, None, None, "audio")
        player.player.request.side_effect = close
        with patch.object(paired_picture, "Presentation", return_value=player), self.assertRaises(VideoUnavailable):
            paired_picture.show(session, None, None, None, media, "video")
        self.assertIsNone(session.picture)
        player.player.close.assert_called_once()

    def test_picture_follows_listener_across_windows_and_ignores_lyric_edits(self):
        media = MediaRef(MediaSource.LOCAL, "sample.mp4")
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="one", position=23,
                                    audio_clock_id="initial", playback_rate=1.25)
        with patch.object(paired_picture, "LocalVideo") as local:
            picture = paired_picture.Presentation(None, lambda: snapshot, None, media)
        self.session.picture = picture
        self.session.playback = {"media_id": media.stable_id, "occurrence": "one",
                                 "listener_target": {"delay": 2.4, "timingRoom": "r"}}
        sample = local.call_args.args[1]
        data = {"occurrence": "one", "autoRoom": "r", "autoLag": 5800, "baseMs": 900, "trimMs": 750}

        def poll(**options):
            code, result = self.session.request("state", self.token, {"timing": data | options}, [])
            self.assertEqual(code, 200)
            self.assertEqual(result["deviceTiming"]["lagMs"], 900)
            return sample()

        self.assertAlmostEqual(poll().position, 15.75)
        self.assertEqual(snapshot.position, 23)
        self.assertAlmostEqual(poll(autoLag=5840).position, 15.7375)
        self.assertEqual(poll(autoLag=0).state, PlaybackState.PAUSED)
        self.assertEqual(poll(pictureClock="host"), snapshot)
        self.assertEqual(poll(autoRoom="other"), snapshot)
        self.assertEqual(poll(autoLag=-1), snapshot)
        self.assertEqual(poll(autoLag=99999), snapshot)
        self.assertAlmostEqual(poll(autoRoom=None, pictureClock="listener").position, 20)
        self.assertAlmostEqual(poll().position, 15.75)
        with patch.object(paired_picture.time, "monotonic", return_value=10**12):
            self.assertEqual(sample(), snapshot)
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="one", position=3,
                                    audio_clock_id="after-seek")
        self.assertEqual(sample(), snapshot)
        self.assertEqual(poll().position, 0)
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="two", position=10)
        self.assertEqual(sample(), snapshot)

    def test_mini_limits_intents_to_current_media(self):
        from mariana import mini_widget

        media = MediaRef(MediaSource.LOCAL, "sample.mp4")
        now = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="abc", duration=50)
        handle = Mock(return_value={"ok": True})
        action = {"session": "abc", "action": "seek", "seconds": 21}
        for fields in ({"session": "expired"}, {"seconds": True}, {"seconds": 75}, {"action": "exit"},
                       {"seconds": None}, {"seconds": "4"}, {"seconds": -1}, {"seconds": float("nan")}):
            self.assertFalse(mini_widget.dispatch(action | fields, now, handle))
        handle.assert_not_called()
        self.assertTrue(mini_widget.dispatch(action, now, handle))
        handle.assert_called_once_with("playback.seek", {"origin": "mini-player", "media_id": media.stable_id,
                                                        "target_seconds": 21})

    def test_mini_unavailable_pipes_leave_no_active_child(self):
        from mariana import mini_widget

        for name in ("stdin", "stdout"):
            process = Mock()
            setattr(process, name, None)
            with patch.object(mini_widget, "_child", None), patch.object(
                mini_widget.subprocess, "Popen", return_value=process,
            ), self.assertRaisesRegex(ValueError, "control connection"):
                mini_widget.show(Mock(), Mock(), Mock(), Mock(), Mock())
            process.kill.assert_called_once_with()
            process.wait.assert_called_once_with(timeout=1)

    def test_occasion_is_optional_and_has_no_location(self):
        from datetime import date

        from mariana.occasions import visual_occasion

        settings = {"banner": {"country": "auto"}}
        self.assertEqual(visual_occasion(settings, current=date(2026, 12, 25)), "winter")
        self.assertEqual(visual_occasion({"banner": {"occasion greetings": False}}, current=date(2026, 12, 25)), "")

    def test_future_picture_requires_the_same_occurrence_and_current_grant(self):
        media = MediaRef(MediaSource.LOCAL, "private.mp4")
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="one")
        with patch.object(paired_picture, "LocalVideo") as local:
            picture = paired_picture.Presentation(None, lambda: snapshot, None, media)
        self.session.picture = picture
        player = local.return_value
        player.snapshot.return_value = snapshot
        player.read_window.return_value = b"picture"
        current = {"state": "ready", "handle": "private-a", "next_handle": "private-b",
                   "window_start_seconds": 1, "window_end_seconds": 7,
                   "position_seconds": 3, "playing": True, "playback_rate": 1}
        player.status.return_value = current

        def request(**data):
            return self.session.request("video-window", self.token, data, [])

        code, info = request()
        self.assertEqual(code, 200)
        self.assertNotIn("private", str(info))
        ticket = info["nextTicket"]
        self.assertNotEqual(ticket, info["ticket"])
        self.assertEqual(request(ticket="0" * 64)[0], 409)
        player.read_window.assert_not_called()
        self.assertEqual(request(ticket=ticket), (200, b"picture", "video/mp4"))
        player.read_window.assert_called_once_with("private-b")
        player.status.side_effect = [current, dict(current, handle="private-b", next_handle="private-c")]
        self.assertEqual(request(ticket=ticket)[0], 200)
        player.status.side_effect = [current, dict(current, handle="replacement", next_handle=None)]
        self.assertEqual(request(ticket=ticket)[0], 409)
        player.status.side_effect = None
        player.snapshot.side_effect = [snapshot, PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="two")]
        self.assertEqual(request(ticket=ticket)[0], 409)
        self.session.review()
        self.assertEqual(request(ticket=ticket)[0], 403)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_browser_hd_quality_preserves_cadence_and_dimensions(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base).resolve(strict=True)
            path = folder / "hd.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=1920x1080:rate=24:duration=1", "-c:v", "mpeg4", "-threads", "2", str(path)],
                           check=True, timeout=30)
            media = MediaRef(MediaSource.LOCAL, str(path), duration=1)
            state = PlaybackSnapshot(PlaybackState.PAUSED, media=media, session_id="hd")
            self.session.host_managed = True
            for width, height in ((1280, 720), (1920, 1080)):
                self.session.picture_height = height
                paired_picture.show(self.session, folder / str(height), lambda: state, lambda tool: tool, media, "video")
                try:
                    deadline = time.monotonic() + 25
                    while True:
                        code, info = self.session.request("video-window", self.token, {}, [])
                        self.assertEqual(code, 200)
                        if info.get("ticket"):
                            break
                        self.assertNotEqual(info.get("state"), "error", info)
                        self.assertLess(time.monotonic(), deadline, info)
                        time.sleep(.05)
                    code, blob, mime = self.session.request("video-window", self.token, {"ticket": info["ticket"]}, [])
                    self.assertEqual((code, mime), (200, "video/mp4"))
                    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                            "stream=codec_name,width,height,r_frame_rate", "-of", "json", "pipe:0"],
                                           input=blob, capture_output=True, check=True, timeout=10)
                    self.assertEqual(json.loads(probe.stdout)["streams"], [
                        {"codec_name": "h264", "width": width, "height": height, "r_frame_rate": "24/1"},
                    ])
                finally:
                    self.session.picture.player.close()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_public_picture_preloads_a_bounded_silent_successor(self):
        with tempfile.TemporaryDirectory() as base:
            folder = Path(base).resolve(strict=True)
            path = folder / "motion.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=848x480:rate=12:duration=14", "-c:v", "mpeg4", str(path)],
                           check=True, timeout=30)
            media = MediaRef(MediaSource.LOCAL, str(path), duration=14)
            state = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="room")
            self.session.host_managed = True
            paired_picture.show(self.session, folder / "frames", lambda: state, lambda tool: tool, media, "video")

            def ready(field, value=None):
                deadline = time.monotonic() + 25
                while True:
                    code, reply = self.session.request("video-window", self.token, {}, [])
                    self.assertEqual(code, 200)
                    if reply.get(field) and (value is None or value == reply[field]):
                        return reply
                    self.assertLess(time.monotonic(), deadline, reply)
                    time.sleep(.05)

            try:
                first = ready("nextTicket")
                self.assertNotIn("motion.mp4", str(first))
                future = first["nextTicket"]
                code, blob, mime = self.session.request("video-window", self.token, {"ticket": future}, [])
                self.assertEqual((code, mime), (200, "video/mp4"))
                self.assertLess(len(blob), 550_000)
                probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                                        "-of", "json", "pipe:0"], input=blob, capture_output=True, check=True, timeout=10)
                streams = json.loads(probe.stdout)["streams"]
                self.assertEqual([stream["codec_type"] for stream in streams], ["video"])
                self.assertLessEqual(streams[0]["width"], 640)
                self.assertLessEqual(streams[0]["height"], 360)
                state = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="room", position=4.95)
                second = ready("ticket", future)
                self.assertLessEqual(second["offset"], state.position)
                self.assertGreater(second["end"], state.position)
                self.assertEqual(self.session.request("video-window", self.token, {"ticket": first["ticket"]}, [])[0], 409)
            finally:
                self.session.picture.player.close()

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
    def test_provider_uses_only_silent_windows(self):
        with tempfile.TemporaryDirectory() as base:
            # Use the physical temporary directory, as pytest's tmp_path does.
            folder = Path(base).resolve(strict=True)
            path = folder / "private.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:size=160x96:duration=2",
                            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "mpeg4",
                            "-c:a", "aac", str(path)], check=True, timeout=15)
            media = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/abcdefghijk")
            state = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="test")
            tracks = VideoTracks(VideoTrack("https://private.invalid/video", container="mp4"), duration=2)
            resolver = Mock(return_value=tracks)
            with patch("mariana.video.video_track_proxy", return_value=nullcontext(path)):
                paired_picture.show(self.session, folder / "frames", lambda: state, lambda tool: tool,
                                    media, "video", resolve_video=resolver)
                try:
                    end = time.monotonic() + 14
                    while True:
                        status, data = self.session.request("video-window", self.token, {}, [])
                        self.assertEqual(status, 200)
                        self.assertNotIn("private", str(data))
                        if data["state"] != "preparing" or time.monotonic() >= end:
                            break
                        time.sleep(0.05)
                    self.assertEqual(data["state"], "ready", self.session.picture.player.status())
                    resolver.assert_called_once()
                    code, blob, mime = self.session.request("video-window", self.token, {"ticket": data["ticket"]}, [])
                    self.assertEqual((code, mime), (200, "video/mp4"))
                    result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                                             "-of", "csv=p=0", "pipe:0"], input=blob, capture_output=True,
                                            timeout=10, check=True)
                    self.assertEqual(result.stdout.strip(), b"video")
                finally:
                    self.session.picture.player.close()
