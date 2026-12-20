"""First-use setup for Mixxx live control on Windows."""

from __future__ import annotations

import csv
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import mixxx_control as bridge
from . import studio_jobs

_LOOPMIDI_PACKAGE = "TobiasErichsen.loopMIDI"
_LOOPBACK_ID = "MarianaMixxxBridge"
_MIDI_BACKEND = "python-rtmidi==1.5.8"


def _ask(read, message: str) -> bool:
    if read is None:
        raise ValueError("Run dj mixxx midi setup in an interactive Mariana terminal to continue setup.")
    try:
        return (read(f"{message} [y/N] ") or "").strip().casefold() in {"y", "yes"}
    except (EOFError, KeyboardInterrupt):
        return False


def _run(arguments: list[str], *, timeout: int, capture: bool = False):
    studio_jobs.mixxx.checkpoint()
    try:
        result = subprocess.run(arguments, timeout=timeout, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                                stderr=subprocess.PIPE if capture else subprocess.DEVNULL, text=True, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{Path(arguments[0]).name} timed out. Run dj mixxx midi setup again to resume.") from None
    studio_jobs.mixxx.checkpoint()
    return result


def _ensure_backend(read, progress) -> bool:
    try:
        importlib.import_module("rtmidi")
    except ImportError:
        if getattr(sys, "frozen", False):
            raise ValueError("This Mariana build is missing its MIDI backend. Use a build with MIDI support.") from None
        if not _ask(read, f"Install {_MIDI_BACKEND} into this Mariana Python environment?"):
            return False
        progress("Installing the Mariana MIDI backend…")
        result = _run([sys.executable, "-m", "pip", "install", _MIDI_BACKEND], timeout=240)
        if result.returncode:
            raise ValueError("MIDI backend installation failed. Check pip and rerun setup.") from None
        importlib.invalidate_caches()
        try:
            importlib.import_module("rtmidi")
        except (ImportError, OSError):
            raise ValueError("Restart Mariana to load the installed MIDI backend, then rerun setup.") from None
    except OSError:
        raise ValueError("The MIDI backend could not load. Repair this Mariana installation and rerun setup.") from None
    return True


def _ports() -> str | None:
    rtmidi = importlib.import_module("rtmidi")

    incoming = rtmidi.MidiIn().get_ports()
    outgoing = rtmidi.MidiOut().get_ports()
    try:
        index = bridge._port_index(incoming)
        bridge._port_index(outgoing)
    except ValueError:
        return None
    # RtMidi appends the WinMM index for display. Mixxx's PortMidi uses
    # the underlying WinMM name as the controller configuration key.
    name = incoming[index]
    return name.removesuffix(f" {index}")


def _wait_for(probe, seconds: float):
    deadline = time.monotonic() + seconds
    while True:
        studio_jobs.mixxx.checkpoint()
        found = probe()
        studio_jobs.mixxx.checkpoint()
        if found or time.monotonic() >= deadline:
            return found
        time.sleep(0.25)


def _loopmidi_executable() -> Path | None:
    if executable := shutil.which("loopMIDI.exe"):
        return Path(executable)
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if root := os.environ.get(variable):
            for relative in ("Tobias Erichsen/loopMIDI/loopMIDI.exe", "Programs/loopMIDI/loopMIDI.exe"):
                candidate = Path(root) / relative
                if candidate.is_file():
                    return candidate
    return None


def _ensure_port(read, progress) -> str | None:
    if name := _ports():
        return name
    if midi := shutil.which("midi.exe"):
        help_result = _run([midi, "basic-loopback", "create", "--help"], timeout=10, capture=True)
        if (help_result.returncode == 0 and "--save-to-config" in help_result.stdout
                and _ask(read, f"Create the persistent '{bridge.PORT_NAME}' port using Windows MIDI Services?")):
            progress("Creating the Windows MIDI loopback…")
            _run([midi, "basic-loopback", "create", "--name", bridge.PORT_NAME,
                  "--unique-identifier", _LOOPBACK_ID, "--save-to-config"], timeout=25)
            if name := _wait_for(_ports, 5):
                return name
            progress("Windows MIDI Services did not expose the bridge port.")
    executable = _loopmidi_executable()
    if not executable:
        winget = shutil.which("winget.exe")
        if not winget:
            raise ValueError("Windows MIDI Services and WinGet are unavailable. Open a MIDI loopback app, "
                             f"create '{bridge.PORT_NAME}', and rerun setup.")
        if not _ask(read, f"Install loopMIDI ({_LOOPMIDI_PACKAGE}) and accept WinGet source and package terms?"):
            return None
        progress("Installing loopMIDI through WinGet. Windows may ask for administrator approval…")
        result = _run([winget, "install", "--id", _LOOPMIDI_PACKAGE, "--exact", "--source", "winget",
                       "--accept-source-agreements", "--accept-package-agreements"], timeout=900)
        executable = _loopmidi_executable()
        if name := _ports():
            return name
        if executable is None:
            raise ValueError(f"Could not locate loopMIDI after WinGet exited with code {result.returncode}. "
                             "Open loopMIDI from Start and rerun setup.")
    studio_jobs.mixxx.checkpoint()
    subprocess.Popen([str(executable)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if name := _wait_for(_ports, 3):
        return name
    if not _ask(read, f"In the loopMIDI window, type '{bridge.PORT_NAME}' in New port-name, click +, "
                     "then confirm here when the port appears. Continue?"):
        return None
    name = _wait_for(_ports, 5)
    if name is None:
        raise ValueError(f"Could not find a unique '{bridge.PORT_NAME}' input and output. "
                         "Leave loopMIDI running and rerun setup.")
    return name


def _mixxx_running(executable: Path) -> bool:
    tasklist = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "tasklist.exe"
    result = _run([str(tasklist), "/FI", f"IMAGENAME eq {executable.name}", "/FO", "CSV", "/NH"],
                  timeout=10, capture=True)
    if result.returncode:
        raise ValueError("Could not determine whether Mixxx is open.")
    return any(row and row[0].casefold() == executable.name.casefold()
               for row in csv.reader(result.stdout.splitlines()))


def _controller_config(
    config: str, port: str, mapping: Path, *, english: bool = False, visible_menu: bool = False
) -> str:
    key = port.translate(str.maketrans({" ": "_", "/": "_", "\\": "_"}))
    desired = {("[Controller]", key): "1", ("[ControllerPreset]", key): mapping.as_posix()}
    if english:
        desired["[Config]", "Locale"] = "en_US"
    if visible_menu:
        desired["[Config]", "hide_menubar"] = "0"
        desired["[Config]", "show_menubar_hint"] = "0"
    newline = "\r\n" if "\r\n" in config else "\n"
    output = []
    section = ""
    written = set()
    for line in config.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped
        fields = stripped.split(maxsplit=1)
        entry = (section, fields[0] if fields else "")
        if entry not in desired:
            output.append(line)
        elif entry not in written:
            output.append(f"{entry[1]} {desired[entry]}{newline}")
            written.add(entry)
    for (section, name), value in desired.items():
        if (section, name) not in written:
            output.extend((newline, section + newline, f"{name} {value}{newline}"))
    return "".join(output)


def _enable_controller(
    config: Path, name: str, mapping: Path, *, english: bool = False, visible_menu: bool = False,
    reviewed: bytes | None = None,
) -> None:
    original = config.read_bytes()
    if reviewed is not None and original != reviewed:
        raise ValueError("Mixxx settings changed during review. Close Mixxx and rerun setup.")
    updated = _controller_config(
        original.decode("utf-8"), name, mapping, english=english, visible_menu=visible_menu
    ).encode("utf-8")
    if updated == original:
        return
    with tempfile.NamedTemporaryFile(dir=config.parent, prefix=".mariana-mixxx-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(updated)
        if config.read_bytes() != original:
            raise ValueError("Mixxx settings changed during setup. Close Mixxx and rerun setup.")
        backup = config.with_name("mixxx.cfg.mariana-backup")
        try:
            with backup.open("xb") as stream:
                stream.write(original)
        except FileExistsError:
            pass
        os.replace(temporary, config)
    finally:
        temporary.unlink(missing_ok=True)


def setup(executable, read, progress) -> str:
    studio_jobs.mixxx.checkpoint()
    if os.name != "nt":
        raise ValueError("Guided Mixxx bridge setup is currently available on Windows.")
    if not executable:
        raise ValueError("Mixxx must be installed. Run dj mixxx external to launch its setup.")
    executable = Path(executable)
    if progress is None:
        progress = print
    if not _ensure_backend(read, progress) or not (port := _ensure_port(read, progress)):
        return "Mixxx bridge setup paused. Run dj mixxx midi setup to resume."
    try:
        bridge._exchange(None)
    except ValueError:
        pass
    else:
        return "Mixxx bridge is connected and responding. Run dj mixxx midi status."
    studio_jobs.mixxx.checkpoint()
    folder = bridge._install_mapping()
    config = folder.parent / "mixxx.cfg"
    running = _mixxx_running(executable)
    if not running and not config.is_file():
        if not _ask(read, "Open Mixxx once to finish its first-run setup?"):
            return "Mixxx bridge setup paused. Run dj mixxx midi setup to resume."
        studio_jobs.mixxx.checkpoint()
        subprocess.Popen([str(executable)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        running = True
    if running and not _ask(read, "Finish any first-run Mixxx prompts, save your work, and close Mixxx. "
                                  "Continue after it has closed?"):
        return "Mixxx bridge setup paused. Run dj mixxx midi setup to resume."
    if _mixxx_running(executable) or not config.is_file():
        raise ValueError(f"Mixxx must be closed and have settings in {config.parent}. "
                         "If you use a custom settings folder, load Mariana Mixxx Bridge in that instance manually.")
    before_review = config.read_bytes()
    if not _ask(read, f"Enable the Mariana controller on '{port}' and open Mixxx to verify it?"):
        return "Mixxx bridge setup paused. Run dj mixxx midi setup to resume."
    english = _ask(read, "Use English (United States) in Mixxx? This only changes Mixxx.")
    visible_menu = _ask(read, "Keep the Mixxx menu bar visible and skip its menu-bar prompt?")
    # A worker may be parked for minutes while the host reviews three decisions.
    if _mixxx_running(executable):
        raise ValueError("Mixxx reopened during review. Close it and rerun setup.")
    studio_jobs.mixxx.checkpoint()
    _enable_controller(config, port, folder / "Mariana-Mixxx.midi.xml",
                       english=english, visible_menu=visible_menu, reviewed=before_review)
    studio_jobs.mixxx.checkpoint()
    from .mixxx_audio import prepare_followed_launch

    if notice := prepare_followed_launch(executable):
        progress(notice)
    studio_jobs.mixxx.checkpoint()
    progress("Starting Mixxx and checking controller feedback…")
    subprocess.Popen([str(executable)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def responds():
        try:
            return bool(bridge._exchange(None))
        except ValueError:
            return False

    success = "Mixxx bridge is connected and responding. Run dj mixxx midi status."
    if _wait_for(responds, 15):
        return success

    log_path = config.with_name("mixxx.log")
    try:
        with log_path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            stream.seek(max(0, stream.tell() - 64 * 1024))
            tail = stream.read().decode("utf-8", errors="replace")
    except OSError:
        tail = ""
    mapping_events = [line for line in tail.splitlines()
                      if port.casefold() in line.casefold() or "mariana-mixxx" in line.casefold()]
    if mapping_events:
        progress("Mixxx controller log:")
        for line in mapping_events[-6:]:
            progress(line)
    progress(f"Finish any open Mixxx prompts. In Preferences > Controllers, select '{port}'. "
             f"Set Load Mapping to '{bridge.MAPPING_NAME}', check Enabled and click Apply. "
             "If the checkbox is greyed out, select the mapping first.")
    if _ask(read, "Retry the connection now?") and _wait_for(responds, 6):
        return success
    return (f"Mixxx has yet to confirm the bridge. Run dj mixxx midi setup to retry. "
            f"Mixxx startup log: {log_path}")
