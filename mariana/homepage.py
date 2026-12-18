"""Local-first homepage projection and bounded editorial feed refresh.

The service deliberately has no knowledge of the CLI, Electron, or Mariana's
database implementation.  Callers provide local summary and app-state cache
callbacks; projections contain display-safe values only.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import math
import os
import re
import stat
import tempfile
import threading
import time
import unicodedata
from calendar import timegm
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from itertools import zip_longest
from pathlib import Path
from typing import Any, Literal, NotRequired, Protocol, TypedDict
from urllib.parse import urljoin, urlsplit, urlunsplit

import feedparser
import requests

from mariana.artwork import (
    ArtworkCancelled,
    ArtworkError,
    ArtworkFetcher,
    SafeArtworkFetcher,
    validate_artwork_image,
)
from mariana.entertainment_catalog import BY_ID, ENTRIES
from mariana.homepage_directory_art import DirectoryArtwork
from mariana.homepage_events import FollowedShows

HOMEPAGE_SCHEMA_VERSION = 2
HOMEPAGE_CACHE_STATE_KEY = "homepage.discovery.v2"
BANDCAMP_DAILY_FEED_URL = "https://daily.bandcamp.com/feed"
LISTENBRAINZ_FRESH_RELEASES_URL = "https://api.listenbrainz.org/1/explore/fresh-releases/"

NEWS_FEEDS = {
    "Pitchfork": ("https://pitchfork.com/feed/feed-news/rss", {"media.pitchfork.com"}),
    "BrooklynVegan": ("https://www.brooklynvegan.com/feed/", {"www.brooklynvegan.com", "cdn.brooklynvegan.com"}),
}
PUBLISHER_PAGES = {
    "Bandcamp Daily": "https://daily.bandcamp.com/",
    "ListenBrainz fresh releases": "https://listenbrainz.org/",
    "Pitchfork": "https://pitchfork.com/",
    "BrooklynVegan": "https://www.brooklynvegan.com/",
    "Ticketmaster": "https://www.ticketmaster.com/",
}
FRONT_PAGE_DESTINATIONS = {"destination:pitchfork", "destination:sxsw", "destination:sxsw-schedule"}

DEFAULT_CACHE_TTL_SECONDS = 6 * 60 * 60
DEFAULT_CACHE_MAX_AGE_SECONDS = 30 * 24 * 60 * 60
DEFAULT_MAX_ITEMS = 12
MAX_LOCAL_ITEMS = 12
MAX_CACHE_BYTES = 64_000
MAX_FEED_BYTES = 1_000_000
HTTP_TIMEOUT = (4, 12)
MAX_HOMEPAGE_IMAGE_BYTES = 2 * 1024 * 1024
MAX_HOMEPAGE_IMAGE_DIMENSION = 4096
MAX_HOMEPAGE_IMAGE_PIXELS = 16_000_000
MAX_HOMEPAGE_IMAGE_CACHE_BYTES = 64 * 1024 * 1024
MAX_HOMEPAGE_IMAGE_CACHE_ENTRIES = 96
HOMEPAGE_IMAGE_CACHE_TTL_SECONDS = 30 * 24 * 60 * 60

_PRIVATE_REFERENCE = re.compile(
    r"(?:https?|ftp|file)://\S+|(?:^|\s)[A-Za-z]:[\\/]|(?:^|\s)\\\\|"
    r"(?:^|\s)~?/[A-Za-z0-9._~-]+(?:[/\\][^\s]*)?|"
    r"\b(?:authorization|cookie|password|token|secret)\b\s*[:=]",
    re.IGNORECASE,
)
_READ_MORE = re.compile(r"\s*Read full story on (?:the )?Bandcamp Daily\.?\s*$", re.IGNORECASE)
_IMAGE_CACHE_NAME = re.compile(r"^[0-9a-f]{64}\.(?:jpg|png|webp)$")
HOMEPAGE_IMAGE_MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
_BANDCAMP_IMAGE_HOST = re.compile(r"^f[0-9]+\.bcbits\.com$", re.IGNORECASE)
_MBID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_LOCAL_KINDS = {"current", "favorite", "playlist", "queue", "recent", "recommendation", "library"}

HomepageState = Literal["offline", "loading", "ready", "stale", "partial", "error"]


class HomepageItemProjection(TypedDict):
    catalogue: NotRequired[dict[str, str]]
    logo_key: NotRequired[str]
    id: str
    title: str
    summary: str | None
    source: str
    published_at: str | None
    link: str | None
    image_key: str | None
    image_mime: str | None


class HomepageSectionProjection(TypedDict):
    key: str
    title: str
    items: list[HomepageItemProjection]


def culture_directory() -> list[dict[str, str]]:
    """Read the shared bundled directory once, including in packaged builds."""
    path = Path(__file__).resolve().parents[1] / "desktop" / "culture_sources.json"
    return json.loads(path.read_bytes())


_CULTURE_DIRECTORY = culture_directory()


def official_destination_sections() -> list[HomepageSectionProjection]:
    """Return fresh display-only records, without remote images or playback claims."""

    native_links = {entry.homepage for entry in ENTRIES}
    return [
        {
            "key": key,
            "title": title,
            "items": [
                {
                    "id": f"destination:{row['id']}",
                    "title": row["title"],
                    "source": row["source"],
                    "summary": row["summary"],
                    "published_at": None,
                    "link": row["url"],
                    "image_key": None,
                    "image_mime": None,
                }
                for row in _CULTURE_DIRECTORY if row["group"] == key and row["url"] not in native_links
            ],
        }
        for key, title in (
            ("culture-links", "Explore culture · official links"),
            ("press-links", "Music press and criticism"),
            ("discovery-links", "Discover artists, records and genres"),
            ("festival-links", "Festivals and conventions"),
            ("chart-links", "Charts · official links"),
            ("performance-links", "Performance channels · official links"),
            ("show-links", "Shows · official links"),
        )
    ]


def catalogue_sections() -> list[HomepageSectionProjection]:
    """Bundled, offline source cards; selecting one uses the existing discovery worker."""
    return [{
        "key": f"catalogue-{index}", "title": category,
        "items": [{
            "id": f"catalogue:{entry.id}", "title": entry.title, "source": entry.publisher,
            "summary": f"{entry.summary} Language: {entry.language}; region: {entry.region}. Checked {entry.validated_at}.",
            "published_at": None, "link": entry.homepage, "image_key": None, "image_mime": None,
            "catalogue": {"language": entry.language, "region": entry.region, "category": entry.category,
                          "kind": entry.kind, "health": entry.health, "validated_at": entry.validated_at or "Not checked"},
        } for entry in ENTRIES if entry.category == category],
    } for index, category in enumerate(dict.fromkeys(entry.category for entry in ENTRIES))]


class HomepageProjection(TypedDict):
    schema_version: int
    show_on_startup: bool
    online_enabled: bool
    state: HomepageState
    refreshed_at: float | None
    safe_message: str | None
    sections: list[HomepageSectionProjection]


class HomepageProviderError(RuntimeError):
    """Raised when a configured homepage provider returns unusable content."""


class _RefreshCancelled(RuntimeError):
    pass


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.image_sources: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() != "img":
            return
        for key, value in attrs:
            if key.casefold() == "src" and value:
                self.image_sources.append(value)
                return


def _plain_text(value: object, *, maximum: int, reject_private: bool = True) -> str | None:
    if not isinstance(value, str):
        return None
    parser = _TextExtractor()
    try:
        parser.feed(value)
        parser.close()
        value = " ".join(parser.parts)
    except (ValueError, AssertionError):
        value = re.sub(r"<[^>]*>", " ", value)
    cleaned = html.unescape(value)
    cleaned = "".join(
        character for character in cleaned if not unicodedata.category(character).startswith("C")
    )
    cleaned = " ".join(cleaned.split()).strip()
    if not cleaned or (reject_private and _PRIVATE_REFERENCE.search(cleaned)):
        return None
    if len(cleaned) > maximum:
        cleaned = cleaned[: maximum - 1].rstrip() + "…"
    return cleaned or None


def official_news_link(value, source=None):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme != "https" or url.port not in {None, 443} or url.username is not None or url.password is not None:
            return None
        host = url.hostname or ""
        if host.removeprefix("www.") == "pitchfork.com":
            good = (source in {None, "Pitchfork"} and re.fullmatch(r"/(?:news|story)/[^/]+/?", url.path))
        elif host.removeprefix("www.") == "brooklynvegan.com":
            good = (source in {None, "BrooklynVegan"} and re.fullmatch(r"/[a-z0-9][a-z0-9%_-]{3,}/?", url.path, re.I)
                    and url.path.rstrip("/") not in {"/feed", "/category", "/about", "/contact"})
        else:
            return None
        return urlunsplit(("https", host, url.path, "", "")) if good else None
    except ValueError:
        return None


def _news_image(value, source):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r"[\s\\\x00-\x1f]", value):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.hostname in NEWS_FEEDS[source][1] and url.port in {None, 443}
                and url.username is None and url.password is None):
            return urlunsplit(("https", url.hostname, url.path, url.query, ""))
    except ValueError:
        pass
    return None


def _official_bandcamp_link(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2_048:
        return None
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.hostname != "daily.bandcamp.com"
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or not parsed.path.startswith("/")
    ):
        return None
    # Provider query strings and fragments are unnecessary for the canonical
    # story link and can contain tracking or transient values.
    return urlunsplit(("https", "daily.bandcamp.com", parsed.path, "", ""))


def _official_bandcamp_image(value: object) -> str | None:
    """Return a public Bandcamp CDN image reference supplied by the official feed."""

    if not isinstance(value, str) or len(value) > 2_048:
        return None
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        return None
    hostname = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or _BANDCAMP_IMAGE_HOST.fullmatch(hostname) is None
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or not parsed.path.startswith("/img/")
    ):
        return None
    return urlunsplit(("https", hostname.casefold(), parsed.path, "", ""))


def _official_musicbrainz_link(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2_048:
        return None
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        return None
    match = re.fullmatch(r"/release/([0-9a-f-]{36})", parsed.path, re.IGNORECASE)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "musicbrainz.org"
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or match is None
        or _MBID.fullmatch(match.group(1)) is None
    ):
        return None
    return f"https://musicbrainz.org/release/{match.group(1).casefold()}"


def _official_cover_art_image(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2_048:
        return None
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        return None
    match = re.fullmatch(r"/release/([0-9a-f-]{36})/front-500", parsed.path, re.IGNORECASE)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "coverartarchive.org"
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or match is None
        or _MBID.fullmatch(match.group(1)) is None
    ):
        return None
    return f"https://coverartarchive.org/release/{match.group(1).casefold()}/front-500"


def _bandcamp_entry_image(entry: Mapping[str, Any]) -> str | None:
    """Select only an image reference embedded in Bandcamp's own feed metadata."""

    for markup in (entry.get("summary"), entry.get("description")):
        if not isinstance(markup, str):
            continue
        parser = _TextExtractor()
        with suppress(ValueError, AssertionError):
            parser.feed(markup)
            parser.close()
        for candidate in parser.image_sources:
            if image := _official_bandcamp_image(candidate):
                return image
    for media_field in ("media_thumbnail", "media_content"):
        values = entry.get(media_field)
        if not isinstance(values, (list, tuple)):
            continue
        for value in values:
            if isinstance(value, Mapping) and (image := _official_bandcamp_image(value.get("url"))):
                return image
    return None


