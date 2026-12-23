"""Install a reviewed Windows build of the Mariana Decks companion."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory

from . import studio_jobs
from .paths import runtime_paths
from .toolchain import ToolchainError, ToolchainManager, platform_key

_RELEASE_ROOT = "https://github.com/Vivojay/mariana-music-player/releases/download/"
_CONNECTED = "Connected to Mariana Decks."


@dataclass(frozen=True)
class DecksRelease:
    tag: str
    binary_sha256: str

    @property
    def binary_url(self) -> str:
        return f"{_RELEASE_ROOT}{self.tag}/mariana-decks-win-x64.zip"

    @property
    def source_url(self) -> str:
        return f"{_RELEASE_ROOT}{self.tag}/mariana-decks-source.zip"

    def manifest(self) -> dict:
        if not re.fullmatch(r"decks-[a-zA-Z0-9._-]+", self.tag):
            raise ValueError("The pinned Mariana Decks release tag is invalid.")
        if not re.fullmatch(r"[a-f0-9]{64}", self.binary_sha256):
            raise ValueError("The pinned Mariana Decks package checksum is invalid.")
        return {
            "schema": 1,
            "toolchain": self.tag,
            "artifacts": {
                "win32-x64": {
                    "url": self.binary_url,
                    "sha256": self.binary_sha256,
                    "archive": "zip",
                    "executables": {"decks": "mixxx.exe"},
                },
            },
        }


# Populated only after approving the Windows build, signing, and publishing its matching source.
RELEASE: DecksRelease | None = None


def _paths():
    paths = runtime_paths()
    return replace(paths, data=paths.state("decks-companion"))


def installed() -> Path | None:
    try:
        if platform_key() != "win32-x64":
            return None
    except ToolchainError:
        return None
    paths = runtime_paths()
    folders = []
    if getattr(sys, "frozen", False):
        parent = Path(sys.executable).resolve().parent
        folders.extend((parent / "mariana-decks", parent.parent / "mariana-decks"))
    else:
        local = paths.resource("build", "mariana-companions")
        try:
            key = json.loads((local / "active.json").read_text())["sha256"]
            if isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key):
                folders.append(local / key)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    for folder in folders:
        if (folder / "mariana-decks.json").is_file() and (folder / "mixxx.exe").is_file():
            return folder / "mixxx.exe"
    manager = ToolchainManager(paths=_paths())
    try:
        executable = manager.resolve("decks")
    finally:
        manager.session.close()
    return Path(executable) if executable else None


def install(read, progress) -> Path | None:
    from .mixxx_setup import _ask

    try:
        target = platform_key()
    except ToolchainError as error:
        raise ValueError(str(error)) from error
    if target != "win32-x64":
        raise ValueError("The managed Mariana Decks build currently targets Windows x64.")
    release = RELEASE
    if release is None:
        raise ValueError("A verified Mariana Decks release has not been published for this version of Mariana.")
    manifest = release.manifest()
    if not _ask(read, f"Install Mariana Decks ({release.tag})? Matching source: {release.source_url}"):
        return None
    if progress:
        progress("Downloading and verifying the Mariana Decks package…")
    with TemporaryDirectory(prefix="mariana-decks-release-") as folder:
        path = Path(folder) / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        manager = ToolchainManager(paths=_paths(), manifest_path=path)
        try:
            destination = manager.install("win32-x64")
        except (OSError, ToolchainError) as error:
            raise ValueError(f"Mariana Decks installation failed: {error}") from error
        finally:
            if hasattr(manager, "session"):
                manager.session.close()
    return destination / "mixxx.exe"

_launch_lock = threading.Lock()
_pending = None


def require_companion() -> Path:
    studio_jobs.mixxx.checkpoint()
    executable = installed()
    if executable is None and sys.platform == "win32" and not getattr(sys, "frozen", False):
        script = runtime_paths().resource("tools", "decks", "stage.py")
        if script.is_file() and platform_key() == "win32-x64":
            if threading.current_thread() is not studio_jobs.mixxx.thread:
                studio_jobs.mixxx.start(require_companion, grace=0, cancellable=True)
                raise ValueError("Decks setup is running. Check dj mixxx jobs and retry when ready.")
            try:
                studio_jobs.mixxx.checkpoint()
                studio_jobs.mixxx.phase("stage")
                subprocess.run([sys.executable, str(script)], check=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900)
                studio_jobs.mixxx.checkpoint()
            except subprocess.TimeoutExpired:
                raise ValueError("Decks staging timed out. Check the staged build before retrying.") from None
            except subprocess.CalledProcessError as error:
                raise ValueError("Could not stage Mariana Decks. Sign in with gh auth login, or pass the "
                                 "original Actions ZIP to python tools/decks/stage.py --archive FILE.") from error
            executable = installed()
    if executable is None:
        raise ValueError("Mariana Decks is unavailable on this host. Windows x64 source checkouts "
                         "can stage the custom build with python tools/decks/stage.py.")
    return executable


_local_launcher: Callable[[], None] | None = None


def set_local_launcher(launch: Callable[[], None] | None) -> None:
    """An isolated host can supply its own verified installation and settings."""
    global _local_launcher
    _local_launcher = launch


def ensure_ready() -> None:
    """Only perform a live command if the bridge responds within the job grace period."""
    # Never put transport, recording, or file selections in a deferred command queue.
    from .mixxx_live_load import recently_connected

    job = studio_jobs.mixxx
    waiting = ("Decks setup is running in the background. Check dj mixxx jobs, "
               "then repeat the command once connected.")
    status = job.public_status()
    if status["state"] in ("running", "waiting"):
        # A control may already be in flight. Only connection attempts are safe
        # to describe as awaiting a fresh command. Never resubmit a write.
        if status["phase"] in ("connect", "stage", "launch") and not status["stopping"]:
            raise ValueError(waiting)
        raise ValueError("A Mixxx operation is running. Check dj mixxx jobs.")
    if recently_connected():
        return
    result = job.start(connect, grace=0.50, cancellable=True)
    if result == "Already running.":
        raise ValueError("A Mixxx operation is running. Check dj mixxx jobs.")
    if result != _CONNECTED:
        if job.status() == "cancelled":
            raise ValueError("Decks setup was cancelled. No command was sent.")
        raise ValueError(waiting)


def connect(sources=(), progress=None) -> str:
    """Attach to the native bridge or launch the bundled companion on the first DJ action."""
    from .mixxx_deck_controls import state

    global _pending
    studio_jobs.mixxx.checkpoint()
    studio_jobs.mixxx.phase("connect")
    with _launch_lock:
        studio_jobs.mixxx.checkpoint()
        try:
            state()
        except ValueError:
            pass
        else:
            if sources:
                raise ValueError("Mariana Decks is already open. Use dj mixxx load to choose the destination deck.")
            return _CONNECTED
        if _local_launcher is not None:
            if sources:
                raise ValueError("Use dj mixxx load after connecting the local companion.")
            studio_jobs.mixxx.checkpoint()
            studio_jobs.mixxx.phase("launch")
            _local_launcher()
            studio_jobs.mixxx.checkpoint()
            state()
            return _CONNECTED
        from .mixxx_audio import prepare_followed_launch
        from .mixxx_live_load import enable
        from .mixxx_setup import _mixxx_running

        executable = require_companion()
        if sources and _pending is not None and _pending.poll() is None:
            raise ValueError("Mariana Decks is starting. Use dj mixxx load after it connects.")
        if _pending is None or _pending.poll() is not None:
            if _mixxx_running(executable):
                raise ValueError("A Mixxx process is open without a responding Mariana Decks bridge. "
                                 "Finish its setup or close it before opening Mariana Decks.")
            studio_jobs.mixxx.checkpoint()
            studio_jobs.mixxx.phase("launch")
            enable()
            notice = prepare_followed_launch(executable)
            if notice and progress:
                progress(notice)
            studio_jobs.mixxx.checkpoint()
            _pending = subprocess.Popen([str(executable), *map(str, sources)], stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        studio_jobs.mixxx.phase("connect")
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            studio_jobs.mixxx.checkpoint()
            try:
                state()
                return _CONNECTED
            except ValueError:
                if _pending.poll() is not None:
                    raise ValueError("Mariana Decks exited before its native bridge became ready.") from None
                time.sleep(0.25)
        raise ValueError("Mariana Decks opened. Finish any first-run prompts, then retry the DJ command.")
