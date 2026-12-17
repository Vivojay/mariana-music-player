"""Assets shared by the static player, packaged companion, and source session."""

from pathlib import Path

_STYLE = "text/css"
_JAVASCRIPT = "text/javascript"

DESKTOP_LAYOUT_ASSETS = {
    "editorial-home.css": ("editorialHome.css", _STYLE),
    "home-cover.webp": ("home-cover.webp", "image/webp"),
    "fonts/instrument-serif.woff2": ("fonts/instrument-serif.woff2", "font/woff2"),
    "fonts/newsreader.woff2": ("fonts/newsreader.woff2", "font/woff2"),
    "fonts/Instrument-Serif-OFL.txt": ("fonts/Instrument-Serif-OFL.txt", "text/plain"),
    "fonts/Newsreader-OFL.txt": ("fonts/Newsreader-OFL.txt", "text/plain"),
}

BROWSER_SURFACE_ASSETS = {
    "editorial-flow.js": _JAVASCRIPT,
    "art-stage.js": _JAVASCRIPT,
    "listening-lyrics.js": _JAVASCRIPT,
    "listening-lyrics.css": _STYLE,
    "voice-colors.css": _STYLE,
    "library-view.js": _JAVASCRIPT,
    "library-view.css": _STYLE,
    "publisher-viewer.js": _JAVASCRIPT,
    "publisher-viewer.css": _STYLE,
    "terminal-transcript.js": _JAVASCRIPT,
    "terminal-chrome.css": _STYLE,
}

XTERM_ASSETS = {
    "terminal-xterm.js": ("lib/xterm.js", _JAVASCRIPT),
    "terminal-xterm.css": ("css/xterm.css", _STYLE),
    "terminal-xterm-LICENSE.txt": ("LICENSE", "text/plain"),
}


def xterm_resources(root: Path):
    return root / "node_modules" / "@xterm" / "xterm"


def desktop_layout_resources(root: Path):
    for name, (relative, mime) in DESKTOP_LAYOUT_ASSETS.items():
        path = root / "desktop" / relative
        if name.startswith("fonts/") and not path.is_file():
            continue
        yield name, path, mime


def browser_surface_assets(root: Path):
    """Expose only named assets. Hosts without Node retain the text console."""
    source = root / "web" / "player"
    payloads = {name: ((source / name).read_bytes(), mime)
                for name, mime in BROWSER_SURFACE_ASSETS.items()}
    payloads.update({
        name: (path.read_bytes(), mime)
        for name, path, mime in desktop_layout_resources(root)
    })
    payloads["mariana-brand.png"] = ((root / "res" / "mariana-wave.png").read_bytes(), "image/png")
    bundled = source / "terminal-xterm"
    package = xterm_resources(root)
    for name, (relative, mime) in XTERM_ASSETS.items():
        path = bundled / name if (bundled / name).is_file() else package / relative
        if path.is_file():
            payloads[name] = (path.read_bytes(), mime)
        else:
            payloads[name] = (b"", mime)
    return payloads
