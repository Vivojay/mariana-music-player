"""One-shot and JSON lines command adapters for a local Mariana process."""
from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import re
import sys

from .api import commands, complete, search
from .command_diagnostics import capture_command_failure
from .command_parser import split_command
from .commands import SearchAction, SearchScope, is_search_command, normalize_command, parse_search

# Operands still go through the native dispatcher. Only meaningful finite operations
# should run in a worker that exits as soon as it has written a single result.
_FINITE = {
    "album": "list show search tracks versions",
    "artist": "help list search emerging discover news releases tracks inbox",
    "blocked": "",
    "catalog": "list status search",
    "chapters": "list",
    "count": "",
    "recent": "",
    "duck": "help",
    "clip": "help",
    "explore": "*",
    "favorites": "",
    "fav": "list",
    "fx": "presets controls help racks inspect",
    "help": "*",
    "hist": "",
    "history": "list",
    "home": "full status search details sources",
    "library": "status list info roots",
    "live": "help",
    "ls": "*",
    "all": "",
    "media": "info",
    "playlist": "list show",
    "playlists": "",
    "profile": "list status",
    "queue": "list tree status",
    "radio": "list",
    "ratings": "",
    "recommend": "daily weekly trending list show",
    "recommendations": "daily weekly trending list show",
    "schedule": "help status on off run",
    "similar": "*",
    "soundbank": "list",
    "tag": "list find search",
    "theme": "list",
}
_ACTIVE = {
    "play": "*", "pause": "", "resume": "", "p": "", "stop": "", "now": "", "progress": "",
    "next": "*", "prev": "*", ".next": "*", ".prev": "*", "..": "", "restart": "",
    "seek": "*", "volume": "*", "m": "", "m?": "", "mute": "", "unmute": "",
    "speed": "*", "crossfade": "*", "eq": "status preset band preamp deesser reset on off",
    "queue": "add insert move remove jump next previous order repeat",
    "playlist": "play queue create rename add history", "album": "play queue", "rating": "*",
    "artist": "follow unfollow read refresh", "fav": "!",
    "captions": "tracks auto on off select offset shift clear",
    "avsync": "reset shift status", "video": "status filter",
    "soundbank": "play",
    "lyrics": "current status hide search pick offset", "clip": "status last start end save snap clear range link",
    "fx": ("status preset add bypass move remove set tune meters off save load pulse "
           "duplicate replace label undo create update copy rename delete restore"),
    "duck": "status on off", "live": "status local stop info fx",
    "recommend": "related autofill", "recommendations": "related autofill",
    "home": "refresh pick picks choices versions play queue cancel", "sleep": "*",
}
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _check(words, persistent):
    if not words:
        raise ValueError("Enter a Mariana command.")
    head = words[0].casefold()
    if is_search_command(head):
        request = parse_search(words)
        if persistent or request.action == SearchAction.LIST:
            return
    elif persistent and re.fullmatch(r"\.[1-9][0-9]*", head) and len(words) == 1:
        return
    else:
        for group in ([_FINITE, _ACTIVE] if persistent else [_FINITE]):
            if head in group and (len(words) == 1 or group[head] == "*" or words[1].casefold() in group[head].split()):
                return
    raise ValueError("Use --batch or --stdio for session commands or the interactive host for other operations. See --help.")


def _result(output="", data=None, error=""):
    return {"ok": not error, "output": _ANSI.sub("", output).strip(), "data": data, "error": error}


def argv_line(words):
    def quote(word):
        if not word or re.search(r"""[\s'"]""", word):
            return '"' + word.replace('"', '""') + '"'
        return word
    line = " ".join(map(quote, words))
    if split_command(line) != words:
        raise ValueError("Use --line with one complete Mariana command.")
    return line


