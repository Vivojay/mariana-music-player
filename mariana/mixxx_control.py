"""Native Mixxx deck control over a user-selected virtual MIDI loopback."""

from __future__ import annotations

import importlib
import json
import os
import re
import secrets
import time
from contextlib import suppress
from pathlib import Path
from xml.etree import ElementTree

PORT_NAME = "Mariana Mixxx"
MAPPING_NAME = "Mariana Mixxx Bridge"
_SCRIPT_NAME = "Mariana-Mixxx.js"
_QUERY = 119
_COMMAND_CHANNEL = 0xB0
_REPLY_CHANNEL = 0xB1
_CONTROLS = {
    20: ("[Channel1]", "play"),
    21: ("[Channel1]", "cue_default"),
    22: ("[Channel1]", "volume"),
    23: ("[Channel2]", "play"),
    24: ("[Channel2]", "cue_default"),
    25: ("[Channel2]", "volume"),
    26: ("[Master]", "crossfader"),
}
_STATE = {number for number, (_, key) in _CONTROLS.items() if key != "cue_default"}
_feedback: tuple[float, dict[int, int]] | None = None


def midi_feedback() -> dict | None:
    """Publish only recent numeric feedback, without opening a port from a dashboard poll."""
    snapshot = _feedback
    if snapshot is None:
        return None
    received, state = snapshot
    elapsed = time.monotonic() - received
    if not 0 <= elapsed < 30:
        return None
    return {
        "age": int(elapsed),
        "crossfader": round(state[26] * 100 / 127),
        "decks": [{"playing": bool(state[k]), "volume": round(state[k + 2] * 100 / 127)} for k in (20, 23)],
    }


def _mapping() -> dict[str, bytes]:
    root = ElementTree.Element("MixxxControllerPreset", mixxxVersion="2.5.0", schemaVersion="1")
    info = ElementTree.SubElement(root, "info")
    ElementTree.SubElement(info, "name").text = MAPPING_NAME
    ElementTree.SubElement(info, "description").text = "Two decks and crossfader through a local MIDI port."
    controller = ElementTree.SubElement(root, "controller", id="Mariana Mixxx")
    scripts = ElementTree.SubElement(controller, "scriptfiles")
    ElementTree.SubElement(scripts, "file", filename=_SCRIPT_NAME, functionprefix="MarianaMixxx")
    controls = ElementTree.SubElement(controller, "controls")
    for number in (*_CONTROLS, _QUERY):
        control = ElementTree.SubElement(controls, "control")
        ElementTree.SubElement(control, "group").text = "[Master]"
        ElementTree.SubElement(control, "key").text = "MarianaMixxx.receive"
        ElementTree.SubElement(control, "status").text = hex(_COMMAND_CHANNEL)
        ElementTree.SubElement(control, "midino").text = hex(number)
        ElementTree.SubElement(ElementTree.SubElement(control, "options"), "script-binding")
    ElementTree.indent(root)
    script = "var MarianaMixxx = {};\nMarianaMixxx.controls = " + json.dumps(_CONTROLS) + ";\n"
    script += f"MarianaMixxx.state = {json.dumps(sorted(_STATE))};\n"
    script += f"MarianaMixxx.query = {_QUERY};\n"
    script += r"""
MarianaMixxx.init = function () {};
MarianaMixxx.shutdown = function () {};

MarianaMixxx.receive = function (channel, control, value) {
    if (channel !== 0) {
        return;
    }
    if (control === MarianaMixxx.query) {
        MarianaMixxx.state.forEach(function (number) {
            const [group, key] = MarianaMixxx.controls[number];
            const current = engine.getValue(group, key);
            const normalized = key === "crossfader" ? (1 + current) / 2 : current;
            const bounded = Math.max(0, Math.min(127, Math.round(normalized * 127)));
            midi.sendShortMsg(0xB1, number, bounded);
        });
        midi.sendShortMsg(0xB1, MarianaMixxx.query, value);
        return;
    }
    const target = MarianaMixxx.controls[control];
    if (!target) {
        return;
    }
    const [group, key] = target;
    if (key === "cue_default") {
        engine.setValue(group, key, 1);
        engine.setValue(group, key, 0);
    } else if (key === "play") {
        engine.setValue(group, key, value ? 1 : 0);
    } else if (key === "crossfader") {
        engine.setValue(group, key, value === 64 ? 0 : (value * 2 / 127 - 1));
    } else {
        engine.setValue(group, key, value / 127);
    }
};
"""
    return {
        "Mariana-Mixxx.midi.xml": ElementTree.tostring(root, encoding="utf-8", xml_declaration=True),
        _SCRIPT_NAME: script.encode("utf-8"),
    }


def _install_mapping() -> Path:
    if os.name != "nt" or not (local := os.environ.get("LOCALAPPDATA")):
        raise ValueError("Automatic mapping setup is available for the default Mixxx settings folder on Windows.")
    folder = Path(local) / "Mixxx" / "controllers"
    folder.mkdir(parents=True, exist_ok=True)
    entries = _mapping()
    # Check the pair before creating either file. An old user script alongside a
    # new XML mapping would make the first launch load an unreviewed script.
    for name, contents in entries.items():
        path = folder / name
        if path.is_symlink() or (path.exists() and path.read_bytes() != contents):
            raise ValueError(f"An existing mapping differs. Rename {path} and run setup again.")
    for name, contents in entries.items():
        path = folder / name
        try:
            with path.open("xb") as stream:
                stream.write(contents)
        except FileExistsError:
            if path.read_bytes() != contents:
                raise ValueError(f"An existing mapping differs. Rename {path} and run setup again.") from None
    return folder


