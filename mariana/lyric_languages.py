"""Explicit, locally cached translations. No host is selected by the renderer."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from importlib import import_module
from urllib.parse import urlsplit

from .listening_cache import ListeningCache
from .lyric_aliases import _roman

_ARABIC: dict[str, str] = dict(zip(
    "ابتثجحخدذرزسشصضطظعغفقكلمنهويءأإآؤئاةىًٌٍَُِ",
    ["a", "b", "t", "th", "j", "ḥ", "kh", "d", "dh", "r", "z", "s", "sh", "ṣ", "ḍ", "ṭ", "ẓ", "ʿ",
     "gh", "f", "q", "k", "l", "m", "n", "h", "w", "y", "\u02bc", "a", "i", "ā", "\u02be", "\u02be", "a", "h",
     "ā", "a", "u", "i", "an", "un", "in"],
    strict=True,
))
_ARABIC.update({"ْ": "", "ّ": "", "ـ": "", "پ": "p", "گ": "g", "چ": "ch", "ژ": "zh", "ی": "y", "ک": "k"})


def romanize(text: str) -> str:
    try:
        unidecode = import_module("unidecode").unidecode
    except ImportError:
        return "\n".join(_roman("".join(_ARABIC.get(c, c) for c in line))
                         for line in text.split("\n"))
    return unidecode(text)


def providers():
    result = []
    for url in os.environ.get("MARIANA_TRANSLATORS", "").split(";")[:3]:
        url = url.strip()
        try:
            parts = urlsplit(url)
            if (parts.hostname and not (parts.username or parts.password or parts.query or parts.fragment)
                    and (parts.scheme == "https" or (parts.scheme == "http" and
                        parts.hostname in ("localhost", "127.0.0.1", "::1")))):
                result.append(url)
        except ValueError:
            continue
    return result


def translate(endpoint, text, target):
    import requests
    with requests.post(endpoint, json={"q": text, "source": "auto", "target": target, "format": "text"},
                       timeout=(3, 12), allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            return None
        body = bytearray()
        for chunk in response.iter_content(8192):
            body.extend(chunk)
            if len(body) > 512000:
                return None
        value = json.loads(body).get("translatedText")
        if isinstance(value, str) and 0 < len(value.strip()) <= 64000:
            return value.strip()
    return None


class Languages:
    """One pending translation per source text and language. Expire failures."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="lyric-language")
        self.lock = threading.Lock()
        self.jobs = {}
        self.cache = None

    def request(self, lyrics, database, media_id, ticket, target, start):
        if target not in ("latin", "en", "hi", "ar", "fr", "es", "de", "ja", "ko", "pt"):
            raise ValueError("Unknown language")
        text = lyrics.language_source(media_id, ticket)
        if target == "latin":
            value = romanize(text)
            if value == text:
                raise ValueError("No supported script to convert")
            return {"ok": True, "languageText": value[:64000]}
        urls = providers()
        digest = hashlib.sha256(json.dumps([urls, text, target], ensure_ascii=False).encode()).hexdigest()
        key = "lyric.translation.v1." + digest
        if self.cache is None or self.cache.db is not database:
            self.cache = ListeningCache(database)
        cache = self.cache
        saved = cache.get("translation", key)
        if isinstance(saved, str) and saved:
            with self.lock:
                if key in self.jobs and self.jobs[key].done():
                    self.jobs.pop(key)
            return {"ok": True, "languageText": saved}
        if not urls:
            return {"ok": True, "languageText": "", "pending": False}
        with self.lock:
            job = self.jobs.get(key)
            if job and job.done():
                result = job.result()
                self.jobs.pop(key)
                if not start:
                    return {"ok": True, "languageText": result}
            if start and (job is None or job.done()):
                self.jobs = {k: v for k, v in self.jobs.items() if not v.done()}
                if len(self.jobs) >= 3:
                    raise ValueError("Translation is busy")
                def work():
                    for url in urls:
                        try:
                            lyrics.language_source(media_id, ticket)
                        except ValueError:
                            return ""
                        try:
                            value = translate(url, text, target)
                            if value:
                                with suppress(Exception):
                                    cache.put("translation", key, value, 30 * 86400)
                                return value
                        except Exception:
                            continue
                    return ""
                self.jobs[key] = self.pool.submit(work)
            return {"ok": True, "pending": key in self.jobs, "languageText": ""}


LANGUAGES = Languages()
