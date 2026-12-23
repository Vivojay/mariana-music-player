"""Machine-readable compatibility aliases retained from Mariana's 2022 testing snapshot."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache


@dataclass(frozen=True, slots=True)
class AliasCompatibility:
    aliases: tuple[str, ...]
    canonical: str
    scope: str
    status: str


ALIAS_COMPATIBILITY = (
    AliasCompatibility(("w",), "waveform", "exact", "native"),
    AliasCompatibility(("rate",), "rating", "token", "native"),
    AliasCompatibility(("chapter", ".chapter", ".chapters"), "chapters", "token", "native"),
    AliasCompatibility(("caption",), "captions", "token", "native"),
    AliasCompatibility((".",), "now", "exact", "compatibility-only"),
    AliasCompatibility((".*",), "now*", "exact", "compatibility-only"),
    AliasCompatibility(("+",), "next", "both", "compatibility-only"),
    AliasCompatibility(("-",), "prev", "both", "compatibility-only"),
    AliasCompatibility((".+",), ".next", "both", "compatibility-only"),
    AliasCompatibility((".-",), ".prev", "both", "compatibility-only"),
    AliasCompatibility((".arand",), ".rand", "exact", "compatibility-only"),
    AliasCompatibility(("=arand",), "=rand", "exact", "compatibility-only"),
    AliasCompatibility(("arand",), "rand", "exact", "compatibility-only"),
    AliasCompatibility(("arand*",), "rand*", "exact", "compatibility-only"),
    AliasCompatibility(("/arand",), "/rand", "exact", "compatibility-only"),
    AliasCompatibility(("mute",), "m", "token", "native"),
    AliasCompatibility(("vh", "volh", "volumeh"), "volume", "token", "compatibility-only"),
    AliasCompatibility(("dl-yv",), "download-yv", "token", "compatibility-only"),
    AliasCompatibility(("dl-ya",), "download-ya", "token", "compatibility-only"),
    AliasCompatibility(("dl-ml",), "download-ml", "token", "compatibility-only"),
    AliasCompatibility(("lv", "libri"), "librivox", "token", "native"),
    AliasCompatibility(("/ysq",), "queue ys", "token", "native"),
    AliasCompatibility(
        ("/reddit-session", "/reddit-sessions", "/rpan"),
        "/rs",
        "token",
        "retired",
    ),
)

EXACT_ALIASES = {
    alias: entry.canonical
    for entry in ALIAS_COMPATIBILITY
    if entry.scope in {"exact", "both"}
    for alias in entry.aliases
}
TOKEN_ALIASES = {
    alias: entry.canonical
    for entry in ALIAS_COMPATIBILITY
    if entry.scope in {"token", "both"}
    for alias in entry.aliases
}

DOWNLOAD_TYPOS = {"donwload", "downlaod", "donwlaod", "donload", "donlaod"}


class SearchMode(StrEnum):
    ALL = "all"
    RAW = "raw"
    LOOSE = "loose"
    REGEX = "regex"
    FUZZY = "fuzzy"
    EXACT = "exact"


class SearchAction(StrEnum):
    LIST = "list"
    FIRST = "first"
    INDEXED = "indexed"
    RANDOM = "random"


class SearchScope(StrEnum):
    CATALOGUE = "catalogue"
    LIBRARY = "library"
    FAVORITES = "favorites"
    BLOCKED = "blocked"
    QUEUE = "queue"
    PLAYLIST = "playlist"


@dataclass(frozen=True, slots=True)
class SearchRequest:
    mode: SearchMode
    action: SearchAction
    query: tuple[str, ...]
    limit: int | None = None
    result_index: int | None = None
    scope: SearchScope = SearchScope.LIBRARY
    scope_name: str | None = None
    sort: str = "index"
    descending: bool = False


SORT_KEYS = ("index", "title", "artist", "album", "plays", "rating", "favorite", "size", "relevance")


def _sort_flags(query, scope, mode):
    key = direction = None
    clean = []
    words = iter(query)
    for token in words:
        flag = token.casefold()
        if flag == "--sort":
            if key is not None:
                raise ValueError("Choose one --sort field")
            key = next(words, "").casefold()
            if key not in SORT_KEYS:
                raise ValueError("Use --sort " + "|".join(SORT_KEYS))
        elif flag in {"--order", "--asc", "--desc"}:
            if direction is not None:
                raise ValueError("Use only one sort direction")
            direction = next(words, "").casefold() if flag == "--order" else flag[2:]
            if direction not in {"asc", "desc"}:
                raise ValueError("Use --order asc or --order desc")
        else:
            clean.append(token)
    if scope == SearchScope.CATALOGUE and (key or direction):
        raise ValueError("Catalogue sources use their provider order")
    if key in {"plays", "size", "rating", "favorite"} and scope != SearchScope.LIBRARY:
        raise ValueError(f"--sort {key} requires the library")
    if key == "relevance" and mode != SearchMode.FUZZY and (
        mode != SearchMode.ALL or scope != SearchScope.LIBRARY
    ):
        raise ValueError("Use --fuzzy for relevance in this search")
    return clean, key or "index", (direction == "desc" if direction else key == "relevance")


SEARCH_NAMES = {"find", "f", "rfind", "rf", "lfind", "lf"}
SEARCH_COMMANDS = SEARCH_NAMES | {f"{prefix}{name}" for prefix in (".", "/") for name in SEARCH_NAMES}
_INDEXED_SEARCH_COMMAND = re.compile(r"\.(find|f|rfind|rf|lfind|lf)([0-9]+)", re.IGNORECASE)


def is_search_command(command: str) -> bool:
    """Return whether a token is a fixed or 1-indexed search command."""
    return command.casefold() in SEARCH_COMMANDS or _INDEXED_SEARCH_COMMAND.fullmatch(command) is not None


def normalize_command(command: str) -> str:
    stripped = command.strip()
    if not stripped:
        return stripped
    exact = EXACT_ALIASES.get(stripped.casefold())
    if exact:
        return exact
    token, separator, remainder = stripped.partition(" ")
    compact_navigation = re.fullmatch(r"(\.?)([+-])(\d+)", token)
    if compact_navigation:
        dotted, direction, count = compact_navigation.groups()
        canonical = f"{dotted}{'next' if direction == '+' else 'prev'}"
        suffix = f" {remainder}" if separator else ""
        return f"{canonical} {count}{suffix}"
    canonical = TOKEN_ALIASES.get(token.casefold())
    return f"{canonical}{separator}{remainder}" if canonical else stripped


def parse_search(tokens: list[str]) -> SearchRequest:
    if not tokens or not is_search_command(tokens[0]):
        raise ValueError("Unknown search command")
    command = tokens[0].casefold()
    indexed = _INDEXED_SEARCH_COMMAND.fullmatch(command)
    result_index = None
    if indexed:
        result_index = int(indexed.group(2))
        if result_index < 1:
            raise ValueError("Search result index must be 1 or greater")
        command = f".{indexed.group(1).casefold()}"
    prefix = command[0] if command[0] in {".", "/"} else ""
    name = command[1:] if prefix else command
    mode = SearchMode.RAW if name.startswith("r") else SearchMode.LOOSE if name.startswith("l") else SearchMode.ALL
    action = (
        SearchAction.INDEXED if result_index is not None
        else SearchAction.FIRST if prefix == "."
        else SearchAction.RANDOM if prefix == "/"
        else SearchAction.LIST
    )
    query = list(tokens[1:])
    match_flags = {"--regex": SearchMode.REGEX, "--re": SearchMode.REGEX,
                   "--fuzzy": SearchMode.FUZZY, "--exact": SearchMode.EXACT}
    overrides = [index for index, value in enumerate(query) if value.casefold() in match_flags]
    if len(overrides) > 1:
        if all(match_flags[query[index].casefold()] == SearchMode.REGEX for index in overrides):
            raise ValueError("Search accepts only one --regex flag")
        raise ValueError("Choose one of --regex, --fuzzy or --exact")
    if overrides:
        mode = match_flags[query.pop(overrides[0]).casefold()]
    scope = SearchScope.LIBRARY
    scope_name = None
    scope_flags = [index for index, value in enumerate(query) if value.casefold() == "--in"]
    if len(scope_flags) > 1:
        raise ValueError("Search accepts only one --in scope")
    if scope_flags:
        scope_index = scope_flags[0]
        if scope_index + 1 >= len(query):
            raise ValueError("Search --in requires library, catalogue, favs, blocked, queue, or playlist <name>")
        raw_scope = query[scope_index + 1].casefold()
        aliases = {
            "catalogue": SearchScope.CATALOGUE,
            "catalog": SearchScope.CATALOGUE,
            "library": SearchScope.LIBRARY,
            "lib": SearchScope.LIBRARY,
            "favorites": SearchScope.FAVORITES,
            "favourites": SearchScope.FAVORITES,
            "favs": SearchScope.FAVORITES,
            "blocked": SearchScope.BLOCKED,
            "blacklist": SearchScope.BLOCKED,
            "queue": SearchScope.QUEUE,
            "playlist": SearchScope.PLAYLIST,
        }
        if raw_scope not in aliases:
            raise ValueError(f"Unknown search scope: {query[scope_index + 1]}")
        scope = aliases[raw_scope]
        consumed = 2
        if scope == SearchScope.PLAYLIST:
            if scope_index + 2 >= len(query):
                raise ValueError("Playlist search requires a playlist name after --in playlist")
            scope_name = query[scope_index + 2].strip()
            if not scope_name:
                raise ValueError("Playlist search requires a non-empty playlist name")
            consumed += 1
        del query[scope_index : scope_index + consumed]
    query, sort, descending = _sort_flags(query, scope, mode)
    limit = result_index
    if action == SearchAction.LIST and mode != SearchMode.RAW and len(query) > 1 and query[-1].isdecimal():
        limit = int(query[-1])
        query = query[:-1]
    if not query:
        raise ValueError("Search requires one or more query terms")
    if mode == SearchMode.REGEX:
        pattern = " ".join(query)
        _compile_search_regex(pattern)
        query = [pattern]
    return SearchRequest(mode, action, tuple(query), limit, result_index, scope, scope_name, sort, descending)


@lru_cache(maxsize=16384)
def _normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    return "".join(character for character in decomposed if character.isalnum() or character.isspace())


def _compile_search_regex(pattern: str) -> re.Pattern[str]:
    if not pattern.strip():
        raise ValueError("Search regular expression must not be empty")
    if len(pattern) > 512:
        raise ValueError("Search regular expression must be 512 characters or fewer")
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as error:
        raise ValueError(f"Invalid find regular expression: {error.msg}") from error


def search_rows(rows: Iterable[tuple[int, str]], request: SearchRequest, *, documents=None, ranked=False):
    """Filter the full candidate set before sorting or taking a result number."""
    from .search_rank import SearchDocument, rank_documents

    if request.limit == 0:
        return []
    if ranked or request.mode == SearchMode.FUZZY:
        if documents is None:
            documents = {i: SearchDocument(i, name) for i, name in rows}
        matches = rank_documents(documents.values(), request.query)
    else:
        matches = filter_rows(rows, request)
    return order_matches(matches, request, documents)


def filter_rows(rows, request):
    from .search_rank import regex_rows

    if request.mode == SearchMode.REGEX:
        return regex_rows(rows, request.query[0], None)
    terms = [_normalized(term) for term in request.query]
    matches = []
    combine = any if request.mode == SearchMode.LOOSE else all
    for index, label in rows:
        candidate = _normalized(label)
        if combine(term in candidate for term in terms):
            matches.append((index, label))
    return matches


def order_matches(matches, request, documents):
    if request.sort == "relevance":
        if not request.descending:
            matches.reverse()
    else:
        matches.sort(key=lambda row: row[0], reverse=request.sort == "index" and request.descending)
        if request.sort != "index":
            def field(row) -> str | int | None:
                index, label = row
                doc = documents.get(index) if documents is not None else None
                value = getattr(doc, request.sort, None)
                if request.sort == "title":
                    value = value or label
                return value.casefold().strip() if isinstance(value, str) else value

            # Compute each key once. Missing metadata stays last in either direction.
            present: list[tuple[str | int, tuple[int, str]]] = []
            missing = []
            for row in matches:
                value = field(row)
                if value is None or value == "":
                    missing.append(row)
                else:
                    present.append((value, row))
            present.sort(key=lambda item: item[0], reverse=request.descending)
            matches = [row for _, row in present]
            matches.extend(missing)
    return matches[:request.limit]
