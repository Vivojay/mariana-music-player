"""URL classification backed by yt-dlp's installed extractor registry."""

from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit


@lru_cache(maxsize=1)
def _dedicated_extractors() -> tuple[type, ...]:
    """Load extractor classes once without retaining user URLs or query tokens."""
    from yt_dlp.extractor import gen_extractor_classes

    return tuple(
        extractor
        for extractor in gen_extractor_classes()
        if getattr(extractor, "IE_NAME", "").casefold() != "generic"
    )


def is_web_media_url(value: str) -> bool:
    if not value or not value.isprintable() or any(character.isspace() for character in value):
        return False
    try:
        parsed = urlsplit(value)
        return bool(
            parsed.scheme in {"http", "https"} and parsed.hostname
            and parsed.username is None and parsed.password is None
            and parsed.port != 0
        )
    except ValueError:
        return False


def extractor_key_for_url(value: str) -> str | None:
    """Return the dedicated yt-dlp extractor key for a safe HTTP(S) URL."""
    value = value.strip()
    if not is_web_media_url(value):
        return None
    for extractor in _dedicated_extractors():
        try:
            if extractor.suitable(value):
                return str(extractor.ie_key())
        except (AttributeError, TypeError, ValueError):
            continue
    return None


def has_dedicated_extractor(value: str) -> bool:
    """Return whether the installed yt-dlp supports *value* explicitly."""
    return extractor_key_for_url(value) is not None


_EXTRACTOR_USAGE = "extractor list [name] [--page N] | extractor match <http(s)-url>"


def extractor_command(arguments: list[str]) -> str:
    """Inspect the installed native registry without resolving or fetching media."""
    if not arguments or arguments == ["help"]:
        return _EXTRACTOR_USAGE
    operation, *words = arguments
    if operation.casefold() == "match":
        if len(words) != 1 or not is_web_media_url(words[0]):
            raise ValueError("Use extractor match with one HTTP(S) URL without embedded credentials.")
        key = extractor_key_for_url(words[0])
        if key:
            return f"Installed extractor: {key}. Use /ml for playback or download-ml for a finite recording."
        return "No dedicated extractor matched. Use /ml for direct media, or to try yt-dlp on an HTML page."
    if operation.casefold() != "list":
        raise ValueError(_EXTRACTOR_USAGE)
    page = 1
    if "--page" in words:
        if len(words) < 2 or words[-2] != "--page" or not re.fullmatch(r"[1-9][0-9]{0,5}", words[-1]):
            raise ValueError(_EXTRACTOR_USAGE)
        page = int(words.pop())
        words.pop()
    if len(words) > 1 or any(word.startswith("--") for word in words):
        raise ValueError(_EXTRACTOR_USAGE)
    query = words[0].casefold() if words else ""
    names = sorted({extractor.ie_key() for extractor in _dedicated_extractors()}, key=str.casefold)
    matches = [name for name in names if query in name.casefold()]
    page_size = 25
    pages = max(1, (len(matches) + page_size - 1) // page_size)
    if page > pages:
        raise ValueError(f"Choose an extractor page from 1 to {pages}.")
    start = (page - 1) * page_size
    return "\n".join([
        f"Installed dedicated extractors: {len(names)}. Matches: {len(matches)}. Page {page}/{pages}.",
        *matches[start:start + page_size],
    ])


def youtube_recording_id(value: str, hint: object = None) -> str | None:
    """Identify a canonical YouTube recording conservatively from its original URL."""
    if not isinstance(value, str) or len(value) > 4096 or any(ord(character) < 33 for character in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or parsed.username or parsed.password or parsed.port:
            return None
        query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=64)
        candidate = None
        if parsed.hostname in {'youtu.be', 'www.youtu.be'}:
            match = re.fullmatch(r'/([A-Za-z0-9_-]{11})/?', parsed.path)
            candidate = match.group(1) if match and 'v' not in query else None
        elif parsed.hostname in {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'}:
            if parsed.path == '/watch' and len(query.get('v', [])) == 1:
                candidate = query['v'][0]
            elif 'v' not in query:
                match = re.fullmatch(r'/(?:shorts|live|embed)/([A-Za-z0-9_-]{11})/?', parsed.path)
                candidate = match.group(1) if match else None
        if candidate is None or not re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate):
            return None
        return candidate if hint is None or hint == candidate else None
    except ValueError:
        return None
