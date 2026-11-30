"""Browse public-domain-labelled audiobooks in the Internet Archive catalogue."""

from __future__ import annotations

import json
import re
import threading
from urllib.parse import quote, urlencode

from .librivox import _clean_text, _duration_seconds
from .models import MediaCapabilities, MediaRef, MediaSource, podcast_episode_identity

_ROOT = "https://archive.org"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_LICENSES = {
    "publicdomain/zero/1.0": "CC0 1.0",
    "publicdomain/mark/1.0": "Public Domain Mark 1.0",
    "licenses/publicdomain": "Public domain dedication/certification (US)",
    "publicdomain/certification/1.0/us": "Public domain dedication/certification (US)",
}
_HELP = ("archivebook search WORDS [--page N] | archivebook chapters ID [PAGE] | "
         "archivebook play ID TRACK | archivebook queue ID TRACK")


def _fetch(url):
    from .artwork import ArtworkError, SafeArtworkFetcher

    client = SafeArtworkFetcher(accept="application/json", user_agent="Mariana-Audiobooks/1",
                                total_timeout=12, max_redirects=0)
    try:
        data = client.fetch(url, max_bytes=2 * 1024 * 1024, cancel=threading.Event()).data
        return json.loads(data)
    except (ArtworkError, ValueError, RecursionError) as error:
        raise ValueError("Internet Archive's public catalogue is unavailable or the response exceeds its limits.") from error
    finally:
        client.close()


def _strings(value):
    values = value if isinstance(value, list) else [value]
    return [item.strip() for item in values if isinstance(item, str) and item.strip()]


def _text(value, limit=180):
    text = _clean_text(", ".join(_strings(value)), maximum=limit)
    return "".join(c for c in text if c.isprintable())


def _restricted(record):
    for key in ("private", "is_dark", "access-restricted-item", "no-download", "nodownload"):
        if str(record.get(key, "")).strip().lower() not in ("", "0", "false", "none"):
            return True
    rights = " ".join(_strings(record.get("rights"))).casefold()
    if any(term in rights for term in ("all rights reserved", "streaming only", "stream only", "no downloads")):
        return True
    return bool({"inlibrary", "printdisabled", "loggedin", "stream_only"} & set(_strings(record.get("collection"))))


def _licence(record):
    if not isinstance(record, dict) or record.get("mediatype") != "audio" or _restricted(record):
        return None
    subjects = {term.strip().casefold() for item in _strings(record.get("subject")) for term in item.split(";")}
    if not ({"audiobook", "audiobooks", "audio book", "audio books"} & subjects
            or "librivoxaudio" in _strings(record.get("collection"))):
        return None
    urls = _strings(record.get("licenseurl"))
    if len(urls) == 1:
        match = re.fullmatch(r"https?://creativecommons\.org/([a-z0-9./-]+?)/?", urls[0], re.ASCII)
        if match and match[1] in _LICENSES:
            return _LICENSES[match[1]], "https://creativecommons.org/" + match[1] + "/"
    return None


def _number(value):
    if not re.fullmatch(r"[1-9][0-9]{0,3}", value):
        raise ValueError("Choose a positive page or track number up to 9999.")
    return int(value)


def _search(words, fetch):
    page = 1
    if len(words) >= 2 and words[-2].casefold() == "--page":
        page = _number(words[-1])
        words = words[:-2]
    query = " ".join(words).strip()
    if not query or len(query) > 180 or any(w.startswith("--") for w in words) or not query.isprintable():
        raise ValueError(_HELP)
    literal = query.replace("\\", "\\\\").replace('"', '\\"')
    scope = '(subject:"audiobook" OR subject:"audiobooks" OR subject:"audio book" OR subject:"audio books" OR collection:librivoxaudio)'
    fields = ["identifier", "title", "creator", "subject", "licenseurl", "mediatype", "collection",
              "access-restricted-item", "nodownload", "no-download", "rights"]
    params = {"q": f'mediatype:audio AND {scope} AND licenseurl:* AND title:"{literal}"',
              "fl[]": fields, "rows": 25, "page": page, "output": "json", "sort[]": "identifier asc"}
    data = fetch(f"{_ROOT}/advancedsearch.php?" + urlencode(params, doseq=True))
    result = data.get("response") if isinstance(data, dict) else None
    if not isinstance(result, dict) or not isinstance(result.get("docs"), list):
        raise ValueError("Internet Archive returned an unreadable search result.")
    lines = []
    for row in result["docs"][:25]:
        if (licence := _licence(row)) and isinstance(key := row.get("identifier"), str) and _ID.fullmatch(key):
            lines.append(f"{key} · {_text(row.get('title')) or key} · {licence[0]}")
    return "\n".join([f"Internet Archive · results page {page}", *lines]) if lines else (
        f"No eligible audiobook on results page {page}. Try another page or title.")


