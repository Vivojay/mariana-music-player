"""Clean lyric sources and rank LRCLIB records for the active song."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher

from .lyric_aliases import aliases
from .lyric_timing import word_sync
from .models import IdentityStatus, LyricsResult, MediaSource, TrackIdentity

_TIME = re.compile(r"^(?:\[\d{1,4}:[0-9.:]+\]\s*)+")
_META = re.compile(r"^\[[a-z]{1,16}:.*\]$", re.I)
_AD = re.compile(
    r"^(?:(?:free\s+)?download(?:ed)?\s+(?:from|by|at)\b|(?:visit|www\.)\s*|"
    r"(?:(?:for\s+)?more (?:songs|music|mp3s?)|(?:songs?|music|mp3s?) (?:download|provided by))\b)", re.I)
_SITE = re.compile(r"\b(?:[\w-]+\.)+(?:in|com|cc|net|org|pk|info|co|me|xyz|to|site|fm|mp3|mobi|biz)\b",re.I)
_PRIVATE = re.compile(r"(?:https?://|file:|[/\\]Users[/\\]|/(?:home|tmp|private|var)/|[a-z]:[/\\]|\\\\|[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069])",re.I)
_TRASH = {"na","unknown","untitled","unknownartist","variousartists","unknownalbum","localmedia","unknowntrack"}


def clean_text(value):
    """Discard promotional lines. Never require an arbitrary minimum lyric length."""
    if not isinstance(value,str) or not value or len(value)>4*1024*1024:
        return None
    kept = []
    content = False
    for raw in value.replace("\x00","\n").splitlines():
        line = _TIME.sub("",raw.strip()).strip(" \t•*-=|~<>_#\"'")
        if line and not _META.fullmatch(line):
            if ((_SITE.search(line) and (_AD.search(line) or len(line.split()) <= 3))
                    or re.match(r"^(?:https?://|www\.)\S+$",line,re.I)
                    or re.fullmatch(r"(?:no lyrics(?: available)?|lyrics (?:not found|unavailable))\.?",line,re.I)):
                continue
            content = content or any(c.isalnum() or c in "♪♫" for c in line)
        kept.append(raw.rstrip())
    return "\n".join(kept).strip() if content else None


def cleaned(result):
    if not result or result.status != IdentityStatus.IDENTIFIED:
        return None
    plain, synced = clean_text(result.plain), clean_text(result.synced)
    if synced and not plain:
        plain = "\n".join(_TIME.sub("",s) for s in synced.splitlines() if not _META.fullmatch(s.strip())).strip()
    timing = tuple(row for row in result.timing if clean_text(row["text"]))
    return replace(result, plain=plain, synced=synced, timing=timing) if plain or synced else None


def norm(value):
    # Ignore accents on Latin letters without losing Hindi vowels or other combining marks.
    result = []
    latin = False
    for char in unicodedata.normalize("NFKD", value or "").casefold():
        if char.isalnum():
            result.append(char)
            latin = "LATIN" in unicodedata.name(char, "")
        elif not latin and unicodedata.category(char).startswith("M"):
            result.append(char)
    return "".join(result)


def field(value):
    if not isinstance(value,str) or len(value)>200 or _PRIVATE.search(value):
        return ""
    value = re.sub(r"[\[(]\s*(?:www\.)?[\w.-]+\.[a-z]{2,5}\s*[\])]"," ",value,flags=re.I)
    value = re.sub(r"\s*[-|–—]\s*(?:www\.)?[\w.-]+\.[a-z]{2,5}\s*$","",value,flags=re.I)
    value = " ".join(value.split())
    if not any(c.isalnum() for c in value) or norm(value) in _TRASH or _SITE.search(value):
        return ""
    return value


def seconds(value):
    return float(value) if type(value) in (float,int) and 0 < value <= 86400 and math.isfinite(value) else None


def declared(identity):
    title,artist,album = map(field,(identity.title,identity.artist,identity.album))
    if title:
        title = re.sub(r"^\s*\d{1,2}\s*[.)-]\s+(?=\D)", "",title).strip()
    return replace(identity,title=title or None,artist=artist or None,album=album or None,duration=seconds(identity.duration))


def local_identity(service,media,identity):
    """Use a previously verified fingerprint if it still belongs to this local file."""
    identity = declared(identity)
    if media.source != MediaSource.LOCAL or identity.recording_mbid or (identity.title and identity.artist):
        return identity
    try:
        row = service.database.fetchone("SELECT identity_json FROM track_identities WHERE stable_id=?",(media.stable_id,))
        if row:
            saved = TrackIdentity.from_dict(json.loads(row["identity_json"]))
            if (saved.status == IdentityStatus.IDENTIFIED and saved.confidence >= .85 and saved.artist
                    and saved.title and saved.metadata.get("fingerprint_file_signature")==service._file_signature(media)
                    and (not identity.title or norm(saved.title) == norm(identity.title))):
                return declared(replace(saved,duration=identity.duration or saved.duration))
    except (AttributeError,TypeError,ValueError,KeyError,OSError):
        pass
    return identity


@dataclass(slots=True)
class Match:
    title: str
    artist: str
    album: str
    duration: float | None
    lyrics: LyricsResult

    def summary(self):
        return {"title": self.title, "artist": self.artist, "album": self.album, "duration": self.duration,
                    "wordTimed": word_sync(self.lyrics), "timed": bool(re.search(r"(?m)^\s*\[\d{1,4}:\d{2}", self.lyrics.synced or ""))}


@dataclass(slots=True)
class Options(LyricsResult):
    choices: tuple[Match,...] = ()
    note: str = ""
    lookup_info: dict | None = None
    selected: int = 0
    recommended: int = 0


def version(result, choices, selected, recommended=1):
    base = {k: getattr(result, k) for k in LyricsResult.__dataclass_fields__}
    return Options(**base, choices=tuple(choices), selected=selected, recommended=recommended,
                   lookup_info=getattr(result, "lookup_info", None))


def versions_for_cache(result):
    selected = getattr(result, "selected", 0)
    if not getattr(result, "choices", ()) or not 0 <= selected <= len(result.choices) <= 6:
        return None
    rows = []
    for m in result.choices:
        record = m.lyrics
        rows.append([m.title, m.artist, m.album, m.duration, record.plain, record.synced,
                     record.provider, record.provider_id, record.timing])
    data = [selected, result.recommended, rows]
    return data if len(json.dumps(data, ensure_ascii=False).encode()) <= 512 * 1024 else None


def restore_versions(result, data):
    from .lyric_timing import enrich
    try:
        selected, recommended, rows = data
        if (type(selected) is not int or type(recommended) is not int or not isinstance(rows, list)
                or not rows or not 0 <= selected <= len(rows) <= 6 or not 0 <= recommended <= len(rows)):
            return result
        choices = []
        for title, artist, album, duration, plain, synced, provider, ident, timing in rows:
            if not field(title) or not field(artist) or not isinstance(provider, str):
                return result
            value = LyricsResult(IdentityStatus.IDENTIFIED, plain=plain, synced=synced,
                                  provider=provider, provider_id=ident, attribution=f"Lyrics provided by {provider}")
            if timing:
                value = enrich(value, timing, "cache")
            value = cleaned(value)
            if not value:
                return result
            choices.append(Match(field(title), field(artist), field(album), seconds(duration), value))
        return version(result, choices, selected, recommended)
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError):
        return result


def _song(title, artist):
    from .lyrics_display import lookup_title
    name = lookup_title(title, artist) or ""
    # Strip only bracketed guest credits. Preserve remix, live and version markers.
    return norm(re.sub(r"(?i)(?:\s*[([](?:with|feat\.?|ft\.?|featuring)\s+[^()\[\]]+[)\]])+\s*$", "", name))


def _lead(name):
    return norm(re.split(r"(?i)\s+(?:with|feat\.?|ft\.?|featuring)\s+", name or "", maxsplit=1)[0])


def with_info(result, info):
    if not info:
        return result
    if not isinstance(result, Options):
        result = Options(**{key: getattr(result, key) for key in LyricsResult.__dataclass_fields__})
    return replace(result, lookup_info=dict(info))


def unavailable(note, status=IdentityStatus.NO_LYRICS):
    return Options(status,note=note)


def length_guard(first, second):
    a, b = seconds(first), seconds(second)
    return a is not None and b is not None and abs(a - b) <= 3


def ranked(client,identity,rows,*,manual=False,exact=False):
    artist, album = norm(identity.artist), norm(identity.album)
    title = _song(identity.title, identity.artist)
    duration = seconds(identity.duration)
    ordered = []
    seen = set()
    for row in rows[:20]:
        if not isinstance(row,dict) or row.get("instrumental") is True:
            continue
        name = field(row.get("trackName") or row.get("name") or (identity.title if exact else None))
        credit = field(row.get("artistName") or (identity.artist if exact else None))
        record = field(row.get("albumName"))
        if not name or not credit:
            continue
        track = norm(name)
        same_title = bool(title and _song(name, credit) == title)
        same_artist = bool(artist and (artist == norm(credit) or _lead(identity.artist) == _lead(credit)))
        credited = identity.metadata.get("lyric_names") or ()
        if (not same_artist and credited and length_guard(identity.duration, row.get("duration"))
                and norm(credit) in {norm(item) for item in credited}):
            same_artist = True
        same_album = bool(album and album == norm(record))
        length = seconds(row.get("duration"))
        difference = abs(length-duration) if length and duration else None
        text = cleaned(client._result(row,identity.confidence))
        if not text or len(text.synced or "")>256000 or len(text.plain or "")>64000:
            continue
        token = (track,norm(credit),norm(record),length,bool(text.synced),word_sync(text))
        if token in seen:
            continue
        seen.add(token)
        # Never silently accept a different artist, a cover, a remix, or a weak title-only match.
        safe = same_title and (
            (same_artist and (difference is None or difference <= 5))
            or (not artist and difference is not None and difference <= 3)
        )
        quality = (int(safe), int(same_title), int(same_artist),
                   int(difference is not None), -(difference if difference is not None else 100000),
                   int(word_sync(text)), int(bool(text.synced)), int(same_album),
                   int(track == title), SequenceMatcher(None, title, track).ratio())
        ordered.append((quality,Match(name,credit,record,length,text)))
    if not ordered:
        return None
    ordered.sort(key=lambda pair: pair[0],reverse=True)
    best, match = ordered[0]
    ambiguous = not artist and any(score[0] and score[4] == best[4] and norm(other.artist)!=norm(match.artist)
                                   for score,other in ordered[1:])
    if not manual and best[0] and not ambiguous:
        info = identity.metadata.get("lyric_info")
        if isinstance(info, dict) and not identity.artist:
            info.update(artist=match.artist, album=match.album, source="LRCLIB")
        return version(match.lyrics, [m for _, m in ordered[:6]], 1)
    return Options(IdentityStatus.AMBIGUOUS,choices=tuple(m for _,m in ordered[:6]),
                   recommended=1 if best[0] and not ambiguous else 0,
                   note="Choose the recording that matches your track.")


def lookup(client, identity, *, manual=False):
    """Keep queries sequential, bounded and deduplicated. Count responses separate from usable results."""
    import requests
    identity = declared(identity)
    if not identity.title:
        return unavailable("No usable song title. Enter the title to search, or add a matching .lrc file.")
    info = identity.metadata.get("lyric_info", {})
    names = identity.metadata.get("lyric_names") or ()
    if not names and identity.artist:
        names = tuple(filter(None, (field(n) for n in re.split(r"\s*(?:,|;|\s&\s|\sfeat\.\s)\s*", identity.artist))))
    primary = names[0] if names else identity.artist
    queries = []

    def add(endpoint, **params):
        params = {k: v for k, v in params.items() if v}
        if (endpoint, params) not in queries:
            queries.append((endpoint, params))

    variants = aliases(identity.title)
    length = round(identity.duration or 0)
    if identity.artist:
        for artist in (identity.artist, primary):
            add("get", track_name=identity.title, artist_name=artist,
                album_name=identity.album, duration=length if 1 <= length <= 3600 else None)
        if len(queries) < 2 or not variants:
            add("search", track_name=identity.title, artist_name=primary)
    add("search", track_name=identity.title)
    # Exhaust exact fields first. Alternate spellings can only become picker choices.
    if not identity.artist:
        add("search", q=identity.title)
    # For a bilingual title, use the final slot for the native-script half
    # instead of repeating the full composite title as a free text query.
    bilingual = len(variants) == 2 and re.search(r"\s+[|/]\s+", identity.title)
    limit = 4 if identity.artist and not bilingual else 5
    for variant in variants[:max(0, limit-len(queries))]:
        add("search", track_name=variant)
    if identity.artist:
        add("search", q=identity.title)

    seen = set()
    best = None
    for endpoint, params in queries[:5]:
        if best and manual and endpoint == "get":
            continue
        try:
            rows = client._get(endpoint, params)
        except (requests.RequestException, ValueError):
            if best:
                return best
            raise
        info["requests"] = info.get("requests", 0) + 1
        if endpoint == "get":
            if not isinstance(rows, dict):
                continue
            rows = [rows]
        elif rows is None:
            rows = []
        elif not isinstance(rows, list):
            raise ValueError("Malformed lyrics search")
        for row in rows[:20]:
            if isinstance(row, dict):
                seen.add(tuple(str(row.get(k, ""))[:200] for k in ("id", "trackName", "artistName", "duration")))
        info["records"] = len(seen)
        variant_query = endpoint == "search" and params.get("track_name") in variants
        candidate = ranked(client, identity, rows, manual=manual or variant_query, exact=endpoint == "get")
        if candidate and variant_query:
            info["alternate"] = params["track_name"]
        if not candidate:
            if best and endpoint == "search" and manual:
                return best
            continue
        if candidate.status == IdentityStatus.IDENTIFIED:
            return merge_options(candidate, best, identity.duration) if best else candidate
        if manual and endpoint == "search":
            # Give the picker the exact version too when the broader search omits it.
            if best:
                return merge_options(best, candidate, identity.duration)
            return candidate
        best = merge_options(best, candidate) if best else candidate
        if endpoint == "search":
            return best
    if best:
        return best
    if seen:
        return unavailable("LRCLIB returned records, but none contained usable lyrics. You can add a matching .lrc file.")
    return unavailable("No lyrics records returned by LRCLIB. Try another spelling or add a matching .lrc file.")


def merge_options(first, second, duration=None):
    def priority(result):
        if not result.recommended:
            return (0, 0, 0, 0)
        item = result.choices[result.recommended - 1]
        difference = abs(item.duration - duration) if item.duration and duration else 100000
        return (1, -difference, int(word_sync(item.lyrics)), int(bool(item.lyrics.synced)))

    if priority(second) > priority(first):
        first, second = second, first
    entries = {}
    for item in (*first.choices, *second.choices):
        key = (norm(item.title), norm(item.artist), norm(item.album), item.duration, bool(item.lyrics.synced), word_sync(item.lyrics))
        entries.setdefault(key, item)
    return replace(first, choices=tuple(entries.values())[:6])
