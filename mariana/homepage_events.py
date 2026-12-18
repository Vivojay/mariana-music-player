"""Optional Ticketmaster dates for the active listener's followed artists."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
import unicodedata
from datetime import UTC, date, datetime
from urllib.parse import urlsplit, urlunsplit

import requests

_ROOT = "https://app.ticketmaster.com/discovery/v2"
_TICKET_HOST = re.compile(
    r"(?:www\.)?ticketmaster\.(?:com|ca|co\.uk|com\.au|co\.nz|ie|de|fr|es|nl|be|se|no|dk|fi|it|ch|at|pl|com\.mx)"
)
_CACHE = "homepage.ticketmaster.v1."
_MAX_BYTES = 512 * 1024
_CACHE_AGE = 2 * 86400


def official_ticket_link(raw):
    if not isinstance(raw, str) or len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f]", raw):
        return None
    try:
        url = urlsplit(raw)
        if (url.scheme != "https" or not _TICKET_HOST.fullmatch(url.hostname or "")
                or url.port not in {None, 443} or url.username is not None or url.password is not None
                or not re.fullmatch(r"/(?:[^/]+/)*event/[A-Za-z0-9-]+/?", url.path, re.I)):
            return None
        return urlunsplit(("https", url.hostname, url.path, "", ""))
    except ValueError:
        return None


def _classed_music(row):
    return isinstance(row, dict) and any(
        (classification.get("segment") or {}).get("name") == "Music"
        for classification in (row.get("classifications") or []) if isinstance(classification, dict)
    )


def _embedded(payload, name):
    items = (payload.get("_embedded") or {}).get(name, [])
    return [row for row in items if isinstance(row, dict)]


def _name(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split()) if isinstance(value, str) else ""


def _records(payload, attraction):
    for event in _embedded(payload, "events")[:20]:
        billed = _embedded(event, "attractions")
        if not any(a.get("id") == attraction for a in billed) or not _classed_music(event):
            continue
        dates = event.get("dates") or {}
        if (dates.get("status") or {}).get("code") in {"cancelled", "postponed"}:
            continue
        start = dates.get("start") or {}
        if start.get("dateTBA") or start.get("dateTBD"):
            continue
        venues = _embedded(event, "venues")
        venue = venues[0] if venues else {}
        yield {"link": event.get("url"), "date": start.get("localDate"), "venue": venue.get("name"),
               "city": (venue.get("city") or {}).get("name"), "title": event.get("name")}


def _event_fields(row, today):
    try:
        if not isinstance(row, dict) or not isinstance(row.get("date"), str):
            return None
        starts = date.fromisoformat(row["date"])
        link = official_ticket_link(row.get("link"))
        if starts < today or starts.isoformat() != row["date"] or not link:
            return None
        return starts, link
    except ValueError:
        return None


class FollowedShows:
    """Refresh a bounded set per pass, keeping recent results for other follows."""

    def __init__(self, database, api_key):
        self.database = database
        self.api_key = api_key

    def _read(self, identifier, now):
        cached = self.database.get_state(_CACHE + identifier)
        if not isinstance(cached, dict):
            return 0, ()
        stamp, rows = cached.get("checked"), cached.get("rows")
        if (not isinstance(stamp, (int, float)) or isinstance(stamp, bool) or not math.isfinite(stamp) or not 0 <= now - stamp <= _CACHE_AGE
                or not isinstance(rows, list)):
            return 0, ()
        return stamp, rows[:20]

    def _request(self, session, route, parameters, key, cancelled):
        if cancelled.wait(.26):
            return {}
        # The API key is used only against the fixed HTTPS API origin.
        with session.get(f"{_ROOT}/{route}.json", params={**parameters, "apikey": key},
                         timeout=(3, 4), stream=True, allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError("Concert provider unavailable")
            payload = bytearray()
            deadline = time.monotonic() + 6
            for chunk in response.iter_content(8192):
                if cancelled.is_set() or time.monotonic() > deadline or len(payload) + len(chunk) > _MAX_BYTES:
                    raise ValueError("Concert response interrupted")
                payload.extend(chunk)
        result = json.loads(payload)
        if not isinstance(result, dict):
            raise ValueError("Invalid concert data")
        return result

    def refresh(self, followed, cancelled: threading.Event):
        key = self.api_key()
        if not key or not followed:
            return
        now = time.time()
        ordered = sorted((self._read(identifier, now)[0], identifier, name) for identifier, name in followed.items())
        with requests.Session() as session:
            session.trust_env = False
            for stamp, identifier, name in ordered[:12]:
                if cancelled.is_set() or now - stamp < 6 * 3600:
                    return
                try:
                    attractions = self._request(session, "attractions", {"keyword": name, "classificationName": "music", "size": 20}, key, cancelled)
                    exact = {row["id"] for row in _embedded(attractions, "attractions")
                             if _classed_music(row) and _name(row.get("name")) == _name(name)
                             and isinstance(row.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", row["id"])}
                    records = []
                    if len(exact) == 1:
                        attraction = exact.pop()
                        params = {"attractionId": attraction, "sort": "date,asc", "size": 20,
                                  "startDateTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
                        events = self._request(session, "events", params, key, cancelled)
                        records = list(_records(events, attraction))
                    if not cancelled.is_set():
                        self.database.set_state(_CACHE + identifier, {"checked": time.time(), "rows": records})
                except (requests.RequestException, ValueError, TypeError, AttributeError):
                    # Keep the last valid dates during a provider or network failure.
                    return

    def cards(self, followed, text):
        if not self.api_key():
            return []
        today = date.today()
        now = time.time()
        events = {}
        for identifier, name in followed.items():
            _, rows = self._read(identifier, now)
            for row in rows:
                fields = _event_fields(row, today)
                if fields is None:
                    continue
                starts, link = fields
                place = " · ".join(filter(None, (
                    text(row.get("venue"), maximum=110), text(row.get("city"), maximum=80),
                )))
                title = text(row.get("title"), maximum=180) or name
                summary = " · ".join(filter(None, (name, place)))
                key = link.rstrip("/")
                events.setdefault(key, {
                    "id": "show:" + hashlib.sha256(key.encode()).hexdigest()[:20],
                    "title": title, "source": "Ticketmaster", "summary": summary,
                    "published_at": starts.isoformat(), "link": link,
                    "image_key": None, "image_mime": None,
                })
        return sorted(events.values(), key=lambda card: (card["published_at"], card["title"]))[:12]