def _book(key, fetch):
    if not _ID.fullmatch(key):
        raise ValueError("Use the Internet Archive identifier printed by archivebook search.")
    data = fetch(f"{_ROOT}/metadata/{key}")
    record = data.get("metadata") if isinstance(data, dict) else None
    licence = _licence(record)
    if (not isinstance(record, dict) or not licence or not isinstance(data, dict)
            or _restricted(data) or record.get("identifier") != key):
        raise ValueError("This item has no eligible public audiobook or public-domain licence declaration.")
    files = data.get("files")
    if not isinstance(files, list):
        raise ValueError("Internet Archive returned no track list.")
    restricted_files = {row["name"] for row in files
                        if isinstance(row, dict) and isinstance(row.get("name"), str) and _restricted(row)}
    chosen = {}
    for row in files:
        if not isinstance(row, dict) or _restricted(row):
            continue
        if row.get("licenseurl") and _licence({**record, "licenseurl": row["licenseurl"]}) != licence:
            continue
        name = row.get("name")
        if (not isinstance(name, str) or not name.isprintable() or len(name) > 400
                or not name.lower().endswith(".mp3") or any(c in name for c in "/\\%")):
            continue
        original = row.get("original")
        group = original if isinstance(original, str) and original else name
        if group in restricted_files:
            continue
        rank = (row.get("source") != "original", row.get("format") != "VBR MP3", name)
        if group not in chosen or rank < chosen[group][0]:
            chosen[group] = (rank, row)
    def track_order(row):
        match = re.fullmatch(r"([0-9]{1,4})(?:/[0-9]{1,4})?", str(row.get("track", "")))
        name = re.split(r"([0-9]+)", row["name"].casefold())
        return (int(match[1]) if match else 10000, tuple(int(s) if i % 2 else s for i, s in enumerate(name)))
    tracks = sorted((entry[1] for entry in chosen.values()), key=track_order)
    if not tracks:
        raise ValueError("This public audiobook has no accessible MP3 tracks.")
    return record, licence, tracks


def archivebook_command(args, select, *, fetch=None):
    """Select by stable item identifier and freshly checked item metadata."""
    fetch = fetch or _fetch
    op = args[0].casefold() if args else "help"
    if op == "help" and len(args) <= 1:
        return _HELP
    if op == "search":
        return _search(args[1:], fetch)
    if not ((op == "chapters" and len(args) in (2, 3)) or (op in ("play", "queue") and len(args) == 3)):
        raise ValueError(_HELP)
    key = args[1]
    index = _number(args[2]) if len(args) > 2 else 1
    record, licence, tracks = _book(key, fetch)
    title = _text(record.get("title")) or key
    if op == "chapters":
        pages = (len(tracks) + 19) // 20
        if index > pages:
            raise ValueError(f"Choose a chapter-list page from 1 to {pages}.")
        start = (index - 1) * 20
        return "\n".join([f"{title} · {licence[0]} · page {index}/{pages}", f"{_ROOT}/details/{key}", licence[1],
                          *(f"{n}. {_text(row.get('title') or row['name'])}" for n, row in
                            enumerate(tracks[start:start + 20], start + 1))])
    if index > len(tracks):
        raise ValueError(f"Choose a track from 1 to {len(tracks)}.")
    row = tracks[index - 1]
    name = row["name"]
    uri = f"{_ROOT}/download/{key}/{quote(name, safe='')}"
    identity = podcast_episode_identity(f"{_ROOT}/details/{key}", guid=f"{key}/{name}")
    if identity is None:
        raise ValueError("This chapter has no durable identity.")
    media = MediaRef(MediaSource.PODCAST, uri, title=_text(row.get("title") or name), album=title,
                     artist=_text(record.get("creator")) or None, duration=_duration_seconds(row.get("length")),
                     stable_id=identity[0], provenance="podcast-feed", capabilities=MediaCapabilities(metadata_available=True),
                     resolver_data={"podcast_identity_kind": identity[1], "archive_book_id": key, "provider_metadata":
                                    {"provider": "Internet Archive", "provider_media_id": key, "license_url": licence[1]}})
    select(media, op == "play")
    return f"{'Selected' if op == 'play' else 'Queued'} · {title} · {media.title} · {licence[0]}"
