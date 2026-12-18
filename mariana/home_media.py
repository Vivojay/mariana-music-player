"""Resolve current Flow cards to public player IDs, never arbitrary renderer URLs."""

import html
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit
from xml.etree import ElementTree

from .artwork import SafeArtworkFetcher
from .homepage import _official_bandcamp_link, official_news_link

MEDIA_HOSTS = {"www.brooklynvegan.com", "cdn.brooklynvegan.com", "media.pitchfork.com",
               "pitchfork.com", "daily.bandcamp.com"}
VIDEO = re.compile(r"[A-Za-z0-9_-]{11}")
NUMBER = re.compile(r"[1-9][0-9]{0,13}")
YT_HOSTS = {"youtube.com", "youtube-nocookie.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
BC_HOST = re.compile(r"[a-z0-9-]{1,63}\.bandcamp\.com")
SMART = re.compile(r"(?:[a-z0-9-]{1,63}\.)?(?:ffm\.to|lnk\.to|song\.link|album\.link|linkfire\.com|fanlink\.to|presave\.io|ditto\.fm)")
SC_PATH = re.compile(r"[a-z0-9_-]{1,80}/(?:sets/)?[a-z0-9_-]{1,180}", re.I)
CARD = re.compile(r"(?:follow:)?editorial:[a-f0-9]{20}|destination:[a-z0-9-]{1,64}")
MAX_PLAYERS = 12


def _url(value, base=""):
    if not isinstance(value, str) or len(value) > 2048 or not value.strip():
        return None
    value = value.strip()
    if re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return None
    try:
        u = urlsplit(urljoin(base, "https:" + value if value.startswith("//") else value))
        if (u.scheme == "https" and u.hostname and u.netloc.lower() == u.hostname
                and re.fullmatch(r"[a-z0-9.-]+", u.hostname)):
            return u
    except ValueError:
        pass
    return None


def player_id(value):
    u = _url(value)
    if not u or not u.hostname:
        return None
    host, path = u.hostname.removeprefix("www."), u.path.strip("/")
    q = parse_qs(u.query)
    if host in YT_HOSTS:
        if path == "oembed" and q.get("url"):
            target = _url(q["url"][0])
            if (target and target.hostname and target.hostname.removeprefix("www.") in YT_HOSTS
                    and target.path.strip("/") != "oembed"):
                return player_id(target.geturl())
        if path == "watch":
            video = q.get("v", [""])[0]
        elif host == "youtu.be":
            video = path
        else:
            video = re.sub(r"^(?:embed|shorts|live|v)/", "", path) if "/" in path else ""
        if VIDEO.fullmatch(video) and video != "videoseries":
            return "youtube:" + video
        playlist = q.get("list", [""])[0]
        if path in {"playlist", "embed/videoseries", "watch"} and re.fullmatch(r"(?:PL|UU|OLAK5uy_)[A-Za-z0-9_-]{10,64}", playlist):
            return "ytlist:" + playlist
    if (host == "bandcamp.com" or BC_HOST.fullmatch(host)) and path.lower().startswith("embeddedplayer/"):
        ids = dict(re.findall(r"/(track|album)=([1-9][0-9]{0,13})(?=/|$)", path))
        for kind in ("track", "album"):
            if kind in ids:
                return f"bandcamp:{kind}:{ids[kind]}"
    if host == "open.spotify.com":
        m = re.fullmatch(r"(?:intl-[a-z-]+/)?(?:embed/)?(album|track|playlist|episode|show)/([a-zA-Z0-9]{22})", path)
        if m:
            return "spotify:" + ":".join(m.groups())
    if host in {"music.apple.com", "embed.music.apple.com"}:
        m = re.fullmatch(r"([a-z]{2})/(song|album|playlist)/(?:[^/]+/)?([A-Za-z0-9.-]{1,90})", path)
        if m:
            country, kind, key = m.groups()
            if kind == "album" and NUMBER.fullmatch(q.get("i", [""])[0]):
                kind, key = "song", q["i"][0]
            if ((kind == "playlist" and re.fullmatch(r"pl\.[A-Za-z0-9-]{6,80}", key))
                    or (kind != "playlist" and NUMBER.fullmatch(key))):
                return f"apple:{country}:{kind}:{key}"
    if host == "w.soundcloud.com" and path == "player":
        u = _url(q.get("url", [""])[0].replace("http://api.soundcloud.com/", "https://api.soundcloud.com/"))
        if not u or not u.hostname:
            return None
        host, path, q = u.hostname.removeprefix("www."), u.path.strip("/"), parse_qs(u.query)
    if "secret_token" in q:
        return None
    if host == "api.soundcloud.com" and re.fullmatch(r"(tracks|playlists)/[0-9]{1,14}", path):
        return "soundcloud:" + path.replace("/", ":")
    if host in {"soundcloud.com", "m.soundcloud.com"} and SC_PATH.fullmatch(path):
        user, suffix = path.split("/", 1)
        if user.lower() not in {"discover", "search", "you", "pages", "charts", "stream", "settings"} and suffix.lower() not in {
                "sets", "likes", "tracks", "reposts", "albums", "popular-tracks", "followers", "following"}:
            return "scpath:" + path
    if host in ("player.vimeo.com", "vimeo.com") and re.fullmatch(r"(?:video/)?[0-9]{5,14}", path) and "h" not in q:
        return "vimeo:" + path.split("/")[-1]
    return None


def public_clip(page, raw):
    u = _url(raw, page)
    if (u and u.hostname in MEDIA_HOSTS and not u.query and not u.fragment and len(u.geturl()) <= 512
            and ".." not in u.path.split("/") and re.fullmatch(r"/[A-Za-z0-9/_.-]+\.(?:mp4|webm|mp3|ogg|m4a)", u.path, re.I)):
        return "clip:" + u.geturl()
    return None


def _label(s):
    if not isinstance(s, str) or re.search(r"https?://|[<>\\]|[\x00-\x08\x0e-\x1f\u202a-\u202e\u2066-\u2069]", s, re.I):
        return ""
    return " ".join(s.split())[:96]


def _child(u, parent, performance):
    """Only follow public release/streaming links and same-site performance details."""
    host = u.hostname
    if u.query and re.search(r"token|signature|password|auth|secret", u.query, re.I):
        return None
    if BC_HOST.fullmatch(host) and re.fullmatch(r"/(?:album|track)/[a-zA-Z0-9_-]{1,180}/?", u.path):
        return "bandcamp"
    if SMART.fullmatch(host) and re.fullmatch(r"/[a-zA-Z0-9_-]{1,128}/?", u.path):
        return "release"
    if (performance and host == urlsplit(parent).hostname
            and u.path.rstrip("/") != urlsplit(parent).path.rstrip("/")
            and re.fullmatch(r"/[A-Za-z0-9_/-]{4,250}", u.path)
            and re.search(r"/(?:shows?|videos?|performances?|episodes?|sessions?|sets?|recording|broadcasts?|events?|concerts?|live|20[0-9]{2}|triplej)/.+|/[^/]*tiny-desk[^/]*", u.path, re.I)):
        return "performance"
    if performance and host.removeprefix("www.") == "youtube.com" and re.fullmatch(r"/(?:@[A-Za-z0-9_.-]{2,50}|channel/UC[A-Za-z0-9_-]{22})(?:/videos)?/?", u.path):
        return "channel"
    return None


# Read escaped URLs in structured data without evaluating scripts or accepting raw HTML.
ESCAPES = re.compile(r'\\(?:u00(2[fF]|3[aA]|26|3[dD]|3[fF]|22|3[cC]|3[eE])|(/))')
URL_TEXT = re.compile(r"""https?://[A-Za-z0-9.-]+/[^\s"'<>\\]{1,1700}""")
YT_FIELD = re.compile(r'''["'](?:youtube_?id|youtubeVideoId|youtubeVideo|ytId)["']\s*:\s*["']([a-zA-Z0-9_-]{11})["']''', re.I)
YT_RENDERER = re.compile(r'"(?:videoRenderer|gridVideoRenderer|reelItemRenderer|videoDetails)"\s*:\s*\{\s*"videoId"\s*:\s*"([a-zA-Z0-9_-]{11})"')


class PublicPlayers(HTMLParser):
    def __init__(self, page, performance=False, child=False):
        super().__init__()
        self.page = page
        self.host = urlsplit(page).hostname or ""
        self.performance = performance
        self.child = child
        self.players, self.labels, self.links = [], {}, {}
        self.budget = 1200
        self.script = False
        self.deferred = []
        self.title = ""

    def add(self, key, label=""):
        if not key:
            return
        if key not in self.players and len(self.players) < MAX_PLAYERS:
            self.players.append(key)
        if key in self.players and _label(label):
            self.labels.setdefault(key, _label(label))

    def consider(self, raw, label=""):
        if self.budget <= 0 or len(self.players) >= MAX_PLAYERS or not isinstance(raw, str) or len(raw) > 2048:
            return
        self.budget -= 1
        u = _url(raw, self.page)
        if not u:
            return
        key = player_id(u.geturl()) or public_clip(self.page, u.geturl())
        if key:
            self.add(key, label)
        elif not self.child and len(self.links) < 32:
            kind = _child(u, self.page, self.performance)
            if kind:
                self.links.setdefault(u._replace(query="", fragment="").geturl(), kind)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.script = True
        label = a.get("title") or a.get("aria-label") or a.get("data-title") or ""
        if tag == "meta" and (a.get("property") or "").lower() == "og:title":
            self.title = _label(a.get("content"))
        if (a.get("data-provider") or a.get("data-plyr-provider") or "").lower() == "youtube":
            ident = a.get("data-plyr-embed-id") or a.get("data-id") or ""
            if VIDEO.fullmatch(ident):
                self.add("youtube:" + ident, label)
        if self.host.endswith(".bandcamp.com") or self.host == "bandcamp.com":
            for kind in ("album", "track"):
                key = a.get("data-" + kind + "-id") or a.get("data-" + kind + "id") or ""
                if NUMBER.fullmatch(key):
                    self.add("bandcamp:" + kind + ":" + key, label)
                    break
            ident = a.get("data-tralbum-id") or a.get("data-item-id") or ""
            kind = a.get("data-tralbum-type") or a.get("data-item-type") or ""
            if NUMBER.fullmatch(ident) and kind in {"album", "track", "a", "t"}:
                self.add("bandcamp:" + ("album" if kind.startswith("a") else "track") + ":" + ident, label)
            raw = a.get("data-tralbum") or ""
            if raw and len(raw) <= 800000 and "data-tralbum" in a:
                try:
                    info = json.loads(raw)
                    cur = info.get("current") or {}
                    kind = {"t": "track", "a": "album", "track": "track", "album": "album"}.get(str(cur.get("type") or ""))
                    ident = str(cur.get("id") or "")
                    if kind and NUMBER.fullmatch(ident):
                        self.add(f"bandcamp:{kind}:{ident}", _label(cur.get("title")))
                except (ValueError, TypeError, AttributeError, RecursionError):
                    pass
            if tag == "meta" and a.get("name") == "bc-page-properties":
                try:
                    data = json.loads(a.get("content") or "{}")
                    for kind in ("track", "album"):
                        ident = str(data.get(kind + "_id") or "")
                        if NUMBER.fullmatch(ident):
                            self.add(f"bandcamp:{kind}:{ident}")
                            break
                except (ValueError, AttributeError, RecursionError):
                    pass
        for attr in ("data-youtube-id", "data-youtube-video-id", "data-yt-id", "data-youtube", "videoid", "data-video-id"):
            value = a.get(attr) or ""
            if VIDEO.fullmatch(value) and (attr not in ("videoid", "data-video-id") or "youtube" in (
                    tag + " " + (a.get("class") or "") + " " + (a.get("data-provider") or "")).lower()):
                self.add("youtube:" + value, label)
        for attr in ("src", "data-src", "data-lazy-src", "data-embed-url", "data-video-url", "data-url",
                     "data-original", "data-href", "data-lazy", "data-src-url", "data-iframe-src", "href", "content",
                     "data-embed", "data-player", "srcdoc", "data-html", "data-embed-html", "data-props"):
            raw = a.get(attr)
            if not raw:
                continue
            if raw.lstrip().startswith(("{", "[", "<", "https%3A", "https:\\/")):
                if len(self.deferred) < 100:
                    self.deferred.append(raw)
            elif tag not in {"img", "link", "script", "style"}:
                self.consider(raw, label)

    def handle_endtag(self, tag):
        if tag == "script":
            self.script = False

    def handle_data(self, data):
        if self.script and len(self.deferred) < 100:
            self.deferred.append(data)

    def finish(self):
        self.close()
        for data in self.deferred:
            if self.budget <= 0 or len(self.players) >= MAX_PLAYERS:
                break
            if data.startswith("https%3A"):
                from urllib.parse import unquote
                data = unquote(data)
            data = html.unescape(ESCAPES.sub(lambda m: "/" if m[2] else chr(int(m[1], 16)), data))
            for m in YT_FIELD.finditer(data):
                self.add("youtube:" + m[1])
            if self.host.removeprefix("www.") in YT_HOSTS:
                for m in YT_RENDERER.finditer(data):
                    self.add("youtube:" + m[1])
            for m in URL_TEXT.finditer(data):
                if self.budget <= 0 or len(self.players) >= MAX_PLAYERS:
                    break
                self.consider(m[0].rstrip("),;"))
        self.deferred.clear()
        return self


class _Problem(Exception):
    """Fixed reason codes are the only errors shared with a viewer."""


class _PlayerRedirect(Exception):
    pass


class _ScopedFetcher(SafeArtworkFetcher):
    def __init__(self, page, accept, timeout):
        super().__init__(accept=accept, timeout=(min(timeout, 2), min(timeout, 3)),
                         total_timeout=timeout, max_redirects=2, user_agent="Mariana-Home/1.1")
        self.origin = urlsplit(page).hostname
        self.current = page

    def _validate_public_target(self, value):
        u = _url(value)
        if not u or not u.hostname or not self.origin:
            raise _Problem("redirect")
        if value != self.current and (key := player_id(value)):
            raise _PlayerRedirect(key)
        if u.hostname.removeprefix("www.") != self.origin.removeprefix("www."):
            raise _Problem("redirect")
        super()._validate_public_target(value)
        self.current = value


def _fetch(page, accept, size, timeout):
    fetcher = _ScopedFetcher(page, accept, timeout)
    try:
        result = fetcher.fetch(page, max_bytes=size, cancel=threading.Event())
        return fetcher.current, (result.content_type or "").split(";")[0].lower(), result.data
    except (_PlayerRedirect, _Problem):
        raise
    except Exception as exc:
        text = str(exc).lower()
        status = getattr(getattr(exc.__cause__, "response", None), "status_code", None)
        if status in (401, 403, 429, 451):
            raise _Problem("blocked") from None
        if "size limit" in text:
            raise _Problem("size") from None
        if "time limit" in text or "timeout" in type(exc.__cause__).__name__.lower():
            raise _Problem("timeout") from None
        raise _Problem("network") from None
    finally:
        fetcher.close()


def _read(page, performance=False, child=False):
    parser = PublicPlayers(page, performance, child)
    if direct := player_id(page):
        parser.add(direct)
        return parser
    channel = re.fullmatch(r"https://(?:www\.)?youtube\.com/channel/UC([a-zA-Z0-9_-]{22})/?", page)
    if channel:
        try:
            _, _, feed = _fetch("https://www.youtube.com/feeds/videos.xml?channel_id=UC" + channel[1],
                                "application/atom+xml,application/xml,text/xml", 512000, 4)
            if not re.search(br"<!\s*(?:DOCTYPE|ENTITY)", feed, re.I):
                for entry in ElementTree.fromstring(feed.decode("utf-8")).findall("{*}entry")[:10]:
                    video = entry.findtext("{*}videoId") or ""
                    if VIDEO.fullmatch(video):
                        parser.add("youtube:" + video, entry.findtext("{*}title") or "")
        except (_Problem, _PlayerRedirect, ElementTree.ParseError, UnicodeError, ValueError):
            pass
        parser.add("ytlist:UU" + channel[1], "Channel uploads")
        return parser
    try:
        final, mime, data = _fetch(page, "text/html,application/xhtml+xml",
                                  2_000_000 if child else 4_000_000, 4 if child else 6)
    except _PlayerRedirect as exc:
        parser.add(exc.args[0])
        return parser
    if mime not in {"text/html", "application/xhtml+xml"}:
        raise _Problem("format")
    if re.search(br"_cf_chl_opt|cf-chl-|<title[^>]*>\s*(?:just a moment|access denied|attention required)", data, re.I):
        raise _Problem("blocked")
    parser = PublicPlayers(final, performance, child)
    parser.feed(data.decode("utf-8", "replace"))
    return parser.finish()


def _result(parser, status):
    return {"ok": True, "players": parser.players, "labels": [parser.labels.get(key, "") for key in parser.players],
            "mediaStatus": status}


def _discover(url, performance):
    page = _read(url, performance)
    # Prefer IDs published directly on the current page. Never chain more than one hop.
    direct_count = len(page.players)
    if direct_count:
        # A review can mention an older video before linking the new release.
        links = [link for link, kind in page.links.items()
                 if kind == "release" or (kind == "bandcamp" and not any(
                     key.startswith("bandcamp:") for key in page.players))][:2]
        if not links or direct_count >= MAX_PLAYERS:
            return _result(page, "direct")
    else:
        links = sorted(page.links, key=lambda link: page.links[link] == "channel")[:4]
        if not links:
            return _result(page, "empty")
    jobs = [_POOL.submit(_read, link, performance, True) for link in links]
    done, pending = wait(jobs, timeout=5)
    for job in pending:
        job.cancel()
    failed = bool(pending)
    for job in jobs:
        if job not in done:
            continue
        try:
            detail = job.result()
        except Exception:
            failed = True
            continue
        for key in detail.players:
            page.add(key, detail.labels.get(key) or detail.title)
    if direct_count:
        return _result(page, "mixed" if len(page.players) > direct_count else "direct")
    return _result(page, "linked" if page.players else "partial" if failed else "empty")


def _search_terms(title):
    """Use only public card metadata and never a renderer-supplied search string."""
    text = _label(title)
    quoted = re.search(r'[“"\u2018]([^”"’]{2,75})[”"’]', text)
    artist = text[:quoted.start()] if quoted else text
    artist = re.split(r"\s+(?:announc(?:e|es|ed)|share[s]?|release[s]?|drop[s]?|cover[s]?|debut[s]?|"
                      r"return[s]?|unveil[s]?|perform[s]?|play[s]?|reveal[s]?|premiere[s]?|sign[s]?|"
                      r"line up|add[s]?|to tour|to release|tour dates|on tour|with|feat\.?|ft\.?)\s", artist, maxsplit=1, flags=re.I)[0]
    artist = re.sub(r"^(?:watch|listen to|listen|stream|premiere|video)[: ]+", "", artist, flags=re.I)
    artist = re.split(r"\s+[–—-]\s+|[,|:]", artist, maxsplit=1)[0].strip(" .")
    artist = re.sub(r"(?:['’]s)?\s*(?:new (?:song|video|single|album)|new)$", "", artist, flags=re.I)
    artist = re.sub(r"['’]s$", "", artist).strip()
    if not artist or len(artist.split()) > 7 or re.match(r"^(?:(?:the )?best |top \d|how |why |our |new music|these |what |this week)", artist, re.I):
        return "", ""
    return artist, quoted[1].strip(" ,.") if quoted else ""


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def _related(url, title):
    page = PublicPlayers(url)
    artist, song = _search_terms(title)
    if not _words(artist):
        return _result(page, "ambiguous")
    now = time.monotonic()
    with _QUOTA_LOCK:
        _CALLS[:] = [t for t in _CALLS if now - t < 60]
        if len(_CALLS) >= 15:
            return _result(page, "limit")
        _CALLS.append(now)
    search = "https://itunes.apple.com/search?" + urlencode({
        "term": (artist + " " + song).strip(), "country": "IN", "media": "music", "entity": "song", "limit": 12,
    })
    _, mime, body = _fetch(search, "application/json,text/javascript", 256000, 5)
    if mime not in {"application/json", "text/javascript", "application/javascript", "text/json", "text/plain"}:
        raise _Problem("format")
    rows = json.loads(body)["results"]
    for row in rows[:12]:
        if not isinstance(row, dict) or row.get("kind") != "song":
            continue
        name, track = _label(row.get("artistName")), _label(row.get("trackName"))
        # Don't substitute a popular song by a different performer or an unrelated recording.
        if not track or _words(name) != _words(artist) or (song and _words(song) != _words(track)):
            continue
        ident = str(row.get("trackId"))
        if NUMBER.fullmatch(ident) and len(page.players) < 5:
            page.add("apple:in:song:" + ident, f"{name} · {track}")
    return _result(page, "related" if page.players else "nomatch")


_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="home-links")
_QUOTA_LOCK = threading.Lock()
_CALLS = []


