"""Profile XP derives from decoded time. Only explicit exports cross profiles."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from collections import defaultdict
from uuid import UUID

# The standalone v3 service and host exchange exact 48 kHz decoded output frame counts.
_PLAY_RATE = 48_000


def _credits(value):
    if not value:
        return {}
    try:
        rows = json.loads(value)["metadata"]["musicbrainz"]["artist-credit"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return {}
    credits = {}
    for row in rows if isinstance(rows, list) else []:
        try:
            artist = row["artist"]
            key = str(UUID(str(artist["id"])))
            name = artist.get("name") or row.get("name")
            if isinstance(name, str) and name.strip():
                credits[key] = name.strip()[:120]
        except (KeyError, TypeError, ValueError):
            continue
    return credits


def _whole(seconds):
    # Floating-point sums may be just below a decoded second. One microsecond
    # is far smaller than a frame at Mariana's playback rate.
    return int(round(seconds, 6))


def _score(seconds):
    whole = _whole(seconds)
    return {"seconds": whole, "xp": whole // 60}


def totals(ledger, *, export=False, periods=False):
    if not ledger.flush():
        raise ValueError("Playback counters are temporarily unavailable.")
    if periods and not export:
        now = time.time()
        # Classify each occurrence once. Future starts do not count in recent periods.
        rows = ledger.database.fetchall("""
            SELECT t.seconds, t.plays, t.age_group, m.artist, i.identity_json
            FROM (SELECT stable_id, SUM(seconds) AS seconds, COUNT(*) AS plays,
                         CASE WHEN started > ? THEN 0 WHEN started >= ? THEN 1
                              WHEN started >= ? THEN 7
                              WHEN started >= ? THEN 30 ELSE 0 END AS age_group
                  FROM stream_engagement WHERE seconds > 0 GROUP BY stable_id, age_group) AS t
            LEFT JOIN media_items m USING(stable_id) LEFT JOIN track_identities i USING(stable_id)
        """, (now, now - 86400, now - 7 * 86400, now - 30 * 86400))
        return {**_summarize(rows, ledger.partial),
                "periods": {f"{days}d": _summarize((r for r in rows if 0 < r["age_group"] <= days), ledger.partial)
                            for days in (1, 7, 30)}}
    rows = ledger.database.fetchall("""
        SELECT t.seconds, t.plays, m.artist, i.identity_json
        FROM (SELECT stable_id, SUM(seconds) AS seconds, COUNT(*) AS plays FROM stream_engagement
              WHERE seconds > 0 GROUP BY stable_id) AS t
        LEFT JOIN media_items m USING(stable_id) LEFT JOIN track_identities i USING(stable_id)
    """)
    return _summarize(rows, ledger.partial, export)


def _summarize(rows, partial, export=False):
    names = {}
    artists = defaultdict(float)
    play_counts = defaultdict(int)
    shared_counts = defaultdict(int)
    total = identified = unidentified = 0.0
    plays = identified_plays = collaboration_plays = 0
    collaboration_seconds = 0.0
    for row in rows:
        seconds = row["seconds"]
        total += seconds
        plays += row["plays"]
        credits = _credits(row["identity_json"])
        if credits:
            identified += seconds
            identified_plays += row["plays"]
            if len(credits) > 1:
                collaboration_plays += row["plays"]
                collaboration_seconds += seconds
        else:
            unidentified += seconds
            if not export and row["artist"] and (label := row["artist"].strip()):
                credits = {"local-" + label.casefold(): label[:120]}
        for key, name in credits.items():
            names[key] = name
            artists[key] += seconds
            if not export:
                play_counts[key] += row["plays"]
                if len(credits) > 1:
                    shared_counts[key] += row["plays"]
    if export:
        return {key: whole for key, value in artists.items() if (whole := _whole(value)) > 0}
    leaders = sorted(artists, key=lambda k: (-artists[k], names[k].casefold(), k))
    return {
        **_score(total), "plays": plays, "identifiedPlays": identified_plays,
        "collaborationPlays": collaboration_plays, "collaborationSeconds": _whole(collaboration_seconds),
        "identifiedSeconds": _whole(identified), "unidentifiedSeconds": _whole(unidentified), "partial": partial,
        "artistCount": len(leaders), "identifiedArtistCount": sum(not key.startswith("local-") for key in leaders),
        "artists": [
            {"name": names[key], "identified": not key.startswith("local-"), **_score(artists[key]),
             "plays": play_counts[key], "collaborationPlays": shared_counts[key]}
            for key in leaders[:50]
        ],
    }


def export_xp(ledger, folder):
    """Create a cumulative, pseudonymous file. No automatic transfer."""
    artists = totals(ledger, export=True)
    with ledger.database.transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS xp_profile(id INTEGER PRIMARY KEY, token TEXT NOT NULL)")
        db.execute("INSERT OR IGNORE INTO xp_profile VALUES(1, ?)", (secrets.token_hex(16),))
        token = db.execute("SELECT token FROM xp_profile WHERE id=1").fetchone()[0]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("artist-xp-" + secrets.token_hex(8) + ".json")
    with target.open("x", encoding="utf-8") as output:
        json.dump({"version": 1, "profile": token, "artists": artists}, output, sort_keys=True)
    return target


def _service():
    from urllib.parse import urlsplit

    endpoint = os.environ.get("MARIANA_XP_ORIGIN", "")
    token = os.environ.get("MARIANA_XP_TOKEN", "")
    url = urlsplit(endpoint)
    if (url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None
            or url.path not in ("", "/") or url.query or url.fragment or not token.isascii()
            or not token.isalnum() or not 32 <= len(token) <= 128):
        raise ValueError("Set a trusted HTTPS MARIANA_XP_ORIGIN and MARIANA_XP_TOKEN on the host.")
    return endpoint.rstrip("/"), {"Authorization": "Bearer " + token}


def contribute(ledger):
    """One explicitly requested snapshot of MBID totals. Host configuration only."""
    import requests

    endpoint, headers = _service()
    mode = os.environ.get("MARIANA_XP_SYNC", "merge")
    if mode not in {"merge", "replace"}:
        raise ValueError("MARIANA_XP_SYNC must be merge or replace.")
    try:
        with requests.Session() as client:
            client.trust_env = False
            if mode == "replace":
                # Capture the revision before reading local data. A concurrent
                # withdrawal or newer upload must invalidate this request.
                with client.post(endpoint + "/v2/credits/revision", headers=headers, allow_redirects=False,
                                 timeout=(3, 8), stream=True) as response:
                    tag = response.headers.get("ETag", "")
                    if response.status_code != 204 or not re.fullmatch('"[0-9a-f]{32}"', tag):
                        raise ValueError("The artist ledger could not prepare a replacement.")
                    headers["If-Match"] = tag
            values = totals(ledger, export=True)
            if not values:
                raise ValueError("No identified artist seconds to contribute.")
            if mode == "replace" and ledger.partial:
                raise ValueError("This session lost listening counters. Review local XP before replacing shared totals.")
            send = client.put if mode == "replace" else client.post
            route = "/v2/credits" if mode == "replace" else "/v1/credits"
            with send(endpoint + route, json={"version": 1, "artists": values},
                      headers=headers, allow_redirects=False, timeout=(3, 8), stream=True) as response:
                if response.status_code == 409:
                    raise ValueError("This profile uses play sync. Do not mix plays with aggregate snapshots.")
                if response.status_code == 412:
                    raise ValueError("Shared credits changed. Review this profile before sharing again.")
                if response.status_code != 204:
                    raise ValueError("The artist ledger did not accept this contribution.")
    except requests.RequestException:
        raise ValueError("The artist ledger could not be reached. Check shared totals before retrying.") from None
    if mode == "replace":
        return f"Replaced shared credits with totals for {len(values)} identified artists."
    return f"Shared cumulative seconds for {len(values)} identified artists."


def _play_batches(ledger):
    """Prepare explicit uploads in memory. No timestamps, titles, file paths or local IDs."""
    if ledger.rate != _PLAY_RATE:
        raise ValueError("Play sync requires Mariana's 48 kHz output counters.")
    if not ledger.flush() or ledger.partial:
        raise ValueError("Playback counters are incomplete. Check local history before sharing.")
    # Load large identity documents once per recording, even for frequently replayed tracks.
    rows = ledger.database.fetchall("""
        WITH plays AS (
            SELECT stable_id, occurrence, seconds,
                   ROW_NUMBER() OVER (PARTITION BY stable_id ORDER BY occurrence) AS seq
            FROM stream_engagement WHERE seconds > 0
        )
        SELECT p.occurrence, p.seconds, p.seq, i.identity_json FROM plays p
        LEFT JOIN track_identities i ON i.stable_id=p.stable_id AND p.seq=1
        ORDER BY p.stable_id, p.seq
    """)
    events = {}
    artists = []
    for row in rows:
        # A playback session uses a random UUID. Copies of that occurrence keep its ID.
        key = hashlib.sha256(b"mariana.play.v3/" + row["occurrence"].encode()).hexdigest()[:32]
        if row["seq"] == 1:
            artists = sorted(_credits(row["identity_json"]))
        if key in events or len(artists) > 256 or not 0 < row["seconds"] < 2**32:
            raise ValueError("Ambiguous playback occurrence, excessive credits or duration.")
        frames = round(row["seconds"] * _PLAY_RATE)
        if not 0 < frames < 2**32 * _PLAY_RATE:
            raise ValueError("Ambiguous playback occurrence, excessive credits or duration.")
        events[key] = json.dumps({"id": key, "frames": frames, "artists": artists},
                                 separators=(",", ":")).encode("ascii")
    if not events:
        raise ValueError("No decoded plays to share.")
    # Hash order avoids disclosing the timeline implicit in row insertion order.
    prefix, suffix = b'{"version":3,"plays":[', b']}'
    batches, parts = [], []
    size = len(prefix) + len(suffix)
    for key in sorted(events):
        part = events[key]
        if len(parts) >= 1000 or size + len(part) + 1 > 2_000_000:
            batches.append(prefix + b",".join(parts) + suffix)
            size = len(prefix) + len(suffix)
            parts = []
        parts.append(part)
        size += len(part) + 1
    batches.append(prefix + b",".join(parts) + suffix)
    return len(events), batches


def preview_plays(ledger):
    """Inspect sync scope locally before granting one upload."""
    count, batches = _play_batches(ledger)
    plays = "play" if count == 1 else "plays"
    unit = "batch" if len(batches) == 1 else "batches"
    return (f"{count} {plays} in {len(batches)} {unit} · {sum(map(len, batches))} bytes. "
            "Includes opaque play IDs, decoded frame counts and identified artist IDs. Unidentified plays count for you. "
            "No timestamps or names. Nothing sent.")


def _next_revision(response):
    if response.status_code == 403:
        raise ValueError("Play sync needs a server-approved profile.")
    if response.status_code == 409:
        raise ValueError("Artist history conflict. Review credits and existing snapshots before sharing.")
    if response.status_code == 422:
        raise ValueError("Play count or duration exceeds the server limit. Check streams shared-xp before retrying.")
    if response.status_code == 412:
        raise ValueError("Shared plays changed during upload. Review this profile before retrying.")
    tag = response.headers.get("ETag", "")
    if response.status_code != 204 or not re.fullmatch('"[0-9a-f]{32}"', tag):
        raise ValueError("Unconfirmed play sync. Check shared XP before retrying.")
    return tag


def share_plays(ledger):
    """Opt in once to sync an independent or mirrored playback history."""
    import requests

    origin, headers = _service()
    target = origin + "/v3/plays"
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.post(target + "/revision", headers=headers, allow_redirects=False,
                             timeout=(3, 8), stream=True) as response:
                tag = _next_revision(response)
            count, batches = _play_batches(ledger)
            for batch in batches:
                with client.put(target, data=batch, headers={**headers, "Content-Type": "application/json",
                                                             "If-Match": tag},
                                allow_redirects=False, timeout=(3, 8), stream=True) as response:
                    tag = _next_revision(response)
    except requests.RequestException:
        raise ValueError("Sync interrupted. Earlier batches may have succeeded. Check streams shared-xp.") from None
    unit = "play" if count == 1 else "plays"
    return f"Synced {count} {unit}. Run streams shared-xp to see your combined listening time."


def shared_xp():
    """Read only the authenticated owner's combined profile totals."""
    import requests

    origin, headers = _service()
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.get(origin + "/v3/profile", headers=headers, allow_redirects=False,
                            timeout=(3, 8), stream=True) as response:
                if response.status_code != 200:
                    raise ValueError
                data = bytearray()
                for chunk in response.iter_content(chunk_size=1024):
                    if len(data) + len(chunk) > 1024:
                        raise ValueError
                    data.extend(chunk)
                result = json.loads(data)
                if (not isinstance(result, dict) or set(result) != {"version", "plays", "seconds"}
                        or type(result["version"]) is not int or result["version"] != 3
                        or type(result["seconds"]) is not int or not 0 <= result["seconds"] < 2**32
                        or type(result["plays"]) is not int or not 0 <= result["plays"] < 2**63):
                    raise ValueError
    except (requests.RequestException, ValueError, RecursionError):
        raise ValueError("Could not verify this profile's shared XP. Check the private v3 ledger.") from None
    seconds = result["seconds"]
    unit = "play" if result["plays"] == 1 else "plays"
    return f"Shared profile · {result['plays']} {unit} · {seconds / 3600:.2f} h · {seconds // 60} XP"


