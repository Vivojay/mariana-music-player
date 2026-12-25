"""Script clients use the same worker and never feed pasted lines into a REPL."""

import io
import json
import unittest
from unittest.mock import Mock, patch

from mariana import api, cli


class TestBatch(unittest.TestCase):
    def test_numbered_results_stop_before_unsafe_commands(self):
        source = io.StringIO("live help\n\ncomplete f song --sort \nweb session --public\nlive help\n")
        with patch("sys.stdin", source), patch("sys.stdout", io.StringIO()) as output:
            self.assertEqual(cli.main(["--json", "--batch"]), 2)
        results = list(map(json.loads, output.getvalue().splitlines()))
        self.assertEqual([row["line"] for row in results], [1, 3, 4])
        self.assertEqual([row["ok"] for row in results], [True, True, False])

    def test_plain_commands(self):
        with patch("sys.stdin", io.StringIO("live help\n")), patch("sys.stdout", io.StringIO()) as output:
            self.assertEqual(cli.main(["--batch"]), 0)
        self.assertIn("live start", output.getvalue())

    def test_client_order_and_error_policy(self):
        client = Mock()
        client.execute.side_effect = [{"ok": False}, {"ok": False}, {"ok": True}]
        self.assertEqual(len(api.Client.execute_many(client, ["bad", "count"])), 1)
        results = api.Client.execute_many(client, ["bad", "count"], stop_on_error=False)
        self.assertEqual([r["ok"] for r in results], [False, True])
        with self.assertRaises(TypeError):
            api.Client.execute_many(client, "count")

    def test_additional_commands_are_session_scoped(self):
        cli._check(["fx", "racks"], False)
        cli._check(["fx", "inspect", "test"], False)
        for line in ("lyrics current", "playlist create Mix", "fx save test", "captions select 1", "fx pulse bank 3",
                     "fx replace 1 choir", "fx duplicate 2", "fx delete test confirm", "fx restore test"):
            cli._check(line.split(), True)
            with self.assertRaises(ValueError):
                cli._check(line.split(), False)
