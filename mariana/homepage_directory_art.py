"""Publisher-supplied page previews for Mariana's bundled destination directory."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import suppress
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from .artwork import ArtworkCancelled, ArtworkError, SafeArtworkFetcher


class _PageImages(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.previews = []
        self.icons = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta":
            name = (fields.get("property") or fields.get("name") or "").casefold()
            if name in {"og:image", "og:image:secure_url", "og:image:url", "twitter:image", "twitter:image:src"}:
                self.previews.append(fields.get("content"))
        elif tag == "link":
            rel = (fields.get("rel") or "").casefold().split()
            if any(r.startswith("apple-touch-icon") for r in rel):
                self.icons.insert(0, fields.get("href"))
            elif "icon" in rel:
                self.icons.append(fields.get("href"))


def _image_urls(page_url, candidates, *, icon=False):
    urls = []
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate.strip() or len(candidate) > 2048:
            continue
        try:
            url = urljoin(page_url, candidate.strip())
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
                continue
            suffix = parts.path.casefold()
            if parts.port not in (None, 443) or suffix.endswith(".svg") or (not icon and suffix.endswith(".ico")):
                continue
        except ValueError:
            continue
        if url not in urls:
            urls.append(url)
            if len(urls) == 3:
                break
    return urls


def publisher_images(page_url, markup):
    parser = _PageImages()
    parser.feed(markup)
    parser.close()
    return (_image_urls(page_url, parser.previews),
            _image_urls(page_url, (*parser.icons, "/favicon.ico"), icon=True))



class DirectoryArtwork:
    """Refresh official pages off-thread and retain the last usable image per card."""

    def __init__(self, cards, cache, *, pages=None, now=time.time):
        self.cards = dict(cards)
        self.cache = cache
        self.pages = pages or SafeArtworkFetcher(
            accept="text/html,application/xhtml+xml", read_html_head=True, timeout=(2.0, 4.0), total_timeout=5.0
        )
        self.now = now
        self._index = cache.cache_dir / "directory-v1.json"
        self._lock = threading.Lock()
        self._records = {}
        self._retry_after = {}
        try:
            with self._index.open("rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                return
            rows = json.loads(raw)
            if isinstance(rows, dict):
                for card_id, row in rows.items():
                    if card_id.removesuffix(":logo") not in self.cards or not isinstance(row, list) or len(row) != 3:
                        continue
                    key, mime, stamp = row
                    if type(stamp) not in (int, float) or not 0 <= stamp <= now() + 300:
                        continue
                    if cache.has_image(key, mime):
                        self._records[card_id] = (key, mime, stamp)
        except (OSError, ValueError, TypeError):
            pass

    def snapshot(self):
        with self._lock:
            return self._records.copy()

    def read(self, key):
        with self._lock:
            mime = next((mime for cached, mime, _ in self._records.values() if cached == key), None)
        if mime and (data := self.cache.read(key, mime)) is not None:
            return data, mime
        return None

    def _save(self):
        with self._lock:
            raw = json.dumps(self._records, separators=(",", ":")).encode()
        path = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.cache.cache_dir, suffix=".tmp", delete=False) as stream:
                path = Path(stream.name)
                stream.write(raw)
            os.replace(path, self._index)
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def _fresh(self, key, stamp):
        with self._lock:
            previous = self._records.get(key)
        return ((previous and 0 <= stamp - previous[2] < 86400 and self.cache.has_image(*previous[:2]))
                or self._retry_after.get(key, 0) > stamp)

    def refresh(self, cancelled, notify):
        changed = False
        dirty = False
        last_update = 0
        # A catalogue may carry several programmes from the same publisher.
        pages_seen = {}
        try:
            for card_id, page_url in self.cards.items():
                if cancelled.is_set():
                    return
                stamp = self.now()
                keys = [(card_id + ":logo", True)]
                if not card_id.startswith("brand:"):
                    keys.append((card_id, False))
                missing = [(key, icon) for key, icon in keys if not self._fresh(key, stamp)]
                if not missing:
                    continue
                try:
                    if page_url not in pages_seen:
                        page = self.pages.fetch(page_url, cancel=cancelled, max_bytes=384 * 1024)
                        mime = (page.content_type or "").casefold()
                        pages_seen[page_url] = publisher_images(
                            page.source_url or page_url,
                            page.data.decode("utf-8", errors="replace"),
                        ) if mime in {"text/html", "application/xhtml+xml"} else ((), ())
                    previews, logos = pages_seen[page_url]
                    for key, icon in missing:
                        for url in (logos if icon else previews):
                            try:
                                # Identical publisher images share one validated cache object.
                                ref = self.cache.resolve(f"{int(stamp // 86400)}:{url}", url, cancelled, publisher_icon=icon)
                            except (ArtworkError, OSError, ValueError):
                                if cancelled.is_set():
                                    return
                                continue
                            if cancelled.is_set():
                                return
                            with self._lock:
                                self._records[key] = (ref.cache_key, ref.mime_type, stamp)
                            changed = dirty = True
                            break
                    if dirty and time.monotonic() - last_update >= 1:
                        notify()
                        dirty = False
                        last_update = time.monotonic()
                except ArtworkCancelled:
                    return
                except (ArtworkError, OSError, ValueError):
                    pass
                finally:
                    if not cancelled.is_set():
                        for key, _ in missing:
                            self._retry_after[key] = stamp + 3600
        finally:
            if changed:
                with suppress(OSError):
                    self._save()
                if not cancelled.is_set():
                    notify()

    def close(self):
        self.pages.close()
        self.cache.close()
