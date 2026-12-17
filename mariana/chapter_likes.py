"""Durable chapter preferences keyed by recording and source offset, independent of ratings."""
from dataclasses import replace
import math
import sqlite3
import threading
import time


class ChapterLikes:
    def __init__(self, database):
        self.db = database
        self._lock = threading.RLock()
        self._cache = None
        self._ready = False

    def _ensure(self):
        if self._ready:
            return
        with self.db.transaction() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS chapter_likes(
                media_id TEXT NOT NULL, start_ms INTEGER NOT NULL, liked_at REAL NOT NULL,
                PRIMARY KEY(media_id, start_ms))""")
        self._ready = True

    def decorate(self, status):
        if not status.media_id or not status.chapter_markers:
            return status
        with self._lock:
            now = time.monotonic()
            cached = self._cache
            if not cached or cached[0] != status.media_id or now >= cached[1]:
                try:
                    self._ensure()
                    rows = self.db.fetchall("SELECT start_ms FROM chapter_likes WHERE media_id=?", (status.media_id,))
                except sqlite3.Error:
                    # A locked or read-only profile must not take playback down.
                    return status
                cached = self._cache = status.media_id, now + 2, frozenset(row[0] for row in rows)
            liked = cached[2]
        if not liked:
            return status
        return replace(status, chapter_markers=[
            replace(m, liked=True) if round(m.start_time * 1000) in liked else m for m in status.chapter_markers
        ])

    def set(self, status, media_id, start, liked):
        if (not media_id or status.media_id != media_id or type(liked) is not bool
                or type(start) not in (float, int) or not 0 <= start <= 1e9 or not math.isfinite(start)
                or not any(m.start_time == start for m in status.chapter_markers)):
            raise ValueError("Select a chapter on the current recording.")
        key = media_id, round(start * 1000)
        with self._lock:
            self._ensure()
            with self.db.transaction() as conn:
                if liked:
                    conn.execute("INSERT OR IGNORE INTO chapter_likes VALUES (?,?,?)", (*key, time.time()))
                else:
                    conn.execute("DELETE FROM chapter_likes WHERE media_id=? AND start_ms=?", key)
            self._cache = None
