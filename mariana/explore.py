"""Shared artist, release and edition navigation for the native and paired player."""
from __future__ import annotations

import re
import threading
import unicodedata

from .albums import _artist_credit
from .artist_catalogues import apple_country, apple_id, apple_rows

PAGE = 24
MBID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
TYPES = ("album", "single", "ep", "compilation", "live", "remix", "soundtrack", "other")
HELP = """explore NAME             Search artists, albums and recordings
explore local NAME       Search tagged local albums and tracks offline
explore open NUMBER      Open an artist, edition or album
explore next | back      Browse more results or return
explore artist MBID      Open an exact MusicBrainz artist
explore apple NAME       Search the configured Apple storefront
Use album play or album queue with a displayed album ID. Playback depends on availability."""


def _text(value):
    return " ".join("".join(ch if ch.isprintable() else " " for ch in str(value or "")).split())[:220]


def _key(value):
    return "".join(c for c in unicodedata.normalize("NFKD", _text(value).casefold()) if not unicodedata.combining(c))


def _desc(*values):
    return " · ".join(filter(None, map(_text, values)))


def _target(view, key, **extra):
    return {"view": view, "key": key, **extra}


def _row(kind, title, detail: str | None = "", target=None, **data):
    return dict(kind=kind, title=_text(title), detail=_text(detail), target=target, **data)


def _id(row):
    value = row.get("id")
    return value if isinstance(value, str) and MBID.fullmatch(value) else ""


def _items(data, key):
    return [r for r in data.get(key, []) if isinstance(r, dict) and _id(r)]


def _credits(data):
    rows = []
    for item in data.get("artist-credit") or []:
        artist = item.get("artist") if isinstance(item, dict) else None
        if isinstance(artist, dict) and _id(artist):
            rows.append(_row("Artist", artist.get("name"), artist.get("disambiguation"),
                             _target("artist", artist["id"])))
    return rows


def _group(row):
    kind = row.get("primary-type") or "Release"
    return _row(kind, row.get("title"), _desc(_artist_credit(row), row.get("first-release-date"),
                *(row.get("secondary-types") or []), row.get("disambiguation")), _target("group", row["id"]))


def _collection_kind(item):
    # The storefront's generic collection type is often "Album" even when
    # the name explicitly identifies a single or EP. Keep the provider title.
    title = _text(item.get("collectionName"))
    suffix = re.search(r"\s+[-–—]\s+(single|ep)$", title, re.I)
    kind = suffix[1] if suffix else _text(item.get("collectionType"))
    return {"single": "Single", "ep": "EP"}.get(kind.casefold(), "Album")


def _more(data, entity, offset):
    return offset + PAGE < int(data.get("count", data.get(entity + "-count", 0)))


