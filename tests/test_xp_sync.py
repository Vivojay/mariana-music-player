"""Isolated profile, contributor and shared artist tests. No network or audio device."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch
from uuid import uuid4

from mariana import listening_xp
from mariana.database import MarianaDatabase
from mariana.stream_engagement import StreamEngagement
from tools.artist_service import application


class ProfileTimeTests(TestCase):
    def test_individual_collaborators_and_decoded_minute(self):
        artists = [str(uuid4()) for _ in range(24)]
        credits = [{"artist": {"id": key}, "name": f"Member {i}"} for i, key in enumerate(artists)]
        identity = {"metadata": {"musicbrainz": {"artist-credit": [None, *credits, *credits]}}}
        with TemporaryDirectory() as temp, closing(MarianaDatabase(Path(temp) / "db")) as db:
            with db.transaction() as connection:
                connection.execute("INSERT INTO track_identities(stable_id,identity_json,updated_at) VALUES(?,?,1)",
                                   ("song", json.dumps(identity)))
            ledger = StreamEngagement(db, 48000, background=False)
            # Repeated 0.3-second flushes exercise floating-point drift at a minute.
            for _ in range(199):
                ledger.submit("song", "play", 14400)
                self.assertTrue(ledger.flush())
            ledger.submit("song", "play", 14399)
            self.assertEqual(listening_xp.totals(ledger)["xp"], 0)
            ledger.submit("song", "play", 1)
            report = listening_xp.totals(ledger)
            self.assertEqual((report["seconds"], report["xp"]), (60, 1))
            self.assertEqual(len(report["artists"]), len(artists))
            self.assertEqual(listening_xp.totals(ledger, export=True), dict.fromkeys(artists, 60))
            ledger.close()


class SharedCreditsTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = str(Path(temp.name) / "artists.sqlite")
        self.users = ("a" * 40, "b" * 40)
        self.artist, self.other = str(uuid4()), str(uuid4())
        self.enterContext(patch.dict(os.environ, {
            "MARIANA_XP_DATABASE": self.db,
            "MARIANA_XP_KEYS": ",".join(hashlib.sha256(k.encode()).hexdigest() for k in self.users),
            "MARIANA_XP_TOKEN": self.users[0],
            "MARIANA_XP_ORIGIN": "https://ledger.example.test",
            "MARIANA_XP_SYNC": "replace",
        }))

    def request(self, method, path, *, user=0, artists=None, tag=""):
        response = MagicMock()
        data = b"" if artists is None else json.dumps({"version": 1, "artists": artists}).encode()
        result = application({
            "HTTP_AUTHORIZATION": "Bearer " + self.users[user], "REQUEST_METHOD": method, "PATH_INFO": path,
            "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(data)), "wsgi.input": BytesIO(data),
            "HTTP_IF_MATCH": tag,
        }, response)
        status, headers = response.call_args.args
        return int(status[:3]), dict(headers), json.loads(result[0]) if result[0] else None

    def revision(self):
        status, headers, _ = self.request("POST", "/v2/credits/revision")
        self.assertEqual(status, 204)
        return headers["ETag"]

    def lookup(self, key):
        return self.request("GET", "/v1/artists/" + key)[2]

    def test_correction_is_per_contributor_and_rejects_stale_requests(self):
        for user in (0, 1):
            self.assertEqual(self.request("POST", "/v1/credits", user=user,
                                          artists={self.artist: 300, self.other: 120})[0], 204)
        tag = self.revision()
        self.assertEqual(tag, self.revision())
        credits = {self.artist: 60}
        self.assertEqual(self.request("PUT", "/v2/credits", artists=credits)[0], 428)
        self.assertEqual(self.request("PUT", "/v2/credits", artists=credits, user=1, tag=tag)[0], 412)
        for invalid in ({}, {self.artist: True}, {"bad": 60}):
            self.assertEqual(self.request("PUT", "/v2/credits", artists=invalid, tag=tag)[0], 400)
        self.assertEqual(self.request("PUT", "/v2/credits", artists=credits, tag=tag)[0], 204)
        self.assertEqual(self.request("PUT", "/v2/credits", artists=credits, tag=tag)[0], 412)
        self.assertEqual(self.lookup(self.artist)["xp"], 6)
        self.assertEqual(self.lookup(self.other)["seconds"], 120)
        for method in ("POST", "DELETE"):
            tag = self.revision()
            self.assertEqual(self.request(method, "/v1/credits", artists=credits if method == "POST" else None)[0], 204)
            self.assertEqual(self.request("PUT", "/v2/credits", artists=credits, tag=tag)[0], 412)
        self.assertEqual(self.lookup(self.artist)["seconds"], 300)

    def test_rollback_preserves_credits_and_revision(self):
        self.request("POST", "/v1/credits", artists={self.artist: 120})
        tag = self.revision()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TRIGGER outage BEFORE INSERT ON credit BEGIN SELECT RAISE(ABORT,'unavailable'); END")
        self.assertEqual(self.request("PUT", "/v2/credits", artists={self.other: 90}, tag=tag)[0], 503)
        self.assertEqual(self.lookup(self.artist)["seconds"], 120)
        self.assertEqual(self.revision(), tag)

    def test_client_replacement_does_not_fall_back_or_retry(self):
        with patch("requests.Session") as session, patch.object(listening_xp, "totals") as totals:
            ledger = MagicMock(partial=False)
            client = session.return_value.__enter__.return_value
            prepare = client.post.return_value.__enter__.return_value
            prepare.status_code = 204
            prepare.headers = {"ETag": "*"}
            with self.assertRaises(ValueError):
                listening_xp.contribute(ledger)
            client.put.assert_not_called()
            totals.assert_not_called()
            prepare.headers = {"ETag": self.revision()}
            answer = client.put.return_value.__enter__.return_value
            answer.status_code = 412
            totals.return_value = {self.artist: 60}
            ledger.partial = True
            with self.assertRaisesRegex(ValueError, "lost listening counters"):
                listening_xp.contribute(ledger)
            client.put.assert_not_called()
            ledger.partial = False
            with self.assertRaisesRegex(ValueError, "changed"):
                listening_xp.contribute(ledger)
            client.put.assert_called_once()
            self.assertEqual(client.put.call_args.kwargs["headers"]["If-Match"], prepare.headers["ETag"])
            self.assertFalse(client.put.call_args.kwargs["allow_redirects"])
            answer.status_code = 204
            self.assertIn("Replaced", listening_xp.contribute(ledger))
            del os.environ["MARIANA_XP_SYNC"]
            self.assertIn("Shared", listening_xp.contribute(ledger))
            self.assertEqual(client.post.call_args.args[0], "https://ledger.example.test/v1/credits")

    def test_shared_chart_aggregates_limits_and_forgets_withdrawn_seconds(self):
        route = "/v2/artists"
        self.assertEqual(self.request("GET", route)[2], {"version": 2, "artists": []})
        self.assertEqual(self.request("POST", route)[0], 404)
        self.assertEqual(self.request("GET", route, artists={})[0], 400)
        scores = {str(uuid4()): 1 for _ in range(25)}
        for user in (0, 1):
            self.request("POST", "/v1/credits", user=user, artists={**scores, self.artist: 30})
        self.request("POST", "/v1/credits", artists={self.artist: 30})
        status, _, data = self.request("GET", route)
        self.assertEqual(status, 200)
        self.assertEqual(listening_xp._verified_leaders(data),
                         [(self.artist, 60), *((k, 2) for k in sorted(scores)[:19])])
        self.assertNotIn("profile", str(data))
        self.request("DELETE", "/v1/credits")
        self.assertEqual(self.request("GET", route)[2]["artists"][0]["seconds"], 30)

    def test_leader_reader_no_unauthorized_redirect_or_untrusted_label(self):
        ledger = MagicMock()
        identity = {"metadata": {"musicbrainz": {"artist-credit": [
            {"artist": {"id": self.artist, "name": "Example"}}
        ]}}}
        ledger.database.fetchall.return_value = [{"identity_json": json.dumps(identity)}]
        with patch("requests.Session") as factory:
            client = factory.return_value.__enter__.return_value
            reply = client.get.return_value.__enter__.return_value
            reply.status_code = 200
            row = {"artist": self.artist, "seconds": 120, "name": "Forged"}
            for entries in ([row] * 21, [row, row], [None], [dict(row, seconds=False)],
                            [dict(row, artist="invalid")], [row, dict(row, artist=self.other, seconds=300)]):
                reply.iter_content.return_value = [json.dumps({"version": 2, "artists": entries}).encode()]
                with self.assertRaises(ValueError):
                    listening_xp.leaders(ledger)
            for raw in (b"x" * 8193, b"{}", b"false", b"{"):
                reply.iter_content.return_value = [raw]
                with self.assertRaises(ValueError):
                    listening_xp.leaders(ledger)
            reply.iter_content.return_value = [json.dumps({"version": 2, "artists": [row]}).encode()]
            text = listening_xp.leaders(ledger)
            self.assertIn("1. Example", text)
            self.assertNotIn("Forged", text)
            self.assertIn("2 XP", text)
            self.assertFalse(client.get.call_args.kwargs["allow_redirects"])
            self.assertEqual(client.get.call_args.args, ("https://ledger.example.test/v2/artists",))
            reply.status_code = 302
            with self.assertRaises(ValueError):
                listening_xp.leaders(ledger)


class ContributorPolicyTests(TestCase):
    def setUp(self):
        shared = SharedCreditsTests()
        shared.setUp()
        self.addCleanup(shared.doCleanups)
        self.service = shared
        keys = [hashlib.sha256(k.encode()).hexdigest() for k in shared.users]
        self.owner = keys[0][:32]
        self.mirror = "c" * 40
        self.third = hashlib.sha256(self.mirror.encode()).hexdigest()
        self.policy = ",".join([*keys, self.third + "=" + self.owner])
        shared.users = (*shared.users, self.mirror)
        self.enterContext(patch.dict(os.environ, {"MARIANA_XP_KEYS": self.policy, "MARIANA_XP_MIN_PROFILES": "2"}))

    def test_mirrors_share_one_high_water_mark_and_privacy_cutoff(self):
        api = self.service
        for user, seconds in [(0, 100), (2, 90), (2, 110)]:
            self.assertEqual(api.request("POST", "/v1/credits", user=user, artists={api.artist: seconds})[0], 204)
            self.assertEqual(api.lookup(api.artist), api.lookup(api.other) | {"artist": api.artist})
            self.assertEqual(api.request("GET", "/v2/artists")[2]["artists"], [])
        self.assertEqual(api.request("POST", "/v1/credits", user=1, artists={api.artist: 10})[0], 204)
        self.assertEqual(api.lookup(api.artist), {"artist": api.artist, "seconds": 120, "xp": 2})
        self.assertEqual(api.request("GET", "/v2/artists")[2]["artists"], [{"artist": api.artist, "seconds": 120}])
        tag = api.revision()
        self.assertEqual(api.request("DELETE", "/v1/credits", user=2)[0], 204)
        self.assertEqual(api.request("PUT", "/v2/credits", artists={api.artist: 130}, tag=tag)[0], 412)
        self.assertEqual(api.lookup(api.artist)["seconds"], 0)
        os.environ["MARIANA_XP_MIN_PROFILES"] = "1"
        self.assertEqual(api.lookup(api.artist)["seconds"], 10)

    def test_revocation_rotation_and_malformed_policies(self):
        api = self.service
        self.assertEqual(api.request("POST", "/v1/credits", artists={api.artist: 180})[0], 204)
        replacement = self.third + "=" + self.owner
        os.environ.update(MARIANA_XP_KEYS=replacement, MARIANA_XP_MIN_PROFILES="1")
        self.assertEqual(api.request("GET", "/v2/artists")[0], 403)
        self.assertEqual(api.request("GET", "/v2/artists", user=2)[2]["artists"][0]["seconds"], 180)
        for config in (replacement + ",", replacement + "," + self.third, self.third + "=", "broken"):
            os.environ["MARIANA_XP_KEYS"] = config
            self.assertEqual(api.request("GET", "/v2/artists", user=2)[0], 503)
        os.environ["MARIANA_XP_KEYS"] = self.policy
        for threshold in ("0", "-1", "1.5", "1000000", "x"):
            os.environ["MARIANA_XP_MIN_PROFILES"] = threshold
            self.assertEqual(api.request("GET", "/v2/artists")[0], 503)
