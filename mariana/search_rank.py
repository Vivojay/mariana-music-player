"""Deterministic local track ranking. Text relevance precedes listening history."""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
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
    rating: int = 0
    favorite: int = 0
    size: int | None = None


@lru_cache(maxsize=32768)
def _text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    if not value.isascii():
        value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W_]+", value))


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
    if term == candidate:
        return 125
    if " " in term:
        return 90 if term in candidate else 0
    if term in candidate:
        words = candidate.split()
        if term in words:
            return 92
        return 72 if any(word.startswith(term) for word in words) else 52
    if len(term) >= 4 and any(_one_edit(term, word) for word in candidate.split()):
        return 32
    return 0


def _scores(documents, query, *, limit=None):
    units = []
    for value in query:
        field, separator, term = value.partition(":")
        scope = field.casefold() if separator and field.casefold() in _FIELDS else ""
        if normalized := _text(term if scope else value):
            units.append((scope, normalized))
    if not units:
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
        ranked.append((document, relevance))
        if limit is not None and len(ranked) >= limit:
            break
    return ranked


def _by_relevance(scored):
    # Popularity cannot move a typo above a higher text score.
    return sorted(scored, key=lambda pair: (-pair[1], -pair[0].plays, -pair[0].recommendations, pair[0].number))


def rank_documents(
    documents: Iterable[SearchDocument], query: tuple[str, ...], limit: int | None = None,
) -> list[tuple[int, str]]:
    if limit == 0:
        return []
    return [(d.number, d.label) for d, _ in _by_relevance(_scores(documents, query))[:limit]]


def _chunks(values):
    for start in range(0, len(values), 400):
        batch = values[start:start + 400]
        yield batch, ",".join("?" for _ in batch)


def _tags(raw):
    try:
        fields = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return fields if isinstance(fields, dict) else {}


class LibrarySearch:
    """One index generation shared by the editor, submitted commands and desktop."""

    def __init__(self, paths, database):
        self.database = database
        self.ids = {}
        documents = {}
        positions = {path: i for i, path in enumerate(paths, 1)}
        for row in database.fetchall(
            "SELECT library_id, canonical_path, metadata_json, size FROM library_files WHERE state='available'"
        ):
            path = row["canonical_path"]
            number = positions.get(path)
            if number is None:
                continue
            fields = _tags(row["metadata_json"])
            label = os.path.splitext(os.path.basename(path))[0]
            self.ids[number] = row["library_id"]
            documents[number] = SearchDocument(
                number, label, str(fields.get("title") or ""), str(fields.get("artist") or ""),
                str(fields.get("album") or ""), size=row["size"],
            )
        for i, path in enumerate(paths, 1):
            if i not in documents:
                documents[i] = SearchDocument(i, os.path.splitext(os.path.basename(path))[0])
        self.documents = documents

        @lru_cache(maxsize=8)
        def cached(query):
            return _scores(documents.values(), query)

        self.scored = cached

    def _signals(self, hits, order):
        # Only read events if they affect this sort, and only for matching tracks.
        ids = [self.ids[i] for i, _ in hits if i in self.ids]
        values = {}
        for batch, marks in _chunks(ids):
            if order in {"plays", "relevance"}:
                sql = ("SELECT stable_id, MAX(SUM(event_type='start'),SUM(event_type='completion')) AS plays, "
                       "SUM(event_type='impression') AS recommendations FROM interaction_events "
                       f"WHERE stable_id IN ({marks}) AND event_type IN ('start','completion','impression') "
                       "GROUP BY stable_id")
            else:
                sql = ("SELECT stable_id, rating, state='favorite' AS favorite FROM media_preferences "
                       f"WHERE stable_id IN ({marks})")
            for row in self.database.fetchall(sql, tuple(batch)):
                item = dict(row)
                key = item.pop("stable_id")
                values[key] = item
        return {i: replace(self.documents[i], **values.get(self.ids.get(i), {})) for i, _ in hits}

    def find(self, request):
        from .commands import SearchMode, filter_rows, order_matches

        if request.limit == 0:
            return []
        scored = []
        if request.mode in {SearchMode.ALL, SearchMode.FUZZY}:
            # Do not scan the whole library to preview the first letters of a common word.
            if request.sort == "index" and request.limit is not None and request.limit <= 3 and (
                len(request.query) == 1 and len(request.query[0]) < 4
            ):
                indices = range(1, len(self.documents) + 1)
                if request.descending:
                    indices = indices[::-1]
                ordered = (self.documents[i] for i in indices)
                return [(d.number, d.label) for d, _ in _scores(ordered, request.query, limit=request.limit)]
            scored = self.scored(request.query)
            hits = [(doc.number, doc.label) for doc, _ in scored]
        else:
            hits = filter_rows(((i, doc.label) for i, doc in self.documents.items()), request)
        docs = self.documents
        if request.sort in {"plays", "relevance", "rating", "favorite"}:
            docs = self._signals(hits, request.sort)
        if request.sort == "relevance":
            ranked = _by_relevance((docs[doc.number], score) for doc, score in scored)
            hits = [(doc.number, doc.label) for doc, _ in ranked]
        return order_matches(hits, request, docs)


def listing_records(database, paths, results):
    """Fetch only display fields. Playback still resolves and checks the chosen item."""
    from .library import path_key

    positions = {path_key(paths[number - 1]): number for number, _ in results}
    records = {}
    for keys, marks in _chunks(list(positions)):
        rows = database.fetchall(
            "SELECT l.path_key, l.canonical_path, l.library_id, l.size, l.metadata_json, "
            "p.rating, p.state='favorite' AS favorite, b.stable_id IS NOT NULL AS blocked "
            "FROM library_files l LEFT JOIN media_preferences p ON p.stable_id=l.library_id "
            "LEFT JOIN blocked_media b ON b.stable_id=l.library_id "
            f"WHERE l.path_key IN ({marks}) AND l.state='available'", tuple(keys),
        )
        for row in rows:
            info = dict(row)
            info["metadata"] = _tags(info.pop("metadata_json"))
            records[positions[info["path_key"]]] = info
    return records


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
