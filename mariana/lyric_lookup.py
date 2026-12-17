"""Clean lyric sources and rank LRCLIB records for the active song."""
from __future__ import annotations

from dataclasses import dataclass, replace
from difflib import SequenceMatcher
import json
import math
import re
import unicodedata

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
            if (_SITE.search(line) and (_AD.search(line) or len(line.split()) <= 3)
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
    return replace(result,plain=plain,synced=synced) if plain or synced else None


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
        return dict(title=self.title,artist=self.artist,album=self.album,duration=self.duration,
                    timed=bool(re.search(r"(?m)^\s*\[\d{1,4}:\d{2}", self.lyrics.synced or "")))


@dataclass(slots=True)
class Options(LyricsResult):
    choices: tuple[Match,...] = ()
    note: str = ""


def unavailable(note, status=IdentityStatus.NO_LYRICS):
    return Options(status,note=note)


def ranked(client,identity,rows,*,manual=False,exact=False):
    title, artist, album = map(norm,(identity.title,identity.artist,identity.album))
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
        same_title = track == title
        same_artist = bool(artist and artist == norm(credit))
        same_album = bool(album and album == norm(record))
        length = seconds(row.get("duration"))
        difference = abs(length-duration) if length and duration else None
        text = cleaned(client._result(row,identity.confidence))
        if not text or len(text.synced or "")>256000 or len(text.plain or "")>64000:
            continue
        token = (track,norm(credit),norm(record),length,bool(text.synced))
        if token in seen:
            continue
        seen.add(token)
        # Never silently accept a different artist, a cover, a remix, or a weak title-only match.
        safe = (same_title and (same_artist and (difference is None or difference<=5)
                or not artist and difference is not None and difference<=3))
        quality = (int(safe),int(same_title),int(same_artist),int(same_album),
                   int(difference is not None and difference<=3),int(bool(text.synced)),
                   -(difference if difference is not None else 100000),
                   SequenceMatcher(None,title,track).ratio())
        ordered.append((quality,Match(name,credit,record,length,text)))
    if not ordered:
        return None
    ordered.sort(key=lambda pair: pair[0],reverse=True)
    best, match = ordered[0]
    ambiguous = not artist and any(score[0] and norm(other.artist)!=norm(match.artist)
                                   for score,other in ordered[1:])
    if not manual and best[0] and not ambiguous:
        return match.lyrics
    return Options(IdentityStatus.AMBIGUOUS,choices=tuple(m for _,m in ordered[:6]),
                   note="Choose the recording that matches your track.")


def lookup(client,identity,*,manual=False):
    identity = declared(identity)
    if not identity.title:
        return unavailable("No usable song title. Enter the title to search, or add a matching .lrc file.")
    search = {"track_name":identity.title}
    if identity.artist:
        search["artist_name"] = identity.artist
    if identity.artist and identity.album and identity.duration and not manual:
        params = {**search,"album_name":identity.album}
        if identity.duration and 1<=round(identity.duration)<=3600:
            params["duration"] = round(identity.duration)
        record = client._get("get",params)
        if isinstance(record,dict):
            exact = ranked(client,identity,[record],exact=True)
            if exact and exact.status==IdentityStatus.IDENTIFIED:
                return exact
    records = client._get("search",search)
    if records is not None and not isinstance(records,list):
        raise ValueError("Malformed lyrics search")
    result = ranked(client,identity,records or [],manual=manual)
    if result:
        return result
    if identity.artist and not manual:
        records = client._get("search",{"track_name":identity.title})
        if isinstance(records,list):
            result = ranked(client,identity,records)
            if result:
                return result
    return unavailable("No lyrics found for this title. Try another spelling or add an artist.")
