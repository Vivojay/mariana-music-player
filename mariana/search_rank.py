"""Deterministic local track ranking. Text relevance precedes listening history."""

from __future__ import annotations

import json
import re
import time
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

_FIELDS = {"title", "artist", "album"}


@dataclass(frozen=True, slots=True)
class SearchDocument:
    number: int
    label: str
    title: str = ""
    artist: str = ""
    album: str = ""
    plays: int = 0
    recommendations: int = 0


@lru_cache(maxsize=32768)
def _text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(
        char for char in value if not unicodedata.combining(char)
    )))


@lru_cache(maxsize=65536)
def _one_edit(query: str, word: str) -> bool:
    if len(query) < 4 or abs(len(query) - len(word)) > 1:
        return False
    if len(query) == len(word):
        mismatches = [i for i, (left, right) in enumerate(zip(query, word, strict=True)) if left != right]
        if len(mismatches) == 1:
            return True
        if len(mismatches) != 2:
            return False
        a, b = mismatches
        return b == a + 1 and query[a] == word[b] and query[b] == word[a]
    short, long = sorted((query, word), key=len)
    index = next((i for i, (left, right) in enumerate(zip(short, long, strict=False)) if left != right), len(short))
    return short[index:] == long[index + 1:]


def _term_score(term: str, candidate: str) -> int:
    words = candidate.split()
    if term == candidate:
        return 125
    if " " in term:
        return 90 if term in candidate else 0
    if term in words:
        return 92
    if any(word.startswith(term) for word in words):
        return 72
    if term in candidate:
        return 52
    if any(_one_edit(term, word) for word in words):
        return 32
    return 0


def rank_documents(
    documents: Iterable[SearchDocument], query: tuple[str, ...], limit: int | None = None,
) -> list[tuple[int, str]]:
    units = []
    for value in query:
        field, separator, term = value.partition(":")
        scope = field.casefold() if separator and field.casefold() in _FIELDS else ""
        if normalized := _text(term if scope else value):
            units.append((scope, normalized))
    if not units or limit == 0:
        return []
    phrase = " ".join(term for _, term in units) if all(not scope for scope, _ in units) else ""
    ranked = []
    for document in documents:
        title = _text(document.title or document.label)
        label = _text(document.label)
        artist = _text(document.artist)
        album = _text(document.album)
        fields = {"title": title, "artist": artist, "album": album}
        combined = f"{title} {artist} {album} {label}".strip()
        scores = [_term_score(term, fields[scope] if scope else combined) for scope, term in units]
        if not all(scores):
            continue
        relevance = sum(scores)
        if phrase and phrase == title:
            relevance += 100
        elif phrase and phrase in title:
            relevance += 20
        # Popularity cannot move a typo above a higher text score.
        ranked.append((-relevance, -document.plays, -document.recommendations, document.number, document.label))
    ranked.sort()
    return [(number, label) for _, _, _, number, label in ranked[:limit]]


def library_signals(database) -> dict[str, tuple[str, str, str, int, int]]:
    rows = database.fetchall(
        "SELECT l.canonical_path, l.metadata_json, COALESCE(s.plays,0) AS plays, "
        "COALESCE(s.recommendations,0) AS recommendations "
        "FROM library_files l LEFT JOIN ("
        "SELECT stable_id, MAX(SUM(event_type='start'), SUM(event_type='completion')) AS plays, "
        "SUM(event_type='impression') AS recommendations FROM interaction_events "
        "WHERE event_type IN ('start','completion','impression') GROUP BY stable_id"
        ") s ON s.stable_id=l.library_id WHERE l.state='available'"
    )
    result = {}
    for row in rows:
        try:
            metadata = json.loads(row["metadata_json"])
        except (TypeError, ValueError):
            metadata = {}
        fields = metadata if isinstance(metadata, dict) else {}
        title, artist, album = (str(fields.get(key) or "") for key in ("title", "artist", "album"))
        result[row["canonical_path"]] = (title, artist, album, row["plays"], row["recommendations"])
    return result


def regex_rows(
    rows: Iterable[tuple[int, str]], pattern: str, limit: int | None,
) -> list[tuple[int, str]]:
    if limit == 0:
        return []
    try:
        import regex
    except ImportError as error:
        raise ValueError("Regex search needs the regex package. Install it from requirements.txt.") from error

    try:
        expression = regex.compile(pattern, regex.IGNORECASE | regex.VERSION0)
    except regex.error as error:
        raise ValueError(f"Invalid find regular expression: {error}") from error
    deadline = time.monotonic() + 0.25
    results = []
    for index, label in rows:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError("Regular expression search timed out. Narrow the pattern or collection.")
        try:
            match = expression.search(label, timeout=remaining)
        except TimeoutError as error:
            raise ValueError("Regular expression search timed out. Narrow the pattern or collection.") from error
        if match is not None:
            results.append((index, label))
            if limit is not None and len(results) >= limit:
                break
    return results
