"""Presentation helpers for explicit lyrics requests."""
from __future__ import annotations

import re
from typing import Any
from unicodedata import normalize

_SUFFIX = re.compile(
    r"\s*[(\[]\s*(?:official\s+)?(?:(?:music|lyric|lyrics)\s+video|audio|video|visuali[sz]er|lyrics?)"
    r"(?:\s+(?:hd|4k))?\s*[)\]]\s*$", re.I,
)


def lookup_title(title: str | None, artist: str | None) -> str | None:
    """Clean declared metadata for lookup only, retaining actual mix/version names."""
    if not title or not artist:
        return title
    name = normalize("NFC", title).strip()
    prefix = re.split(r"\s+[-–—]\s+", name, maxsplit=1)
    head = re.split(r"\s+(?:with|feat\.?|ft\.?|featuring)\s+", prefix[0], maxsplit=1, flags=re.I)[0]
    if len(prefix) == 2 and normalize("NFC", artist).strip().casefold() in (prefix[0].strip().casefold(), head.strip().casefold()):
        name = prefix[1].strip()
    return _SUFFIX.sub("", name).strip() or title


def show_terminal_lyrics(service, host, initial, write):
    """Show current and adjacent cues inside the existing terminal, or print to a CLI."""
    ticket = initial.get("ticket")
    start = 0

    def read() -> dict[str, Any]:
        nonlocal ticket, start
        state = service.projection()
        if not state.get("visible"):
            return {"state": "idle", "unavailable_reason": "Lyrics closed."}
        if state.get("ticket") != ticket:
            ticket, start = state.get("ticket"), 0
        return state

    def content(state):
        if state.get("plain"):
            return state["plain"]
        if state.get("state") == "timed":
            return "\n".join(("› " if name == "active" else "  ") + cue["text"]
                             for name in ("previous", "active", "following")
                             if (cue := state.get(name)) and cue.get("text")) or "Instrumental"
        return state.get("unavailable_reason") or "Waiting for lyrics…"

    if host is None:
        if initial["state"] == "loading":
            service.wait_for_idle(timeout=4)
        state = read()
        if state["state"] == "loading":
            write("Still loading. Use lyrics status in a moment.")
        elif initial["state"] == "loading" or state.get("plain") or (state["state"] == "timed" and not state.get("active")):
            write(content(state))
            if initial["state"] == "loading" and state.get("attribution"):
                write(state["attribution"])
        if state["state"] in {"unavailable", "error"}:
            write("Try lyrics current --refresh or add a matching .lrc file beside the track.")
        return

    from prompt_toolkit.formatted_text.base import OneStyleAndTextTuple
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import FormattedTextControl, HSplit, Window

    keys = KeyBindings()
    start = 0

    @keys.add("escape", eager=True)
    @keys.add("q")
    @keys.add("c-c", eager=True)
    def close(_event):
        host.close_view()

    @keys.add("up")
    @keys.add("down")
    @keys.add("pageup")
    @keys.add("pagedown")
    def scroll(event):
        nonlocal start
        lines = (read().get("plain") or "").splitlines()
        name = event.key_sequence[-1].key
        step = {"up": -1, "down": 1, "pageup": -6, "pagedown": 6}.get(name, 0)
        start = max(0, min(max(0, len(lines) - 1), start + step))

    def render() -> list[OneStyleAndTextTuple]:
        s = read()
        if s["state"] == "timed":
            return [(style, "\n  " + ((s.get(name) or {}).get("text") or ("♪" if name == "active" else "")) + "\n")
                    for name, style in (("previous", "italic"), ("active", "bold fg:ansicyan"), ("following", ""))]
        if s.get("plain"):
            return [("", "\n".join(s["plain"].splitlines()[start:start + 60]))]
        hint = "\nTry lyrics current --refresh or a matching .lrc file." if s["state"] in {"unavailable", "error"} else ""
        return [("", content(s) + hint)]

    body = FormattedTextControl(render, focusable=True)
    view = HSplit([
        Window(FormattedTextControl(lambda: [("bold", "  Lyrics  ·  " + read()["state"])]), height=1),
        Window(body, wrap_lines=True),
        Window(FormattedTextControl(lambda: [("", "  " + (read().get("attribution") or ""))]), height=1),
        Window(FormattedTextControl("  ↑ ↓  Scroll text     Q / Esc  Close"), height=1),
    ])
    try:
        host.run_view(view, focus=body, bindings=keys, refresh_interval=.15)
    finally:
        if service.projection().get("visible"):
            service.hide()
