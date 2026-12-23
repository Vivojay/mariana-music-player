"""Run the actual WSGI service over loopback using a temporary, synthetic ledger."""

import hashlib
import http.client
import json
import os
import threading
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from wsgiref.simple_server import WSGIRequestHandler, make_server

from mariana.listening_xp import _next_revision
from tools.artist_service import application


class _QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class PrivateLedgerTests(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.a, self.b, self.c = (uuid4().hex for _ in range(3))
        owner, other = uuid4().hex, uuid4().hex
        self.artist = str(uuid4())
        self.keys = [f"{hashlib.sha256(key.encode()).hexdigest()}={profile}"
                     for key, profile in ((self.a, owner), (self.b, owner), (self.c, other))]
        self.enterContext(patch.dict(os.environ, {
            "MARIANA_XP_DATABASE": str(folder / "synthetic.db"),
            "MARIANA_XP_KEYS": ",".join(self.keys),
            "MARIANA_XP_PLAY_OWNERS": f"{owner},{other}",
            "MARIANA_XP_MIN_PROFILES": "2",
            "MARIANA_XP_MAX_PLAYS": "2",
            "MARIANA_XP_MAX_PLAY_SECONDS": "120",
        }))
        server = self.enterContext(make_server("127.0.0.1", 0, application, handler_class=_QuietHandler))
        self.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, args=(.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 3)
        self.addCleanup(server.shutdown)

    def send(self, key, method, path, expected, *, data=None, revision=None):
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if revision:
            headers["If-Match"] = revision
        body = json.dumps(data).encode() if data is not None else b""
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)) as client:
            client.request(method, path, body, headers)
            reply = client.getresponse()
            raw = reply.read()
            self.assertEqual(reply.status, expected)
            self.assertEqual(reply.getheader("Cache-Control"), "no-store")
            return reply.getheader("ETag") or (json.loads(raw) if raw else None)

    def revision(self, key):
        return self.send(key, "POST", "/v3/plays/revision", 204)

    def put(self, key, tag, *plays, expected=204):
        data = {"version": 3, "plays": [{"id": name, "frames": seconds * 48000, "artists": [self.artist]}
                                        for name, seconds in plays]}
        return self.send(key, "PUT", "/v3/plays", expected, data=data, revision=tag)

    def test_mirrors_rotation_audience_and_withdrawal(self):
        a, b, c = self.a, self.b, self.c
        first, second = uuid4().hex, uuid4().hex
        old = self.revision(a)
        fresh = self.put(a, old, (first, 60))
        self.put(b, old, (first, 60), expected=412)
        self.put(b, fresh, (first, 60), (second, 30))
        self.assertEqual(self.send(a, "GET", "/v3/profile", 200), {"version": 3, "plays": 2, "seconds": 90})
        self.assertEqual(self.send(a, "GET", "/v2/artists", 200)["artists"], [])
        self.put(c, self.revision(c), (first, 30))
        path = "/v1/artists/" + self.artist
        self.assertEqual(self.send(c, "GET", path, 200), {"artist": self.artist, "seconds": 120, "xp": 2})
        os.environ["MARIANA_XP_KEYS"] = ",".join(self.keys[1:])
        self.send(a, "GET", "/v3/profile", 403)
        outstanding = self.revision(b)
        self.send(b, "DELETE", "/v1/credits", 204)
        self.put(b, outstanding, (first, 60), expected=412)
        self.assertEqual(self.send(c, "GET", path, 200)["xp"], 0)
        self.assertEqual(self.send(c, "GET", "/v3/profile", 200)["seconds"], 30)
        self.assertEqual(self.send(b, "GET", "/v3/profile", 200)["plays"], 0)

    def test_quota_failure_rolls_back_credit_and_preserves_revision(self):
        first, second, third = (uuid4().hex for _ in range(3))
        key = self.a
        tag = self.put(key, self.revision(key), (first, 119))
        self.put(key, tag, (first, 120), (second, 5), (third, 5), expected=422)
        self.put(key, tag, (second, 5), (first, 121), expected=422)
        self.assertEqual(self.send(key, "GET", "/v3/profile", 200)["seconds"], 119)
        tag = self.put(key, tag, (first, 120), (second, 5))
        tag = self.put(self.b, tag, (first, 120), (second, 5))
        self.assertEqual(self.send(key, "GET", "/v3/profile", 200)["seconds"], 125)
        for invalid in ("0", "-1", "", "9999999999", "one"):
            os.environ["MARIANA_XP_MAX_PLAYS"] = invalid
            self.put(key, tag, (first, 120), expected=503)
        self.send(key, "DELETE", "/v1/credits", 204)
        with self.assertRaisesRegex(ValueError, "server limit"):
            _next_revision(SimpleNamespace(status_code=422))

    def test_profile_limit_rolls_back_across_devices_and_allows_retry(self):
        os.environ["MARIANA_XP_MAX_TOTAL_SECONDS"] = "90"
        first, second = uuid4().hex, uuid4().hex
        revision = self.put(self.a, self.revision(self.a), (first, 60))
        self.put(self.b, revision, (first, 65), (second, 30), expected=422)
        self.assertEqual(self.send(self.a, "GET", "/v3/profile", 200)["seconds"], 60)
        self.put(self.b, revision, (first, 60), (second, 30))
        self.assertEqual(self.send(self.a, "GET", "/v3/profile", 200)["seconds"], 90)

    def test_aggregate_limits_cover_legacy_snapshots_and_revisioned_replacement(self):
        os.environ["MARIANA_XP_PLAY_OWNERS"] = ""
        os.environ["MARIANA_XP_MAX_CREDIT_SECONDS"] = "60"
        data = {"version": 1, "artists": {self.artist: 60}}
        self.send(self.a, "POST", "/v1/credits", 204, data=data)
        self.send(self.b, "POST", "/v1/credits", 422, data={"version": 1, "artists": {str(uuid4()): 1}})
        version = self.send(self.b, "POST", "/v2/credits/revision", 204)
        self.send(self.a, "PUT", "/v2/credits", 422, data={"version": 1, "artists": {self.artist: 61}}, revision=version)
        self.send(self.b, "PUT", "/v2/credits", 204, data=data, revision=version)

    def test_write_budget_survives_key_rotation_and_never_blocks_withdrawal(self):
        os.environ["MARIANA_XP_WRITES_PER_MINUTE"] = "1"
        play = uuid4().hex
        tag = self.put(self.a, self.revision(self.a), (play, 10))
        self.put(self.b, tag, (play, 20), expected=429)
        self.put(self.c, self.revision(self.c), (play, 10))
        self.send(self.b, "DELETE", "/v1/credits", 204)
        self.assertEqual(self.send(self.a, "GET", "/v3/profile", 200)["seconds"], 0)