# Clearly marked archive options for official performance directories, never for news.
_ARCHIVE = {
    "https://boilerroom.tv/": ("c0-hvjV2A5Y", "Fred again.. · London"),
    "https://colorsxstudios.com/": ("fYwRsJAPfec", "Jorja Smith · Blue Lights"),
    "https://www.bookclub.radio/": ("f9q3_4LeoSQ", "Tinzo · Brooklyn"),
    "https://www.cercle.io/": ("sCNlt5nvSI8", "FKJ · Salar de Uyuni"),
    "https://www.npr.org/series/tiny-desk-concerts/": ("QrR_gm6RqCo", "Mac Miller · Tiny Desk"),
    "https://www.abc.net.au/triplej/programs/like-a-version": ("Y1eAR92dTPE", "DMA’S · Believe"),
}


class HomeMedia:
    def __init__(self, homepage):
        self.homepage = homepage
        self.lock = threading.Lock()
        self.pending = set()
        self.cache = {}

    def lookup(self, item_id):
        if not isinstance(item_id, str):
            return {"ok": False}
        related = item_id.startswith("related:")
        key = item_id.removeprefix("related:")
        if not CARD.fullmatch(key) or (related and key.startswith("destination:")):
            return {"ok": False}
        key = key.removeprefix("follow:")
        current = self.homepage.snapshot(include_local=False)
        if not current["online_enabled"]:
            return {"ok": False}
        performance = key.startswith("destination:")
        sections = {"performance-links"} if performance else {"culture", "pitchfork-news", "following-news"}
        card = next((item for section in current["sections"] if section["key"] in sections
                     for item in section["items"] if item["id"].removeprefix("follow:") == key), None)
        if not card:
            return {"ok": False}
        link = card.get("link")
        url = link if performance else official_news_link(link) or _official_bandcamp_link(link)
        if not _url(url):
            return {"ok": False}
        title = card.get("title") if related else None
        cache_key = (url, related, title)
        with self.lock:
            now = time.monotonic()
            self.cache = {k: v for k, v in self.cache.items() if v[0] > now}
            if cache_key in self.cache:
                return self.cache[cache_key][1]
            if cache_key not in self.pending:
                if len(self.pending) >= 3:
                    return _result(PublicPlayers(url), "busy")
                self.pending.add(cache_key)
                try:
                    threading.Thread(target=self._load, args=(cache_key, performance), daemon=True, name="home-media").start()
                except RuntimeError:
                    self.pending.discard(cache_key)
                    return _result(PublicPlayers(url), "busy")
        return {"ok": True, "pending": True}

    def _load(self, key, performance):
        url, related, title = key
        try:
            result = _related(url, title) if related else _discover(url, performance)
        except _Problem as exc:
            result = _result(PublicPlayers(url), exc.args[0])
        except Exception:
            result = _result(PublicPlayers(url), "parse")
        if performance and not result["players"] and url in _ARCHIVE:
            video, title = _ARCHIVE[url]
            result.update(players=["youtube:" + video], labels=[title], mediaStatus="archive")
        with self.lock:
            self.pending.discard(key)
            if len(self.cache) >= 48:
                self.cache.pop(next(iter(self.cache)))
            ttl = 90 if result["mediaStatus"] == "archive" else 900 if result["players"] else 60 if result["mediaStatus"] in {"empty", "ambiguous", "nomatch"} else 4
            self.cache[key] = (time.monotonic() + ttl, result)