class Explorer:
    def __init__(self, albums, client):
        self.albums, self.client = albums, client
        self.history = []
        self.lock = threading.Lock()

    def page(self, request):
        if set(request) - {"view", "key", "offset", "type"}:
            raise ValueError("Unexpected search option.")
        view, key = request.get("view", "search"), request.get("key")
        offset, kind = request.get("offset", 0), request.get("type", "")
        if (not isinstance(view, str) or not isinstance(key, str) or not 1 <= len(key.strip()) <= 220
                or not key.isprintable() or type(offset) is not int or not 0 <= offset <= 100000
                or kind not in ("", *TYPES) or (kind and view != "artist")):
            raise ValueError("Choose a valid catalogue page.")
        key = key.strip()
        result = {"title": key, "detail": "", "rows": [], "request": dict(request), "more": False}
        if view in {"search", "local", "library", "disc"}:
            self._local(result, view, key, offset)
            if view == "search":
                self._search(result, key, offset)
        elif view == "apple" or (view in {"apple-artist", "apple-album"} and apple_id(key)):
            self._storefront(result, view, key, offset)
        elif view in {"artist", "group", "release", "song"} and MBID.fullmatch(key):
            self._browse(result, view, key, offset, kind)
        else:
            raise ValueError("Choose an artist, recording or release from the results.")
        return result

    def _local(self, result, view, key, offset):
        records = self.albums.local_albums(persist=False)
        if view == "disc":
            album = next((a for a in records if a.album_id == key), None)
            if not album:
                raise ValueError("This album is no longer in the library.")
            self.albums._persist(album)
            result.update(title=_text(album.title), detail=_desc(album.album_artist, album.date, "Library"), album=key)
            result["rows"].append(_row("Artist", album.album_artist, "Library", _target("library", _text(album.album_artist))))
            self._tracks(result, album.tracks, offset)
            return
        term = _key(key)
        artists, albums, tracks = {}, [], []
        for album in records:
            name, target = _text(album.album_artist), _target("disc", album.album_id)
            if view == "library":
                if term != _key(name):
                    continue
            else:
                if term in _key(name):
                    artists[name] = _row("Artist", name, "Library", _target("library", name))
                for track in album.tracks:
                    if term in _key(track.title):
                        tracks.append(_row("Recording", track.title, _desc(track.artist, album.title, "Library"), target))
                if term not in _key(_desc(name, album.title)):
                    continue
            albums.append(_row("Album", album.title, _desc(name, album.date, "Library"), target))
        rows = [*artists.values(), *albums, *tracks]
        result.update(detail=f"Library · {len(rows)} matches", rows=rows[offset:offset+PAGE], more=len(rows) > offset+PAGE)
        if view == "library":
            result["rows"].append(_row("Search", "Search online for " + key, "MusicBrainz", _target("search", key)))

    def _search(self, result, key, offset):
        # Quote literal user terms. A catalogue outage must never hide local matches.
        query = '"' + key.replace("\\", "\\\\").replace('"', '\\"') + '"'
        result["title"] = "Results for “" + key + "”"
        counts = [result["detail"]]
        for entity, field in (("artist", "artist"), ("release-group", "releasegroup"), ("recording", "recording")):
            try:
                data = self.client.explore(entity + "/", query=field + ":" + query, limit=PAGE, offset=offset)
            except ValueError as exc:
                missing = {"artist": "Artist", "release-group": "Release", "recording": "Recording"}[entity]
                counts.append(f"{missing} search incomplete")
                result["notice"] = _text(exc)
                break
            result["more"] |= _more(data, entity, offset)
            counts.append(f"{data.get('count', 0)} " + {"artist": "artists", "recording": "recordings",
                                                         "release-group": "releases"}[entity])
            for row in _items(data, entity + "s"):
                if entity == "artist":
                    card = _row("Artist", row.get("name"), _desc(row.get("disambiguation"), row.get("country"),
                                row.get("type"), "MusicBrainz"), _target("artist", row["id"]))
                elif entity == "recording":
                    card = _row("Recording", row.get("title"), _desc(_artist_credit(row), row.get("first-release-date")),
                                _target("song", row["id"]))
                else:
                    card = _group(row)
                result["rows"].append(card)
        result["detail"] = _desc(*counts)
        result["alternate"] = _target("apple", key)

    def _browse(self, result, view, key, offset, kind):
        read = self.client.explore
        args = {"limit": PAGE, "offset": offset}
        if view == "artist":
            person = read("artist/" + key, inc="genres+aliases")
            if _id(person) != key:
                raise ValueError("This artist is unavailable.")
            area = person.get("area") or {}
            life = person.get("life-span") or {}
            genres = sorted(person.get("genres") or [], key=lambda g: g.get("count", 0), reverse=True)
            result.update(title=_text(person.get("name")), follow=key, types=TYPES,
                          detail=_desc(person.get("disambiguation"), person.get("type"), area.get("name"),
                                       life.get("begin"), life.get("end"), *(g.get("name") for g in genres[:4])))
            aliases = [r.get("name") for r in person.get("aliases", []) if r.get("name") and r.get("name") != person.get("name")]
            if aliases:
                result["detail"] = _desc(result["detail"], "Also known as " + ", ".join(map(_text, aliases[:3])))
            if kind:
                args["type"] = kind
            data = read("release-group/", artist=key, inc="artist-credits", **args)
            groups = _items(data, "release-groups")
            groups.sort(key=lambda r: r.get("first-release-date") or "", reverse=True)
            result.update(total=data.get("release-group-count", len(groups)), more=_more(data, "release-group", offset),
                          rows=[_group(r) for r in groups])
        elif view in {"group", "song"}:
            entity = "release-group" if view == "group" else "recording"
            info = read(entity + "/" + key, inc="artist-credits")
            if _id(info) != key:
                raise ValueError("This release is unavailable.")
            data = read("release/", **{entity: key}, inc="media+artist-credits", **args)
            rows = _credits(info)
            # MusicBrainz may truncate a page early based on total track count.
            consumed = len(data.get("releases", []))
            for item in _items(data, "releases"):
                formats = dict.fromkeys(_text(m.get("format")) for m in item.get("media", []))
                rows.append(_row("Edition", item.get("title"), _desc(item.get("date"), item.get("country"),
                                 item.get("status"), *formats, item.get("disambiguation")), _target("release", item["id"])))
            result.update(title=_text(info.get("title")), detail=_desc(_artist_credit(info), "Choose an edition"),
                          rows=rows, more=bool(consumed and offset + consumed < int(data.get("release-count", 0))),
                          nextOffset=offset + consumed, total=data.get("release-count"))
        else:
            payload = read("release/" + key, inc="recordings+artist-credits+release-groups+media")
            if _id(payload) != key or not payload.get("title"):
                raise ValueError("This edition is unavailable.")
            album = self.albums._release_stub(payload)
            tracks = self.albums._remote_tracks(album, payload)
            if not tracks:
                raise ValueError("No tracks are indexed for this edition.")
            result.update(title=_text(album.title), detail=_desc(album.album_artist, album.date, album.country),
                          album=self.albums.remember_edition(payload), rows=_credits(payload))
            self._tracks(result, tracks, offset)

    @staticmethod
    def _tracks(result, tracks, offset):
        result.update(total=len(tracks), more=offset + PAGE < len(tracks))
        for t in tracks[offset:offset+PAGE]:
            duration = f"{int(t.duration)//60}:{int(t.duration)%60:02d}" if t.duration else ""
            result["rows"].append(_row("Track", t.title, _desc(f"{t.disc_number}.{t.track_number}", t.artist,
                                                               duration), number=t.position))

    @staticmethod
    def _storefront(result, view, key, offset):
        if view == "apple":
            items = apple_rows("search", term=key, media="music", entity="musicArtist", limit=200)
        else:
            items = apple_rows("lookup", id=key[6:], entity="album" if view == "apple-artist" else "song", limit=200)
        rows = []
        for item in items:
            artist = apple_id("apple:" + str(item.get("artistId")))
            album = apple_id("apple:" + str(item.get("collectionId")))
            name = _text(item.get("artistName"))
            if item.get("wrapperType") == "artist" and artist:
                if view == "apple":
                    rows.append(_row("Artist", name, item.get("primaryGenreName"), _target("apple-artist", artist)))
                elif artist == key:
                    result.update(title=name, follow=artist)
            elif item.get("wrapperType") == "collection" and album:
                if view == "apple-album" and key == album:
                    result.update(title=_text(item.get("collectionName")))
                    if artist:
                        rows.append(_row("Artist", name, "", _target("apple-artist", artist)))
                else:
                    rows.append(_row(_collection_kind(item), item.get("collectionName"), _desc(name, item.get("releaseDate", "")[:10]),
                                     _target("apple-album", album)))
            elif item.get("kind") == "song" and album == key:
                rows.append(_row("Track", item.get("trackName"), _desc(item.get("trackNumber"), name),
                                 _target("search", _text(item.get("trackName")))))
        result.update(detail=f"Apple Music · {apple_country()} · up to 200 catalogue entries",
                      rows=rows[offset:offset+PAGE], more=len(rows) > offset+PAGE, total=len(rows))

    def command(self, args):
        op = args[0].casefold() if args else "help"
        if op in {"help", "?"}:
            return HELP
        with self.lock:
            previous = self.history[-1] if self.history else None
            artist_name = ""
            if op == "back" and len(args) == 1 and len(self.history) > 1:
                self.history.pop()
                return self._format(self.history[-1])
            if op == "open" and len(args) == 2 and previous and args[1].isdecimal():
                index = int(args[1]) - 1
                if not 0 <= index < len(previous["rows"]):
                    raise ValueError("Choose a displayed number.")
                row = previous["rows"][index]
                if not row["target"]:
                    return f"album play {previous['album']} --tracks {row['number']}"
                target = row["target"]
                artist_name = row["title"]
            elif op == "next" and len(args) == 1 and previous and previous["more"]:
                target = dict(previous["request"], offset=previous.get("nextOffset", previous["request"].get("offset", 0)+PAGE))
                artist_name = previous["title"]
            elif op in {"open", "next", "back"}:
                raise ValueError("No such selection or page. Try explore NAME.")
            elif op in {"local", "artist", "apple", "search"} and len(args) > 1:
                target = _target("apple-artist" if op == "artist" and apple_id(args[1]) else op, " ".join(args[1:]))
            else:
                target = _target("search", " ".join(args))
            try:
                result = self.page(target)
            except ValueError as exc:
                # Preserve the previous page and its row numbers. Only contact
                # another catalogue when the listener explicitly chooses it.
                if target["view"] == "artist" and artist_name:
                    raise ValueError(f"{exc}\nTry the alternate catalogue with  explore apple {artist_name}") from exc
                raise
            self.history = [*self.history[-19:], result]
            return self._format(result)

    @staticmethod
    def _format(result):
        lines = [_desc(result["title"], result["detail"], result.get("notice"))]
        for n, item in enumerate(result["rows"], 1):
            lines.append(f"{n:>3}  {item['kind']:<10}  " + _desc(item["title"], item["detail"]))
        if result.get("notice") and result.get("alternate"):
            lines.append("Try the alternate catalogue with  explore apple " + result["alternate"]["key"])
        elif not result["rows"]:
            lines.append("No matches on this page. Try another name or explore apple NAME.")
        if "follow" in result:
            lines.append("artist follow " + result["follow"])
        if "album" in result:
            lines.append("album play " + result["album"] + "  ·  album queue " + result["album"])
        lines.append("explore open NUMBER · explore back" + (" · explore next" if result["more"] else ""))
        return "\n".join(lines)
