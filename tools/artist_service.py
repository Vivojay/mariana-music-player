"""Opt-in artist aggregation behind a TLS reverse proxy. Run with a WSGI server."""

import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from uuid import UUID

from .artist_totals import (
    HistoryConflict,
    PlayLimitExceeded,
    StaleSnapshot,
    ingest,
    merge_plays,
    play_summary,
    prepare,
    revision,
    withdraw,
)


def _policy(config, fingerprint):
    """Server-assigned contributor IDs survive token rotation and mirror sharing."""
    credentials = {}
    for entry in config:
        key, _, owner = entry.strip().partition("=")
        if not re.fullmatch("[a-f0-9]{64}(?:=[a-f0-9]{32})?", entry.strip()) or key in credentials:
            raise ValueError("Invalid or duplicate contributor credential")
        credentials[key] = owner or key[:32]
    threshold = os.environ.get("MARIANA_XP_MIN_PROFILES", "1")
    if not re.fullmatch("[1-9][0-9]{0,5}", threshold):
        raise ValueError("Invalid minimum contributor count")
    return next((owner for key, owner in credentials.items() if hmac.compare_digest(fingerprint, key)), None), int(threshold)


def _play_opt_in(profile):
    owners = os.environ.get("MARIANA_XP_PLAY_OWNERS", "")
    if not owners:
        return False
    entries = [part.strip() for part in owners.split(",")]
    if any(not re.fullmatch("[0-9a-f]{32}", owner) for owner in entries):
        raise ValueError("Invalid play sync configuration")
    return profile in entries


def _limit(name):
    configured = os.environ.get(name)
    if configured is None:
        return None
    if not re.fullmatch("[1-9][0-9]{0,8}", configured):
        raise ValueError("Invalid play limit")
    return int(configured)


