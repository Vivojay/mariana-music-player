"""Local interactive command recall for the current Mariana profile."""

from __future__ import annotations

import re
import sqlite3
import threading
import time
import unicodedata
from collections import Counter, deque
from contextlib import closing, suppress
from functools import lru_cache

from prompt_toolkit.history import History

from .paths import runtime_paths

_LIMIT = 100
_WRITE_LOCK = threading.Lock()
# Persist only known commands with non-sensitive, closed/numeric operands.
# Saving plain music searches requires a separate opt-in.
_SAVEABLE = re.compile(
    r"(?:help|p|history|hist|recent|open (?:lyr|lyrics|history|hist)|media identify|now\*?|\.next|\.prev|\.\.|lyr(?:ics)?(?: (?:help|status|current|hide|refresh|show))?|"
    r"(?:play|queue (?:add|jump|move|remove)|ls|history|vol(?:ume)?|chapter|rate|sleep|speed|skip)"
    r" [+-]?\d{1,8}(?:\.\d{1,3})?[x%smh]?(?: \d{1,8})?(?: --(?:video|audio|auto))?|"
    r"(?:sleep|tools|media|lyrics|chapter|chapters|hotspots|session|library|cast|stems|home|profile|loop|"
    r"autoplay|crossfade|shuffle|banner|station|radio|replaygain|speed|karaoke|queue|eq) "
    r"(?:help|status|on|off|demo|list|setup|next|prev|current|clear|stop|start)|"
    r"(?:queue|eq|dj|speech|karaoke|tone|theme|accounts|fx|clip|avsync) (?:help|status|list)|"
    r"fx pulse (?:(?:time|volume|beats|bpm|mix (?:time|volume)) \d{1,3}(?:\.\d{1,3})?|sync (?:now|beat|bar)|"
    r"set (?:(?:dc|declick|hq|compensate) (?:on|off)|(?:phase|tension|attack|release) -?\d{1,4}(?:\.\d{1,5})?))|"
    r"tone procedure (?:list|play twinkle(?: --(?:bpm|level|chorus) \d{1,3})*)|"
    r"video (?:open|close|status)|play current(?: --(?:audio|video|auto))?|"
    r"seek [-+]?(?:\d{1,6}(?:\.\d{1,3})?[smh%]?|\d{1,2}:\d{2}(?::\d{2})?)|"
    r"tone (?:sine|square|triangle|sawtooth) \d{1,5}(?:\.\d{1,3})?(?: --seconds \d{1,3}(?:\.\d{1,3})?)?)",
    re.IGNORECASE | re.ASCII,
)


# Only parser-owned literals, numeric operands and optionally plain song searches
# can be written. Never persist arbitrary command lines, terminal output or prompts.
@lru_cache(maxsize=1)
def _literal_commands():
    from .command_assist import declared_commands
    from .command_catalog import COMMAND_CATALOG
    items = set()
    for spec in COMMAND_CATALOG:
        names = (spec.canonical, *(a.spelling for a in spec.aliases))
        for name in names:
            items.add(name.casefold())
            for form in spec.forms:
                if form.tokens:
                    items.add(" ".join((name, *form.tokens)).casefold())
    for row in declared_commands():
        for name in (row["path"], *row.get("aliases", ())):
            if "<" not in name:
                items.add(name.casefold())
    return {name for name in items if name.split()[0] not in {"q", "quit", "exit", "bye", "recall"}}


_QUERY = re.compile(r"^(f|find|rf|rfind|lf|lfind|/ys|artist search|lyrics search) +(.+)$", re.I | re.ASCII)
_FIND_OPTIONS = frozenset(("--sort", "--order", "--asc", "--desc", "--fuzzy", "--exact"))


def _search(line):
    match = _QUERY.fullmatch(line)
    if not match or len(line) > 256:
        return False
    return all(c.isalnum() or c in " '’\",-()" or unicodedata.category(c).startswith("M") for c in match[2])


