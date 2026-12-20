"""Inspect and repair Mixxx's Main output on Windows."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import mixxx_control, mixxx_setup
from .output_devices import OutputDeviceError, default_output_device

_WASAPI = "Windows WASAPI"


def _parse(data: bytes) -> ET.Element:
    try:
        config = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError("Mixxx's soundconfig.xml could not be read.") from error
    if config.tag != "SoundManagerConfig":
        raise ValueError("Mixxx's audio settings format is unrecognized.")
    return config


def _is_main(route: ET.Element) -> bool:
    return route.tag == "output" and route.get("type", "").casefold() in {"master", "main"}


def _summary(config: ET.Element) -> str:
    names = [device.get("name", "Unknown device") for device in config.findall("SoundDevice")
             for route in device if _is_main(route)]
    return f"{config.get('api') or 'Unknown audio API'} / Main: {', '.join(names) or 'unassigned'}"


def _default_output(sample_rate: int = 0) -> tuple[str, int]:
    import sounddevice

    try:
        selected = default_output_device(audio=sounddevice, required_hostapi=_WASAPI)
        index = selected.index
        device = sounddevice.query_devices(index, "output")
        name = selected.portaudio_name
        api = sounddevice.query_hostapis(device["hostapi"])
        if sum(sounddevice.query_devices(i)["name"] == name for i in api["devices"]) != 1:
            raise ValueError("Several WASAPI devices share the default output name. Choose one in Mixxx.")
        rate = sample_rate or int(device["default_samplerate"])
        sounddevice.check_output_settings(device=index, channels=2, samplerate=rate)
        return name, rate
    except (OutputDeviceError, sounddevice.PortAudioError) as error:
        raise ValueError(f"Windows could not provide a confirmed stereo WASAPI output: {error}") from error


def _route_main(original: bytes, name: str, rate: int) -> bytes:
    config = _parse(original)
    devices = config.findall("SoundDevice")
    extra = [route for device in devices for route in device if not _is_main(route)]
    if config.get("api") != _WASAPI and extra:
        raise ValueError("Mixxx has other audio routes. Switching to WASAPI could disable them. "
                         "Change the API and assign those routes together in Mixxx Sound Hardware.")
    if any(device.get("name") == name and route.tag == "output" and not _is_main(route)
           and int(route.get("channel", "0")) < 2 for device in devices for route in device):
        raise ValueError("Another Mixxx output already uses channels 1–2 on the Windows default device.")
    existing = [(device.get("name"), route.get("channel"), route.get("channel_count"))
                for device in devices for route in device if _is_main(route)]
    if (config.get("api") == _WASAPI and existing == [(name, "0", "2")]
            and (extra or config.get("samplerate") == str(rate))):
        return original
    config.set("api", _WASAPI)
    if not extra:
        config.set("samplerate", str(rate))
    for device in devices:
        for route in list(device):
            if _is_main(route):
                device.remove(route)
        if not list(device):
            config.remove(device)
    target = next((device for device in config.findall("SoundDevice") if device.get("name") == name), None)
    if target is None:
        target = ET.SubElement(config, "SoundDevice", name=name)
    ET.SubElement(target, "output", type="Master", index="0", channel="0", channel_count="2")
    ET.indent(config)
    return ET.tostring(config, encoding="utf-8", xml_declaration=True)


def _write(path: Path, content: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".mariana-audio-", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _config_path() -> Path | None:
    if os.name == "nt" and (local := os.environ.get("LOCALAPPDATA")):
        return Path(local) / "Mixxx" / "soundconfig.xml"
    return None


def _follow_marker(path: Path) -> Path:
    return path.with_name("mariana-follow-output")


def _followed_route(original: bytes) -> bytes:
    config = _parse(original)
    has_extra_routes = any(not _is_main(route) for device in config.findall("SoundDevice") for route in device)
    previous_rate = int(config.get("samplerate", "0")) if has_extra_routes else 0
    name, rate = _default_output(previous_rate)
    return _route_main(original, name, rate)


def prepare_followed_launch(executable: Path) -> str | None:
    """Refresh an opted-in route before launch while Mixxx is closed."""
    path = _config_path()
    if path is None or not _follow_marker(path).is_file():
        return None
    try:
        if mixxx_setup._mixxx_running(executable):
            return "Mixxx is already open. Device following applies the next time it starts from Mariana."
        original = path.read_bytes()
        updated = _followed_route(original)
        if updated != original:
            if mixxx_setup._mixxx_running(executable) or path.read_bytes() != original:
                raise ValueError("Mixxx reopened or its audio settings changed.")
            _write(path, updated)
        return f"Mixxx follows the system output via {_summary(_parse(updated))}."
    except (OSError, ValueError) as error:
        return f"Could not refresh Mixxx's output. Keeping its saved route. {error}"



def command(arguments: list[str], *, executable=None, read=None, progress=None) -> str:
    operation = arguments[0] if arguments else "status"
    if len(arguments) > 1 or operation not in {"status", "repair", "restore"}:
        raise ValueError("Use dj mixxx audio status, repair, or restore.")
    path = _config_path()
    if path is None:
        raise ValueError("Mixxx audio setup is currently available on Windows.")
    marker = _follow_marker(path)
    backup = path.with_name("soundconfig.xml.mariana-audio-backup")
    if not path.is_file():
        raise ValueError("Mixxx has not saved its audio settings yet. Open Mixxx once and close it.")
    if operation == "status":
        summary = _summary(_parse(path.read_bytes()))
        try:
            decks = mixxx_control.command(["status"])
        except ValueError as error:
            decks = str(error)
        follow = "on at launch" if marker.is_file() else "off"
        return f"Saved Mixxx output: {summary}\nFollow Mariana output: {follow}\n{decks}"
    if not executable:
        raise ValueError("Mariana could not locate the Mixxx executable.")
    executable = Path(executable)
    if mixxx_setup._mixxx_running(executable):
        if not mixxx_setup._ask(read, "Save your work and close Mixxx. Continue after it has closed?"):
            return "Mixxx audio setup cancelled."
        if mixxx_setup._mixxx_running(executable):
            raise ValueError("Mixxx is still open. Close it and rerun the command.")
    original = path.read_bytes()
    if operation == "restore":
        if not backup.is_file():
            raise ValueError("Mariana has no previous Mixxx audio configuration to restore.")
        updated = backup.read_bytes()
    else:
        updated = _followed_route(original)
    summary = _summary(_parse(updated))
    policy = ("follow Mariana's output on future launches" if operation == "repair"
              else "turn off device following")
    if not mixxx_setup._ask(read, f"Use {summary}, {policy}, and reopen Mixxx?"):
        return "Mixxx audio setup cancelled."
    if (mixxx_setup._mixxx_running(executable) or path.read_bytes() != original
            or (operation == "restore" and backup.read_bytes() != updated)):
        raise ValueError("Mixxx audio settings changed or Mixxx reopened. Close it and retry.")
    if operation == "repair" and not marker.is_file():
        _write(backup, original)
    if updated != original:
        _write(path, updated)
    if operation == "repair":
        _write(marker, b"enabled\n")
    else:
        marker.unlink(missing_ok=True)
    if progress:
        progress(f"Opening Mixxx with {summary}…")
    subprocess.Popen([str(executable)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return ("Mixxx opened with the saved output settings. Load a track to test playback. "
            "Use dj mixxx audio status to inspect the route or dj mixxx audio restore to undo the repair.")
