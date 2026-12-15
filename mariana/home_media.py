"""Extract public player identifiers from a current Home article on demand."""

import re
import threading
import time
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

from .artwork import SafeArtworkFetcher
from .homepage import _official_bandcamp_link, official_news_link


def player_id(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit("https:" + value if value.startswith("//") else value)
        if url.scheme != "https" or url.username is not None or url.port is not None:
            return None
        host = (url.hostname or "").removeprefix("www.")
    except ValueError:
        return None
    path = url.path.strip("/")
    if host in ("youtube.com", "youtube-nocookie.com", "youtu.be", "m.youtube.com"):
        if path == "watch":
            path = parse_qs(url.query).get("v", [""])[0]
        elif host != "youtu.be":
            path = re.sub(r"^(?:embed|shorts|live)/", "", path)
        if re.fullmatch(r"[\w-]{11}", path, re.ASCII):
            return "youtube:" + path
    if host == "bandcamp.com":
        match = re.match(r"EmbeddedPlayer/(track|album)=(\d{1,14})(?:/|$)", path, re.ASCII)
        if match:
            return "bandcamp:" + ":".join(match.groups())
    if host == "open.spotify.com":
        match = re.fullmatch(r"(?:embed/)?(album|track|playlist|episode)/([a-zA-Z0-9]{22})", path)
        if match:
            return "spotify:" + ":".join(match.groups())
    if host == "w.soundcloud.com" and path == "player":
        target = parse_qs(url.query).get("url", [""])[0]
        match = re.fullmatch(r"https://api.soundcloud.com/(tracks|playlists)/([0-9]{1,14})", target)
        if match:
            return "soundcloud:" + ":".join(match.groups())
    if host in ("player.vimeo.com", "vimeo.com") and re.fullmatch(r"(?:video/)?[0-9]{5,14}", path):
        return "vimeo:" + path.split("/")[-1]
    return None


MEDIA_HOSTS = {"www.brooklynvegan.com", "cdn.brooklynvegan.com", "media.pitchfork.com",
               "pitchfork.com", "daily.bandcamp.com"}


def public_clip(page, raw):
    if not raw or len(raw) > 512:
        return None
    try:
        url = urlsplit(urljoin(page, raw))
    except ValueError:
        return None
    if (url.scheme == "https" and url.netloc in MEDIA_HOSTS and not url.query and not url.fragment
            and re.fullmatch(r"/[A-Za-z0-9/_.-]+\.(?:mp4|webm|mp3|ogg|m4a)", url.path, re.I)):
        return "clip:" + url.geturl()
    return None


class PublicPlayers(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.players = []

    def handle_starttag(self, tag, attrs):
        if len(self.players) >= 12:
            return
        if tag in ("audio", "video", "source"):
            clip = public_clip(self.page, dict(attrs).get("src"))
            if clip and clip not in self.players:
                self.players.append(clip)
            return
        if tag not in ("iframe", "a", "embed", "div", "meta", "lite-youtube"):
            return
        values = dict(attrs)
        for key in ("src", "data-src", "data-lazy-src", "data-embed-url", "href", "content"):
            item = player_id(values.get(key))
            if item and item not in self.players:
                self.players.append(item)
                return
        video = values.get("data-youtube-id") or (values.get("videoid") if tag == "lite-youtube" else None)
        if video and re.fullmatch(r"[a-zA-Z0-9_-]{11}", video) and "youtube:" + video not in self.players:
            self.players.append("youtube:" + video)


def _read_players(link):
    fetcher = SafeArtworkFetcher(accept="text/html", timeout=(2, 3), total_timeout=6, max_redirects=0)
    try:
        page = fetcher.fetch(link, max_bytes=2_000_000, cancel=threading.Event())
        if (page.content_type or "").lower() not in {"text/html", "application/xhtml+xml"}:
            return []
        if b"cf-chl-" in page.data or b"/cdn-cgi/challenge-platform/" in page.data:
            return []
        parser = PublicPlayers(link)
        parser.feed(page.data.decode("utf-8", errors="replace"))
        return parser.players
    finally:
        fetcher.close()


class HomeMedia:
    """Keep network I/O off the desktop control and paired session threads."""

    def __init__(self, homepage):
        self.homepage = homepage
        self.lock = threading.Lock()
        self.pending = set()
        self.cache = {}

    def lookup(self, item_id):
        if not isinstance(item_id, str) or not re.fullmatch(r"(?:follow:)?editorial:[a-f0-9]{20}|destination:[a-z0-9-]{1,64}", item_id):
            return {"ok": False}
        current = self.homepage.snapshot(include_local=False)
        if not current["online_enabled"]:
            return {"ok": False}
        key = item_id.removeprefix("follow:")
        if key.startswith("destination:"):
            url = next((item.get("link") for section in current["sections"] if section["key"] == "performance-links"
                        for item in section["items"] if item["id"] == key), None)
            if not url or not url.startswith("https://"):
                return {"ok": False}
        else:
            link = next((item.get("link") for section in current["sections"] if section["key"] == "culture"
                         for item in section["items"] if item["id"] == key), None)
            url = official_news_link(link) or _official_bandcamp_link(link)
        if not url:
            return {"ok": False}
        with self.lock:
            now = time.monotonic()
            self.cache = {uri: result for uri, result in self.cache.items() if result[0] > now}
            if url in self.cache:
                return {"ok": True, "players": self.cache[url][1]}
            if url not in self.pending:
                if len(self.pending) >= 2:
                    return {"ok": False}
                self.pending.add(url)
                threading.Thread(target=self._load, args=(url,), daemon=True, name="home-media").start()
        return {"ok": True, "pending": True}

    def _load(self, url):
        try:
            players = _read_players(url)
        except Exception:
            # The source link remains available even if the publisher rejects the request.
            players = []
        with self.lock:
            self.pending.discard(url)
            if len(self.cache) >= 48:
                self.cache.pop(next(iter(self.cache)))
            self.cache[url] = (time.monotonic() + (900 if players else 90), players)