class Worker:
    def __init__(self, persistent=False):
        self.persistent = persistent
        self.host = None
        self.audio = False

    def execute(self, line):
        if not isinstance(line, str) or not 0 < len(line) <= 4096 or not line.isprintable():
            raise ValueError("Expected one plain command line.")
        if line == "commands" or line.startswith("commands "):
            rows = commands(line[8:].strip())
            for item in rows:
                head = item["canonical"].split()[0]
                item["standalone"] = _FINITE.get(head)
                item["session_extra"] = _ACTIVE.get(head)
            return _result("\n".join(f"{r['canonical']}  {r['summary']}" for r in rows), rows)
        if line.startswith("complete "):
            query = line[9:]
            matches = complete(query.removeprefix("--history "), history=query.startswith("--history "))
            return _result("\n".join(r["line"] for r in matches), matches)
        words = split_command(normalize_command(line))
        _check(words, self.persistent)
        if not self.persistent and is_search_command(words[0]) and parse_search(words).scope == SearchScope.LIBRARY:
            rows = search(line)
            return _result("\n".join(f"{item['index']:>5}  {item['title']}" for item in rows) or "No matches.", rows)
        if not self.persistent and [word.casefold() for word in words[:2]] in (
            ["schedule", "on"], ["schedule", "off"], ["schedule", "run"],
        ):
            if len(words) < 3 and words[1].casefold() == "run":
                raise ValueError("Choose daily, weekly or trending for a one-shot run. Use the player for Home.")
            if len(words) >= 3 and words[2].casefold() == "home":
                raise ValueError("Refresh Home in the running player.")
        if words[0].casefold() == "live" and len(words) == 2 and words[1].casefold() == "help":
            from .live_rooms import HELP
            return _result(HELP)
        if self.host is None:
            self.host = importlib.import_module("main")
        host = self.host
        if not host.FOCUS_MODE.allows_command(words):
            raise ValueError("Focus mode is active.")
        head = words[0].casefold()
        if head == "lyrics" and len(words) == 1:
            line = "lyrics current"
        if head == "schedule":
            if not self.persistent and len(words) == 2 and words[1].casefold() in ("on", "off"):
                return _result(host.SCHEDULE.command(words[1:], start_worker=False))
            return _result(host.SCHEDULE.command(words[1:]))
        if head == "live":
            return _result(host.LIVE_ROOMS.command(words[1:]))
        if head in {"recommend", "recommendations"} and len(words) == 2 and words[1].casefold() in {
            "daily", "weekly", "trending",
        }:
            rows = host.SCHEDULE.picks(words[1].casefold(), host._sound_files)
            return _result("\n".join(f"{i:>5}  {title}" for i, title in rows) or "No saved picks.",
                           [{"index": i, "title": title} for i, title in rows])
        if head == "fx":
            return _result(host.FX.command(words[1:]))
        if head == "explore":
            return _result(host.EXPLORER.command(words[1:]))
        if self.persistent and not self.audio and (head in {"play", "p", "resume", "next", "prev"}
                                                   or head.startswith((".", "/")) or "play" in words[1:2]):
            host.initialize_audio_output()
            self.audio = True
        from .install_prompt_context import InstallPrompt, bind_install_prompt

        output = io.StringIO()
        data = None
        with (contextlib.redirect_stdout(output), bind_install_prompt(InstallPrompt(lambda _: None, lambda _: None)),
              capture_command_failure() as failure):
            if is_search_command(head) and parse_search(words).action == SearchAction.LIST:
                matches = host.advanced_search_command(words)
                if parse_search(words).scope != SearchScope.CATALOGUE:
                    data = [{"index": index, "title": title} for index, title in matches]
            else:
                host.process(line, native_terminal=False, offer_youtube_signin=False)
        return _result(output.getvalue(), data, failure.summary)

    def close(self):
        if self.host is None:
            return
        host = self.host
        for component in (host.SCHEDULE, host.LIVE_ROOMS, host.HOMEPAGE, host.vas.supervisor):
            with contextlib.suppress(Exception):
                component.close()


def _respond(worker, line):
    try:
        return worker.execute(line)
    except (EOFError, KeyboardInterrupt):
        return _result(error="Cancelled. This operation needs an interactive terminal.")
    except ValueError as exc:
        return _result(error=str(exc) or "Invalid command.")
    except (Exception, SystemExit) as exc:
        return _result(error=f"Mariana could not run this command ({type(exc).__name__}). Check the active profile and environment.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Mariana commands for scripts. Global options go before the command.",
        epilog="Try f simar --sort title, commands, complete, complete --history 'f ima', schedule status or fx presets. "
               "Use --stdio for playback and dependent commands in a private worker. "
               "Pairing, setup and public streaming stay in the host terminal.")
    parser.add_argument("--profile")
    parser.add_argument("--workspace")
    parser.add_argument("--json", action="store_true", help="print a single JSON response")
    parser.add_argument("--stdio", action="store_true", help='one {"command":"now"} request per line until EOF')
    parser.add_argument("--batch", action="store_true", help="run plain command lines from stdin in order, stopping on error")
    parser.add_argument("--line", help="one complete REPL command, including its quoting")
    parser.add_argument("words", nargs=argparse.REMAINDER)
    options = parser.parse_args(argv)
    if sum((options.stdio, options.batch, options.line is not None, bool(options.words))) != 1:
        parser.error("Choose a command, --line, --batch or --stdio")
    for name in ("profile", "workspace"):
        if value := getattr(options, name):
            os.environ["MARIANA_" + name.upper()] = value
    source, sink = sys.stdin, sys.stdout
    worker = Worker(options.stdio or options.batch)
    # Keep command prompts and background messages out of the wire protocol.
    with (open(os.devnull, "w", encoding="utf-8") as quiet, contextlib.redirect_stdout(quiet),
          contextlib.ExitStack() as stack):
        sys.stdin = io.StringIO("")
        stack.callback(setattr, sys, "stdin", source)
        stack.callback(worker.close)
        if options.batch:
            for number, raw in enumerate(source, 1):
                command = raw.strip()
                if not command:
                    continue
                result = _respond(worker, command)
                if options.json:
                    print(json.dumps({"line": number, **result}), file=sink, flush=True)
                else:
                    if result["output"]:
                        print(result["output"], file=sink, flush=True)
                    if result["error"]:
                        print(f"Line {number} failed. {result['error']}", file=sys.stderr)
                if not result["ok"]:
                    return 2
            return 0
        if options.stdio:
            for request in source:
                try:
                    payload = json.loads(request)
                    line = payload["command"] if isinstance(payload, dict) and set(payload) == {"command"} else None
                except ValueError:
                    line = None
                print(json.dumps(_respond(worker, line)), file=sink, flush=True)
            return 0
        if options.line is not None:
            line = options.line
        elif options.words[0] == "complete":
            line = "complete " + " ".join(options.words[1:])
        else:
            try:
                line = argv_line(options.words)
            except ValueError as exc:
                parser.error(str(exc))
        result = _respond(worker, line)
        if options.json:
            print(json.dumps(result), file=sink)
        else:
            if result["output"]:
                print(result["output"], file=sink)
            if result["error"]:
                print(result["error"], file=sys.stderr)
        return 0 if result["ok"] else 2
