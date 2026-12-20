"""User commands for the native Mixxx bridge and its current state."""

from __future__ import annotations

import json
import math
from pathlib import Path

from .mixxx_live_load import deck_number, request, supports_controls

_DECK_TAPS = {"play", "pause", "cue", "cue-button", "sync", "eject"}
_DECK_VALUES = {
    "gain": (0, 4),
    "rate": (0.5, 2),
    "pitch": (-3, 3),
    "seek": (0, None),
}
_DECK_SWITCHES = {"mute", "pfl", "keylock", "quantize", "slip"}
_MIXER_VALUES = {"main-gain", "headphone-gain"}
_MIXER_POSITIONS = {"crossfader", "headphone-mix"}


def control_reference() -> dict:
    """Describe static operations without probing the bridge or opening a MIDI port."""
    return {"taps": sorted(_DECK_TAPS), "switches": sorted(_DECK_SWITCHES),
            "ranges": [{"id": action, "minimum": low, "maximum": high}
                       for action, (low, high) in _DECK_VALUES.items()]}


def _number(raw: str, minimum: float, maximum: float | None) -> float:
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < minimum or (maximum is not None and value > maximum):
        range_text = f"{minimum:g} to {maximum:g}" if maximum is not None else f"at least {minimum:g}"
        raise ValueError(f"Expected a number from {range_text}." if maximum is not None else f"Expected {range_text}.")
    return value


def _slot(token: str, maximum: int) -> int:
    if token not in {str(i) for i in range(1, maximum + 1)}:
        raise ValueError(f"Choose a whole number from 1 to {maximum}.")
    return int(token)


def _on_off(token: str) -> int:
    if token not in {"on", "off"}:
        raise ValueError("Choose on or off.")
    return int(token == "on")


def _deck_operation(arguments: list[str]) -> dict:
    deck, action, *values = arguments
    operation = {"action": action, "deck": deck_number(deck)}
    if action in _DECK_TAPS and not values:
        return operation
    if len(values) == 1:
        value = values[0]
        if action in _DECK_VALUES:
            return {**operation, "value": _number(value, *_DECK_VALUES[action])}
        if action == "volume":
            return {**operation, "value": _number(value, 0, 100) / 100}
        if action in _DECK_SWITCHES:
            return {**operation, "value": _on_off(value)}
        if action == "loop":
            return {**operation, "value": 0 if value == "off" else _number(value, 0.03125, 512)}
    if len(values) == 2:
        if action == "hotcue" and values[0] in {"set", "goto", "clear"}:
            return {**operation, "action": f"hotcue-{values[0]}", "slot": _slot(values[1], 8)}
        if action == "eq" and values[0] in {"low", "mid", "high"}:
            band = {"low": 1, "mid": 2, "high": 3}[values[0]]
            return {**operation, "slot": band, "value": _number(values[1], 0, 4)}
    raise ValueError("Use dj mixxx deck A|B|C|D with play, pause, cue, sync, eject, seek, volume, gain, rate, "
                     "pitch, mute, pfl, keylock, quantize, slip, loop, hotcue, or eq. See help dj.")


def state() -> dict:
    result = request({"operation": "state"})
    decks = result.get("decks")
    if not isinstance(decks, list) or not all(isinstance(item, dict) for item in decks):
        raise ValueError("Mixxx did not provide a valid deck snapshot.")
    return result


def loaded_path(deck: str) -> Path:
    number = deck_number(deck)
    match = next((item for item in state()["decks"] if item.get("deck") == number), None)
    if not match or not match.get("track_loaded") or not isinstance(match.get("path"), str) or not match["path"]:
        raise ValueError(f"Mixxx deck {deck.upper()} has no confirmed loaded track.")
    path = Path(match["path"])
    if not path.is_file():
        raise ValueError(f"Mixxx's loaded file is unavailable to Mariana: {path}")
    return path