def _terms(line):
    """Extract only song text. Never learn options, scoped names, patterns or counts."""
    from .command_parser import split_command
    from .commands import SEARCH_NAMES, parse_search

    match = _QUERY.fullmatch(line)
    if not match or not _search(line) or _private(line):
        return []
    head = match[1].casefold()
    try:
        parts = split_command(match[2])
        if any(word.startswith("-") and word.casefold() not in _FIND_OPTIONS for word in parts):
            return []
        if head in SEARCH_NAMES:
            parts = list(parse_search([head, *parts]).query)
        elif head == "/ys" and len(parts) > 1 and parts[-1].isdecimal():
            parts.pop()
    except ValueError:
        return []
    words = " ".join(parts).split()
    if len(words) > 16 or any(word.startswith("-") or '"' in word or "'" in word for word in words):
        return []
    return words


def _ordinary(line):
    return len(line) <= 512 and (line.casefold() in _literal_commands() or bool(_SAVEABLE.fullmatch(line)))


def _private(line):
    return bool(re.search(r"(?:^|\s)(?:--?)?(?:password|passphrase|token|secret|api[_-]?key|key|pin|"
                          r"cookie[s]?|authorization|bearer|login|pair|invite|credential[s]?)(?:\s|[=:]|$)"
                          r"|://|[?&]\w+=", line.replace('"', " ").replace("'", " "), re.I))


