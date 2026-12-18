"""Bounded SQLite result cache for public music metadata and explicit song lookups."""
from __future__ import annotations

import json
import time
import zlib
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256

DAY = 86400
MISS = object()
_active = ContextVar("listening_active", default=None)
_refresh = ContextVar("listening_refresh", default=False)


_stats: ContextVar[dict[str, int] | None] = ContextVar("lyric_calls", default=None)
_extra = ContextVar("lyric_extras", default=False)


@contextmanager
def meter(extras):
    totals = {"http": 0, "hits": 0}
    previous = _stats.set(totals)
    flag = _extra.set(extras)
    try:
        yield totals
    finally:
        _extra.reset(flag)
        _stats.reset(previous)


def count(kind):
    stats = _stats.get()
    if stats is not None:
        stats[kind] += 1


def extra_sources():
    return _extra.get()


class Superseded(Exception):
    """Raised between provider calls after the user closes or changes the song."""


def checkpoint():
    valid = _active.get()
    if valid is not None and not valid():
        raise Superseded()


@contextmanager
def lookup_scope(valid, refresh=False):
    old = _active.set(valid)
    force = _refresh.set(bool(refresh))
    try:
        checkpoint()
        yield
    finally:
        _refresh.reset(force)
        _active.reset(old)


def refreshing():
    return _refresh.get()


def key_for(service, terms):
    raw = json.dumps([service, terms], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


class ListeningCache:
    """No credentials, headers, file paths or raw requests. Transient failures never become misses."""
    def __init__(self, db):
        self.db = db
        self.ready = False
        try:
            with db.transaction() as conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS listening_api_cache (
                    k TEXT PRIMARY KEY, source TEXT NOT NULL, response BLOB NOT NULL,
                    saved REAL NOT NULL, expires REAL NOT NULL)""")
                conn.execute("CREATE INDEX IF NOT EXISTS listening_expiry ON listening_api_cache(expires)")
            self.ready = True
        except Exception:
            pass

    def get(self, service, terms, *, refresh=False):
        checkpoint()
        if not self.ready or refresh or refreshing():
            return MISS
        try:
            row = self.db.fetchone("SELECT response FROM listening_api_cache WHERE k=? AND expires>?",
                                   (key_for(service, terms), time.time()))
            if row:
                decoder = zlib.decompressobj()
                raw = decoder.decompress(bytes(row["response"]), 4 * 1024 * 1024 + 1)
                if decoder.eof and len(raw) <= 4 * 1024 * 1024:
                    result = json.loads(raw)
                    count("hits")
                    return result
        except Exception:
            pass
        return MISS

    def put(self, service, terms, response, ttl):
        if not self.ready:
            return
        try:
            raw = json.dumps(response, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            if len(raw) > 4 * 1024 * 1024:
                return
            payload = zlib.compress(raw, 3)
            now = time.time()
            with self.db.transaction() as conn:
                conn.execute("DELETE FROM listening_api_cache WHERE expires<=?", (now,))
                conn.execute("INSERT OR REPLACE INTO listening_api_cache VALUES(?,?,?,?,?)",
                             (key_for(service, terms), service, payload, now, now + ttl))
                count, size = conn.execute("SELECT count(*),coalesce(sum(length(response)),0) FROM listening_api_cache").fetchone()
                if count > 5000 or size > 96 * 1024 * 1024:
                    conn.execute("""DELETE FROM listening_api_cache WHERE k IN (
                        SELECT k FROM (SELECT k,row_number() OVER (ORDER BY saved DESC) AS n,
                        sum(length(response)) OVER (ORDER BY saved DESC) AS total FROM listening_api_cache)
                        WHERE n>4800 OR total>90000000)""")
        except Exception:
            pass