def _write_window(db, profile, budget):
    """Share the write budget between workers and devices for one contributor."""
    if budget is None:
        return 0
    now = int(time.time())
    with db:
        prepare(db)
        db.execute("INSERT OR IGNORE INTO xp_window VALUES(?,?,0)", (profile, now))
        start, count = db.execute("SELECT start,count FROM xp_window WHERE owner=?", (profile,)).fetchone()
        if now < start or now >= start + 60:
            start, count = now, 0
        if count >= budget:
            return start + 60 - now
        db.execute("UPDATE xp_window SET start=?, count=? WHERE owner=?", (start, count + 1, profile))
    return 0


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def application(environ, start_response):
    def reply(status, body=None, extra=()):
        data = b"" if body is None else json.dumps(body).encode()
        start_response(status, [("Content-Type", "application/json"), ("Cache-Control", "no-store"), *extra])
        return [data]

    path = environ.get("PATH_INFO", "")
    config = os.environ.get("MARIANA_XP_KEYS", "").split(",")
    database = os.environ.get("MARIANA_XP_DATABASE")
    if not database or not config[0]:
        return reply("503 Service Unavailable")
    auth = environ.get("HTTP_AUTHORIZATION", "")
    if not auth.startswith("Bearer ") or not 39 <= len(auth) <= 135:
        return reply("401 Unauthorized")
    fingerprint = hashlib.sha256(auth[7:].encode()).hexdigest()
    try:
        profile, minimum = _policy(config, fingerprint)
        play_enabled = _play_opt_in(profile)
    except ValueError:
        return reply("503 Service Unavailable")
    if profile is None:
        return reply("403 Forbidden")
    if path in {"/v3/profile", "/v3/plays", "/v3/plays/revision"} and not play_enabled:
        return reply("403 Forbidden")
    try:
        with closing(sqlite3.connect(database, timeout=5)) as connection:
            method = environ.get("REQUEST_METHOD")
            if (method, path) in {("DELETE", "/v1/credits"), ("POST", "/v2/credits/revision"),
                                   ("GET", "/v3/profile"), ("POST", "/v3/plays/revision")}:
                if (environ.get("CONTENT_LENGTH") not in (None, "", "0") or environ.get("QUERY_STRING")
                        or environ.get("HTTP_TRANSFER_ENCODING")):
                    return reply("400 Bad Request")
                if method == "GET":
                    return reply("200 OK", play_summary(connection, profile))
                if method == "POST":
                    token = revision(connection, profile, plays=path == "/v3/plays/revision")
                    return reply("204 No Content", extra=[("ETag", f'"{token}"')])
                withdraw(connection, profile)
                return reply("204 No Content")
            if (method, path) in {("POST", "/v1/credits"), ("PUT", "/v2/credits"), ("PUT", "/v3/plays")}:
                if play_enabled and path != "/v3/plays":
                    return reply("409 Conflict")
                expected = None
                if method == "PUT":
                    tag = environ.get("HTTP_IF_MATCH", "")
                    if not re.fullmatch('"[0-9a-f]{32}"', tag):
                        return reply("428 Precondition Required")
                    expected = tag[1:-1]
                size = int(environ.get("CONTENT_LENGTH") or 0)
                if not 1 <= size <= 2_000_000 or environ.get("CONTENT_TYPE") != "application/json":
                    return reply("400 Bad Request")
                if environ.get("QUERY_STRING") or environ.get("HTTP_TRANSFER_ENCODING"):
                    return reply("400 Bad Request")
                try:
                    retry = _write_window(connection, profile, _limit("MARIANA_XP_WRITES_PER_MINUTE"))
                    max_total = _limit("MARIANA_XP_MAX_TOTAL_SECONDS")
                    max_credit = _limit("MARIANA_XP_MAX_CREDIT_SECONDS")
                except ValueError:
                    return reply("503 Service Unavailable")
                if retry:
                    return reply("429 Too Many Requests", extra=[("Retry-After", str(retry))])
                payload = environ["wsgi.input"].read(size)
                if len(payload) != size:
                    return reply("400 Bad Request")
                data = json.loads(payload, object_pairs_hook=_unique_object)
                if path == "/v3/plays":
                    try:
                        max_plays = _limit("MARIANA_XP_MAX_PLAYS")
                        max_seconds = _limit("MARIANA_XP_MAX_PLAY_SECONDS")
                    except ValueError:
                        return reply("503 Service Unavailable")
                    token = merge_plays(connection, profile, data, expected,
                                        max_plays=max_plays, max_play_seconds=max_seconds, max_total_seconds=max_total)
                    return reply("204 No Content", extra=[("ETag", f'"{token}"')])
                if not isinstance(data, dict) or "profile" in data:
                    return reply("400 Bad Request")
                ingest(connection, {**data, "profile": profile}, report=False, expected_revision=expected,
                       max_credit_seconds=max_credit)
                return reply("204 No Content")
            if method == "GET" and path == "/v2/artists":
                if (environ.get("QUERY_STRING") or environ.get("HTTP_TRANSFER_ENCODING")
                        or environ.get("CONTENT_LENGTH") not in (None, "", "0")):
                    return reply("400 Bad Request")
                prepare(connection)
                rows = connection.execute(
                    "SELECT artist, SUM(seconds) AS total FROM credit GROUP BY artist "
                    "HAVING COUNT(DISTINCT profile) >= ? ORDER BY total DESC, artist LIMIT 20", (minimum,)
                )
                return reply("200 OK", {"version": 2, "artists": [
                    {"artist": key, "seconds": seconds} for key, seconds in rows
                ]})
            if method == "GET" and path.startswith("/v1/artists/"):
                key = str(UUID(path.removeprefix("/v1/artists/")))
                prepare(connection)
                row = connection.execute(
                    "SELECT CASE WHEN COUNT(DISTINCT profile) >= ? THEN COALESCE(SUM(seconds),0) ELSE 0 END "
                    "FROM credit WHERE artist=?", (minimum, key)
                ).fetchone()
                return reply("200 OK", {"artist": key, "seconds": row[0], "xp": row[0] // 60})
        return reply("404 Not Found")
    except PlayLimitExceeded:
        return reply("422 Unprocessable Entity", {"error": "Play limit exceeded"})
    except HistoryConflict:
        return reply("409 Conflict")
    except StaleSnapshot:
        return reply("412 Precondition Failed")
    except (KeyError, TypeError, ValueError, RecursionError):
        return reply("400 Bad Request")
    except sqlite3.Error:
        return reply("503 Service Unavailable")
