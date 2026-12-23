"""Aggregate trusted opt-in profile exports. Re-importing a snapshot cannot mint XP."""

import argparse
import json
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

# The standalone v3 service and host exchange exact 48 kHz decoded output frame counts.
_PLAY_RATE = 48_000


def prepare(db):
    db.execute("CREATE TABLE IF NOT EXISTS credit(profile TEXT, artist TEXT, seconds INTEGER, "
               "PRIMARY KEY(profile,artist))")
    db.execute("CREATE TABLE IF NOT EXISTS xp_window(owner TEXT PRIMARY KEY, start INTEGER, count INTEGER)")
    db.execute("CREATE INDEX IF NOT EXISTS credit_artists ON credit(artist)")
    db.execute("CREATE TABLE IF NOT EXISTS credit_revision(profile TEXT PRIMARY KEY, revision TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS xp_play(profile TEXT, play TEXT, frames INTEGER NOT NULL, "
               "artists TEXT NOT NULL, PRIMARY KEY(profile,play))")
    # An empty artist ID holds the owner's decoded time, once per occurrence.
    db.execute("CREATE TABLE IF NOT EXISTS xp_duration(profile TEXT, artist TEXT, frames INTEGER NOT NULL, "
               "PRIMARY KEY(profile,artist))")


def revision(db, profile, *, plays=False):
    """A single-use concurrency guard. Invalidate on any credit write or withdrawal."""
    with db:
        prepare(db)
        db.execute("INSERT OR IGNORE INTO credit_revision VALUES (?, ?)", (profile, secrets.token_hex(16)))
        if plays:
            _check_play_mode(db, profile)
        return db.execute("SELECT revision FROM credit_revision WHERE profile=?", (profile,)).fetchone()[0]


class StaleSnapshot(ValueError):
    """A competing write or withdrawal consumed this revision."""


class HistoryConflict(ValueError):
    """The two histories cannot be reconciled by increasing listening time."""


def _consume(db, profile, expected):
    cursor = db.execute("DELETE FROM credit_revision WHERE profile=? AND revision=?", (profile, expected))
    if cursor.rowcount != 1:
        raise StaleSnapshot("Contributor data changed")


def withdraw(db, profile):
    """All credentials for the same owner share this withdrawal boundary."""
    with db:
        prepare(db)
        db.execute("DELETE FROM credit_revision WHERE profile=?", (profile,))
        db.execute("DELETE FROM xp_window WHERE owner=?", (profile,))
        db.execute("DELETE FROM xp_duration WHERE profile=?", (profile,))
        db.execute("DELETE FROM xp_play WHERE profile=?", (profile,))
        db.execute("DELETE FROM credit WHERE profile=?", (profile,))


def _play_rows(data):
    if (not isinstance(data, dict) or set(data) != {"version", "plays"}
            or type(data["version"]) is not int or data["version"] != 3
            or not isinstance(data["plays"], list) or not 1 <= len(data["plays"]) <= 1000):
        raise ValueError("Invalid play batch")
    rows = {}
    for item in data["plays"]:
        if not isinstance(item, dict) or set(item) != {"id", "frames", "artists"}:
            raise ValueError("Invalid play")
        key, frames, artists = item["id"], item["frames"], item["artists"]
        if (not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key) or key in rows
                or type(frames) is not int or not 0 < frames < 2**32 * _PLAY_RATE
                or not isinstance(artists, list) or len(artists) > 256
                or any(not isinstance(artist, str) or str(UUID(artist)) != artist for artist in artists)
                or len(set(artists)) != len(artists)):
            raise ValueError("Invalid play data")
        rows[key] = frames, sorted(artists)
    return rows


def _check_play_mode(db, profile):
    if (not db.execute("SELECT 1 FROM xp_play WHERE profile=? LIMIT 1", (profile,)).fetchone()
            and db.execute("SELECT 1 FROM credit WHERE profile=? LIMIT 1", (profile,)).fetchone()):
        raise HistoryConflict("Aggregate snapshots have no play identities")


class PlayLimitExceeded(ValueError):
    """An opt-in server limit would be exceeded by this batch."""