class SessionHistory(History):
    """Per-reader drafts and recall, with a bounded profile/workspace SQLite store."""

    def __init__(self, path=None):
        super().__init__()
        self.path = path if path is not None else runtime_paths().state("terminal", "history.sqlite3")
        self._entries = deque(maxlen=_LIMIT)
        self._entries_lock = threading.Lock()
        self._clear_mark = 0
        self._uses: Counter[str] = Counter()
        self._cache_key = None
        self._phrases = []
        self.error = ""

    def _connect(self, *, create=False):
        if create:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.resolve().as_uri() + ("?mode=rwc" if create else "?mode=rw")
        return sqlite3.connect(uri, uri=True, timeout=2.0 if create else .25)

    @staticmethod
    def _prepare(db):
        # Preserve the original preference schema and every explicit opt-out.
        db.execute("CREATE TABLE IF NOT EXISTS preference (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS recent (line TEXT PRIMARY KEY, entered INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS recall_options (id INTEGER PRIMARY KEY, searches INTEGER, cleared INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS query_counts (line TEXT PRIMARY KEY, uses INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO preference VALUES (1, 1)")
        db.execute("INSERT OR IGNORE INTO recall_options VALUES (1, 0, 0)")

    @staticmethod
    def _order(db):
        # A clear and several commands can share a clock tick. Order writes in
        # the SQLite transaction, including after a clock rollback or restart.
        cleared, newest = db.execute(
            "SELECT cleared, (SELECT coalesce(max(entered), 0) FROM recent) FROM recall_options WHERE id=1"
        ).fetchone()
        return cleared, max(time.time_ns(), cleared + 1, newest + 1)

    def _sync_clear_locked(self, cleared):
        # Session-only commands have no row in recent. Retire them by clear
        # generation, independently of their local timestamps.
        if cleared > self._clear_mark:
            self._clear_mark = cleared
            self._entries.clear()
            self._uses.clear()
            self._cache_key = None

    def _saved(self):
        try:
            if not self.path.is_file():
                return True, False, []
            with closing(self._connect()) as db:
                db.execute("BEGIN")
                enabled = db.execute("SELECT enabled FROM preference WHERE id=1").fetchone()
                options = db.execute("SELECT 1 FROM sqlite_master WHERE name='recall_options'").fetchone()
                searches, cleared = (db.execute("SELECT searches, cleared FROM recall_options WHERE id=1").fetchone()
                                     if options else (0, 0))
                with self._entries_lock:
                    self._sync_clear_locked(cleared)
                if not enabled or not enabled[0]:
                    return False, False, []
                rows = db.execute("SELECT entered, line FROM recent ORDER BY entered DESC, rowid DESC LIMIT ?", (_LIMIT,))
                valid = [(stamp, line) for stamp, line in rows if type(stamp) is int and isinstance(line, str)
                         and line.isprintable() and not _private(line) and (_ordinary(line) or (searches and _search(line)))]
                return True, bool(searches), valid[::-1]
        except (sqlite3.Error, OSError, TypeError, ValueError):
            self.error = "Saved history is unavailable. Using session recall."
            return False, False, []

    @property
    def saving(self):
        return self._saved()[0]

    def _configure(self, enabled=None, searches=False):
        self.error = ""
        mark = 0
        try:
            with _WRITE_LOCK, closing(self._connect(create=True)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._prepare(db)
                if enabled is not None:
                    db.execute("UPDATE preference SET enabled=? WHERE id=1", (int(enabled),))
                    db.execute("UPDATE recall_options SET searches=? WHERE id=1", (int(searches),))
                    if enabled and not searches:
                        for (line,) in db.execute("SELECT line FROM recent").fetchall():
                            if not _ordinary(line):
                                db.execute("DELETE FROM recent WHERE line=?", (line,))
                if not enabled:
                    _, mark = self._order(db)
                    db.execute("DELETE FROM recent")
                    db.execute("UPDATE recall_options SET cleared=? WHERE id=1", (mark,))
                if not searches:
                    db.execute("DELETE FROM query_counts")
            self._cache_key = None
            if not enabled:
                with self._entries_lock:
                    self._sync_clear_locked(mark)
            return True
        except (sqlite3.Error, OSError):
            self.error = "Could not update saved command history."
            return False

    def set_saving(self, enabled):
        return self._configure(bool(enabled))

    def clear(self):
        return self._configure()

    def manage(self, action="status", *, paired=False):
        if action == "clear":
            return "Command history cleared." if self.clear() else self.error
        if action in ("on", "off") or (action == "searches" and not paired):
            if not self._configure(action != "off", action == "searches"):
                return self.error
        elif action != "status":
            return "Use recall status, on, off or clear." if paired else "Use recall status, on, searches, off or clear."
        self.error = ""
        enabled, searches, rows = self._saved()
        if self.error:
            return self.error
        if not enabled:
            return "Command history is session only. Use recall on to save commands."
        mode = "commands and music searches" if searches else "commands"
        return f"Remembering {mode} locally ({len(rows)}/{_LIMIT}). Use recall clear or recall off."

    def _remember(self, line, cleared, stamp):
        # Repeating any line should refresh its position without displacing
        # another distinct entry when the session is full.
        with self._entries_lock:
            self._sync_clear_locked(cleared)
            if self._entries:
                stamp = max(stamp, self._entries[-1][0] + 1)
            previous = next((entry for entry in self._entries if entry[1] == line), None)
            if previous is not None:
                self._entries.remove(previous)
            if len(self._entries) == _LIMIT:
                self._uses.pop(self._entries[0][1], None)
            self._entries.append((stamp, line))
            if _search(line):
                self._uses[line] += 1
            self._cache_key = None
            return stamp

    def append_string(self, string):
        if not string.strip() or len(string) > 4096 or not string.isprintable():
            return
        line = string.strip()
        if line.split(maxsplit=1)[0].casefold() == "recall" or _private(line):
            return
        ordinary = _ordinary(line)
        if not ordinary and not _search(line):
            # A session-only line must never create a database or reach SQL.
            cleared, stamp = 0, time.time_ns()
            if self.path.is_file():
                with suppress(sqlite3.Error, OSError, TypeError, ValueError), closing(self._connect()) as db:
                    cleared, stamp = self._order(db)
            self._remember(line, cleared, stamp)
            return
        remembered = False
        try:
            with _WRITE_LOCK, closing(self._connect(create=True)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._prepare(db)
                stamp = self._remember(line, *self._order(db))
                remembered = True
                db.execute("INSERT OR REPLACE INTO recent (line, entered) SELECT ?, ? "
                           "FROM preference p JOIN recall_options o ON o.id=p.id "
                           "WHERE p.id=1 AND p.enabled=1 AND (o.searches=1 OR ?=1) AND o.cleared < ?",
                           (line, stamp, int(ordinary), stamp))
                if _search(line):
                    db.execute("INSERT INTO query_counts SELECT line, 1 FROM recent "
                               "WHERE line=? AND entered=? AND (SELECT searches FROM recall_options WHERE id=1)=1 "
                               "ON CONFLICT(line) DO UPDATE SET uses=min(uses+1, 10000)", (line, stamp))
                db.execute("DELETE FROM recent WHERE line IN "
                           "(SELECT line FROM recent ORDER BY entered DESC, rowid DESC LIMIT -1 OFFSET ?)", (_LIMIT,))
                db.execute("DELETE FROM query_counts WHERE line NOT IN (SELECT line FROM recent)")
        except (sqlite3.Error, OSError, TypeError, ValueError):
            if not remembered:
                self._remember(line, 0, time.time_ns())
            self.error = "Could not save this command."

    def _frequent(self):
        # Rebuild on writes, including recall clear from another reader.
        try:
            info = self.path.stat()
            key = (info.st_mtime_ns, info.st_size)
        except OSError:
            key = ()
        if key == self._cache_key:
            return self._phrases
        _, consent, rows = self._saved()
        with self._entries_lock:
            counts = self._uses.copy()
            recent = {line: stamp for stamp, line in (*rows, *self._entries)}
        if consent:
            try:
                with closing(self._connect()) as db:
                    for line, uses in db.execute("SELECT line, uses FROM query_counts LIMIT ?", (_LIMIT,)):
                        if line in recent and isinstance(uses, int):
                            counts[line] = max(counts[line], uses)
            except (OSError, sqlite3.Error):
                pass
        stats = {}
        for text, entered in sorted(recent.items(), key=lambda item: item[1])[-_LIMIT:]:
            words = _terms(text)
            if not words:
                continue
            phrases = {" ".join(words)}
            for width in (1, 2, 3):
                phrases.update(" ".join(words[i:i + width]) for i in range(len(words) - width + 1))
            for token, phrase in {v.casefold(): v for v in phrases}.items():
                if len(token) >= 3 and not token.isdecimal():
                    uses = stats.get(token, (0,))[0] + max(counts[text], 1)
                    stats[token] = uses, entered, phrase
        self._phrases = [(k, v) for k, v in stats.items() if v[0] >= 2]
        self._cache_key = key
        return self._phrases

    def suggestions(self, line, cursor):
        from .command_assist import Suggestion
        from .search_rank import _one_edit

        match = _QUERY.fullmatch(line)
        if cursor != len(line) or not match or '"' in line or "'" in line or line.endswith(" "):
            return ()
        words = _terms(line)
        if not words or words[-1] != line.rsplit(" ", 1)[-1] or re.search(r"--(?:sort|order) +\S+$", line, re.I):
            return ()
        start_query = line.rfind(" ") + 1 if "--" in line else match.start(2)
        query = line[start_query:].casefold()
        if len(query) < 2 or not query.strip():
            return ()
        candidates = {}
        for text, (count, stamp, phrase) in self._frequent():
            for part in (query, query.split()[-1]):
                if len(part) < 2 or text == part:
                    continue
                if part in text:
                    distance = int(not text.startswith(part))
                elif len(part) >= 4 and any(_one_edit(part, word) for word in text.split()):
                    distance = 2
                else:
                    continue
                start = start_query if part == query else line.rfind(" ") + 1
                if start > match.start(2) and text.startswith(line[:start].split()[-1].casefold() + " "):
                    continue
                completion = line[:start] + phrase
                if completion.casefold() == line.casefold():
                    continue
                rank = (part != query, distance, -count, -stamp, len(text), text)
                item = Suggestion(phrase, start, cursor, phrase, "Repeated search", "history")
                if completion not in candidates or candidates[completion][0] > rank:
                    candidates[completion] = (rank, item)
                break
        return tuple(item for _, item in sorted(candidates.values(), key=lambda pair: pair[0])[:4])

    def get_strings(self):
        _, _, saved = self._saved()
        by_line = {}
        with self._entries_lock:
            entries = (*saved, *self._entries)
        for stamp, text in entries:
            by_line[text] = max(stamp, by_line.get(text, 0))
        return sorted(by_line, key=by_line.__getitem__)[-_LIMIT:]

    async def load(self):
        for entry in reversed(self.get_strings()):
            yield entry

    def load_history_strings(self):
        return reversed(self.get_strings())

    def store_string(self, string):
        self.append_string(string)
