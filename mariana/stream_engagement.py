"""Local per-stream listening time, measured in decoded output frames."""
from __future__ import annotations

import sqlite3
import threading
import time
from collections import deque
from datetime import datetime


class StreamEngagement:
    """The audio callback only appends small counters. SQLite runs off the mixer."""

    PAGE = 20

    def __init__(self, database, sample_rate, *, background=True):
        self.database = database
        self.rate = sample_rate
        self._queue = deque(maxlen=32768)
        self._lock = threading.Lock()
        self._pending = {}
        self._stop = threading.Event()
        self._thread = None
        self._overflow = False
        self._schema = False
        if background:
            self._thread = threading.Thread(target=self._worker, daemon=True, name="mariana-stream-time")
            self._thread.start()

    def submit(self, media_id, session_id, frames):
        if self._stop.is_set() or not media_id or not session_id or frames < 0:
            return
        if len(self._queue) == self._queue.maxlen:
            self._overflow = True
        self._queue.append((media_id, session_id, frames, time.time()))

    def _worker(self):
        while not self._stop.wait(2):
            if self._queue or self._pending:
                self.flush()
        self.flush()

    def flush(self):
        with self._lock:
            for _ in range(len(self._queue)):
                media, session, frames, when = self._queue.popleft()
                key = (media, session)
                if key not in self._pending:
                    self._pending[key] = [when, 0]
                self._pending[key][1] += frames
            if not self._pending and self._schema:
                return True
            try:
                with self.database.transaction() as db:
                    if not self._schema:
                        db.execute("""CREATE TABLE IF NOT EXISTS stream_engagement (
                            stable_id TEXT NOT NULL, occurrence TEXT NOT NULL,
                            started REAL NOT NULL, seconds REAL NOT NULL CHECK(seconds >= 0),
                            PRIMARY KEY(stable_id, occurrence))""")
                        db.execute("CREATE INDEX IF NOT EXISTS stream_by_time "
                                   "ON stream_engagement(stable_id, started DESC)")
                    db.executemany(
                        "INSERT INTO stream_engagement(stable_id, occurrence, started, seconds) VALUES(?,?,?,?) "
                        "ON CONFLICT(stable_id, occurrence) DO UPDATE SET seconds=seconds+excluded.seconds",
                        [(key[0], key[1], when, frames / self.rate)
                         for key, (when, frames) in self._pending.items()],
                    )
            except sqlite3.Error:
                # Retain deltas across transient database contention.
                while len(self._pending) > 4096:
                    self._overflow = True
                    del self._pending[next(iter(self._pending))]
                return False
            self._schema = True
            self._pending.clear()
            return True

    @property
    def partial(self) -> bool:
        """Some counters have been discarded in this process."""
        return self._overflow

    def page(self, media_id, offset=0):
        if not media_id or type(offset) is not int or not 0 <= offset <= 100_000_000:
            raise ValueError("Invalid stream history request.")
        if not self.flush():
            raise ValueError("Listening time could not be saved. Try again shortly.")
        totals = self.database.fetchone(
            "SELECT COUNT(*) AS count, COALESCE(SUM(seconds), 0) AS seconds "
            "FROM stream_engagement WHERE stable_id=?", (media_id,))
        rows = self.database.fetchall(
            "SELECT started, seconds FROM stream_engagement WHERE stable_id=? "
            "ORDER BY started DESC, rowid DESC LIMIT ? OFFSET ?", (media_id, self.PAGE, offset))
        return {"count": totals["count"], "seconds": round(totals["seconds"], 3),
                "partial": self.partial,
                "plays": [{"started": row["started"], "seconds": round(row["seconds"], 3)} for row in rows]}

    def close(self):
        self._stop.set()
        if self._thread:
            self._thread.join(1.5)
            return not self._thread.is_alive() and not self._pending
        return self.flush()


def duration_label(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def describe_streams(ledger, arguments, current, library):
    if len(arguments) > 2:
        raise ValueError("Use streams [current or library number] [page].")
    ref = arguments[0].casefold() if arguments else "current"
    page = arguments[1] if len(arguments) > 1 else "1"
    if not page.isdecimal() or not 1 <= int(page) <= 5_000_001 or (ref != "current" and not ref.isdecimal()):
        raise ValueError("Use streams [current or library number] [page].")
    media = current if ref == "current" else library(int(ref))
    if not media:
        raise ValueError("Play a recording or enter streams followed by its library number.")
    offset = (int(page) - 1) * ledger.PAGE
    result = ledger.page(media.stable_id, offset)
    yield f"{media.title or 'Recording'} · {result['count']} timed streams · {duration_label(result['seconds'])} total"
    if result['partial']:
        yield "Some listening time could not be counted."
    if not result["plays"]:
        yield "No timed streams on this page. Earlier plays have no recorded duration."
    for n, row in enumerate(result["plays"]):
        date = datetime.fromtimestamp(row["started"]).strftime("%Y-%m-%d %H:%M:%S")
        yield f"#{result['count'] - offset - n}   {date}   {duration_label(row['seconds'])}"
    if offset + len(result["plays"]) < result["count"]:
        yield f"Older streams · streams {ref} {int(page) + 1}"
