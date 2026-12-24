"""Check the real HTTP pairing boundary and the new Studio adapters."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from mariana import studio_api
from mariana.web_session import NativeSession, make_server


class ControllerReviewTests(TestCase):
    def setUp(self):
        self.now = 0.
        self.session = NativeSession(clock=lambda: self.now, trusted=True, share_output=True)
        self.session.library = list
        self.session.studio_view = self.read
        assets = Path(__file__).resolve().parents[1] / "web/player"
        self.server = self.enterContext(make_server(self.session, assets, []))
        worker = threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.server.shutdown)
        self.token = self.post("pair", payload={"library": True})["token"]

    @staticmethod
    def read(kind):
        if kind == "xp":
            return {"seconds": 123, "xp": 2, "plays": 9, "partial": False, "artistCount": 2, "artists": ["PRIVATE"]}
        if kind == "decks":
            return {"decks": [{"deck": 1, "pfl": True, "mute": False, "playing": True, "path": "PRIVATE"}],
                    "mixer": {"crossfader": -.5, "headphone_mix": 1, "secret": "PRIVATE"}}
        return {}

    def post(self, name, expected=200, *, payload=None):
        port = self.server.server_port
        bearer = self.session.invite if name == "pair" else self.token
        path = "/api/pair" if name == "pair" else "/api/studio/v1/" + name
        with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as client:
            client.request("POST", path, json.dumps(payload or {}), headers={
                "Authorization": "Bearer " + bearer, "Content-Type": "application/json",
                "Origin": f"http://127.0.0.1:{port}",
            })
            reply = client.getresponse()
            raw = reply.read()
            self.assertEqual(reply.status, expected, name)
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            self.assertNotIn(b"PRIVATE", raw)
            return json.loads(raw)

    def test_discovery_redaction_and_individual_grants(self):
        expected = {
            "listening-summary": {"version": 1, "seconds": 123, "xp": 2, "plays": 9, "partial": False, "artistCount": 2},
            "mixxx-routing": {"version": 1, "probing": False, "crossfader": -.5, "headphoneMix": 1,
                              "decks": [{"deck": 1, "headphones": True, "muted": False, "playing": True}]},
        }
        for name in (*expected, "clip-formats", "discovery-options"):
            self.now += 2
            result = self.post(name)
            if name in expected:
                self.assertEqual(result, expected[name])
            elif name == "clip-formats":
                self.assertIn("wav", result["formats"])
            else:
                self.assertIn("album", result["releaseTypes"])
            path = "/api/studio/v1/" + name
            self.assertIn(path, self.post("services")["paths"])
            self.assertEqual(set(result), set(self.post("schema")["responses"][path]["required"]))
            self.post(name, 400, payload={"write": True})
            self.session.services("deny " + name)
            self.post(name, 403)
            self.assertNotIn(path, self.post("schema")["responses"])
            self.assertNotIn(path, self.post("services")["paths"])
            self.session.services("allow " + name)
            self.assertEqual(self.post(name), result)

    def test_budget_and_revoke_during_read(self):
        name = "listening-summary"
        for _ in range(studio_api.BURST):
            self.post(name)
        self.post("clip-formats", 429)
        self.now += 2
        started, release = threading.Event(), threading.Event()

        def slow(kind):
            started.set()
            self.assertTrue(release.wait(4))
            return self.read(kind)

        self.session.studio_view = slow
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.post, name, 403)
            try:
                self.assertTrue(started.wait(3))
                self.session.services("deny " + name)
                self.session.services("allow " + name)
            finally:
                release.set()
            self.assertNotIn("xp", pending.result(timeout=5))
        self.session.review()
        self.post(name, 403)
        self.session.approve(share_output=True)
        self.assertEqual(self.post(name)["xp"], 2)

    def test_missing_control_states_are_unknown(self):
        self.session.studio_view = lambda _: {
            "mixer": {"crossfader": True, "headphone_mix": float("nan")},
            "decks": [{"deck": False}, {"deck": 3, "playing": 1}, {}, {"deck": 8}],
        }
        self.assertEqual(self.post("mixxx-routing"), {
            "version": 1, "probing": False, "crossfader": None, "headphoneMix": None,
            "decks": [{"deck": 3, "playing": None, "headphones": None, "muted": None}],
        })
        self.assertEqual(self.post("listening-summary"), {
            "version": 1, "seconds": None, "xp": None, "plays": None, "artistCount": None, "partial": None,
        })

    def test_level_types_do_not_coerce_flags_or_missing_values(self):
        for invalid in (None, False, "0", float("nan"), -0.01, 5.1):
            with self.subTest(value=invalid):
                self.now += 2
                self.session.studio_view = lambda _, bad=invalid: {
                    "mixer": {"main_meter": bad, "main_gain": bad, "headphone_gain": 0.125},
                }
                levels = self.post("mixxx-levels")
                self.assertIsNone(levels["mainMeter"])
                self.assertIsNone(levels["mainGain"])
                self.assertEqual(levels["headphoneGain"], 0.125)

    def test_level_and_period_reads_bound_values_and_recheck_grants(self):
        self.session.studio_view = lambda _: {
            "periods": {"1d": {"plays": 1, "seconds": 123, "xp": 2, "partial": False, "title": "PRIVATE"},
                        "7d": {"plays": True, "seconds": -1, "xp": 2**64}, "30d": "PRIVATE"},
            "mixer": {"main_meter": 0, "main_clipping": 1, "main_gain": 5, "headphone_gain": float("inf")},
        }
        self.assertEqual(self.post("mixxx-levels"), {"version": 1, "mainMeter": 0, "mainGain": 5,
                         "headphoneGain": None, "clipping": None, "probing": False})
        windows = self.post("listening-periods")["windows"]
        self.assertEqual([item["seconds"] for item in windows], [123, None, None])
        self.assertEqual([item["xp"] for item in windows], [2, None, None])
        for key in ("listening-periods", "mixxx-levels", "caption-summary"):
            self.now += 2
            path = "/api/studio/v1/" + key
            self.assertEqual(set(self.post(key)), set(self.post("schema")["responses"][path]["required"]))
            self.session.services("deny " + key)
            self.post(key, 403)
            self.assertNotIn(path, self.post("services")["paths"])
            self.assertNotIn(path, self.post("schema")["responses"])

    def test_caption_summary_is_scoped_to_active_picture_without_text_or_identity(self):
        self.assertIsNone(self.post("caption-summary")["available"])
        details = {"captions": {"selected_id": "PRIVATE", "enabled": True,
                                "tracks": [{"id": "zero"}, {"id": "PRIVATE", "text": "PRIVATE"}]}}
        player = SimpleNamespace(status=lambda: details)
        self.session.picture = SimpleNamespace(current=lambda: True, player=player)
        self.assertEqual(self.post("caption-summary"), {"version": 1, "available": 2, "selected": 2,
                                                        "enabled": True, "picture": True})

        def changed():
            self.session.picture_revision += 1
            return details

        player.status = changed
        self.post("caption-summary", 409)
        self.session.picture.current = lambda: False
        self.assertIsNone(self.post("caption-summary")["selected"])
