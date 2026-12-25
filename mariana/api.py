"""Public local API. Clients use the same non-interactive worker as python -m mariana."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path


def commands(prefix=""):
    from .command_catalog import serialize_command_catalog

    prefix = prefix.casefold()
    return [row for row in serialize_command_catalog()
            if any(name.casefold().startswith(prefix) for name in (row["canonical"], *row["aliases"]))]


def complete(line, cursor=None, *, history=False):
    """Offer syntax edits. Only explicit local callers request saved music suggestions."""
    from .command_assist import command_suggestions

    if cursor is not None and (not isinstance(cursor, int) or not 0 <= cursor <= len(line)):
        return []
    if history:
        from prompt_toolkit.document import Document

        from .focus_mode import FocusStateStore
        from .paths import runtime_paths
        from .terminal_history import SessionHistory
        from .terminal_prompt import CommandCompleter

        if FocusStateStore(runtime_paths().state("focus-state.json")).load().active:
            raise ValueError("Focus mode is active.")
        choices = CommandCompleter(history=SessionHistory()).choices(Document(line, cursor))
    else:
        choices = command_suggestions(line, len(line) if cursor is None else cursor)
    return [{"line": item.apply(line)[0], "cursor": item.apply(line)[1],
             "label": item.label, "description": item.summary} for item in choices]


def search(line):
    """Query a consistent snapshot of the selected profile without starting playback."""
    from .command_parser import split_command
    from .commands import SearchAction, SearchScope, parse_search
    from .focus_mode import FocusStateStore
    from .paths import runtime_paths
    from .search_rank import LibrarySearch

    request = parse_search(split_command(line))
    if request.scope != SearchScope.LIBRARY or request.action != SearchAction.LIST:
        raise ValueError("Use a library list query such as f simar.")
    paths = runtime_paths()
    if not paths.database.is_file():
        raise ValueError("Open Mariana once to index your library.")
    if FocusStateStore(paths.state("focus-state.json")).load().active:
        raise ValueError("Focus mode is active.")
    with closing(sqlite3.connect(paths.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")

        class Snapshot:
            @staticmethod
            def fetchall(statement, parameters=()):
                return db.execute(statement, parameters).fetchall()

        files = [row[0] for row in db.execute(
            "SELECT canonical_path FROM library_files WHERE state='available' ORDER BY path_key"
        )]
        rows = LibrarySearch(files, Snapshot).find(request)
    return [{"index": index, "title": title} for index, title in rows]


def _start(options, *, profile=None, workspace=None):
    env = dict(os.environ, PYTHONUTF8="1")
    for name, value in (("MARIANA_PROFILE", profile), ("MARIANA_WORKSPACE", workspace)):
        if value is not None:
            env[name] = value
    return subprocess.Popen([sys.executable, "-B", "-u", "-m", "mariana", *options],
                            cwd=Path(__file__).resolve().parents[1], env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, encoding="utf-8")


def execute(command, *, profile=None, workspace=None, timeout=90):
    """Run one command, returning {ok, output, data, error}. Never invoke a shell."""
    with _start(["--json", "--line", command], profile=profile, workspace=workspace) as worker:
        try:
            out, _ = worker.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.communicate()
            raise
        if not out:
            raise RuntimeError("Mariana did not return a result.")
        return json.loads(out)


class Client:
    """A private stateful player. Use as a context manager for dependent commands."""

    def __init__(self, *, profile=None, workspace=None):
        self.worker = _start(["--stdio"], profile=profile, workspace=workspace)

    def execute(self, command):
        pipe, output = self.worker.stdin, self.worker.stdout
        if not pipe or not output or self.worker.poll() is not None:
            raise RuntimeError("Mariana session ended.")
        pipe.write(json.dumps({"command": command}) + "\n")
        pipe.flush()
        result = output.readline()
        if not result:
            raise RuntimeError("Mariana did not return a result.")
        return json.loads(result)

    def execute_many(self, lines, *, stop_on_error=True):
        """Run dependent commands against the same player, preserving individual results."""
        if isinstance(lines, (str, bytes)):
            raise TypeError("Pass a sequence of command lines.")
        results = []
        for line in lines:
            result = self.execute(line)
            results.append(result)
            if stop_on_error and not result["ok"]:
                break
        return results

    def close(self):
        if self.worker.stdin:
            self.worker.stdin.close()
        try:
            self.worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.worker.kill()
            self.worker.wait()
        if self.worker.stdout:
            self.worker.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