def merge_plays(db, profile, data, expected, *, max_plays=None, max_play_seconds=None, max_total_seconds=None):
    """Merge a device batch atomically. Consuming the ETag first serializes writers."""
    rows = _play_rows(data)
    with db:
        prepare(db)
        _consume(db, profile, expected)
        _check_play_mode(db, profile)
        # Check inside the revision transaction. Mirrored retries use no new
        # slots, and a rejected batch must not consume the owner's revision.
        remaining = None
        if max_plays is not None:
            count = db.execute("SELECT COUNT(*) FROM xp_play WHERE profile=?", (profile,)).fetchone()[0]
            remaining = max_plays - count
        changes = {"": 0}
        for key, (frames, artists) in rows.items():
            old = db.execute("SELECT frames,artists FROM xp_play WHERE profile=? AND play=?", (profile, key)).fetchone()
            before, prior = (old[0], json.loads(old[1])) if old else (0, [])
            if artists and prior and artists != prior:
                raise HistoryConflict("Identified credits changed on another device")
            if old is None and remaining is not None:
                if remaining <= 0:
                    raise PlayLimitExceeded("Play count limit")
                remaining -= 1
            if max_play_seconds is not None and frames > max_play_seconds * _PLAY_RATE and frames > before:
                raise PlayLimitExceeded("Play duration limit")
            duration = max(before, frames)
            if old and before == duration and (prior or not artists):
                continue
            db.execute("INSERT INTO xp_play VALUES(?,?,?,?) ON CONFLICT(profile,play) DO UPDATE SET "
                       "frames=excluded.frames,artists=excluded.artists",
                       (profile, key, duration, json.dumps(prior or artists)))
            changes[""] += duration - before
            # A play identified later earns its full lifetime for each new artist.
            for artist in prior or artists:
                changes[artist] = changes.get(artist, 0) + duration - (before if prior else 0)
        for artist, delta in changes.items():
            if not delta:
                continue
            db.execute("INSERT INTO xp_duration VALUES(?,?,?) ON CONFLICT(profile,artist) "
                       "DO UPDATE SET frames=frames+excluded.frames", (profile, artist, delta))
            total = db.execute("SELECT frames FROM xp_duration WHERE profile=? AND artist=?",
                               (profile, artist)).fetchone()[0]
            if not artist and max_total_seconds is not None and total > max_total_seconds * _PLAY_RATE:
                raise PlayLimitExceeded("Profile listening time limit")
            if total >= 2**32 * _PLAY_RATE:
                raise ValueError("Listening time exceeds the service limit")
            # Subsecond listeners must not count towards the audience threshold.
            if artist and total >= _PLAY_RATE:
                db.execute("INSERT INTO credit VALUES(?,?,?) ON CONFLICT(profile,artist) "
                           "DO UPDATE SET seconds=excluded.seconds", (profile, artist, total // _PLAY_RATE))
        token = secrets.token_hex(16)
        db.execute("INSERT INTO credit_revision VALUES(?,?)", (profile, token))
    return token


def play_summary(db, profile):
    prepare(db)
    _check_play_mode(db, profile)
    plays, frames = db.execute(
        "SELECT COUNT(*), COALESCE((SELECT frames FROM xp_duration WHERE profile=? AND artist=''),0) "
        "FROM xp_play WHERE profile=?", (profile, profile)
    ).fetchone()
    return {"version": 3, "plays": plays, "seconds": frames // _PLAY_RATE}


def ingest(db, data, *, report=True, expected_revision=None, max_credit_seconds=None):
    if not isinstance(data, dict) or set(data) != {"version", "profile", "artists"} or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("Unsupported XP file")
    profile, artists = data["profile"], data["artists"]
    if not isinstance(profile, str) or not re.fullmatch("[0-9a-f]{32}", profile) or not isinstance(artists, dict):
        raise ValueError("Invalid profile or artist list")
    rows = []
    for key, seconds in artists.items():
        if str(UUID(key)) != key or type(seconds) is not int or not 0 < seconds < 2**32:
            raise ValueError("Expected a MusicBrainz artist ID and seconds")
        rows.append((profile, key, seconds))
    with db:
        prepare(db)
        if expected_revision is not None:
            if not rows:
                raise ValueError("Use explicit withdrawal for an empty snapshot")
            # One transaction compares and consumes the revision, removes obsolete
            # credits and writes the replacement. A failed insert restores both.
            _consume(db, profile, expected_revision)
            db.execute("DELETE FROM credit WHERE profile=?", (profile,))
        else:
            db.execute("DELETE FROM credit_revision WHERE profile=?", (profile,))
        if db.execute("SELECT 1 FROM xp_play WHERE profile=? LIMIT 1", (profile,)).fetchone():
            raise HistoryConflict("Play history must be withdrawn before importing totals")
        db.executemany("INSERT INTO credit VALUES(?,?,?) ON CONFLICT(profile,artist) DO UPDATE SET "
                       "seconds=MAX(seconds,excluded.seconds)", rows)
        # Legacy snapshots contain per-artist credits, not raw listening time.
        # Apply a separate ceiling after combining overlapping v1 submissions.
        if max_credit_seconds is not None:
            credited = db.execute("SELECT SUM(seconds) FROM credit WHERE profile=?", (profile,)).fetchone()[0]
            if (credited or 0) > max_credit_seconds:
                raise PlayLimitExceeded("Profile artist credit limit")
    if not report:
        return []
    return [{"artist": artist, "seconds": seconds, "xp": seconds // 60} for artist, seconds in db.execute(
        "SELECT artist, SUM(seconds) FROM credit GROUP BY artist ORDER BY SUM(seconds) DESC,artist")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("files", type=Path, nargs="+")
    options = parser.parse_args()
    with closing(sqlite3.connect(options.database)) as connection:
        results = []
        for path in options.files:
            if path.stat().st_size > 8_000_000:
                raise ValueError("Snapshot too large")
            results = ingest(connection, json.loads(path.read_text(encoding="utf-8")))
        print(json.dumps(results, indent=2))