def artist_total(identifier):
    """Read one aggregate from the configured service. Never accept a caller URL."""
    import requests

    try:
        artist = str(UUID(identifier))
    except ValueError:
        raise ValueError("Supply a MusicBrainz artist UUID.") from None
    endpoint, headers = _service()
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.get(endpoint + "/v1/artists/" + artist, headers=headers, allow_redirects=False,
                            timeout=(3, 8), stream=True) as response:
                if response.status_code != 200:
                    raise ValueError
                data = bytearray()
                for chunk in response.iter_content(chunk_size=1024):
                    if len(data) + len(chunk) > 1024:
                        raise ValueError
                    data.extend(chunk)
                record = json.loads(data)
                if not isinstance(record, dict) or record.get("artist") != artist:
                    raise ValueError
                seconds = record.get("seconds")
                if type(seconds) is not int or not 0 <= seconds <= 2**63 - 1:
                    raise ValueError
    except (requests.RequestException, ValueError, RecursionError):
        raise ValueError("Could not verify the artist total from the configured service.") from None
    return f"Shared artist {artist} · {seconds / 3600:.2f} h · {seconds // 60} XP"


def withdraw():
    """Remove only this contributor's shared credit. Leave local listening intact."""
    import requests

    endpoint, headers = _service()
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.delete(endpoint + "/v1/credits", headers=headers, allow_redirects=False,
                               timeout=(3, 8), stream=True) as response:
                if response.status_code != 204:
                    raise ValueError("The service did not confirm withdrawal.")
    except requests.RequestException:
        raise ValueError("The artist ledger could not be reached. Retry withdrawal.") from None
    return "Removed this contributor’s shared credits. Local XP is unchanged."


