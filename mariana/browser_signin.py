"""Find native Firefox and its profile registry without touching credentials."""

import os
import shutil
from pathlib import Path


def firefox_locations(platform: str) -> tuple[str, Path]:
    home = Path.home()
    if platform == "linux":
        root = home / ".mozilla/firefox"
        binaries = (shutil.which("firefox"), shutil.which("firefox-esr"))
    elif platform == "darwin":
        root = home / "Library/Application Support/Firefox"
        app = "Firefox.app/Contents/MacOS/firefox"
        binaries = (Path("/Applications") / app, home / "Applications" / app, shutil.which("firefox"))
    else:
        raise ValueError("Select your browser using youtube auth set.")
    for executable in binaries:
        if executable and Path(executable).is_absolute() and Path(executable).is_file() and os.access(executable, os.X_OK):
            return str(executable), root
    raise ValueError("Firefox was not found. Open it yourself and use youtube auth set.")