def _bounded_count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return min(10_000_000, max(0, number))


@dataclass(frozen=True, slots=True)
class HomepageConfiguration:
    show_on_startup: bool = True
    online_enabled: bool = False

    @classmethod
    def from_mapping(cls, value: object) -> HomepageConfiguration:
        section = value if isinstance(value, Mapping) else {}
        startup = section.get("show on startup", True)
        online = section.get("online content", False)
        return cls(
            show_on_startup=startup if type(startup) is bool else True,
            online_enabled=online if type(online) is bool else False,
        )


@dataclass(frozen=True, slots=True)
class HomepageLocalItem:
    kind: str
    title: str
    subtitle: str | None = None
    card_id: str | None = None

    def to_projection_item(self) -> HomepageItemProjection:
        identity = f"{self.kind}\0{self.title}\0{self.subtitle or ''}"
        return {
            "id": self.card_id or f"local:{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:20]}",
            "title": self.title,
            "summary": self.subtitle,
            "source": f"Mariana {self.kind}",
            "published_at": None,
            "link": None,
            "image_key": None,
            "image_mime": None,
        }


@dataclass(frozen=True, slots=True)
class HomepageLocalContent:
    library_count: int = 0
    favorite_count: int = 0
    playlist_count: int = 0
    queue_count: int = 0
    items: tuple[HomepageLocalItem, ...] = ()

    def to_section(self) -> HomepageSectionProjection:
        summaries = (
            ("library", "Library", self.library_count, "media items"),
            ("favorites", "Rated media", self.favorite_count, "one-to-five-star ratings"),
            ("playlists", "Playlists", self.playlist_count, "playlists"),
            ("queue", "Queue", self.queue_count, "queued items"),
        )
        items: list[HomepageItemProjection] = []
        for key, title, count, label in summaries:
            if count:
                items.append(
                    {
                        "id": f"local-summary:{key}",
                        "title": title,
                        "summary": f"{count} {label}",
                        "source": "Mariana",
                        "published_at": None,
                        "link": None,
                        "image_key": None,
                        "image_mime": None,
                    }
                )
        used_ids = {item["id"] for item in items}
        for local_item in self.items:
            projected = local_item.to_projection_item()
            base_id = projected["id"]
            suffix = 2
            while projected["id"] in used_ids:
                projected["id"] = f"{base_id}:{suffix}"
                suffix += 1
            used_ids.add(projected["id"])
            items.append(projected)
        return {"key": "local", "title": "Your Mariana", "items": items[:MAX_LOCAL_ITEMS]}


@dataclass(frozen=True, slots=True)
class HomepageArticle:
    article_id: str
    title: str
    excerpt: str
    source: str
    link: str
    published_at: str | None = None
    attribution: str | None = None
    category: str | None = None
    section: Literal["culture", "releases"] = "culture"
    image_url: str | None = None
    image_key: str | None = None
    image_mime: str | None = None

    def to_cache_dict(self) -> dict[str, str | None]:
        return {
            "article_id": self.article_id,
            "title": self.title,
            "excerpt": self.excerpt,
            "source": self.source,
            "link": self.link,
            "published_at": self.published_at,
            "attribution": self.attribution,
            "category": self.category,
            "section": self.section,
            "image_key": self.image_key,
            "image_mime": self.image_mime,
        }

    def to_projection_item(self) -> HomepageItemProjection:
        source = self.source
        if self.attribution:
            source = f"{source} · {self.attribution}"
        source = _plain_text(source, maximum=80) or self.source
        summary = self.excerpt
        release_link = _official_musicbrainz_link(self.link) if self.section == "releases" else None
        if release_link:
            release_id = release_link.rsplit("/", 1)[-1]
            # Display-only guidance uses the public edition identity, never a
            # provider-supplied title or executable action from a feed.
            summary += f" · Inspect this edition: album search reid:{release_id} --scope online"
        return {
            "id": f"{'release' if self.section == 'releases' else 'editorial'}:{self.article_id}",
            "title": self.title,
            "summary": summary,
            "source": source,
            "published_at": self.published_at,
            "link": self.link,
            "image_key": self.image_key,
            "image_mime": self.image_mime,
        }


class HomepageProvider(Protocol):
    source_name: str

    def fetch(self, cancelled: threading.Event) -> tuple[HomepageArticle, ...]: ...


@dataclass(frozen=True, slots=True)
class HomepageImageRef:
    cache_key: str
    mime_type: str


