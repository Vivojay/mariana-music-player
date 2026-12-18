from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from mariana.database import MarianaDatabase
from mariana.playback_events import LocalPlaybackEvents
from mariana.stream_engagement import StreamEngagement, describe_streams


class StreamTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = MarianaDatabase(Path(temp.name) / "time.sqlite")
        self.addCleanup(self.db.close)
        self.ledger = StreamEngagement(self.db, 48000, background=False)
        self.addCleanup(self.ledger.close)

    def test_session_identity_and_persistence(self):
        add = self.ledger.submit
        add("song", "first", 0)
        add("song", "first", 48000 * 12)
        self.assertEqual(self.ledger.page("song")["seconds"], 12)
        # Changing media position adds no frames. More playback on the same
        # occurrence accumulates time independently of timestamp or rate.
        add("song", "first", 24000)
        add("other", "separate", 1440000)
        add("song", "repeat", 96000)
        self.ledger.close()
        reopened = StreamEngagement(self.db, 48000, background=False)
        result = reopened.page("song")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["seconds"], 14.5)
        self.assertEqual([x["seconds"] for x in result["plays"]], [2, 12.5])
        self.assertEqual(reopened.page("other")["seconds"], 30)
        self.assertEqual(reopened.page("unknown")["count"], 0)

    def test_pagination_and_commands(self):
        for i in range(23):
            self.ledger.submit("song", str(i), 48000)
        self.assertEqual(len(self.ledger.page("song")["plays"]), 20)
        self.assertEqual(len(self.ledger.page("song", 20)["plays"]), 3)
        with self.assertRaises(ValueError):
            self.ledger.page("song", True)
        item = SimpleNamespace(stable_id="song", title="Test")
        output = list(describe_streams(self.ledger, ["41", "2"], None, lambda i: item if i == 41 else None))
        self.assertIn("23 timed streams", output[0])
        self.assertIn("#1 ", output[-1])
        self.assertIn("0:23", next(describe_streams(self.ledger, [], item, None)))

    def test_deliberate_seeks_only(self):
        events = LocalPlaybackEvents(self.db, enabled=True)
        self.addCleanup(events.close)
        values = {"stable_id": "song", "session_id": "session"}
        events.capture(**values, action="play", origin="cli", play_kind="start", position_seconds=0)
        for i, origin in enumerate(("desktop", "web", "mini-player", "cli", "automatic", "recovery"), 1):
            self.assertTrue(events.capture(**values, action="seek", origin=origin,
                                           position_seconds=i, seek_to_seconds=i, seek_from_seconds=0))
        bins = events.aggregate("song", bin_seconds=1, seeks_only=True)
        self.assertEqual([b["start_seconds"] for b in bins], [1, 2, 3, 4])