def _verified_leaders(data):
    if not isinstance(data, dict) or data.get("version") != 2:
        raise ValueError("Unknown ledger schema")
    rows = data.get("artists")
    if not isinstance(rows, list) or len(rows) > 20:
        raise ValueError("Invalid leader count")
    seen = set()
    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid score")
        key, seconds = row.get("artist"), row.get("seconds")
        if (not isinstance(key, str) or str(UUID(key)) != key or key in seen
                or type(seconds) is not int or not 0 < seconds < 2**63):
            raise ValueError("Invalid artist or time")
        seen.add(key)
        result.append((key, seconds))
    if result != sorted(result, key=lambda pair: (-pair[1], pair[0])):
        raise ValueError("Invalid order")
    return result


def leaders(ledger):
    """Fetch an aggregate chart only on explicit request. Names stay local."""
    import requests

    origin, headers = _service()
    try:
        with requests.Session() as client:
            client.trust_env = False
            with client.get(origin + "/v2/artists", headers=headers, allow_redirects=False,
                            timeout=(3, 8), stream=True) as response:
                if response.status_code != 200:
                    raise ValueError
                data = bytearray()
                for block in response.iter_content(chunk_size=2048):
                    if len(data) + len(block) > 8192:
                        raise ValueError
                    data.extend(block)
                chart = _verified_leaders(json.loads(data))
    except (requests.RequestException, ValueError, RecursionError):
        raise ValueError("Could not verify artist rankings. Check the private v2 ledger.") from None
    if not chart:
        return "No shared artist credits yet."
    names = {}
    wanted = {key for key, _ in chart}
    for row in ledger.database.fetchall("SELECT identity_json FROM track_identities"):
        for key, label in _credits(row["identity_json"]).items():
            if key in wanted:
                names[key] = "".join(c for c in label if c.isprintable()) or key
        if len(names) == len(wanted):
            break
    lines = ["Shared artists by listening time"]
    for rank, (key, seconds) in enumerate(chart, 1):
        lines.append(f"{rank}. {names.get(key, key)} · {seconds / 3600:.2f} h · {seconds // 60} XP")
    return "\n".join(lines)
