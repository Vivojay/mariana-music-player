"""Shared native FX state. EffectStudio serializes commands and editor requests here."""
from __future__ import annotations

import hashlib
import json
import random
import re
import tempfile
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from .pulse import validate_controls, validate_points

LANES = ("time", "volume")
HELP = """fx pulse on | off | toggle | status | meters | open | close | align
fx pulse banks | bank 1–15 [time|volume] | combine TIME_BANK VOLUME_BANK | undo-bank
fx pulse copy|swap time|volume|both SOURCE_PAD TARGET_PAD
fx pulse find time|volume FILTER | assign LANE TARGET bank-N-pad-N
fx pulse curve LANE PAD | point LANE PAD INDEX|add POSITION VALUE line|smooth|hold|in|out
fx pulse remove LANE PAD INDEX | steps LANE PAD VALUE VALUE ... (2–16)
fx pulse transform LANE PAD invert|repeat|flatten
Position and volume use 0–100 percent. Time delay uses 0–8 beats.
fx pulse randomize [time|volume] | hybridize [time|volume]
fx pulse time PAD | volume PAD | pair TIME_PAD VOLUME_PAD (1–36) | pads [time|volume]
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


def factory_slots(lane):
    data = library()
    layout_count = len(data["layouts"])
    pool = list(presets(lane))
    for index, name in enumerate(data["banks"]):
        start = (index - layout_count) * 36
        slots = data["layouts"][index][lane] if start < 0 else pool[start:start + 36]
        for number, slot in enumerate(slots, 1):
            yield f"bank-{index + 1}-pad-{number}", name, slot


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


def pad_version(slot):
    # An editor can change the curve without changing the selected pad number.
    data = json.dumps(slot, sort_keys=True, separators=(",", ":")).encode()
    return "v-" + hashlib.sha256(data).hexdigest()[:16]


def _edit_points(action, lane, slot, args):
    points = deepcopy(slot["points"])
    scale = 100 if lane == "volume" else 1
    if action == "steps" and 2 <= len(args) <= 16:
        points = [[i / len(args), float(value) / scale, "hold"] for i, value in enumerate(args)]
        points.append([1, points[-1][1], "hold"])
    elif action == "point" and len(args) == 4:
        key, position, value, mode = args
        item = [float(position) / 100, float(value) / scale, mode]
        if key == "add":
            points.append(item)
            points.sort(key=lambda p: p[0])
        elif key.isdecimal() and 1 <= int(key) <= len(points):
            points[int(key) - 1] = item
        else:
            raise ValueError("Use a listed point number or add.")
    elif action == "remove" and len(args) == 1:
        if not args[0].isdecimal() or not 1 < int(args[0]) < len(points):
            raise ValueError("Only interior points can be removed.")
        points.pop(int(args[0]) - 1)
    elif action == "transform" and args == ["invert"]:
        top = 1 if lane == "volume" else max(p[1] for p in points)
        points = [[x, top - y, mode] for x, y, mode in points]
    elif action == "transform" and args == ["repeat"]:
        if points[-2][2] != "hold" and points[0][1] != points[-1][1]:
            raise ValueError("Match the endpoints or hold the final segment before doubling.")
        endpoint = points[-1]
        points = [[(i + x) / 2, y, mode] for i in (0, 1) for x, y, mode in points[:-1]]
        points.append(endpoint)
    elif action == "transform" and args == ["flatten"]:
        points = [[x, int(lane == "volume"), "line"] for x in (0, 1)]
    else:
        raise ValueError("Invalid Pulse curve edit. Use fx pulse help.")
    validate_points(points, 8 if lane == "time" else 1)
    return points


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
        if action == "banks" and not args:
            return "\n".join(f"{i}. {name}" for i, name in enumerate(library()["banks"], 1))
        if action == "find" and len(args) >= 2 and args[0] in LANES:
            query = slug(" ".join(args[1:]))
            found = [f"{code} · {name} / {slot['name']}" for code, name, slot in factory_slots(args[0])
                     if query and query in slug(name + " " + slot["name"] + " " + code)]
            return "\n".join(found) or "No matching Pulse pads."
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
        if action in {"curve", "steps", "point", "remove", "transform"} and len(args) >= 2 and args[0] in LANES:
            lane, number, *values = args
            index = pad(number)
            slot = bank[lane][index]
            if action == "curve" and not values:
                unit = " beats" if lane == "time" else "%"
                scale = 1 if lane == "time" else 100
                rows = [f"{i}. {x * 100:g}% · {y * scale:g}{unit} · {mode}"
                        for i, (x, y, mode) in enumerate(slot["points"], 1)]
                return "\n".join([slot["name"] + " · " + pad_version(slot), *rows])
            if (values and values[0].startswith("v-")
                    and (values.pop(0) != pad_version(slot) or k[lane + "Slot"] != index)):
                raise ValueError("The selected pad changed. Refresh Pulse before editing.")
            points = _edit_points(action, lane, slot, values)
            if points == slot["points"]:
                if k[lane + "Slot"] != index:
                    k[lane + "Slot"] = index
                    self._apply(enabled, k, bank)
                return self.status()
            updated = bank.copy()
            updated[lane] = bank[lane].copy()
            updated[lane][index] = {"name": f"Custom {lane} {index + 1}", "points": points}
            check_bank(updated)
            k[lane + "Slot"] = index
            self._apply(enabled, k, updated)
            self._previous_bank = bank
            return self.status()
        if action in ("copy", "swap"):
            if len(args) != 3 or args[0] not in (*LANES, "both"):
                raise ValueError("Use fx pulse copy|swap time|volume|both SOURCE_PAD TARGET_PAD.")
            source, target = pad(args[1]), pad(args[2])
            updated = bank.copy()
            for lane in LANES if args[0] == "both" else (args[0],):
                slots = updated[lane] = bank[lane].copy()
                slots[target] = deepcopy(bank[lane][source])
                if action == "swap":
                    slots[source] = deepcopy(bank[lane][target])
            if updated != bank:
                check_bank(updated)
                self._apply(enabled, k, updated)
                self._previous_bank = bank
            return self.status()
        if action in ("bank", "combine"):
            catalog = library()
            valid = {str(i + 1) for i in range(len(catalog["banks"]))}
            if action == "combine":
                if len(args) != 2 or any(number not in valid for number in args):
                    raise ValueError("Use fx pulse combine TIME_BANK VOLUME_BANK with numbers 1–15.")
                sources = dict(zip(LANES, args, strict=True))
            else:
                if (len(args) not in (1, 2) or args[0] not in valid
                        or (len(args) == 2 and args[1] not in LANES)):
                    raise ValueError("Use fx pulse bank 1–15 [time|volume].")
                sources = dict.fromkeys(args[1:] or LANES, args[0])
            previous = bank
            bank = bank.copy()
            layouts = catalog["layouts"]
            for lane, number in sources.items():
                index = int(number) - 1
                start = (index - len(layouts)) * 36
                bank[lane] = deepcopy(layouts[index][lane] if start < 0 else list(presets(lane))[start:start + 36])
            if bank != previous:
                check_bank(bank)
                self._apply(enabled, k, bank)
                self._previous_bank = previous
            names = " / ".join(catalog["banks"][int(number) - 1] for number in (args if action == "combine" else args[:1]))
            return "Pulse bank " + names + " · fx pulse undo-bank to restore"
        if action in ("randomize", "hybridize") and (not args or (len(args) == 1 and args[0] in LANES)):
            previous = bank
            bank = bank.copy()
            for lane in (args or LANES):
                pool = list(presets(lane))
                indices = range(36) if action == "randomize" else range(1, 36, 2)
                bank[lane] = bank[lane].copy()
                for index, slot in zip(indices, random.sample(pool, len(indices)), strict=True):
                    bank[lane][index] = deepcopy(slot)
            check_bank(bank)
            self._apply(enabled, k, bank)
            self._previous_bank = previous
            return "Pulse bank changed · fx pulse undo-bank to restore"
        if action == "undo-bank" and not args:
            previous = getattr(self, "_previous_bank", None)
            if previous is None:
                raise ValueError("No bank switch to undo.")
            self._apply(enabled, k, previous)
            self._previous_bank = bank
            return "Pulse bank restored."
        if action in ("on", "toggle") and not args:
            enabled = action == "on" or not enabled
        elif action == "pair" and len(args) == 2:
            k["timeSlot"], k["volumeSlot"] = pad(args[0]), pad(args[1])
        elif action in LANES and len(args) == 1:
            k[action + "Slot"] = pad(args[0])
        elif action == "assign" and len(args) >= 3 and args[0] in LANES:
            lane, number, *name = args
            index, key = pad(number), slug(" ".join(name))
            preset = next((s for s in presets(lane) if slug(s["name"]) == key), None)
            if preset is None:
                preset = next((s for code, _, s in factory_slots(lane) if code == key), None)
            if preset is None:
                raise ValueError(f"Unknown preset. Use fx pulse presets {lane}.")
            if bank[lane][index] != preset:
                previous = bank
                bank = bank.copy()
                bank[lane] = bank[lane].copy()
                bank[lane][index] = deepcopy(preset)
                check_bank(bank)
                k[lane + "Slot"] = index
                self._apply(enabled, k, bank)
                self._previous_bank = previous
                return self.status()
            if k[lane + "Slot"] == index:
                return self.status()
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