def _format_state(result: dict) -> str:
    lines = []
    for item in result.get("decks", []):
        letter = "ABCD"[item["deck"] - 1]
        title = item.get("title") or (Path(item["path"]).name if item.get("path") else "empty")
        transport = "playing" if item.get("playing") else "paused" if item.get("track_loaded") else "idle"
        position = (item.get("playposition") or 0) * (item.get("duration") or 0)
        line = f"Mixxx {letter}: {title} · {transport} · {position:.1f}s"
        if isinstance(item.get("bpm"), (int, float)) and item["bpm"] > 0:
            line += f" · {item['bpm']:.1f} BPM"
        if item.get("loop_enabled"):
            line += " · loop on"
        lines.append(line)
    meter = result.get("main_meter")
    if isinstance(meter, (int, float)):
        lines.append(f"Main meter: {meter * 100:.1f}%{' · clipping' if result.get('main_clipping') else ''}")
    if result.get("recording") is not None:
        lines.append(f"Recording: {_recording_state(result['recording'])}")
    return "\n".join(lines) or "Mixxx has no available decks."


def _recording_state(value) -> str:
    return {0: "stopped", 1: "starting", 2: "active"}.get(value, f"state {value}")


def command(arguments: list[str]) -> str:
    category, *values = [value.casefold() for value in arguments]
    if category == "state" and values in ([], ["json"]):
        snapshot = state()
        return json.dumps(snapshot, indent=2, ensure_ascii=False) if values else _format_state(snapshot)
    if category == "deck" and len(values) >= 2:
        operation = _deck_operation(values)
    elif category == "mixer" and len(values) == 2 and values[0] in _MIXER_VALUES | _MIXER_POSITIONS:
        action, raw = values
        value = _number(raw, 0, 100) / 50 - 1 if action in _MIXER_POSITIONS else _number(raw, 0, 5)
        operation = {"action": action, "value": value}
    elif category == "fx" and len(values) == 3 and values[0] == "mix":
        operation = {"action": "fx-mix", "slot": _slot(values[1], 4), "value": _number(values[2], 0, 100) / 100}
    elif category == "fx" and len(values) == 4 and values[0] == "route":
        operation = {"action": "fx-route", "slot": _slot(values[1], 4),
                     "deck": deck_number(values[2]), "value": _on_off(values[3])}
    elif category == "record" and values == ["status"]:
        return f"Mixxx recording: {_recording_state(state().get('recording'))}"
    elif category == "record" and values in (["start"], ["stop"]):
        operation = {"action": f"record-{values[0]}"}
    else:
        raise ValueError("Use dj mixxx state [json], deck, mixer, fx, or record. See help dj.")

    result = request({"operation": "control", **operation})
    if category == "record":
        return f"Mixxx recording: {_recording_state(result.get('recording'))}"
    prefix = "Mixxx"
    deck = operation.get("deck")
    if isinstance(deck, int):
        prefix += f" deck {'ABCD'[deck - 1]}"
    action = operation["action"]
    if result.get("confirmed") is True:
        if action == "seek":
            return f"{prefix} seek confirmed."
        observed = result["observed"]
        if action in {"volume", "fx-mix"}:
            return f"{prefix} {action}: {observed * 100:g}%"
        if action in _MIXER_POSITIONS:
            return f"{prefix} {action}: {(observed + 1) * 50:g}%"
        if action in _DECK_SWITCHES | {"fx-route"}:
            return f"{prefix} {action}: {'on' if observed else 'off'}"
        return f"{prefix} {action}: {observed:g}"
    if result.get("confirmed") is False:
        return f"{prefix} {action} requested. Current control value: {result.get('observed')}."
    if result.get("submitted") is True:
        return f"{prefix} {action} submitted. Use dj mixxx state to see the resulting state."
    raise ValueError("Mixxx did not acknowledge the operation.")


def native_alias(words: list[str]) -> str | None:
    """Use the native companion when available, otherwise leave stock MIDI commands alone."""
    if not supports_controls():
        return None
    verb, *args = words
    if verb == "status" and not args:
        return command(["state"])
    if verb == "crossfader" and len(args) == 1:
        return command(["mixer", verb, *args])
    if verb in {"play", "pause", "cue"} and len(args) == 1:
        return command(["deck", args[0], "cue-button" if verb == "cue" else verb])
    if verb == "volume" and len(args) == 2:
        return command(["deck", args[0], verb, args[1]])
    return None
