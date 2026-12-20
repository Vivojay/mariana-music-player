"""Local SQLite tests for wall import boundaries and playback-derived entries."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from mariana import music_wall as wall
from mariana.database import MarianaDatabase


class MusicWallEdgeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.db = MarianaDatabase(self.root / "test.db")
        self.addCleanup(self.db.close)
        self.path = self.root / "snapshot.json"

    def command(self, *args, current=None):
        return wall.wall_command(self.db, list(args), current=current)

    def test_malformed_refresh_never_replaces_previous_posts(self):
        post = {"id": str(uuid4()), "kind": "track", "artist": "Band", "title": "Title",
                "body": "", "stars": 0, "created": 123}
        profile = str(uuid4())
        saved = {"format": "mariana.wall.v2", "id": profile, "name": "Guest", "posts": [post]}
        self.path.write_text(json.dumps(saved), encoding="utf-8")
        self.command("import", str(self.path))
        for update in (
            {"format": "unknown"}, {"posts": [post, post]}, {"posts": [{}]},
            {"posts": [{**post, "artist": 12}]}, {"posts": [{**post, "kind": "unknown"}]},
            {"posts": [{**post, "kind": "article", "body": None}]},
            {"posts": [{**post, "created": True}]},
        ):
            self.path.write_text(json.dumps({**saved, **update}), encoding="utf-8")
            with self.subTest(update=update), self.assertRaises(ValueError):
                self.command("import", str(self.path))
            self.assertIn("Band Title", self.command("list", profile))
        with self.assertRaisesRegex(ValueError, "No matching"):
            self.command("delete", post["id"])
        self.assertIn("Band Title", self.command("list", profile))

    def test_size_limits_and_failed_writes_leave_no_partial_export(self):
        self.path.write_bytes(b"oversize")
        with patch.object(wall, "MAX_BYTES", 3):
            with self.assertRaisesRegex(ValueError, "too large"):
                self.command("import", str(self.path))
            self.path.unlink()
            with self.assertRaisesRegex(ValueError, "size limit"):
                self.command("export", str(self.path))
        with patch.object(wall.os, "fsync", side_effect=OSError()), self.assertRaises(OSError):
            self.command("export", str(self.path))
        self.assertFalse(self.path.exists())

    def test_current_track_requires_credit_and_ambiguous_titles_are_excluded_from_quiz(self):
        self.assertIn("wall listen", self.command())
        self.assertIn("Listener", self.command("profile"))
        with self.assertRaisesRegex(ValueError, "artist and title"):
            self.command("listen", "current", current=SimpleNamespace(title="Single", artist=None))
        result = self.command("listen", "current", current=SimpleNamespace(title="Single", artist="First"))
        self.command("listen", "Second", "single")
        with self.assertRaisesRegex(ValueError, "quiz first"):
            self.command("answer", "First")
        self.assertIn("unlock", self.command("quiz"))
        post_id = result.split("[")[1].split("]")[0]
        self.command("delete", post_id)
        self.assertIn("single", self.command("quiz"))
        with patch.object(wall, "MAX_POSTS", 1), self.assertRaisesRegex(ValueError, "Wall is full"):
            self.command("add", "track", "Another", "Title")
        with self.assertRaisesRegex(ValueError, "wall profile"):
            self.command("unknown")

    def test_history_orders_catalogued_starts_and_excludes_resumes(self):
        with self.db.transaction() as conn:
            conn.execute("""INSERT INTO media_items(stable_id, source, original_uri, title, capabilities_json,
                            resolver_json, provenance, updated_at) VALUES ('song','url','stream','Title','{}','{}','test',0)""")
            conn.executemany("""INSERT INTO playback_events(event_id, occurred_at, stable_id, session_id, action,
                                origin, position_seconds, play_kind) VALUES (?, ?, 'song','s','play','native',0,?)""",
                             [("first", 0, "start"), ("second", 3600, "start"), ("third", 7200, "resume")])
        self.assertEqual(self.command("history").splitlines(), [
            "1970-01-01 01:00 UTC · Unknown artist · Title",
            "1970-01-01 00:00 UTC · Unknown artist · Title",
        ])
