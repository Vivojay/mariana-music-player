"""Live operations on the Mixxx companion over local IPC."""

from __future__ import annotations

import json
import os
import re
import socket
import stat
import sys
import threading
import time
from contextvars import ContextVar
from pathlib import Path
from time import monotonic

_SEND_BY: ContextVar[float | None] = ContextVar("mixxx_send_by", default=None)


# Reuse proof of a recent state read, never a socket or a deck snapshot.
# Every operation still authenticates to the current private endpoint.
_recent: tuple[int, str, float] | None = None
_recent_lock = threading.Lock()
_EXPECTED: ContextVar[tuple[int, str] | None] = ContextVar("mixxx_expected", default=None)


def _invalidate(address):
    global _recent
    with _recent_lock:
        if _recent and _recent[:2] == (address["port"], address["token"]):
            _recent = None


def recently_connected() -> bool:
    with _recent_lock:
        proof = _recent
    if not proof or not 0 <= time.monotonic() - proof[2] < 30:
        return False
    try:
        address = _address()
    except ValueError:
        return False
    return address.get("controls") == 1 and proof[:2] == (address["port"], address["token"])


def live_control(words: list[str], *, expected=None) -> str:
    """Let the bridge finish its single accepted request without holding the command loop."""
    from . import studio_jobs
    from .mixxx_control import command

    job = studio_jobs.mixxx
    deadline = monotonic() + 0.04

    def exchange():
        job.phase("control")
        token = _SEND_BY.set(deadline)
        endpoint = _EXPECTED.set(expected)
        try:
            return command(words)
        finally:
            _EXPECTED.reset(endpoint)
            _SEND_BY.reset(token)

    # A longer wait for an acknowledgement never extends the 40 ms send deadline.
    words_lower = [word.casefold() for word in words]
    patient = words_lower in (["state"], ["state", "json"], ["status"]) or (
        len(words_lower) == 4 and words_lower[0] == "deck" and words_lower[2] == "pfl"
    )
    return job.start(exchange, grace=0.45 if patient else 0.04)


_MAX_MESSAGE = 65536
_ADDRESS_FILE = "mariana-live-load.json"


def _settings_directory() -> Path:
    if override := os.environ.get("MARIANA_MIXXX_SETTINGS_PATH"):
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        if local := os.environ.get("LOCALAPPDATA"):
            return Path(local) / "Mixxx"
        raise ValueError("Windows did not provide a local application data directory.")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Mariana Decks"
    if sys.platform.startswith("linux"):
        return Path.home() / ".mixxx"
    raise ValueError("The native Mixxx companion targets Windows, macOS and Linux.")


def enable() -> str:
    settings = _settings_directory()
    settings.mkdir(mode=0o700, parents=True, exist_ok=True)
    (settings / "mariana-live-load.enabled").touch(mode=0o600, exist_ok=True)
    return ("Mixxx live loading enabled for the next launch of a compatible Mixxx build. "
            "After that launch, use dj mixxx load A|B|C|D <local track> without restarting Mixxx.")


def deck_number(deck: str) -> int:
    number = {"a": 1, "b": 2, "c": 3, "d": 4}.get(deck.casefold())
    if number is None:
        raise ValueError("Choose Mixxx deck A, B, C, or D.")
    return number


def _address() -> dict:
    address_file = _settings_directory() / _ADDRESS_FILE
    try:
        with address_file.open("r", encoding="utf-8") as stream:
            if os.name == "posix":
                owner = os.fstat(stream.fileno())
                if owner.st_uid != os.getuid() or stat.S_IMODE(owner.st_mode) & 0o077:
                    raise PermissionError("The Mixxx bridge address must be private to your account.")
            address = json.loads(stream.read(_MAX_MESSAGE))
    except PermissionError as error:
        raise ValueError(f"Cannot read a private Mixxx bridge address: {error}") from None
    except (OSError, ValueError):
        raise ValueError("Mixxx's native live loader is unavailable. Open a compatible Mixxx build "
                         "with live loading enabled.") from None
    if not isinstance(address, dict):
        raise ValueError("Mixxx returned an invalid live-loader address.")
    port, token = address.get("port"), address.get("token")
    if (address.get("version") != 1 or type(port) is not int or not 1 <= port <= 65535
            or not isinstance(token, str) or not re.fullmatch(r"[a-f0-9-]{36}", token)):
        raise ValueError("Mixxx returned an invalid live-loader address.")
    return address


def supports_controls() -> bool:
    try:
        return _address().get("controls") == 1
    except ValueError:
        return False


def request(values: dict, *, controls: bool = True) -> dict:
    """Exchange one authenticated request with the running native bridge."""
    global _recent
    address = _address()
    expected = _EXPECTED.get()
    if expected is not None and (address["port"], address["token"]) != expected:
        raise ValueError("Decks changed during the check. No command was sent.")
    try:
        reply = _exchange(values, address, controls)
    except (OSError, ValueError):
        _invalidate(address)
        raise
    if (values.get("operation") == "state" and address.get("controls") == 1
            and isinstance(reply.get("decks"), list) and reply["decks"]
            and all(isinstance(row, dict) for row in reply["decks"])):
        with _recent_lock:
            _recent = address["port"], address["token"], time.monotonic()
    return reply


def _exchange(values, address, controls):
    port, token = address["port"], address["token"]
    if controls and address.get("controls") != 1:
        raise ValueError("This Mixxx build supports live loading only. The updated native bridge is required.")
    payload = json.dumps({**values, "token": token}, allow_nan=False).encode() + b"\n"
    if len(payload) >= _MAX_MESSAGE:
        raise ValueError("The Mixxx bridge request is too large.")
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
            connection.settimeout(15)
            # A delayed socket connection must never turn into a late deck or recording edit.
            deadline = _SEND_BY.get()
            if deadline is not None and monotonic() >= deadline:
                raise ValueError("Mixxx was slow to connect. No command was sent. Check the bridge and retry.")
            connection.sendall(payload)
            with connection.makefile("rb") as stream:
                reply = stream.readline(_MAX_MESSAGE)
    except TimeoutError:
        raise ValueError("Mixxx did not confirm the operation. Check Mixxx before retrying.") from None
    except OSError:
        raise ValueError("Could not reach the Mixxx live loader. Check that the compatible build is running.") from None
    try:
        result = json.loads(reply)
    except ValueError:
        raise ValueError("Mixxx did not return a valid bridge result. Check Mixxx before retrying.") from None
    if not isinstance(result, dict):
        raise ValueError("Mixxx returned an invalid load result.")
    if result.get("error"):
        raise ValueError(str(result["error"]))
    return result


def load(deck: str, path: Path) -> str:
    number = deck_number(deck)
    path = path.resolve()
    if not path.is_file():
        raise ValueError(f"Local track is unavailable: {path}")
    result = request({"deck": number, "path": str(path)}, controls=number > 2)
    loaded_title, loaded_path = result.get("title"), result.get("path")
    if (result.get("deck") != number or not isinstance(loaded_path, str)
            or os.path.normcase(os.path.normpath(loaded_path)) != os.path.normcase(str(path))
            or not isinstance(loaded_title, str)):
        raise ValueError("Mixxx did not confirm the requested file on the target deck.")
    return f"Mixxx deck {deck.upper()} loaded and paused: {loaded_title or path.name}"