def _port_index(ports: list[str]) -> int:
    # WinMM may append a device number to the driver-provided port name.
    exact = [index for index, name in enumerate(ports) if name.casefold() == PORT_NAME.casefold()]
    matches = exact or [
        index for index, name in enumerate(ports)
        if re.fullmatch(re.escape(PORT_NAME) + r" \d+", name, re.IGNORECASE)
    ]
    if len(matches) != 1:
        raise ValueError(f"Create one duplex virtual MIDI port named '{PORT_NAME}', then enable its mapping in Mixxx.")
    return matches[0]


def _snapshot(input_port, output_port) -> dict[int, int]:
    nonce = secrets.randbelow(128)
    output_port.send_message([_COMMAND_CHANNEL, _QUERY, nonce])
    deadline = time.monotonic() + 1.5
    values: dict[int, int] = {}
    while time.monotonic() < deadline:
        event = input_port.get_message()
        if event is None:
            time.sleep(0.01)
            continue
        message = event[0]
        if len(message) != 3 or message[0] != _REPLY_CHANNEL:
            continue
        _, number, value = message
        if number == _QUERY and value == nonce and _STATE.issubset(values):
            return values
        if number in _STATE:
            values[number] = value
    raise ValueError(f"Mixxx did not answer. Open Mixxx and enable '{MAPPING_NAME}' on the '{PORT_NAME}' port.")


def _exchange(command: tuple[int, int] | None) -> dict[int, int]:
    global _feedback
    _feedback = None
    try:
        rtmidi = importlib.import_module("rtmidi")
    except (ImportError, OSError):
        raise ValueError("Install the optional MIDI backend with python -m pip install python-rtmidi==1.5.8.") from None
    input_port = output_port = None
    try:
        input_port = rtmidi.MidiIn()
        output_port = rtmidi.MidiOut()
        input_port.open_port(_port_index(input_port.get_ports()))
        output_port.open_port(_port_index(output_port.get_ports()))
        state = _snapshot(input_port, output_port)
        if command is not None:
            output_port.send_message([_COMMAND_CHANNEL, *command])
            state = _snapshot(input_port, output_port)
        if any(type(state.get(k)) is not int or not 0 <= state[k] <= 127 for k in _STATE):
            raise ValueError("The Mixxx MIDI bridge returned incomplete or invalid feedback.")
        _feedback = (time.monotonic(), {k: state[k] for k in _STATE})
        return state
    except (OSError, RuntimeError, SystemError) as error:
        raise ValueError(f"Could not communicate with the Mixxx MIDI port: {error}") from None
    finally:
        for port in (input_port, output_port):
            if port is not None:
                with suppress(OSError, RuntimeError, SystemError):
                    port.close_port()


def _percent(value: str) -> int:
    level = float(value)
    if not 0 <= level <= 100:
        raise ValueError("Use a value from 0 to 100.")
    return round(level * 127 / 100)


def midi_command(words: list[str]) -> str:
    """Only for the explicitly selected virtual MIDI bridge."""
    if words == ["status"]:
        action = None
    elif len(words) == 2 and words[0] == "crossfader":
        action = (26, _percent(words[1]))
    elif len(words) == 2 and words[0] in {"play", "pause", "cue"} and words[1] in {"a", "b"}:
        base = 20 if words[1] == "a" else 23
        action = (base + (words[0] == "cue"), 0 if words[0] == "pause" else 127)
    elif len(words) == 3 and words[0] == "volume" and words[1] in {"a", "b"}:
        action = (22 if words[1] == "a" else 25, _percent(words[2]))
    else:
        return ("Standalone Mixxx: dj mixxx midi setup | status | play A|B | pause A|B | cue A|B | "
                "volume A|B <0-100> | crossfader <0-100>")

    state = _exchange(action)
    return (
        f"Mixxx A: {'playing' if state[20] else 'paused'}, volume {round(state[22] * 100 / 127)}%\n"
        f"Mixxx B: {'playing' if state[23] else 'paused'}, volume {round(state[25] * 100 / 127)}%\n"
        f"Crossfader: {round(state[26] * 100 / 127)}% (0 left, 50 center, 100 right)"
    )


def command(arguments: list[str], *, executable=None, read=None, progress=None) -> str:
    """Control Mixxx's running instance without touching Mariana's DJ decks."""
    words = [word.casefold() for word in arguments]
    if words == ["setup"]:
        from .mixxx_companion import connect

        return connect(progress=progress)
    if words == ["live-enable"]:
        from .mixxx_live_load import enable

        return enable()
    if words and words[0] in {"state", "deck", "mixer", "fx", "record"}:
        from .mixxx_deck_controls import command as deck_command

        return deck_command(words)
    if words[:1] == ["audio"]:
        from .mixxx_audio import command as audio_command

        return audio_command(words[1:], executable=executable, read=read, progress=progress)
    if words and words[0] in {"status", "crossfader", "play", "pause", "cue", "volume"}:
        from .mixxx_deck_controls import native_alias

        if result := native_alias(words):
            return result
        raise ValueError("The Mariana Decks native bridge is required. Check the command and run dj mixxx.")
    return ("Mariana Decks: dj mixxx setup | status | play A|B | pause A|B | cue A|B | "
            "volume A|B <0-100> | crossfader <0-100> | audio status|repair|restore | "
            "live-enable | load | receive | state | deck | mixer | fx | record")
