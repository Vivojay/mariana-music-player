"""Exercise the opt-in host client and private WSGI service together, offline."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing, nullcontext
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

import requests

from mariana import listening_xp
from mariana.database import MarianaDatabase
from mariana.stream_engagement import StreamEngagement
from tools.artist_service import application
from tools.artist_totals import HistoryConflict, ingest


class PlaySyncTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = str(self.root / "shared.sqlite")
        self.artist, self.guest = str(uuid4()), str(uuid4())
        self.keys = ["a" * 48, "b" * 48, "c" * 48]
        self.owner, self.other = uuid4().hex, uuid4().hex
        self.origin = "https://private.example.test"
        digests = [hashlib.sha256(key.encode()).hexdigest() for key in self.keys]
        self.enterContext(patch.dict(os.environ, {
            "MARIANA_XP_KEYS": f"{digests[0]}={self.owner},{digests[1]}={self.owner},{digests[2]}={self.other}",
            "MARIANA_XP_PLAY_OWNERS": self.owner,
            "MARIANA_XP_DATABASE": self.db,
            "MARIANA_XP_MIN_PROFILES": "1",
            "MARIANA_XP_TOKEN": self.keys[0],
            "MARIANA_XP_ORIGIN": self.origin,
        }))
        self.client = Mock()
        self.client.post.side_effect = self.transport("POST")
        self.client.get.side_effect = self.transport("GET")
        self.client.put.side_effect = self.transport("PUT")
        self.client.delete.side_effect = self.transport("DELETE")
        self.enterContext(patch("requests.Session", side_effect=lambda: nullcontext(self.client)))

    def request(self, path, method="GET", *, payload=None, tag="", token=None, **environ):
        wire = b"" if payload is None else payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        response = Mock()
        body, = application({
            "HTTP_AUTHORIZATION": "Bearer " + (token or os.environ["MARIANA_XP_TOKEN"]),
            "REQUEST_METHOD": method, "PATH_INFO": path, "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(wire)), "wsgi.input": BytesIO(wire), "HTTP_IF_MATCH": tag, **environ,
        }, response)
        status, headers = response.call_args.args
        headers = dict(headers)
        self.assertEqual(headers["Cache-Control"], "no-store")
        return int(status[:3]), headers.get("ETag"), body

    def test_artist_count_includes_rows_beyond_the_local_display_limit(self):
        identity = json.dumps({"metadata": {"musicbrainz": {"artist-credit": [
            {"artist": {"name": "Identified", "id": self.artist}},
        ]}}})
        rows = [{"artist": f"Artist {n}", "seconds": 60, "plays": 1, "identity_json": None} for n in range(52)]
        rows.append({"artist": "Identified", "seconds": 10, "plays": 1, "identity_json": identity})
        result = listening_xp._summarize(rows, False)
        self.assertEqual((result["artistCount"], result["identifiedArtistCount"]), (53, 1))
        self.assertEqual(len(result["artists"]), 50)
        self.assertEqual((result["seconds"], result["xp"]), (3130, 52))
        self.assertEqual(listening_xp._summarize(rows, False, export=True), {self.artist: 10})

    def test_fractional_credit_does_not_round_up_unidentified_time(self):
        identity = json.dumps({"metadata": {"musicbrainz": {"artist-credit": [
            {"artist": {"name": "One", "id": self.artist}}, {"artist": {"name": "Two", "id": self.guest}},
        ]}}})
        rows = [{"artist": "Local", "seconds": 59.75, "plays": 1, "identity_json": value}
                for value in (identity, None)]
        report = listening_xp._summarize(rows, False)
        self.assertEqual((report["seconds"], report["xp"]), (119, 1))
        self.assertEqual((report["collaborationPlays"], report["collaborationSeconds"]), (1, 59))
        one = {"artist": {"name": "One", "id": self.artist}}
        duplicate = json.dumps({"metadata": {"musicbrainz": {"artist-credit": [one, one]}}})
        same = listening_xp._summarize([{**rows[0], "identity_json": duplicate}], False)
        self.assertEqual((same["collaborationPlays"], same["collaborationSeconds"]), (0, 0))
        self.assertEqual((report["identifiedSeconds"], report["unidentifiedSeconds"]), (59, 59))
        self.assertEqual(listening_xp._summarize(rows, False, export=True), {self.artist: 59, self.guest: 59})

    def transport(self, method):
        def send(url, *, headers, allow_redirects, timeout, stream, data=None):
            self.assertTrue(url.startswith(self.origin + "/"))
            self.assertFalse(allow_redirects)
            self.assertFalse(self.client.trust_env)
            self.assertEqual(timeout, (3, 8))
            self.assertTrue(stream)
            if data:
                self.assertEqual(headers["Content-Type"], "application/json")
            status, tag, body = self.request(url.removeprefix(self.origin), method, payload=data,
                                             tag=headers.get("If-Match", ""),
                                             token=headers["Authorization"].removeprefix("Bearer "))
            return nullcontext(SimpleNamespace(status_code=status, headers={"ETag": tag} if tag else {},
                                               iter_content=Mock(return_value=[body])))
        return send

    def ledger(self):
        db = self.enterContext(closing(MarianaDatabase(self.root / uuid4().hex)))
        ledger = StreamEngagement(db, 48000, background=False)
        self.addCleanup(ledger.close)
        return ledger

    def identify(self, ledger, *credits):
        info = {"metadata": {"musicbrainz": {"artist-credit": [
            {"artist": {"id": artist, "name": "Private name"}} for artist in credits
        ]}}}
        with ledger.database.transaction() as db:
            db.execute("INSERT OR REPLACE INTO track_identities(stable_id,identity_json,updated_at) VALUES(?,?,1)",
                       ("local-secret", json.dumps(info)))

    def test_artist_play_counts_do_not_multiply_duplicate_credits_or_change_exports(self):
        def recording(artists, plays, seconds):
            credits = [{"artist": {"id": key, "name": "Artist"}} for key in artists]
            return {"plays": plays, "seconds": seconds, "artist": "Guest",
                    "identity_json": json.dumps({"metadata": {"musicbrainz": {"artist-credit": credits}}})}

        rows = [recording([self.artist, self.artist, self.guest], 3, 121),
                recording([self.artist], 2, 60), recording([], 4, 40)]
        totals = listening_xp._summarize(rows, False)
        self.assertEqual((totals["plays"], totals["seconds"]), (9, 221))
        self.assertEqual([(a["plays"], a["collaborationPlays"], a["xp"]) for a in totals["artists"]],
                         [(5, 3, 3), (3, 3, 2), (4, 0, 0)])
        self.assertEqual(listening_xp._summarize(rows, False, export=True), {self.artist: 181, self.guest: 121})

    def test_rolling_play_start_windows_credit_each_collaborator_once(self):
        ledger = self.ledger()
        self.identify(ledger, self.artist, self.artist, self.guest)
        now = 4_000_000
        for index, age in enumerate((0, 86400, 86401, 7 * 86400, 7 * 86400 + 1, 30 * 86400, 30 * 86400 + 1, -1)):
            with patch("mariana.stream_engagement.time.time", return_value=now - age):
                ledger.submit("local-secret", str(index), 60 * 48000)
        with patch("mariana.listening_xp.time.time", return_value=now):
            result = listening_xp.totals(ledger, periods=True)
        for group, count in ((result, 8), (result["periods"]["1d"], 2), (result["periods"]["7d"], 4),
                             (result["periods"]["30d"], 6)):
            self.assertEqual(group["xp"], count)
            self.assertEqual(group["plays"], count)
            self.assertEqual(group["identifiedSeconds"], 60 * count)
            self.assertEqual([(item["plays"], item["collaborationPlays"]) for item in group["artists"]],
                             [(count, count), (count, count)])
            self.assertEqual([item["xp"] for item in group["artists"]], [count, count])
        self.assertEqual(listening_xp.totals(ledger, periods=True, export=True), {self.artist: 480, self.guest: 480})
        self.assertEqual(self.client.post.call_count, 0)

    def total(self, artist):
        return json.loads(self.request("/v1/artists/" + artist)[2])["seconds"]

    def revision(self):
        status, tag, _ = self.request("/v3/plays/revision", "POST")
        self.assertEqual(status, 204)
        return tag

    def put(self, tag, *plays, **extra):
        return self.request("/v3/plays", "PUT", tag=tag, payload={"version": 3, "plays": plays, **extra})

    def test_offline_device_merge_mirror_replay_and_private_summary(self):
        first, second = self.ledger(), self.ledger()
        for ledger in (first, second):
            self.identify(ledger, self.artist, self.guest, self.artist)
            ledger.submit("local-secret", "copied-play", 48000 * 30)
        first.submit("local-secret", "first-extra", 48000 * 15)
        second.submit("local-secret", "second-extra", 48000 * 15)
        first.submit("unknown", "my-uncredited-track", 48000 * 60)
        self.assertIn("3 plays", listening_xp.preview_plays(first))
        self.client.post.assert_not_called()
        for ledger, user in [(first, 0), (second, 1), (first, 0), (second, 1)]:
            os.environ["MARIANA_XP_TOKEN"] = self.keys[user]
            self.assertIn("Synced", listening_xp.share_plays(ledger))
        self.assertEqual(listening_xp.shared_xp(), "Shared profile · 4 plays · 0.03 h · 2 XP")
        self.assertEqual(self.total(self.artist), 60)
        self.assertEqual(self.total(self.guest), 60)
        report = listening_xp.totals(first)
        self.assertEqual(report["seconds"], 105)
        self.assertEqual((report["plays"], report["identifiedPlays"], report["identifiedSeconds"]), (3, 2, 45))
        self.assertFalse(report["partial"])
        for call in self.client.put.call_args_list:
            wire = call.kwargs["data"]
            for private in (b"Private name", b"local-secret", b"copied-play", b"extra", b"unknown",
                            b"timestamp", b"started", self.owner.encode()):
                self.assertNotIn(private, wire)
        self.assertEqual(self.request("/v3/profile", token=self.keys[2])[0], 403)
        os.environ["MARIANA_XP_PLAY_OWNERS"] += "," + self.other
        os.environ["MARIANA_XP_TOKEN"] = self.keys[2]
        self.assertIn("0 plays", listening_xp.shared_xp())
        os.environ["MARIANA_XP_MIN_PROFILES"] = "2"
        self.assertEqual(self.total(self.artist), 0)
        listening_xp.share_plays(second)
        self.assertEqual(self.total(self.artist), 105)

    def test_decoded_frames_keep_fractional_track_boundaries_exact(self):
        ledger = self.ledger()
        self.identify(ledger, self.artist)
        # Rounding these durations independently to microseconds would lose one XP.
        for i, frames in enumerate((48_000 * 59 + 16_000, 16_000, 15_999)):
            ledger.submit("local-secret", str(i), frames)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 59)
        ledger.submit("local-secret", "2", 1)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 60)
        self.assertIn("1 XP", listening_xp.shared_xp())
        self.assertEqual(listening_xp.totals(ledger)["xp"], 1)
        with patch.object(ledger, "rate", 44100), self.assertRaisesRegex(ValueError, "48 kHz"):
            listening_xp.preview_plays(ledger)

    def test_subsecond_credit_late_identification_and_stale_metadata(self):
        ledger = self.ledger()
        ledger.submit("local-secret", "play", 48000 * 59 + 24000)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 0)
        self.identify(ledger, self.artist)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 59)
        ledger.submit("local-secret", "play", 23999)
        listening_xp.share_plays(ledger)
        self.assertIn("0 XP", listening_xp.shared_xp())
        ledger.submit("local-secret", "other", 1)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 60)
        self.assertIn("1 XP", listening_xp.shared_xp())
        self.identify(ledger)
        ledger.submit("local-secret", "play", 48000)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 61)
        self.identify(ledger, self.guest)
        with self.assertRaisesRegex(ValueError, "conflict"):
            listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 61)
        self.assertEqual(self.total(self.guest), 0)

    def test_withdrawal_rejects_delayed_batch_and_removes_all_play_rows(self):
        ledger = self.ledger()
        self.identify(ledger, self.artist)
        ledger.submit("local-secret", "play", 48000)
        listening_xp.share_plays(ledger)
        tag = self.revision()
        os.environ["MARIANA_XP_TOKEN"] = self.keys[1]
        listening_xp.withdraw()
        listening_xp.withdraw()
        self.assertEqual(self.put(tag, {"id": uuid4().hex, "artists": [], "frames": 100})[0], 412)
        with closing(sqlite3.connect(self.db)) as db:
            for table in ("credit", "credit_revision", "xp_duration", "xp_play"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        self.assertEqual(listening_xp.totals(ledger)["seconds"], 1)
        self.assertEqual(self.total(self.artist), 0)

    def test_old_snapshots_cannot_stack_with_plays(self):
        os.environ["MARIANA_XP_PLAY_OWNERS"] = ""
        old = {"version": 1, "artists": {self.artist: 60}}
        self.assertEqual(self.request("/v1/credits", "POST", payload=old)[0], 204)
        os.environ["MARIANA_XP_PLAY_OWNERS"] = self.owner
        play = {"id": uuid4().hex, "artists": [self.artist], "frames": 48_000}
        self.assertEqual(self.request("/v3/plays/revision", "POST")[0], 409)
        self.assertEqual(self.request("/v3/profile")[0], 409)
        legacy_tag = self.request("/v2/credits/revision", "POST")[1]
        self.assertEqual(self.put(legacy_tag, play)[0], 409)
        self.assertEqual(self.total(self.artist), 60)
        listening_xp.withdraw()
        self.assertEqual(self.put(self.revision(), play)[0], 204)
        self.assertEqual(self.request("/v1/credits", "POST", payload=old)[0], 409)
        os.environ["MARIANA_XP_PLAY_OWNERS"] = ""
        self.assertEqual(self.request("/v1/credits", "POST", payload=old)[0], 409)
        legacy_tag = self.request("/v2/credits/revision", "POST")[1]
        with closing(sqlite3.connect(self.db)) as db, self.assertRaises(HistoryConflict):
            ingest(db, {**old, "profile": self.owner}, expected_revision=legacy_tag[1:-1])
        self.assertEqual(self.total(self.artist), 1)

    def test_concurrent_writes_and_conflicts_are_atomic(self):
        ticket = self.revision()
        a = {"id": uuid4().hex, "artists": [self.artist], "frames": 48_000}
        b = dict(a, id=uuid4().hex)
        code, next_ticket, _ = self.put(ticket, a)
        self.assertEqual(code, 204)
        self.assertNotEqual(ticket, next_ticket)
        self.assertEqual(self.put(ticket, b)[0], 412)
        self.assertEqual(self.put(next_ticket, b, dict(a, artists=[self.guest]))[0], 409)
        self.assertEqual(self.revision(), next_ticket)
        self.assertEqual(self.total(self.artist), 1)
        self.assertEqual(self.put(next_ticket, b)[0], 204)
        self.assertEqual(self.total(self.artist), 2)
        ticket = self.revision()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TRIGGER outage BEFORE INSERT ON credit BEGIN SELECT RAISE(ABORT,'offline'); END")
        self.assertEqual(self.put(ticket, dict(a, frames=240_000))[0], 503)
        self.assertEqual(self.revision(), ticket)
        self.assertEqual(self.total(self.artist), 2)
        self.assertEqual(json.loads(self.request("/v3/profile")[2])["seconds"], 2)

    def test_explicit_owner_opt_in_and_no_remote_fallback(self):
        ledger = self.ledger()
        ledger.submit("local-secret", "play", 48000)
        for setting in ("", self.other, "invalid"):
            os.environ["MARIANA_XP_PLAY_OWNERS"] = setting
            with self.assertRaises(ValueError):
                listening_xp.share_plays(ledger)
            self.client.put.assert_not_called()
        self.assertEqual(self.request("/v3/profile")[0], 503)
        os.environ["MARIANA_XP_PLAY_OWNERS"] = self.owner
        os.environ["MARIANA_XP_KEYS"] = os.environ["MARIANA_XP_KEYS"].split(",")[1]
        self.assertEqual(self.request("/v3/plays/revision", "POST")[0], 403)
        self.assertEqual(self.request("/v3/profile", token=self.keys[1])[0], 200)

    def test_malformed_plays_and_invalid_headers_are_rejected(self):
        tag = self.revision()
        item = {"id": uuid4().hex, "frames": 2_880_000, "artists": [self.artist]}
        self.assertEqual(self.put("", item)[0], 428)
        self.assertEqual(self.put(tag, item, profile="client")[0], 400)
        for bad in (True, {}, dict(item, id="local"), dict(item, artists=[None]), dict(item, label="private"),
                    dict(item, frames=True), dict(item, frames=0), dict(item, frames=2**32 * 48_000),
                    dict(item, artists=[self.artist] * 2), dict(item, artists="id"), dict(item, artists=[self.guest] * 257)):
            self.assertEqual(self.put(tag, bad)[0], 400)
        self.assertEqual(self.put(tag, item, item)[0], 400)
        self.assertEqual(self.put(tag, *([item] * 1001))[0], 400)
        for raw in (b'{"version":3,"version":3,"plays":[]}', b'{"version":3.0,"plays":[]}', b"[]"):
            self.assertEqual(self.request("/v3/plays", "PUT", tag=tag, payload=raw)[0], 400)
        for extra in ({"CONTENT_LENGTH": "4"}, {"HTTP_TRANSFER_ENCODING": "chunked"}, {"QUERY_STRING": "a=b"}):
            self.assertEqual(self.request("/v3/profile", **extra)[0], 400)
        self.assertEqual(self.revision(), tag)
        self.assertEqual(self.put(tag, item)[0], 204)

    def test_incomplete_or_ambiguous_local_history_is_blocked(self):
        ledger = self.ledger()
        with self.assertRaisesRegex(ValueError, "No decoded"):
            listening_xp.preview_plays(ledger)
        ledger.submit("track", "ambiguous", 48000)
        ledger.submit("another", "ambiguous", 48000)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            listening_xp.share_plays(ledger)
        with patch.object(ledger, "flush", return_value=False), self.assertRaisesRegex(ValueError, "incomplete"):
            listening_xp.preview_plays(ledger)
        self.client.put.assert_not_called()

    def test_independent_batch_failure_keeps_prior_receipt_and_allows_manual_replay(self):
        ledger = self.ledger()
        for i in range(1001):
            ledger.submit("song", str(i), 48000)
        delivered = self.transport("PUT")

        def interrupt(url, **options):
            if self.client.put.call_count == 2:
                raise requests.Timeout
            return delivered(url, **options)

        self.client.put.side_effect = interrupt
        with self.assertRaisesRegex(ValueError, "interrupted"):
            listening_xp.share_plays(ledger)
        self.assertIn("1000 plays", listening_xp.shared_xp())
        self.client.put.side_effect = delivered
        listening_xp.share_plays(ledger)
        self.assertIn("1001 plays", listening_xp.shared_xp())

    def test_individual_and_aggregate_limits_preserve_the_prior_history(self):
        tag = self.revision()
        item = {"id": uuid4().hex, "frames": 2**32 * 48_000 - 1, "artists": []}
        code, fresh, _ = self.put(tag, item)
        self.assertEqual(code, 204)
        self.assertEqual(self.put(fresh, dict(item, id=uuid4().hex, frames=1))[0], 400)
        self.assertEqual(self.revision(), fresh)
        self.assertEqual(json.loads(self.request("/v3/profile")[2])["plays"], 1)

    def test_multiple_batches_continue_with_next_tag_and_aggregate_once(self):
        ledger = self.ledger()
        self.identify(ledger, self.artist)
        for i in range(1001):
            ledger.submit("local-secret", str(i), 48000)
        self.assertIn("1001 plays in 2 batches", listening_xp.preview_plays(ledger))
        self.assertIn("1001 plays", listening_xp.share_plays(ledger))
        first, second = self.client.put.call_args_list
        self.assertNotEqual(first.kwargs["headers"]["If-Match"], second.kwargs["headers"]["If-Match"])
        self.assertLessEqual(len(first.kwargs["data"]), 2_000_000)
        self.assertEqual(self.total(self.artist), 1001)
        listening_xp.share_plays(ledger)
        self.assertEqual(self.total(self.artist), 1001)

    def test_client_stops_on_stale_data_redirects_and_bad_replies(self):
        ledger = self.ledger()
        ledger.submit("local-secret", "play", 48000)
        for code, error in ((302, "Unconfirmed"), (412, "changed"), (204, "Unconfirmed")):
            self.client.put.side_effect = [nullcontext(SimpleNamespace(status_code=code, headers={}))]
            with self.assertRaisesRegex(ValueError, error):
                listening_xp.share_plays(ledger)
        self.client.put.side_effect = requests.RequestException("error")
        with self.assertRaisesRegex(ValueError, "interrupted"):
            listening_xp.share_plays(ledger)
        for response in (b"{}", b"x" * 1025, b"false", b'{"version":3,"plays":1,"seconds":true}'):
            self.client.get.side_effect = [nullcontext(SimpleNamespace(status_code=200,
                                                                       iter_content=Mock(return_value=[response])))]
            with self.assertRaises(ValueError):
                listening_xp.shared_xp()
        self.client.get.side_effect = [nullcontext(SimpleNamespace(status_code=302))]
        with self.assertRaises(ValueError):
            listening_xp.shared_xp()
