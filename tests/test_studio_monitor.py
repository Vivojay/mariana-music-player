"""Service monitor grants, source projections and actual loopback requests."""

import http.client
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from mariana import studio_api, studio_samples
from mariana.fx_presets import NOTES, SCALES
from mariana.web_session import NativeSession, make_server


class StudioMonitor(unittest.TestCase):
    def setUp(self):
        self.assertEqual(studio_api.BURST, 12)
        self.clock = 0
        self.session = NativeSession(clock=lambda: self.clock, trusted=True, share_output=True)
        self.session.library = list
        self.reader = Mock()
        self.session.studio_view = self.reader
        self.token = self.session.request("pair", self.session.invite, {"library": True}, [])[1]["token"]

    def read(self, route, expected=200):
        code, data = self.session.request("studio/v1/" + route, self.token, {}, [])
        self.assertEqual(code, expected)
        text = json.dumps(data, allow_nan=False)
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn(self.token, text)
        return data

    def test_sample_rules_and_pitch_steps_match_engines(self):
        samples = self.read("samples")
        self.assertEqual(samples["kinds"], sorted(studio_samples.KINDS))
        self.assertEqual(samples["maxSampleBytes"], 32 * 1024 * 1024)
        self.assertEqual(samples["sampleBits"], [8, 16, 24, 32])
        self.assertEqual(samples["channels"], [1, 2])
        self.assertEqual((samples["minSampleRate"], samples["maxSampleRate"]), (8000, 192000))
        scales = self.read("scales")
        self.assertEqual(scales["notes"], list(NOTES))
        self.assertEqual({s["id"]: tuple(s["semitones"]) for s in scales["scales"]}, SCALES)
        self.reader.assert_not_called()

    def test_broadcast_never_exports_credentials_diagnostics_or_titles(self):
        self.reader.return_value = dict.fromkeys(("profile", "url", "title", "error", "credential_ref"), "PRIVATE") | {
            "state": "live", "codec": "opus", "bitrate_kbps": 128, "reconnects": 5, "dropped_blocks": 3}
        self.assertEqual(self.read("broadcast"), {"version": 1, "state": "live", "codec": "opus",
                                                  "bitrateKbps": 128, "reconnects": 5, "droppedBlocks": 3})
        self.reader.assert_called_once_with("broadcast")
        self.reader.return_value = {"state": ["PRIVATE"], "codec": "PRIVATE", "bitrate_kbps": 321,
                                    "reconnects": 2**54, "dropped_blocks": True}
        self.assertTrue(all(v is None for k, v in self.read("broadcast").items() if k != "version"))

    def test_timer_and_transition_boundaries(self):
        self.reader.return_value = {"active": True, "action": "pause", "gain": 0.33, "remaining_seconds": 3.5,
                                    "duration_seconds": 300, "fade_seconds": 10}
        self.assertEqual(self.read("sleep"), {"version": 1, "active": True, "action": "pause", "gain": 0.33,
                                              "remainingSeconds": 3.5, "durationSeconds": 300.0, "fadeSeconds": 10.0})
        self.reader.return_value = {"active": 1, "action": "PRIVATE", "gain": 1.1, "remaining_seconds": -1,
                                    "duration_seconds": True, "fade_seconds": float("inf")}
        self.assertTrue(all(v is None for k, v in self.read("sleep").items() if k != "version"))
        for duration, enabled in [(0, False), (30, True), (-1, None), (31, None), (True, None), (float("nan"), None)]:
            self.reader.return_value = {"curve": "equal-power", "seconds": duration}
            self.assertEqual(self.read("crossfade"), {"version": 1, "enabled": enabled,
                             "seconds": duration if enabled is not None else None,
                             "curve": "equal-power" if enabled is not None else None})

    def test_layer_peaks_skip_invalid_samples_and_ignore_rack_content(self):
        self.reader.return_value = {"layers": ["PRIVATE"], "meters": {
            "2": {"input": 0.25, "output": 1.5, "reduction": [1, 0, 2.25], "tag": "PRIVATE"},
            "1": {"input": 0, "output": 0, "reduction": [1, "PRIVATE", 2]},
            "3": {"input": -1, "output": 1}, "4": "PRIVATE", "5": {"input": 1, "output": 1}}}
        self.assertEqual(self.read("meters"), {"version": 1, "layers": [
            {"layer": 1, "inputPeak": 0.0, "outputPeak": 0.0, "reductionDb": []},
            {"layer": 2, "inputPeak": .25, "outputPeak": 1.5, "reductionDb": [1., 0., 2.25]}]})
        self.reader.assert_called_once_with("fx")
        self.reader.return_value = None
        self.assertEqual(self.read("meters")["layers"], [])

    def test_unavailable_busy_and_changed_track(self):
        self.session.studio_view = None
        self.assertIsNone(self.read("broadcast")["state"])
        self.session.studio_view = self.reader
        self.reader.side_effect = RuntimeError("PRIVATE")
        self.read("crossfade", 409)
        self.session.playback = {"occurrence": "one"}

        def change(_):
            self.session.publish_playback({"occurrence": "two"})
            return {}

        self.reader.side_effect = change
        self.read("meters", 409)

    def test_grant_changes_discard_in_flight_reads_and_notify_controller(self):
        def change(_):
            self.session.services("deny sleep")
            return {"active": True}

        self.reader.side_effect = change
        self.read("sleep", 403)
        self.read("sleep", 403)
        self.reader.assert_called_once_with("sleep")
        self.assertNotIn("/api/studio/v1/sleep", self.read("schema")["responses"])
        self.assertEqual(self.session.request("state", self.token, {}, [])[1]["serviceRevision"], 1)
        self.session.review()
        self.assertNotIn("serviceRevision", self.session.request("state", self.token, {}, [])[1])

    def test_real_loopback_handlers_require_an_empty_object(self):
        self.reader.return_value = {"state": "live", "profile": "PRIVATE"}
        assets = Path(__file__).resolve().parents[1] / "web/player"
        with make_server(self.session, assets, [], lambda: True) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                port = server.server_port
                headers = {"Authorization": "Bearer " + self.token, "Origin": f"http://127.0.0.1:{port}",
                           "Content-Type": "application/json"}
                for key in ("broadcast", "sleep", "crossfade", "scales", "meters", "samples"):
                    for body, status in [('{"url":"PRIVATE"}', 400), ("{}", 200)]:
                        client = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                        try:
                            client.request("POST", "/api/studio/v1/" + key, body, headers)
                            reply = client.getresponse()
                            data = reply.read()
                            self.assertEqual(reply.status, status)
                            self.assertNotIn(b"PRIVATE", data)
                            if status == 200:
                                self.assertEqual(json.loads(data)["version"], 1)
                        finally:
                            client.close()
            finally:
                server.shutdown()
                worker.join(3)
        self.assertEqual(self.reader.call_count, 4)
