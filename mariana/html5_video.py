"""Recognize a single static, same-origin HTML5 video before provider discovery."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from time import monotonic
from urllib.parse import urljoin, urlsplit

import requests
from urllib3.exceptions import HTTPError

_LIMIT = 32 * 1024
_TYPES = {"mp4": "video/mp4", "webm": "video/webm"}
_LAYOUT = frozenset({"html", "head", "body", "div", "main", "article", "section", "p", "span", "h1", "h2", "br"})


@dataclass(frozen=True, slots=True)
class StaticVideo:
    url: str
    content_type: str
    title: str | None
    seekable: bool


class _Player(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.video = False
        self.closed = False
        self.in_title = False
        self.title = ""
        self.src = ""
        self.mime = ""

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if self.in_title or len(values) != len(attrs) or any(k.startswith("on") for k in values):
            raise ValueError
        if tag == "title":
            self.in_title = True
        elif tag == "video" and not self.video and not self.closed:
            self.video = True
        elif tag == "source" and self.video and not self.src and not values.get("media"):
            if not values.get("src"):
                raise ValueError
        elif tag not in _LAYOUT:
            # Scripts, base URLs, caption tracks, embeds and extra players need
            # the provider path, which understands their selection semantics.
            raise ValueError
        if tag in {"video", "source"} and "src" in values:
            self.src = values["src"] or ""
            self.mime = (values.get("type") or "").split(";", 1)[0].strip().casefold()

    def handle_endtag(self, tag):
        if tag == "video":
            if not self.video:
                raise ValueError
            self.video = False
            self.closed = True
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


def _parse(page: str, body: bytes) -> tuple[str, str, str | None] | None:
    player = _Player()
    try:
        player.feed(body.decode("utf-8-sig"))
        player.close()
    except AssertionError:
        # Unsupported HTML declarations can trigger parser assertions.
        return None
    src = player.src
    if not player.closed or player.in_title or not re.fullmatch(r"[a-zA-Z0-9_./~-]{1,1024}", src):
        return None
    if "." not in src.rsplit("/", 1)[-1] or src.startswith("//") or ".." in src.split("/"):
        return None
    target = urljoin(page, src)
    mime = _TYPES.get(src.rsplit(".", 1)[-1].casefold())
    if not mime or (player.mime and player.mime != mime) or urlsplit(target).netloc != urlsplit(page).netloc:
        return None
    return target, mime, " ".join(player.title.split())[:256] or None


def _plain(response: requests.Response, url: str, mime: str) -> bool:
    return (
        response.status_code == 200 and response.url == url and not response.history
        and response.headers.get("Content-Type", "").split(";", 1)[0].strip().casefold() == mime
        and not any(h in response.request.headers for h in ("Authorization", "Cookie"))
        and "Set-Cookie" not in response.headers
    )


def single_video(session: requests.Session, page: str, probe: requests.Response) -> StaticVideo | None:
    """Use only a bounded, unambiguous file. A miss leaves normal extraction intact."""
    try:
        if not isinstance(probe, requests.Response):
            return None
        parsed = urlsplit(page)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or "@" in parsed.netloc
                or parsed.query or parsed.fragment or not _plain(probe, page, "text/html")):
            return None
        size = int(probe.headers.get("Content-Length", "0"))
        if not 0 < size <= _LIMIT:
            return None
        headers = {"Accept-Encoding": "identity", "User-Agent": "Mariana/0.7"}
        deadline = monotonic() + 3
        with session.get(page, stream=True, allow_redirects=False, headers=headers, timeout=(1, 1)) as response:
            if (not _plain(response, page, "text/html") or "Transfer-Encoding" in response.headers
                    or response.headers.get("Content-Encoding", "identity").casefold() != "identity"
                    or int(response.headers.get("Content-Length", "0")) != size):
                return None
            body = bytearray()
            while len(body) < size and monotonic() < deadline:
                chunk = response.raw.read1(size - len(body))
                if not chunk:
                    break
                body.extend(chunk)
            if len(body) != size or monotonic() >= deadline:
                return None
        selected = _parse(page, bytes(body))
        if not selected:
            return None
        url, mime, title = selected
        with session.head(url, allow_redirects=False, headers=headers, timeout=(1, 1)) as check:
            if (not _plain(check, url, mime) or int(check.headers.get("Content-Length", "0")) <= 0
                    or monotonic() >= deadline):
                return None
            return StaticVideo(url, mime, title, check.headers.get("Accept-Ranges", "").casefold() == "bytes")
    except (ValueError, OSError, HTTPError):
        return None
