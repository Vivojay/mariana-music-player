"""Shared Mixxx probe lifecycle without opening an installed Mixxx application."""

import threading
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from mariana import studio_view


class MixxxProbeTests(TestCase):
    def test_both_waiters_receive_the_same_read_even_after_first_consumes_it(self):
        probe = studio_view._DeckProbe()
        arrived = threading.Barrier(3, timeout=4)
        release = threading.Event()
        original = studio_view._DeckRead.wait

        def observe(event, wait):
            arrived.wait()
            return original(event, wait)

        def snapshot():
            release.wait(4)
            return {"decks": [{"deck": 1, "playing": 1, "path": "private"}]}

        with (
            patch.object(studio_view, "state", side_effect=snapshot) as read,
            patch.object(studio_view._DeckRead, "wait", observe),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            requests = [pool.submit(probe.read, None, 4) for _ in range(2)]
            try:
                arrived.wait()
            finally:
                release.set()
            first, second = (request.result(timeout=5) for request in requests)
        self.assertEqual(first, second)
        self.assertTrue(first["decks"][0]["playing"])
        self.assertNotIn("private", str(first))
        read.assert_called_once_with()

    def test_failed_worker_creation_does_not_leave_an_unfinished_probe(self):
        probe = studio_view._DeckProbe()
        with patch("threading.Thread.start", side_effect=RuntimeError("unavailable")), self.assertRaises(RuntimeError):
            probe.read(None)
        self.assertIsNone(probe.ready)
        with patch.object(studio_view, "state", return_value={"decks": []}):
            self.assertEqual(probe.read(None, 3), {"decks": []})

    def test_previous_setup_generation_cannot_supply_live_telemetry(self):
        probe = studio_view._DeckProbe()
        old = studio_view._DeckRead(threading.Thread())
        old.snapshot = {"decks": [{"deck": 3}]}
        old.set()
        probe.ready = old
        with patch.object(studio_view, "state", return_value={"decks": [{"deck": 2}]}):
            self.assertEqual(probe.read(threading.Thread(), 3)["decks"][0]["deck"], 2)