class HomepageImageCache:
    """Bounded cache for public provider images; projections receive keys only."""

    def __init__(
        self,
        cache_dir: str | os.PathLike[str],
        *,
        fetcher: ArtworkFetcher | None = None,
        max_encoded_bytes: int = MAX_HOMEPAGE_IMAGE_BYTES,
        max_cache_bytes: int = MAX_HOMEPAGE_IMAGE_CACHE_BYTES,
        max_cache_entries: int = MAX_HOMEPAGE_IMAGE_CACHE_ENTRIES,
        cache_ttl_seconds: float = HOMEPAGE_IMAGE_CACHE_TTL_SECONDS,
        now: Callable[[], float] = time.time,
    ) -> None:
        if max_encoded_bytes <= 0 or max_cache_bytes <= 0 or max_cache_entries <= 0:
            raise ValueError("Homepage image cache limits must be positive")
        if cache_ttl_seconds <= 0:
            raise ValueError("Homepage image cache lifetime must be positive")
        self.cache_dir = Path(cache_dir).resolve(strict=False)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.directory: DirectoryArtwork | None = None
        self._owns_fetcher = fetcher is None
        self._fetcher = fetcher or SafeArtworkFetcher(timeout=(3.0, 6.0), total_timeout=8.0)
        self._max_encoded_bytes = min(int(max_encoded_bytes), int(max_cache_bytes))
        self._max_cache_bytes = int(max_cache_bytes)
        self._max_cache_entries = int(max_cache_entries)
        self._cache_ttl_seconds = float(cache_ttl_seconds)
        self._now = now
        self._lock = threading.RLock()
        self._closed = False
        self._cleanup(remove_temporary=True)

    @staticmethod
    def _identity_key(identity: str) -> str:
        return hashlib.sha256(f"mariana-homepage-image-v1\0{identity}".encode()).hexdigest()

    def resolve(
        self,
        identity: str,
        image_url: str,
        cancelled: threading.Event,
        *, publisher_icon: bool = False,
    ) -> HomepageImageRef:
        """Return a validated cache entry for one provider-bound public image."""

        if cancelled.is_set():
            raise ArtworkCancelled("Homepage image request was cancelled")
        identity = str(identity).strip()
        if not identity:
            raise ValueError("Homepage image requires a stable identity")
        cache_stem = self._identity_key(identity)
        with self._lock:
            if self._closed:
                raise ArtworkCancelled("Homepage image cache is closed")
            if cached := self._read_cached(cache_stem, cancelled):
                return cached
        fetched = self._fetcher.fetch(
            image_url,
            cancel=cancelled,
            max_bytes=min(256 * 1024, self._max_encoded_bytes) if publisher_icon else self._max_encoded_bytes,
        )
        encoded, content_type = fetched.data, fetched.content_type
        if publisher_icon and encoded.startswith(b"\x00\x00\x01\x00"):
            from PIL import Image
            try:
                with Image.open(io.BytesIO(encoded), formats=["ICO"]) as icon:
                    if not (1 <= icon.width <= 256 and 1 <= icon.height <= 256):
                        raise ValueError("Unsupported favicon size")
                    output = io.BytesIO()
                    icon.convert("RGBA").save(output, format="PNG")
                    encoded, content_type = output.getvalue(), "image/png"
            except (OSError, SyntaxError) as error:
                raise ValueError("Could not decode publisher favicon") from error
        validated = validate_artwork_image(
            encoded,
            None if publisher_icon and content_type in {
                "image/x-icon", "image/vnd.microsoft.icon", "application/octet-stream"
            } else content_type,
            max_encoded_bytes=self._max_encoded_bytes,
            max_dimension=MAX_HOMEPAGE_IMAGE_DIMENSION,
            max_pixels=MAX_HOMEPAGE_IMAGE_PIXELS,
        )
        destination = self.cache_dir / f"{cache_stem}.{validated.extension}"
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=self.cache_dir,
                prefix=f".{cache_stem}-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(validated.data)
                temporary.flush()
                os.fsync(temporary.fileno())
            with self._lock:
                if self._closed or cancelled.is_set():
                    raise ArtworkCancelled("Homepage image request was cancelled")
                for extension in ("jpg", "png", "webp"):
                    other = self.cache_dir / f"{cache_stem}.{extension}"
                    if other != destination:
                        self._safe_unlink(other)
                os.replace(temporary_path, destination)
                temporary_path = None
                self._cleanup(preserve=destination)
            return HomepageImageRef(destination.name, validated.mime_type)
        finally:
            if temporary_path is not None:
                self._safe_unlink(temporary_path)

    def _read_image_file(self, path: Path, mime_type: str) -> bytes:
        before = path.lstat()
        if (not stat.S_ISREG(before.st_mode) or before.st_size < 1
                or before.st_size > self._max_encoded_bytes
                or self._now() - before.st_mtime > self._cache_ttl_seconds):
            raise ValueError("Homepage image cache entry is unavailable")
        with path.open("rb") as opened:
            current = os.fstat(opened.fileno())
            if not os.path.samestat(before, current) or not stat.S_ISREG(current.st_mode):
                raise ValueError("Homepage image cache entry changed while opening")
            data = opened.read(self._max_encoded_bytes + 1)
        return validate_artwork_image(
            data, mime_type, max_encoded_bytes=self._max_encoded_bytes,
            max_dimension=MAX_HOMEPAGE_IMAGE_DIMENSION, max_pixels=MAX_HOMEPAGE_IMAGE_PIXELS,
        ).data

    def has_image(self, key: object, mime: object) -> bool:
        if not isinstance(key, str) or not _IMAGE_CACHE_NAME.fullmatch(key):
            return False
        if HOMEPAGE_IMAGE_MIME[key.rsplit(".", 1)[-1]] != mime:
            return False
        try:
            info = (self.cache_dir / key).lstat()
        except OSError:
            return False
        return (stat.S_ISREG(info.st_mode) and 0 < info.st_size <= self._max_encoded_bytes
                and self._now() - info.st_mtime <= self._cache_ttl_seconds)

    def read(self, cache_key: str, mime_type: str) -> bytes | None:
        """Read a published image from disk without starting a provider request."""
        if (_IMAGE_CACHE_NAME.fullmatch(cache_key) is None
                or HOMEPAGE_IMAGE_MIME.get(cache_key.rsplit(".", 1)[-1]) != mime_type):
            return None
        with self._lock:
            if self._closed:
                return None
            with suppress(ArtworkError, OSError, ValueError):
                return self._read_image_file(self.cache_dir / cache_key, mime_type)
        return None

    def _read_cached(
        self,
        cache_stem: str,
        cancelled: threading.Event,
    ) -> HomepageImageRef | None:
        for extension, mime_type in HOMEPAGE_IMAGE_MIME.items():
            path = self.cache_dir / f"{cache_stem}.{extension}"
            try:
                if cancelled.is_set():
                    raise ArtworkCancelled("Homepage image request was cancelled")
                self._read_image_file(path, mime_type)
                with suppress(OSError):
                    os.utime(path, None)
                return HomepageImageRef(path.name, mime_type)
            except ArtworkCancelled:
                raise
            except (ArtworkError, OSError, ValueError):
                self._safe_unlink(path)
        return None

    def _cleanup(self, preserve: Path | None = None, *, remove_temporary: bool = False) -> None:
        with self._lock:
            entries: list[tuple[float, int, Path]] = []
            try:
                paths = tuple(self.cache_dir.iterdir())
            except OSError:
                return
            for path in paths:
                if path.name.endswith(".tmp"):
                    if remove_temporary:
                        self._safe_unlink(path)
                    continue
                if _IMAGE_CACHE_NAME.fullmatch(path.name) is None or path.is_symlink():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if self._now() - stat.st_mtime > self._cache_ttl_seconds:
                    self._safe_unlink(path)
                    continue
                entries.append((stat.st_mtime, stat.st_size, path))
            entries.sort(key=lambda entry: (entry[0], entry[2].name))
            total = sum(entry[1] for entry in entries)
            while len(entries) > self._max_cache_entries or total > self._max_cache_bytes:
                index = next(
                    (i for i, entry in enumerate(entries) if preserve is None or entry[2] != preserve),
                    None,
                )
                if index is None:
                    break
                _modified, size, path = entries.pop(index)
                self._safe_unlink(path)
                total -= size

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        if self.directory is not None:
            self.directory.close()
        if self._owns_fetcher:
            close = getattr(self._fetcher, "close", None)
            if callable(close):
                with suppress(Exception):
                    close()

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        with suppress(OSError):
            path.unlink(missing_ok=True)


