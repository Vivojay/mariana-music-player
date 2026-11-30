"""Retain a verified installer archive in a directory selected by the host."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path, PureWindowsPath


def _verify(path: Path, expected: str) -> None:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Choose a download folder where {path.name} is an ordinary file or does not yet exist.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(before, opened):
            raise ValueError(f"{path.name} changed during verification. Retry the command.")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        after = path.lstat()
        if (not os.path.samestat(opened, after) or opened.st_size != after.st_size
                or opened.st_mtime_ns != after.st_mtime_ns):
            raise ValueError(f"{path.name} changed during verification. Retry the command.")
    if digest != expected:
        raise ValueError(f"{path.name} failed SHA-256 verification. Check the download or choose a different folder.")


def retain_package(directory: Path, filename: str, expected_sha256: str, download: Callable[[Path], None]) -> Path:
    """Return a verified cached package or publish its verified download without overwriting another file."""
    name = PureWindowsPath(filename)
    if (not filename or name.name != filename or name.is_reserved() or filename.endswith((" ", "."))
            or re.search(r'[<>:"|?*\x00-\x1f]', filename)):
        raise ValueError("The package name must be a plain filename.")
    if re.fullmatch("[a-fA-F0-9]{64}", expected_sha256) is None:
        raise ValueError("The package needs a valid SHA-256 checksum.")
    if not directory.is_absolute():
        raise ValueError("Choose an absolute download folder.")
    expected = expected_sha256.lower()
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / filename
    try:
        _verify(destination, expected)
    except FileNotFoundError:
        pass
    else:
        return destination

    with tempfile.TemporaryDirectory(prefix=".mariana-download-", dir=directory) as staging:
        pending = Path(staging) / filename
        download(pending)
        _verify(pending, expected)
        try:
            if os.name == "nt":
                # Windows rename refuses existing destinations and works on drives without hard links.
                os.rename(pending, destination)
            else:
                os.link(pending, destination)
        except FileExistsError:
            _verify(destination, expected)
    return destination
