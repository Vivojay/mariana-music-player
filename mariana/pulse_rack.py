"""Shared native FX state. EffectStudio serializes commands and editor requests here."""
from __future__ import annotations

import json
import re
import tempfile
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from .pulse import validate_controls, validate_points

LANES = ("time", "volume")
HELP = """fx pulse on | off | toggle | status | meters | open | close | align
fx pulse time PAD | volume PAD (1–36) | pads [time|volume]
fx pulse presets [time|volume] [FILTER] | assign time|volume PAD PRESET
fx pulse bpm 40–240 | beats 1|2|4|8 | sync now|beat|bar | mix time|volume 0–100
fx pulse set attack 0–500 | release 0–1000 (ms) | phase -4–4 (beats) | tension -100–100
fx pulse set declick|dc|hq|compensate on|off
fx save NAME and fx load NAME include Pulse. fx off bypasses the whole monitor rack."""


@lru_cache(maxsize=1)
def library():
    return json.loads(Path(__file__).with_name("pulse_presets.json").read_text(encoding="utf-8"))


def presets(lane):
    for section in library()["sections"][lane]:
        yield from section["slots"]


def slug(name):
    return re.sub("[^a-z0-9]+", "-", name.casefold().replace("×", "x")).strip("-")


def check_bank(bank):
    if type(bank) is not dict or set(bank) != set(LANES):
        raise ValueError("Invalid Pulse bank.")
    for lane in LANES:
        slots = bank[lane]
        if type(slots) is not list or len(slots) != 36:
            raise ValueError("Expected 36 pads per lane.")
        for slot in slots:
            if (type(slot) is not dict or set(slot) != {"name", "points"}
                    or type(slot["name"]) is not str or len(slot["name"]) > 40
                    or re.search(r"[\x00-\x1f\x7f-\x9f]", slot["name"])
                    or len(slot["name"].encode("utf-16-le")) > 80):
                raise ValueError("Invalid Pulse pad.")
            validate_points(slot["points"], 8 if lane == "time" else 1)
    if len(json.dumps(bank, ensure_ascii=False, separators=(",", ":")).encode()) > 390000:
        raise ValueError("Pulse bank is too large.")


def configuration(bank, knobs, hold=False, scratch=0):
    if type(knobs) is not dict or knobs.keys() != library()["knobs"].keys():
        raise ValueError("Invalid Pulse controls.")
    config = dict(knobs, hold=hold, scratch=scratch, time=None, volume=None)
    validate_controls(config)
    for lane in LANES:
        config[lane] = bank[lane][knobs[lane + "Slot"]]["points"]
    return config


def validate_snapshot(data):
    if (type(data) is not dict or set(data) != {"version", "enabled", "bank", "knobs"}
            or data["version"] != 1 or type(data["enabled"]) is not bool):
        raise ValueError("Invalid Pulse rack.")
    check_bank(data["bank"])
    configuration(data["bank"], data["knobs"])


def pad(text):
    if not re.fullmatch(r"0?[1-9]|[12][0-9]|3[0-6]", text):
        raise ValueError("Choose a Pulse pad from 1 to 36.")
    return int(text) - 1


