"""Route a browser-initiated application setup through the owning terminal."""

from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass
class InstallPrompt:
    read: Callable[[str], str | None]
    progress: Callable[[str], None]
    result: tuple[str, bool] | None = None

    def confirm(self, message: str) -> bool:
        answer = self.read(message)
        return answer is not None and answer.strip().casefold() in {"yes", "y"}

    def finish(self, message: str, *, ok: bool) -> None:
        """Store a public-safe receipt for the originating browser command."""
        self.result = (message, ok)


_current: ContextVar[InstallPrompt | None] = ContextVar("mariana_install_prompt", default=None)


def current_install_prompt() -> InstallPrompt | None:
    return _current.get()


@contextmanager
def bind_install_prompt(prompt: InstallPrompt) -> Iterator[None]:
    token = _current.set(prompt)
    try:
        yield
    finally:
        _current.reset(token)


def _browse_folder(title: str) -> str:
    """Open the chooser on the host. A terminal without a display can still accept paths."""
    mac_worker = sys.platform == "darwin" and threading.current_thread() is not threading.main_thread()
    headless_linux = sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    if mac_worker or headless_linux:
        raise ValueError("A graphical folder picker is unavailable here. Type the full path.")
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        raise ValueError("A graphical folder picker is unavailable here. Type the full path.") from None
    try:
        window = tk.Tk()
        try:
            window.withdraw()
            return filedialog.askdirectory(parent=window, title=title, mustexist=True)
        finally:
            window.destroy()
    except (tk.TclError, RuntimeError):
        raise ValueError("The folder picker could not open. Type the full path.") from None


def _folder_path(value: str) -> Path:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    if not value.isprintable():
        raise ValueError("Enter a single path without control characters.")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Enter the full path, including the drive on Windows.")
    if path.drive.startswith("\\\\"):
        raise ValueError("Choose a folder on a local drive.")
    if path.exists() and not path.is_dir():
        raise ValueError("That path points to a file. Choose a directory.")
    return path


def _folder_choice(label: str, read: Callable[[str], str | None]) -> Path | str | None:
    notice = ""
    while True:
        value = read(f"{notice}{label}: type an absolute path, browse, back, cancel, or Enter for default > ")
        if value is None:
            return "cancel"
        value = value.strip()
        if not value:
            return None
        action = value.casefold()
        if action in {"back", "cancel"}:
            return action
        try:
            if action == "browse":
                value = _browse_folder(label)
                if not value:
                    notice = ""
                    continue
            return _folder_path(value)
        except (OSError, ValueError) as error:
            notice = f"{error}\n"


def _pasted_roles(path: Path, fields: list[tuple[str, str]], read: Callable[[str], str | None]) -> list[str] | None:
    if len(fields) == 1:
        return [fields[0][0]]
    options = {"download": ["download_dir"], "install": ["install_dir"],
               "both": ["download_dir", "install_dir"]}
    notice = ""
    while True:
        answer = read(f"{notice}Use {path} for the package download, application install, or both? "
                      "[download/install/both/back/cancel] ")
        choice = answer.strip().casefold() if answer is not None else ""
        if choice in options:
            return options[choice]
        if choice == "back":
            return []
        if choice in {"", "n", "no", "cancel"}:
            return None
        notice = "Type download, install, or both to choose what goes in this folder.\n"


def _review_folders(
    plan, label: str, fields: list[tuple[str, str]], initial: dict[str, Path], read: Callable[[str], str | None],
) -> dict[str, Path] | Literal["back"] | None:
    from .external_app_setup import folder_install_description

    locations = initial.copy()
    remaining = [(key, title) for key, title in fields if key not in initial]
    index = 0
    notice = ""
    while index >= 0:
        if index < len(remaining):
            key, title = remaining[index]
            folder = _folder_choice(title, read)
            if folder == "cancel":
                return None
            if folder == "back":
                index -= 1
                continue
            if isinstance(folder, Path):
                locations[key] = folder
            else:
                locations.pop(key, None)
            index += 1
            continue

        method = folder_install_description(plan, **locations)
        review = [method, f"Package download folder: {locations.get('download_dir', 'Default')}",
                  f"Application install folder: {locations.get('install_dir', 'Default')}"]
        answer = read(notice + "\n".join(review) + f"\nInstall {label} with these folders and continue? [y/N/back] ")
        choice = answer.strip().casefold() if answer is not None else ""
        if choice in {"y", "yes"}:
            return locations
        if choice in {"", "n", "no", "cancel"}:
            return None
        if choice == "back":
            notice = ""
            index -= 1
        else:
            notice = "Type y to install, n to cancel, or back to change the folders.\n"
    return "back"


def review_install(plan, label: str, read: Callable[[str], str | None]) -> dict[str, Path] | None:
    """Return approved overrides, an empty dict for defaults, or None on cancellation."""
    from .external_app_setup import folder_options

    download, install = folder_options(plan)
    fields = []
    if download:
        fields.append(("download_dir", "Package download folder"))
    if install:
        fields.append(("install_dir", "Application install folder"))
    hint = ("Type folders to choose destinations, or paste a full folder path. " if fields else
            f"{plan.manager} uses its configured folders on this computer. ")
    options = "[y/N/folders]" if fields else "[y/N]"
    notice = ""
    while True:
        answer = read(f"{notice}Set up {label}\n{plan.description}\n{hint}"
                      f"Install using the defaults and continue? {options} ")
        value = answer.strip() if answer is not None else ""
        choice = value.casefold()
        if choice in {"yes", "y"}:
            return {}
        if choice in {"", "n", "no", "cancel"}:
            return None
        notice = ""
        if not fields:
            notice = f"{plan.manager} manages its folders. Enter y to accept the defaults, or n to cancel.\n"
            continue
        if choice in {"folders", "custom"}:
            result = _review_folders(plan, label, fields, {}, read)
            if result == "back":
                continue
            return result
        try:
            path = _folder_path(value)
        except (OSError, ValueError) as error:
            notice = f"{error} You can also type folders, y, or n.\n"
            continue
        while True:
            roles = _pasted_roles(path, fields, read)
            if roles is None:
                return None
            if not roles:
                break
            result = _review_folders(plan, label, fields, dict.fromkeys(roles, path), read)
            if result != "back":
                return result
            if len(fields) == 1:
                break