class BandcampDailyProvider:
    """Fetch short, attributed entries from Bandcamp Daily's official RSS feed."""

    source_name = "Bandcamp Daily"

    def __init__(
        self,
        *,
        request_get: Callable[..., Any] | None = None,
        max_items: int = DEFAULT_MAX_ITEMS,
        max_bytes: int = MAX_FEED_BYTES,
        total_timeout: float = 20.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session: requests.Session | None = None
        if request_get is None:
            # Editorial discovery is public, unauthenticated traffic.  Do not
            # let ambient proxy or .netrc credentials cross this boundary.
            self._session = requests.Session()
            self._session.trust_env = False
            self._request_get = self._session.get
        else:
            self._request_get = request_get
        self.max_items = min(DEFAULT_MAX_ITEMS, max(1, int(max_items)))
        self.max_bytes = min(MAX_FEED_BYTES, max(1, int(max_bytes)))
        self.total_timeout = max(0.1, float(total_timeout))
        self.monotonic = monotonic

    def close(self) -> None:
        """Release only the network session owned by this provider."""

        session, self._session = self._session, None
        if session is not None:
            session.close()

    @staticmethod
    def _published(entry: Mapping[str, Any]) -> tuple[float, str | None]:
        parsed = entry.get("published_parsed") or entry.get("updated_parsed")
        if parsed:
            try:
                timestamp = float(timegm(parsed))
                return timestamp, datetime.fromtimestamp(timestamp, UTC).isoformat()
            except (OverflowError, TypeError, ValueError):
                pass
        raw = entry.get("published") or entry.get("updated")
        if isinstance(raw, str):
            try:
                value = parsedate_to_datetime(raw)
                if value.tzinfo is None:
                    value = value.replace(tzinfo=UTC)
                value = value.astimezone(UTC)
                return value.timestamp(), value.isoformat()
            except (TypeError, ValueError, OverflowError):
                pass
        return 0.0, None

    def _response_bytes(self, cancelled: threading.Event) -> bytes:
        if cancelled.is_set():
            raise _RefreshCancelled
        deadline = self.monotonic() + self.total_timeout
        response = self._request_get(
            BANDCAMP_DAILY_FEED_URL,
            headers={"User-Agent": "Mariana/0.7 (+https://github.com/Vivojay/mariana-music-player)"},
            timeout=HTTP_TIMEOUT,
            stream=True,
            allow_redirects=False,
        )
        try:
            if self.monotonic() > deadline:
                raise HomepageProviderError("Bandcamp Daily feed exceeded its time limit")
            if int(getattr(response, "status_code", 200)) in {301, 302, 303, 307, 308}:
                raise HomepageProviderError("Bandcamp Daily feed redirects are not followed")
            if _official_bandcamp_link(getattr(response, "url", BANDCAMP_DAILY_FEED_URL)) is None:
                raise HomepageProviderError("Bandcamp Daily redirected outside its official feed host")
            response.raise_for_status()
            content_length = (getattr(response, "headers", {}) or {}).get("Content-Length")
            try:
                declared_size = int(content_length) if content_length is not None else None
            except (TypeError, ValueError, OverflowError):
                declared_size = None
            if declared_size is not None and declared_size > self.max_bytes:
                raise HomepageProviderError("Bandcamp Daily feed exceeds the homepage size limit")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_content(chunk_size=16_384):
                if cancelled.is_set():
                    raise _RefreshCancelled
                if self.monotonic() > deadline:
                    raise HomepageProviderError("Bandcamp Daily feed exceeded its time limit")
                if not isinstance(chunk, bytes) or not chunk:
                    continue
                size += len(chunk)
                if size > self.max_bytes:
                    raise HomepageProviderError("Bandcamp Daily feed exceeds the homepage size limit")
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

    def fetch(self, cancelled: threading.Event) -> tuple[HomepageArticle, ...]:
        payload = self._response_bytes(cancelled)
        if cancelled.is_set():
            raise _RefreshCancelled
        feed = feedparser.parse(payload)
        if getattr(feed, "bozo", False) and not getattr(feed, "entries", ()):
            raise HomepageProviderError("Bandcamp Daily returned an invalid feed")
        articles: list[tuple[float, HomepageArticle]] = []
        seen: set[str] = set()
        for raw_entry in getattr(feed, "entries", ()):
            if cancelled.is_set():
                raise _RefreshCancelled
            if not isinstance(raw_entry, Mapping):
                continue
            link = _official_bandcamp_link(raw_entry.get("link"))
            title = _plain_text(raw_entry.get("title"), maximum=180)
            description = _plain_text(
                raw_entry.get("summary") or raw_entry.get("description"),
                maximum=320,
                reject_private=False,
            )
            if description:
                description = _READ_MORE.sub("", description).strip()
                description = _plain_text(description, maximum=240)
            if not link or not title or not description or link in seen:
                continue
            seen.add(link)
            published_sort, published_at = self._published(raw_entry)
            attribution = _plain_text(
                raw_entry.get("author") or raw_entry.get("dc_creator"), maximum=120
            )
            categories = raw_entry.get("tags") or ()
            category = None
            if categories and isinstance(categories, (list, tuple)):
                first = categories[0]
                if isinstance(first, Mapping):
                    category = _plain_text(first.get("term"), maximum=64)
            category = category or _plain_text(raw_entry.get("category"), maximum=64)
            articles.append(
                (
                    published_sort,
                    HomepageArticle(
                        article_id=hashlib.sha256(link.encode("utf-8")).hexdigest()[:20],
                        title=title,
                        excerpt=description,
                        source=self.source_name,
                        link=link,
                        published_at=published_at,
                        attribution=attribution,
                        category=category,
                        image_url=_bandcamp_entry_image(raw_entry),
                    ),
                )
            )
        articles.sort(key=lambda item: (-item[0], item[1].title.casefold(), item[1].link))
        return tuple(article for _, article in articles[: self.max_items])


class _PitchforkNewsParser(HTMLParser):
    """Collect only anchors to official news articles and their linked artwork."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.articles = {}
        self.link = None
        self.text = []
        self.title = None
        self.image = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a":
            self.handle_endtag("a")
            self.link = official_news_link(urljoin("https://pitchfork.com/news/", values.get("href") or ""), "Pitchfork")
            self.text = []
            self.title = values.get("aria-label")
            self.image = None
        elif self.link and tag in {"img", "source"} and self.image is None:
            srcset = values.get("srcset") or values.get("data-srcset") or ""
            for src in (values.get("src"), values.get("data-src"), srcset.split()[0] if srcset.split() else None):
                if src and (image := _news_image(urljoin("https://pitchfork.com/", src), "Pitchfork")):
                    self.image = image
                    break

    def handle_data(self, data):
        if self.link:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag != "a" or self.link is None:
            return
        title = _plain_text(" ".join(self.text), maximum=180) or _plain_text(self.title, maximum=180)
        previous_title, previous_image = self.articles.get(self.link, (None, None))
        self.articles[self.link] = (previous_title or title, previous_image or self.image)
        self.link = None


class MusicNewsProvider:
    def __init__(self, source: str):
        self.source_name = source
        self.feed = NEWS_FEEDS[source][0]
        self._fetcher = SafeArtworkFetcher(
            accept="text/html,application/rss+xml,application/atom+xml,application/xml",
            timeout=(2, 4), total_timeout=5,
        )

    def close(self):
        self._fetcher.close()

    def fetch(self, cancelled):
        if self.source_name == "Pitchfork":
            try:
                data = self._fetcher.fetch(
                    "https://pitchfork.com/news/", max_bytes=2_000_000, cancel=cancelled,
                ).data
                parser = _PitchforkNewsParser()
                parser.feed(data.decode("utf-8", errors="replace"))
                articles = tuple(
                    HomepageArticle(hashlib.sha256(link.encode()).hexdigest()[:20], title,
                                    "Read at Pitchfork", self.source_name, link, None, image_url=image)
                    for link, (title, image) in parser.articles.items() if title
                )
                if articles:
                    from mariana.homepage_directory_art import publisher_images
                    picked = list(articles[:DEFAULT_MAX_ITEMS])
                    for index, article in enumerate(picked[:2]):
                        if article.image_url or cancelled.is_set():
                            continue
                        try:
                            page = self._fetcher.fetch(article.link, max_bytes=512_000, cancel=cancelled).data
                            previews, _ = publisher_images(article.link, page.decode("utf-8", errors="replace"))
                            if image := next((candidate for value in previews
                                              if (candidate := _news_image(value, self.source_name))), None):
                                picked[index] = replace(article, image_url=image)
                        except ArtworkCancelled:
                            raise
                        except (ArtworkError, OSError, ValueError):
                            pass
                    return tuple(picked)
            except ArtworkCancelled:
                raise _RefreshCancelled from None
            except (ArtworkError, OSError, ValueError):
                pass
        payload = self._fetcher.fetch(self.feed, max_bytes=MAX_FEED_BYTES, cancel=cancelled).data
        if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", payload, re.I):
            raise HomepageProviderError("Unsupported news feed")
        document = feedparser.parse(payload)
        if not document.version:
            raise HomepageProviderError("Invalid news feed")
        articles = {}
        for entry in document.entries[:100]:
            if cancelled.is_set():
                raise _RefreshCancelled
            link = official_news_link(entry.get("link"), self.source_name)
            title = _plain_text(entry.get("title"), maximum=180)
            if not link or not title or link in articles:
                continue
            # Show only one brief feed-supplied excerpt; the publisher hosts the article.
            summary = _plain_text(entry.get("summary") or entry.get("description"), maximum=120)
            images = (*entry.get("media_content", []), *entry.get("media_thumbnail", []), *entry.get("links", []))
            image = next((url for item in images if isinstance(item, Mapping)
                          if (url := _news_image(item.get("url") or item.get("href"), self.source_name))
                          and (str(item.get("type") or "").startswith("image/") or item.get("url"))), None)
            _, published = BandcampDailyProvider._published(entry)
            articles[link] = HomepageArticle(
                hashlib.sha256(link.encode()).hexdigest()[:20], title, summary or f"Read at {self.source_name}",
                self.source_name, link, published, image_url=image,
            )
        return tuple(sorted(articles.values(), key=lambda row: row.published_at or "", reverse=True)[:DEFAULT_MAX_ITEMS])


class ListenBrainzFreshReleasesProvider:
    """Fetch recent release metadata with stable MusicBrainz identities."""

    source_name = "ListenBrainz fresh releases"

    def __init__(
        self,
        *,
        request_get: Callable[..., Any] | None = None,
        max_items: int = DEFAULT_MAX_ITEMS,
        max_bytes: int = MAX_FEED_BYTES,
        total_timeout: float = 20.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session: requests.Session | None = None
        if request_get is None:
            self._session = requests.Session()
            self._session.trust_env = False
            self._request_get = self._session.get
        else:
            self._request_get = request_get
        self.max_items = min(DEFAULT_MAX_ITEMS, max(1, int(max_items)))
        self.max_bytes = min(MAX_FEED_BYTES, max(1, int(max_bytes)))
        self.total_timeout = min(20.0, max(0.1, float(total_timeout)))
        self.monotonic = monotonic

    def close(self) -> None:
        session, self._session = self._session, None
        if session is not None:
            session.close()

    def fetch(self, cancelled: threading.Event) -> tuple[HomepageArticle, ...]:
        if cancelled.is_set():
            raise _RefreshCancelled
        deadline = self.monotonic() + self.total_timeout
        response = self._request_get(
            LISTENBRAINZ_FRESH_RELEASES_URL,
            params={"days": 14},
            headers={"User-Agent": "Mariana/0.7 (+https://github.com/Vivojay/mariana-music-player)"},
            timeout=HTTP_TIMEOUT,
            stream=True,
            allow_redirects=False,
        )
        try:
            if self.monotonic() > deadline:
                raise HomepageProviderError("ListenBrainz exceeded its time limit")
            if int(getattr(response, "status_code", 200)) in {301, 302, 303, 307, 308}:
                raise HomepageProviderError("ListenBrainz redirects are not followed")
            response_url = urlsplit(
                str(getattr(response, "url", LISTENBRAINZ_FRESH_RELEASES_URL))
            )
            if response_url.scheme != "https" or response_url.hostname != "api.listenbrainz.org":
                raise HomepageProviderError("ListenBrainz redirected outside its official API")
            response.raise_for_status()
            content_length = (getattr(response, "headers", {}) or {}).get("Content-Length")
            try:
                declared_size = int(content_length) if content_length is not None else None
            except (TypeError, ValueError, OverflowError):
                declared_size = None
            if declared_size is not None and declared_size > self.max_bytes:
                raise HomepageProviderError("ListenBrainz response exceeds the homepage size limit")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_content(chunk_size=16_384):
                if cancelled.is_set():
                    raise _RefreshCancelled
                if self.monotonic() > deadline:
                    raise HomepageProviderError("ListenBrainz exceeded its time limit")
                if not isinstance(chunk, bytes) or not chunk:
                    continue
                size += len(chunk)
                if size > self.max_bytes:
                    raise HomepageProviderError("ListenBrainz response exceeds the homepage size limit")
                chunks.append(chunk)
            try:
                document = json.loads(b"".join(chunks))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise HomepageProviderError("ListenBrainz returned invalid release data") from error
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
        payload = document.get("payload") if isinstance(document, Mapping) else None
        values = payload.get("releases") if isinstance(payload, Mapping) else None
        if not isinstance(values, list):
            raise HomepageProviderError("ListenBrainz returned invalid release data")
        releases: list[HomepageArticle] = []
        seen: set[str] = set()
        for value in values:
            if cancelled.is_set():
                raise _RefreshCancelled
            if not isinstance(value, Mapping):
                continue
            release_mbid = value.get("release_mbid")
            if not isinstance(release_mbid, str) or _MBID.fullmatch(release_mbid) is None:
                continue
            release_mbid = release_mbid.casefold()
            if release_mbid in seen:
                continue
            title = _plain_text(value.get("release_name"), maximum=180)
            artist = _plain_text(value.get("artist_credit_name"), maximum=120)
            release_date = _plain_text(value.get("release_date"), maximum=10)
            release_type = _plain_text(value.get("release_group_primary_type"), maximum=40)
            if (
                not title
                or not artist
                or not release_date
                or re.fullmatch(r"\d{4}-\d{2}-\d{2}", release_date) is None
            ):
                continue
            seen.add(release_mbid)
            link = f"https://musicbrainz.org/release/{release_mbid}"
            caa_mbid = value.get("caa_release_mbid") or release_mbid
            image_url = (
                f"https://coverartarchive.org/release/{str(caa_mbid).casefold()}/front-500"
                if isinstance(caa_mbid, str) and _MBID.fullmatch(caa_mbid)
                else None
            )
            summary_parts = [part for part in (release_type, f"Released {release_date}") if part]
            releases.append(
                HomepageArticle(
                    article_id=hashlib.sha256(link.encode("utf-8")).hexdigest()[:20],
                    title=title,
                    excerpt=" · ".join(summary_parts),
                    source=self.source_name,
                    link=link,
                    published_at=release_date,
                    attribution=artist,
                    category=release_type,
                    section="releases",
                    image_url=image_url,
                )
            )
        releases.sort(key=lambda item: (item.published_at or "", item.title.casefold()), reverse=True)
        return tuple(releases[: self.max_items])


def _local_content(value: object) -> HomepageLocalContent:
    if isinstance(value, HomepageLocalContent):
        raw: Mapping[str, object] = {
            "library_count": value.library_count,
            "favorite_count": value.favorite_count,
            "playlist_count": value.playlist_count,
            "queue_count": value.queue_count,
            "items": value.items,
        }
    elif isinstance(value, Mapping):
        raw = value
    else:
        raw = {}
    items: list[HomepageLocalItem] = []
    raw_items = raw.get("items", ())
    if isinstance(raw_items, (list, tuple)):
        for candidate in raw_items[:MAX_LOCAL_ITEMS]:
            if isinstance(candidate, HomepageLocalItem):
                kind, title, subtitle = candidate.kind, candidate.title, candidate.subtitle
                card_id = candidate.card_id
            elif isinstance(candidate, Mapping):
                kind = candidate.get("kind")
                title = candidate.get("title")
                subtitle = candidate.get("subtitle")
                card_id = candidate.get("card_id")
            else:
                continue
            if kind not in _LOCAL_KINDS:
                continue
            safe_title = _plain_text(title, maximum=160)
            safe_subtitle = _plain_text(subtitle, maximum=160) if subtitle is not None else None
            if safe_title:
                valid_id = card_id if isinstance(card_id, str) and re.fullmatch(r"local:[0-9a-f]{20}", card_id) else None
                items.append(HomepageLocalItem(kind, safe_title, safe_subtitle, valid_id))
    return HomepageLocalContent(
        library_count=_bounded_count(raw.get("library_count")),
        favorite_count=_bounded_count(raw.get("favorite_count")),
        playlist_count=_bounded_count(raw.get("playlist_count")),
        queue_count=_bounded_count(raw.get("queue_count")),
        items=tuple(items),
    )


def _article_from_cache(value: object) -> HomepageArticle | None:
    if not isinstance(value, Mapping) or set(value) != {
        "article_id",
        "title",
        "excerpt",
        "source",
        "link",
        "published_at",
        "attribution",
        "category",
        "section",
        "image_key",
        "image_mime",
    }:
        return None
    source = _plain_text(value.get("source"), maximum=64)
    section = value.get("section")
    if section not in {"culture", "releases"}:
        return None
    link = (
        _official_bandcamp_link(value.get("link"))
        if source == BandcampDailyProvider.source_name and section == "culture"
        else _official_musicbrainz_link(value.get("link"))
        if source == ListenBrainzFreshReleasesProvider.source_name and section == "releases"
        else official_news_link(value.get("link"), source) if source in NEWS_FEEDS and section == "culture"
        else None
    )
    article_id = value.get("article_id")
    title = _plain_text(value.get("title"), maximum=180)
    excerpt = _plain_text(value.get("excerpt"), maximum=240)
    published_at = _plain_text(value.get("published_at"), maximum=40)
    attribution = _plain_text(value.get("attribution"), maximum=120)
    category = _plain_text(value.get("category"), maximum=64)
    image_key = value.get("image_key")
    image_mime = value.get("image_mime")
    if image_key is not None and (
        not isinstance(image_key, str) or _IMAGE_CACHE_NAME.fullmatch(image_key) is None
    ):
        return None
    if image_mime not in {None, "image/jpeg", "image/png", "image/webp"}:
        return None
    if (image_key is None) != (image_mime is None):
        return None
    if isinstance(image_key, str) and isinstance(image_mime, str):
        expected_mime = (
            "image/jpeg"
            if image_key.endswith(".jpg")
            else "image/png"
            if image_key.endswith(".png")
            else "image/webp"
        )
        if image_mime != expected_mime:
            return None
    expected_id = hashlib.sha256(link.encode("utf-8")).hexdigest()[:20] if link else None
    if (
        not isinstance(article_id, str)
        or not source
        or not re.fullmatch(r"[0-9a-f]{20}", article_id)
        or article_id != expected_id
        or not link
        or not title
        or not excerpt
    ):
        return None
    return HomepageArticle(
        article_id,
        title,
        excerpt,
        source,
        link,
        published_at,
        attribution,
        category,
        section=section,
        image_key=image_key,
        image_mime=image_mime,
    )


def _safe_provider_article(value: object) -> HomepageArticle | None:
    """Revalidate provider output at the service/cache projection boundary."""

    if not isinstance(value, HomepageArticle):
        return None
    if value.source == BandcampDailyProvider.source_name and value.section == "culture":
        link = _official_bandcamp_link(value.link)
        image_url = _official_bandcamp_image(value.image_url)
    elif value.source == ListenBrainzFreshReleasesProvider.source_name and value.section == "releases":
        link = _official_musicbrainz_link(value.link)
        image_url = _official_cover_art_image(value.image_url)
    elif value.source in NEWS_FEEDS and value.section == "culture":
        link = official_news_link(value.link, value.source)
        image_url = _news_image(value.image_url, value.source)
    else:
        return None
    title = _plain_text(value.title, maximum=180)
    excerpt = _plain_text(value.excerpt, maximum=240)
    published_at = _plain_text(value.published_at, maximum=40)
    attribution = _plain_text(value.attribution, maximum=120)
    category = _plain_text(value.category, maximum=64)
    image_key = value.image_key
    image_mime = value.image_mime
    if image_key is not None or image_mime is not None:
        # Provider output cannot nominate application-owned cache keys. Those
        # are attached only after validated bytes are written by the service.
        image_key = None
        image_mime = None
    if not link or not title or not excerpt:
        return None
    return HomepageArticle(
        hashlib.sha256(link.encode("utf-8")).hexdigest()[:20],
        title,
        excerpt,
        value.source,
        link,
        published_at,
        attribution,
        category,
        section=value.section,
        image_url=image_url,
        image_key=image_key,
        image_mime=image_mime,
    )


@dataclass
class HomepageService:
    """Project local state immediately and refresh opted-in editorial data off-thread."""

    configuration: HomepageConfiguration = field(default_factory=HomepageConfiguration)
    local_loader: Callable[[], object] = field(default=dict)
    cache_load: Callable[[], object] = field(default=lambda: None)
    cache_save: Callable[[dict[str, object]], None] = field(default=lambda _value: None)
    provider: HomepageProvider = field(default_factory=BandcampDailyProvider)
    additional_providers: tuple[HomepageProvider, ...] = ()
    image_cache: HomepageImageCache | None = None
    on_update: Callable[[HomepageProjection], None] | None = None
    follows: Callable[[], Mapping[str, str]] = field(default=dict)
    shows: FollowedShows | None = None
    now: Callable[[], float] = time.time
    cache_ttl_seconds: float = DEFAULT_CACHE_TTL_SECONDS
    cache_max_age_seconds: float = DEFAULT_CACHE_MAX_AGE_SECONDS
    local_target: Callable[[str], tuple[str, str] | None] = field(default=lambda _item_id: None)

    def __post_init__(self) -> None:
        self._lock = threading.RLock()
        self._closed = False
        self._generation = 0
        self._workers: set[threading.Thread] = set()
        self._cancel_events: set[threading.Event] = set()
        self._shows_worker: threading.Thread | None = None
        self._directory_worker: threading.Thread | None = None
        self._directory_cancel = threading.Event()
        self._shows_cancel = threading.Event()
        self._articles: tuple[HomepageArticle, ...] = ()
        self._fetched_at: float | None = None
        self._online_state: HomepageState = "offline"
        self._safe_error: str | None = None
        self._load_cached_content()

    def _provider_tuple(self) -> tuple[HomepageProvider, ...]:
        return (self.provider, *self.additional_providers)

    def _provider_sources(self) -> list[str]:
        return [provider.source_name for provider in self._provider_tuple()]

    def _load_cached_content(self) -> None:
        try:
            raw = self.cache_load()
            encoded = json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        # The cache is an optional startup accelerator.  Storage callbacks can
        # fail for reasons beyond malformed JSON (for example, an unavailable
        # user-state database), and must never prevent Mariana from starting
        # with an empty homepage cache.
        except Exception:
            return
        if not isinstance(raw, Mapping) or len(encoded) > MAX_CACHE_BYTES:
            return
        if set(raw) != {"schema_version", "sources", "fetched_at", "items"}:
            return
        fetched_at = raw.get("fetched_at")
        if (
            raw.get("schema_version") != HOMEPAGE_SCHEMA_VERSION
            or (
                raw.get("sources") != self._provider_sources()
                and not (
                    raw.get("sources") in (
                        [BandcampDailyProvider.source_name, ListenBrainzFreshReleasesProvider.source_name],
                        [BandcampDailyProvider.source_name, ListenBrainzFreshReleasesProvider.source_name, "Pitchfork"],
                    )
                    and self._provider_sources() == [
                        BandcampDailyProvider.source_name, ListenBrainzFreshReleasesProvider.source_name,
                        "Pitchfork", "BrooklynVegan",
                    ]
                )
            )
            or isinstance(fetched_at, bool)
            or not isinstance(fetched_at, (int, float))
        ):
            return
        try:
            fetched_at = float(fetched_at)
        except OverflowError:
            return
        if not math.isfinite(fetched_at) or fetched_at < 0:
            return
        age = self.now() - float(fetched_at)
        if age < -300 or age > max(0.0, self.cache_max_age_seconds):
            return
        raw_items = raw.get("items")
        if not isinstance(raw_items, list):
            return
        articles = tuple(
            article
            for value in raw_items[: DEFAULT_MAX_ITEMS * len(self._provider_tuple())]
            if (article := _article_from_cache(value)) is not None
        )
        if not articles:
            return
        self._articles = articles
        self._fetched_at = float(fetched_at)
        if self.configuration.online_enabled:
            self._online_state = "ready" if age <= self.cache_ttl_seconds else "stale"

    def _local_section(self) -> tuple[HomepageSectionProjection, str | None]:
        try:
            return _local_content(self.local_loader()).to_section(), None
        except Exception:
            return (
                {"key": "local", "title": "Your Mariana", "items": []},
                "Local homepage information is temporarily unavailable",
            )

    def cached_image(self, cache_key: str) -> tuple[bytes, str] | None:
        """Return the bounded public artwork currently referenced by a feed card."""
        with self._lock:
            if self._closed or self.image_cache is None:
                return None
            mime_type = next((a.image_mime for a in self._articles if a.image_key == cache_key), None)
            image_cache = self.image_cache
            directory = image_cache.directory if self.configuration.online_enabled else None
        if mime_type is None and directory is not None:
            return directory.read(cache_key)
        if mime_type and (data := image_cache.read(cache_key, mime_type)) is not None:
            return data, mime_type
        return None

    def _followed(self):
        try:
            return {identifier: name for identifier, raw in self.follows().items()
                    if (name := _plain_text(raw, maximum=120))}
        except Exception:
            return {}

    def snapshot(self, *, include_local: bool = True) -> HomepageProjection:
        """Return the allowlisted, JSON-safe renderer projection."""

        with self._lock:
            fetched_at = self._fetched_at
            online_state = self._online_state
            online_error = self._safe_error
            articles = self._articles
            startup = self.configuration.show_on_startup
            online_enabled = self.configuration.online_enabled
            directory = self.image_cache.directory if online_enabled and self.image_cache is not None else None
        local_sections = []
        local_error = None
        if include_local:
            local_section, local_error = self._local_section()
            local_sections.append(local_section)
        editorial = sorted(
            (article for article in articles if article.section == "culture"),
            key=lambda row: row.published_at or "", reverse=True,
        )
        editorial_section: HomepageSectionProjection = {
            "key": "culture", "title": "Music news",
            "items": [row.to_projection_item() for row in editorial if row.source != "Pitchfork"][:30],
        }
        personalized: list[HomepageSectionProjection] = []
        if include_local and online_enabled and (followed := self._followed()):
            names = [re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.I) for name in set(followed.values())]
            headlines = []
            for row in editorial:
                if any(name.search(row.title) for name in names):
                    card = row.to_projection_item()
                    headlines.append({**card, "id": "follow:" + card["id"]})
            personalized.append({"key": "following-news", "title": "Artists you follow", "items": headlines[:12]})
            concerts = []
            if self.shows:
                with suppress(Exception):
                    concerts = self.shows.cards(followed, _plain_text)
            personalized.append({"key": "on-tour", "title": "On tour", "items": concerts})
        release_section: HomepageSectionProjection = {
            "key": "releases",
            "title": "New releases",
            "items": [
                article.to_projection_item() for article in articles if article.section == "releases"
            ],
        }
        spotlights: dict[str, HomepageItemProjection] = {}
        for release in articles:
            if release.section != "releases" or not release.attribution:
                continue
            artist = release.attribution
            if artist.casefold() not in spotlights:
                card = release.to_projection_item()
                card.update(id=f"spotlight:{release.article_id}", title=artist, source=release.source,
                            summary=f"Credited on {release.title}")
                spotlights[artist.casefold()] = card
        # A deterministic daily order keeps repeated renders stable and gives other
        # artists a turn even between successful feed refreshes.
        day = int(self.now() // 86400)
        spotlight_cards = sorted(
            spotlights.values(), key=lambda card: hashlib.sha256(f"{day}:{card['id']}".encode()).digest()
        )[:4]
        spotlight_section: HomepageSectionProjection = {
            "key": "artist-spotlight", "title": "Artist spotlight · fresh releases", "items": spotlight_cards,
        }
        directory_sections = [*catalogue_sections(), *official_destination_sections()]
        desks: HomepageSectionProjection = {"key": "publisher-editions", "title": "From the publishers", "items": []}
        for section in directory_sections:
            desks["items"].extend(item for item in section["items"] if item["id"] in FRONT_PAGE_DESTINATIONS)
            section["items"] = [item for item in section["items"] if item["id"] not in FRONT_PAGE_DESTINATIONS]
        pitchfork = [row for row in editorial if row.source == "Pitchfork"][:5]
        if cover := next((row for row in pitchfork if row.image_key), None):
            for item in desks["items"]:
                if item["id"] == "destination:pitchfork":
                    item.update(image_key=cover.image_key, image_mime=cover.image_mime)
        pitchfork_section: HomepageSectionProjection = {
            "key": "pitchfork-news", "title": "Pitchfork news",
            "items": [row.to_projection_item() for row in pitchfork],
        }
        sections = [
            *local_sections, editorial_section, release_section, *personalized, desks,
            *([pitchfork_section] if pitchfork else []),
            *([spotlight_section] if spotlight_cards else []), *directory_sections,
        ]
        if directory is not None:
            images = directory.snapshot()
            for section in sections:
                for item in section["items"]:
                    card_id = item["id"]
                    if image := images.get(card_id):
                        item.update(image_key=image[0], image_mime=image[1])
                    publisher = item["source"].partition(" · ")[0]
                    logo = images.get(card_id + ":logo") or images.get(f"brand:{publisher}:logo")
                    if logo:
                        item["logo_key"] = logo[0]
        if not online_enabled:
            state: HomepageState = "offline"
            message = local_error or "Online discovery is off"
        elif local_error and online_state in {"ready", "stale", "loading"}:
            state = "partial"
            message = local_error
        elif local_error and online_state in {"offline", "error"} and not articles:
            state = "error"
            message = local_error
        else:
            state = online_state
            message = online_error or local_error
        return {
            "schema_version": HOMEPAGE_SCHEMA_VERSION,
            "show_on_startup": startup,
            "online_enabled": online_enabled,
            "state": state,
            "refreshed_at": fetched_at,
            "safe_message": message,
            "sections": sections,
        }

    def release_target(self, item_id: str) -> tuple[str, str] | None:
        """Bind an eligible current card without trusting a renderer-supplied URL."""
        if item_id.startswith("local:") or item_id == "local-summary:favorites":
            with self._lock:
                if self._closed:
                    return None
            return self.local_target(item_id)
        with self._lock:
            if self._closed or not self.configuration.online_enabled:
                return None
            if item_id.startswith("catalogue:"):
                entry = BY_ID.get(item_id.removeprefix("catalogue:"))
                return entry.binding() if entry and entry.native else None
            for article in self._articles:
                if article.section != "releases" or f"release:{article.article_id}" != item_id:
                    continue
                link = _official_musicbrainz_link(article.link)
                if link:
                    identity = json.dumps([link, article.title, article.published_at], ensure_ascii=False)
                    return link.rsplit("/", 1)[-1], hashlib.sha256(identity.encode()).hexdigest()
        return None

    def configure(
        self,
        *,
        show_on_startup: bool | None = None,
        online_enabled: bool | None = None,
    ) -> HomepageProjection:
        if show_on_startup is not None and type(show_on_startup) is not bool:
            raise ValueError("Homepage startup setting must be true or false")
        if online_enabled is not None and type(online_enabled) is not bool:
            raise ValueError("Homepage online setting must be true or false")
        with self._lock:
            if self._closed:
                return self.snapshot()
            startup = (
                self.configuration.show_on_startup
                if show_on_startup is None
                else show_on_startup
            )
            online = self.configuration.online_enabled if online_enabled is None else online_enabled
            if self.configuration.online_enabled and not online:
                self._directory_cancel.set()
                self._shows_cancel.set()
                self._generation += 1
                for event in self._cancel_events:
                    event.set()
            self.configuration = HomepageConfiguration(startup, online)
            if not online:
                self._online_state = "offline"
                self._safe_error = None
            elif self._fetched_at is None:
                self._online_state = "offline"
            else:
                age = self.now() - self._fetched_at
                self._online_state = "ready" if age <= self.cache_ttl_seconds else "stale"
        projection = self.snapshot()
        self._notify(projection)
        return projection

    def _notify(self, projection: HomepageProjection | None = None) -> None:
        if self.on_update is None:
            return
        with suppress(Exception):
            self.on_update(projection or self.snapshot())

    def refresh_async(self) -> bool:
        """Start a fresh provider request without blocking the caller."""

        with self._lock:
            if self._closed or not self.configuration.online_enabled:
                return False
            # A slow provider must never create an unbounded pile of refresh
            # workers. The current projection already reports ``loading``;
            # callers can retry after that bounded request settles.
            if any(worker.is_alive() for worker in self._workers if worker not in {self._directory_worker, self._shows_worker}):
                return False
            self._generation += 1
            generation = self._generation
            for event in self._cancel_events:
                event.set()
            cancelled = threading.Event()
            self._cancel_events.add(cancelled)
            self._online_state = "loading"
            self._safe_error = None
            worker = threading.Thread(
                target=self._refresh_worker,
                args=(generation, cancelled),
                name=f"mariana-homepage-{generation}",
                daemon=True,
            )
            self._workers.add(worker)
            worker.start()
            if self.shows and (self._shows_worker is None or not self._shows_worker.is_alive()):
                self._shows_cancel = threading.Event()
                self._shows_worker = threading.Thread(
                    target=self._refresh_shows, args=(self._shows_cancel,),
                    name="mariana-homepage-dates", daemon=True,
                )
                self._workers.add(self._shows_worker)
                self._shows_worker.start()
            directory = self.image_cache.directory if self.image_cache is not None else None
            if directory and (self._directory_worker is None or not self._directory_worker.is_alive()):
                self._directory_cancel = threading.Event()
                self._directory_worker = threading.Thread(
                    target=self._refresh_directory, args=(directory, self._directory_cancel),
                    name="mariana-homepage-publishers", daemon=True,
                )
                self._workers.add(self._directory_worker)
                self._directory_worker.start()
        self._notify()
        return True

    def _refresh_shows(self, cancelled):
        try:
            if self.shows:
                with suppress(Exception):
                    self.shows.refresh(self._followed(), cancelled)
                if not cancelled.is_set():
                    self._notify()
        finally:
            with self._lock:
                self._workers.discard(threading.current_thread())

    def _refresh_directory(self, directory: DirectoryArtwork, cancelled: threading.Event) -> None:
        try:
            directory.refresh(cancelled, self._notify)
        finally:
            with self._lock:
                self._workers.discard(threading.current_thread())

    def _refresh_worker(self, generation: int, cancelled: threading.Event) -> None:
        try:
            if cancelled.is_set():
                raise _RefreshCancelled
            collected: list[HomepageArticle] = []
            with self._lock:
                previous = self._articles
            available_sources: set[str] = set()
            provider_failed = False
            failures_were_offline = True
            for provider in self._provider_tuple():
                try:
                    fetched = provider.fetch(cancelled)
                except _RefreshCancelled:
                    raise
                except requests.RequestException:
                    provider_failed = True
                    continue
                except Exception:
                    provider_failed = True
                    failures_were_offline = False
                    continue
                usable = tuple(
                    article
                    for value in fetched[:DEFAULT_MAX_ITEMS]
                    if (article := _safe_provider_article(value)) is not None
                )
                if not usable:
                    provider_failed = True
                    failures_were_offline = False
                    continue
                available_sources.add(provider.source_name)
                collected.extend(usable)
            articles = tuple(collected)
            if articles and provider_failed:
                # Carry forward cache-backed cards from failed providers only for
                # their original freshness window, never as fresh news indefinitely.
                cutoff = datetime.fromtimestamp(self.now() - self.cache_max_age_seconds, UTC).isoformat()
                articles += tuple(row for row in previous
                                  if row.source not in available_sources and row.published_at and row.published_at >= cutoff)
            if not articles:
                self._finish_failure(
                    generation,
                    cancelled,
                    "Online discovery is temporarily unavailable"
                    if failures_were_offline
                    else "Online discovery could not be refreshed",
                    offline=failures_were_offline,
                )
                return
            cache = {
                "schema_version": HOMEPAGE_SCHEMA_VERSION,
                "sources": self._provider_sources(),
                "fetched_at": self.now(),
                "items": [article.to_cache_dict() for article in articles],
            }
            if len(json.dumps(cache, ensure_ascii=False).encode("utf-8")) > MAX_CACHE_BYTES:
                raise HomepageProviderError("Homepage cache exceeds its size limit")
            with self._lock:
                if self._closed or cancelled.is_set() or generation != self._generation:
                    return
                self._articles = articles
                self._fetched_at = float(cache["fetched_at"])
                try:
                    self.cache_save(cache)
                except Exception:
                    self._online_state = "partial"
                    self._safe_error = "Fresh discovery is shown but could not be cached"
                else:
                    self._online_state = "partial" if provider_failed else "ready"
                    self._safe_error = (
                        "Some discovery sources are temporarily unavailable"
                        if provider_failed
                        else None
                    )
            self._notify()
            image_cache = self.image_cache
            if image_cache is None:
                return
            enriched: list[HomepageArticle] = []
            changed = False
            for index, article in enumerate(articles):
                if cancelled.is_set():
                    raise _RefreshCancelled
                image = None
                if article.image_url:
                    try:
                        image = image_cache.resolve(article.article_id, article.image_url, cancelled)
                    except ArtworkCancelled:
                        raise _RefreshCancelled from None
                    except (ArtworkError, OSError, ValueError):
                        image = None
                if image is None:
                    enriched.append(article)
                    continue
                changed = True
                enriched.append(
                    replace(
                        article,
                        image_key=image.cache_key,
                        image_mime=image.mime_type,
                    )
                )
                # A slow later image must not hold back an already validated cover.
                # Generation checks also prevent disabled/closed workers publishing.
                with self._lock:
                    if self._closed or cancelled.is_set() or generation != self._generation:
                        return
                    self._articles = (*enriched, *articles[index + 1 :])
                self._notify()
            if not changed:
                return
            image_cache_payload = {
                **cache,
                "items": [article.to_cache_dict() for article in enriched],
            }
            if len(json.dumps(image_cache_payload, ensure_ascii=False).encode("utf-8")) > MAX_CACHE_BYTES:
                return
            with self._lock:
                if self._closed or cancelled.is_set() or generation != self._generation:
                    return
                self._articles = tuple(enriched)
                with suppress(Exception):
                    self.cache_save(image_cache_payload)
            self._notify()
        except _RefreshCancelled:
            return
        except requests.RequestException:
            self._finish_failure(
                generation,
                cancelled,
                "Online discovery is temporarily unavailable",
                offline=True,
            )
        except Exception:
            self._finish_failure(
                generation,
                cancelled,
                "Online discovery could not be refreshed",
                offline=False,
            )
        finally:
            with self._lock:
                self._cancel_events.discard(cancelled)
                self._workers.discard(threading.current_thread())

    def _finish_failure(
        self,
        generation: int,
        cancelled: threading.Event,
        safe_error: str,
        *,
        offline: bool,
    ) -> None:
        with self._lock:
            if self._closed or cancelled.is_set() or generation != self._generation:
                return
            if self._articles:
                self._online_state = "partial"
            else:
                self._online_state = "offline" if offline else "error"
            self._safe_error = safe_error
        self._notify()

    def wait(self, timeout: float = 1.0) -> bool:
        """Wait for current refresh workers; primarily useful to deterministic callers/tests."""

        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            with self._lock:
                workers = tuple(self._workers)
            if not workers:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            for worker in workers:
                worker.join(timeout=max(0.0, remaining))

    def close(self, timeout: float = 1.0) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._directory_cancel.set()
            self._shows_cancel.set()
            self._generation += 1
            for event in self._cancel_events:
                event.set()
            workers = tuple(self._workers)
        deadline = time.monotonic() + max(0.0, timeout)
        for worker in workers:
            worker.join(timeout=max(0.0, deadline - time.monotonic()))
        for provider in self._provider_tuple():
            close = getattr(provider, "close", None)
            if callable(close):
                with suppress(Exception):
                    close()
        if self.image_cache is not None:
            with suppress(Exception):
                self.image_cache.close()


def create_homepage_image_cache(
    cache_dir: str | os.PathLike[str],
) -> HomepageImageCache | None:
    """Create the optional visual cache without making homepage startup fragile."""

    try:
        cache = HomepageImageCache(cache_dir)
    except (OSError, ValueError):
        return None

    sections = [*official_destination_sections(), *catalogue_sections()]
    cards = ((item["id"], item["link"]) for group in zip_longest(*(s["items"] for s in sections))
             for item in group if item and item["link"])
    try:
        publishers = HomepageImageCache(Path(cache_dir) / "publishers", max_cache_entries=384)
    except (OSError, ValueError):
        return cache
    try:
        cache.directory = DirectoryArtwork(
            (*((f"brand:{name}", url) for name, url in PUBLISHER_PAGES.items()), *cards), publishers,
        )
    except (OSError, ValueError):
        publishers.close()
    return cache