class PulseRack:
    def __init__(self, engine, directory, notify=None):
        self.engine = engine
        self.notify = notify or (lambda view: False)
        self.path = directory / "pulse" / "state.json"
        self.revision = 0
        self.fresh = True
        self.dirty = False
        self.warning = ""
        self._processor = None
        self.bank: dict[str, list[dict]] | None = None

    def _init(self):
        if self.bank is not None:
            return
        try:
            if self.path.stat().st_size > 512000:
                raise ValueError
            data = json.loads(self.path.read_text(encoding="utf-8"))
            validate_snapshot(data)
            self.knobs, self.bank = data["knobs"], data["bank"]
            self.fresh = False
            return
        except FileNotFoundError:
            pass
        except (ValueError, OSError, RecursionError, OverflowError):
            self.warning = "Could not read saved Pulse settings."
            self.fresh = False
        self.knobs = library()["knobs"].copy()
        self.bank = {lane: list(presets(lane))[:36] for lane in LANES}

    def _active_bank(self) -> dict[str, list[dict]]:
        if self.bank is None:
            raise ValueError("Pulse bank has not been initialized.")
        return self.bank

    def processor(self):
        current = getattr(self.engine(), "pulse", None)
        if current is None:
            raise ValueError("Pulse FX needs the native Mariana playback engine.")
        if current is not self._processor:
            self._init()
            if self._processor is not None and self._processor.status()["enabled"]:
                current.control({"set": configuration(self.bank, self.knobs)})
            self._processor = current
        return current

    def snapshot(self):
        return {"version": 1, "enabled": self.processor().status()["enabled"], "bank": self.bank, "knobs": self.knobs}

    def persist(self):
        if not self.dirty:
            return
        try:
            # Cold starts always bypass audio. Only an explicit rack load restores enablement.
            data = {"version": 1, "enabled": False, "bank": self.bank, "knobs": self.knobs}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.path.parent) as tmp:
                stage = Path(tmp) / "state.json"
                stage.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                stage.replace(self.path)
            self.dirty = False
            self.warning = ""
        except OSError:
            self.warning = "Pulse changes are active but could not be saved."

    def _apply(self, enabled, knobs, bank, *, hold=False, scratch=0, external=True):
        if type(enabled) is not bool:
            raise ValueError("Expected Pulse on or off.")
        config = configuration(bank, knobs, hold, scratch)
        processor = self.processor()
        if enabled:
            processor.control({"set": config})
        elif processor.status()["enabled"]:
            processor.control({"op": "off"})
        self.dirty |= bank is not self.bank or knobs != self.knobs
        self.bank, self.knobs, self.fresh = bank, knobs, False
        if external:
            self._changed()

    def _changed(self):
        # Invalidate any old slider edit already queued by the renderer.
        self.revision += 1
        self.persist()
        self.notify("changed")

    def load(self, data):
        if data is None:  # Earlier racks contain only monitor layers.
            self.off()
            return
        validate_snapshot(data)
        self._apply(data["enabled"], data["knobs"], data["bank"])

    def off(self):
        self.processor().control({"op": "off"})
        self._changed()

    def request(self, data):
        processor = self.processor()
        if set(data) == {"edit"}:
            edit = data["edit"]
            keys = {"revision", "knobs", "enabled", "hold", "scratch"}
            if (type(edit) is not dict or set(edit) not in (keys, keys | {"bank"})
                    or type(edit["revision"]) is not int):
                raise ValueError("Invalid editor request.")
            if edit["revision"] != self.revision:
                return self.request({"op": "editor"})
            if "bank" in edit:
                check_bank(edit["bank"])
            self._apply(edit["enabled"], edit["knobs"], edit.get("bank", self.bank),
                        hold=edit["hold"], scratch=edit["scratch"], external=False)
        elif data == {"op": "editor"}:
            return dict(processor.status(), revision=self.revision, fresh=self.fresh,
                        editor=deepcopy(self.snapshot()), warning=self.warning)
        elif data == {"op": "persist"}:
            self.persist()
        elif data == {"op": "off"}:
            self.off()
        elif set(data) in ({"op"}, {"midi"}):
            result = processor.control(data)
            if "alignment" in result:
                self.knobs = dict(self.knobs, phase=result["alignment"])
                self.dirty = True
                self.persist()
            return dict(result, revision=self.revision)
        else:
            raise ValueError("Unknown Pulse request.")
        return dict(processor.status(), revision=self.revision, warning=self.warning)

    def status(self, *, details=False):
        m = self.processor().status()
        k, bank = self.knobs, self._active_bank()
        state = "faulted" if m["fault"] else "on" if m["enabled"] else "off"
        parts = [f"Pulse FX {state}" + (" (queued)" if m["pending"] else ""),
                 f"{k['bpm']:g} BPM", f"{k['beats']} beats", f"sync {k['sync']}"]
        for lane in LANES:
            i = k[lane + "Slot"]
            parts.append(f"{lane} {i+1} {bank[lane][i]['name']} {k[lane+'Mix']:.0%}")
        if "input" in m:
            parts.append(f"peaks {m['input']:.2f} → {m['output']:.2f}")
        if details:
            parts.extend((f"phase {k['phase']:g}", f"attack {k['attack']:g} ms",
                          f"release {k['release']:g} ms", f"tension {k['tension']:.0%}"))
            parts.extend(f"{key} {'on' if k[key] else 'off'}" for key in ("declick", "dc", "hq", "compensate"))
        if self.warning:
            parts.append(self.warning)
        return " · ".join(parts)

    def _list(self, action, args):
        lanes = [args.pop(0)] if args and args[0] in LANES else LANES
        query = slug(" ".join(args))
        rows = []
        for lane in lanes:
            if action == "pads":
                rows.append(lane + ": " + " · ".join(f"{i}. {slot['name']}" for i, slot in enumerate(self._active_bank()[lane], 1)))
            else:
                for group in library()["sections"][lane]:
                    names = [slug(slot["name"]) for slot in group["slots"]
                             if query in slug(group["name"] + " " + slot["name"])]
                    if names:
                        rows.append(f"{lane} / {group['name']}: " + " · ".join(names))
        return "\n".join(rows) or "No matching Pulse presets."

    def command(self, words):
        action, *args = [w.casefold() for w in words] or ["status"]
        if action in ("help", "?"):
            return HELP
        if action in ("open", "close") and not args:
            if not self.notify(action):
                return "The editor requires Electron. Use fx pulse help for console controls."
            return "Pulse FX editor " + ("opened." if action == "open" else "closed.")
        if action == "presets":
            return self._list(action, args)
        processor = self.processor()
        if action in ("status", "meters") and not args:
            return self.status(details=action == "status")
        if action == "pads" and (not args or (len(args) == 1 and args[0] in LANES)):
            return self._list(action, args)
        if action in ("off", "bypass") and not args:
            self.off()
            return self.status()
        if action == "align" and not args:
            if "alignment" not in self.request({"op": "align"}):
                return "Enable Pulse and play audio before aligning."
            self._changed()
            return self.status()
        enabled = processor.status()["enabled"]
        k, bank = self.knobs.copy(), self._active_bank()
        if action in ("on", "toggle") and not args:
            enabled = action == "on" or not enabled
        elif action in LANES and len(args) == 1:
            k[action + "Slot"] = pad(args[0])
        elif action == "assign" and len(args) >= 3 and args[0] in LANES:
            lane, number, *name = args
            index, key = pad(number), slug(" ".join(name))
            preset = next((s for s in presets(lane) if slug(s["name"]) == key), None)
            if preset is None:
                raise ValueError(f"Unknown preset. Use fx pulse presets {lane}.")
            bank = bank.copy()
            bank[lane] = bank[lane].copy()
            bank[lane][index] = preset
            k[lane + "Slot"] = index
        elif action in ("bpm", "beats", "sync") and len(args) == 1:
            k[action] = {"bpm": float, "beats": int, "sync": str}[action](args[0])
        elif action == "mix" and len(args) == 2 and args[0] in LANES:
            k[args[0] + "Mix"] = float(args[1]) / 100
        elif action == "set" and len(args) == 2:
            key, value = args
            if key in ("attack", "release", "phase", "tension"):
                k[key] = float(value) / (100 if key == "tension" else 1)
            elif key in ("declick", "dc", "hq", "compensate") and value in ("on", "off"):
                k[key] = value == "on"
            else:
                raise ValueError("Unknown control or switch. Use fx pulse help.")
        else:
            raise ValueError("Unknown Pulse command. Use fx pulse help.")
        self._apply(enabled, k, bank)
        return self.status(details=action == "set")
