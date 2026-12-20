"""Local interactive command recall for the current Mariana profile."""

from __future__ import annotations

import re
import sqlite3
import threading
import time
import unicodedata
from collections import deque
from contextlib import closing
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


def _search(line):
    if not re.match(r"^(?:f|find|rfind|lfind|/ys|artist search|lyrics search) ", line, re.I | re.ASCII):
        return False
    return len(line) <= 256 and all(c.isalnum() or c in " '’\",-()" or
                                    unicodedata.category(c).startswith("M") for c in line)


def _ordinary(line):
    return len(line) <= 512 and (line.casefold() in _literal_commands() or bool(_SAVEABLE.fullmatch(line)))


def _private(line):
    return bool(re.search(r"(?:^|\s)(?:--?)?(?:password|passphrase|token|secret|api[_-]?key|key|pin|"
                          r"cookie[s]?|authorization|bearer|login|pair|invite|credential[s]?)(?:\s|[=:]|$)"
                          r"|://|[?&]\w+=", line, re.I))


class SessionHistory(History):
    """Per-reader drafts and recall, with a bounded profile/workspace SQLite store."""

    def __init__(self, path=None):
        super().__init__()
        self.path = path if path is not None else runtime_paths().state("terminal", "history.sqlite3")
        self._entries = deque(maxlen=_LIMIT)
        self._entries_lock = threading.Lock()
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
        db.execute("INSERT OR IGNORE INTO preference VALUES (1, 1)")
        db.execute("INSERT OR IGNORE INTO recall_options VALUES (1, 0, 0)")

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
                    while self._entries and self._entries[0][0] <= cleared:
                        self._entries.popleft()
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
        try:
            with _WRITE_LOCK, closing(self._connect(create=True)) as db, db:
                self._prepare(db)
                if enabled is not None:
                    db.execute("UPDATE preference SET enabled=? WHERE id=1", (int(enabled),))
                    db.execute("UPDATE recall_options SET searches=? WHERE id=1", (int(searches),))
                    if enabled and not searches:
                        for (line,) in db.execute("SELECT line FROM recent").fetchall():
                            if not _ordinary(line):
                                db.execute("DELETE FROM recent WHERE line=?", (line,))
                if not enabled:
                    db.execute("DELETE FROM recent")
                    db.execute("UPDATE recall_options SET cleared=? WHERE id=1", (time.time_ns(),))
            if not enabled:
                with self._entries_lock:
                    self._entries.clear()
            return True
        except (sqlite3.Error, OSError):
            self.error = "Could not update saved command history."
            return False

    def set_saving(self, enabled):
        return self._configure(bool(enabled))

    def clear(self):
        with self._entries_lock:
            self._entries.clear()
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

    def append_string(self, string):
        if not string.strip() or len(string) > 4096 or not string.isprintable():
            return
        line = string.strip()
        if line.split(maxsplit=1)[0].casefold() == "recall" or _private(line):
            return
        # Repeating any line should refresh its position without displacing
        # another distinct entry when the session is full.
        with self._entries_lock:
            stamp = time.time_ns()
            previous = next((entry for entry in self._entries if entry[1] == line), None)
            if previous is not None:
                self._entries.remove(previous)
            self._entries.append((stamp, line))
        ordinary = _ordinary(line)
        if not ordinary and not _search(line):
            return
        try:
            with _WRITE_LOCK, closing(self._connect(create=True)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                self._prepare(db)
                db.execute("INSERT OR REPLACE INTO recent (line, entered) SELECT ?, ? "
                           "FROM preference p JOIN recall_options o ON o.id=p.id "
                           "WHERE p.id=1 AND p.enabled=1 AND (o.searches=1 OR ?=1) AND o.cleared < ?",
                           (line, stamp, int(ordinary), stamp))
                db.execute("DELETE FROM recent WHERE line IN "
                           "(SELECT line FROM recent ORDER BY entered DESC, rowid DESC LIMIT -1 OFFSET ?)", (_LIMIT,))
        except (sqlite3.Error, OSError):
            self.error = "Could not save this command."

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
