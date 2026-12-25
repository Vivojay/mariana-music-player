"""Read-only views shared between the host and approved controller."""

import threading
from dataclasses import asdict
from math import isfinite
from time import monotonic

from . import studio_jobs, wavetables
from .fx_presets import CHOICES, CONTROLS, PRESET_GROUPS, UNITS
from .listening_xp import totals
from .mixxx_control import midi_feedback
from .mixxx_deck_controls import state

VIEWS = ("fx", "decks", "xp", "pulse", "presets", "tables")


def _bank_matches(lane, pads):
    from .pulse_rack import library, presets

    # Compare the points as well as the labels. A user can change a curve in place.
    layouts = library()["layouts"]
    candidates = [item[lane] for item in layouts]
    slots = list(presets(lane))
    candidates.extend(slots[i:i + 36] for i in range(0, len(slots), 36))
    return [n for n, bank in enumerate(candidates, 1) if bank == pads]


def studio_view(kind, fx, ledger):
    if kind == "tables":
        return {"families": {group: wavetables.names(group) for group in wavetables.FAMILIES},
                "frames": wavetables.FRAMES, "partials": wavetables.PARTIALS, "frameSize": wavetables.FRAME}
    if kind == "presets":
        from .pulse_rack import LANES, library, slug

        catalog = library()
        result = {lane: [{"name": group["name"],
                          "slots": [{"id": slug(s["name"]), "name": s["name"], "points": s["points"]}
                                    for s in group["slots"]]} for group in catalog["sections"][lane]]
                  for lane in LANES}
        # The six remaining banks are consecutive groups of the same 216 curves per lane.
        # Keep only one copy of each curve in the wire representation.
        return {**result, "factory": {"names": catalog["banks"], "layouts": catalog["layouts"]}}
    if kind == "xp":
        return totals(ledger, periods=True)
    if kind == "fx":
        with fx.lock:
            layers = [{"name": layer.name, "bypass": layer.bypass, "values": asdict(layer.rack)}
                      for layer in fx.layers]
            chain = getattr(fx.engine(), "monitor_effect", None)
            readings: dict[str, dict] = {}
            for i, before, after in getattr(chain, "peaks", ()):
                if isfinite(before) and isfinite(after):
                    readings[str(i)] = {"input": before, "output": after}
            for i, stage in getattr(chain, "processors", ()):
                if stage.multiband is not None and str(i) in readings:
                    reduction = [float(value) for value in stage.multiband.reduction]
                    if all(map(isfinite, reduction)):
                        readings[str(i)]["reduction"] = reduction
        return {"layers": layers, "racks": fx.rack_index() if hasattr(fx, "rack_index") else {}, "meters": readings, "choices": CHOICES, "controls": CONTROLS, "units": UNITS,
                "groups": {name: list(items) for name, items in PRESET_GROUPS.items()}}
    if kind == "pulse":
        from .pulse_rack import LANES, library, pad_version

        with fx.lock:
            editor = fx.pulse_request({"op": "editor"})["editor"]
        return {"banks": library()["banks"], "enabled": editor["enabled"], "knobs": editor["knobs"],
                "matches": {lane: _bank_matches(lane, editor["bank"][lane]) for lane in LANES},
                "padCurves": {lane: [pad["points"] for pad in editor["bank"][lane]] for lane in LANES},
                "padVersions": {lane: pad_version(editor["bank"][lane][editor["knobs"][lane + "Slot"]])
                                for lane in LANES},
                "curves": {lane: editor["bank"][lane][editor["knobs"][lane + "Slot"]]["points"]
                           for lane in LANES},
                "pads": {lane: [pad["name"] for pad in editor["bank"][lane]] for lane in LANES}}
    if kind == "decks":
        job = studio_jobs.mixxx
        if job.active():
            return {"decks": [], "setup": "running", **job.activity()}
        generation = job.thread
        snapshot = _bridge.read(generation)
        setup = job.status()
        if job.thread is not generation or setup in ("running", "waiting"):
            return {"decks": [], "setup": setup}
        if snapshot is None:
            return {"decks": [], "setup": setup, "probing": True}
        if not snapshot["decks"] and (feedback := midi_feedback()):
            return {"decks": [], "setup": setup, "midi": feedback}
        return {**snapshot, "setup": setup}
    raise ValueError("Unknown studio view.")


def _public_decks(snapshot=None):
    decks = []
    for row in (state() if snapshot is None else snapshot)["decks"][:4]:
        if type(row.get("deck")) is not int or row["deck"] not in range(1, 5):
            continue
        # deckSnapshot() publishes the play flag as a bool and native ControlObjects as doubles.
        item = {k: row.get(k) == 1 for k in ("track_loaded", "playing", "loop_enabled")}
        item.update({k: row[k] == 1 for k in ("mute", "pfl", "keylock", "quantize", "slip")
                     if row.get(k) in (0, 1)})
        stats: dict = {k: v for k in ("bpm", "duration", "playposition", "volume", "deck")
                       if type(v := row.get(k)) in (int, float) and isfinite(v)}
        for name, minimum, maximum in (("gain", 0, 4), ("rate", 0.5, 2), ("pitch", -3, 3)):
            value = row.get(name)
            if type(value) in (int, float) and minimum <= value <= maximum:
                stats[name] = value
        bands = row.get("eq")
        if isinstance(bands, list) and len(bands) == 3 and all(type(v) in (int, float) and 0 <= v <= 4 for v in bands):
            stats["eq"] = bands
        cues = row.get("hotcues")
        if isinstance(cues, list):
            # Slot availability only. No host positions, labels or imported track information.
            active = {c["slot"] for c in cues[:8] if isinstance(c, dict) and type(c.get("slot")) is int
                      and 1 <= c["slot"] <= 8 and type(c.get("status")) in (float, int) and c["status"] in (1, 2)}
            if active:
                stats["cueSlots"] = sorted(active)
        decks.append({**item, **stats})
    return decks


def _control_value(value: object, lower: int, upper: int) -> float | int | None:
    """Accept only bridge JSON numbers in range, including zero but excluding boolean flags."""
    if type(value) is int or type(value) is float:
        return value if lower <= value <= upper else None
    return None


def _public_mixer(snapshot, decks):
    """Publish only the native bridge's known numeric controls and available routing."""
    mixer: dict = {}
    for name, lower, upper in (("main_gain", 0, 5), ("headphone_gain", 0, 5), ("crossfader", -1, 1),
                               ("headphone_mix", -1, 1), ("main_meter", 0, 1)):
        value = _control_value(snapshot.get(name), lower, upper)
        if value is not None:
            mixer[name] = value
    if snapshot.get("main_clipping") in (0, 1):
        mixer["main_clipping"] = snapshot["main_clipping"] == 1
    recording = snapshot.get("recording")
    if type(recording) in (int, float) and recording in (0, 1, 2):
        mixer["recording"] = ("stopped", "starting", "active")[int(recording)]
    units = {}
    effects = snapshot.get("effects")
    available = {d["deck"] for d in decks}
    for unit in (effects[:4] if isinstance(effects, list) else ()):
        if not isinstance(unit, dict) or type(slot := unit.get("unit")) is not int or not 1 <= slot <= 4:
            continue
        entry: dict = {"unit": slot}
        wet = _control_value(unit.get("mix"), 0, 1)
        if wet is not None:
            entry["mix"] = wet
        routes = unit.get("decks")
        if isinstance(routes, list):
            flags = {str(i): flag == 1 for i, flag in enumerate(routes[:4], 1) if i in available and flag in (0, 1)}
            if flags:
                entry["routes"] = flags
        if len(entry) > 1:
            units[slot] = entry
    if units:
        mixer["effects"] = list(units.values())
    return mixer


class _DeckRead(threading.Event):
    """One bounded request, shared by the host and any overlapping controller reads."""

    def __init__(self, generation):
        super().__init__()
        self.generation = generation
        self.snapshot: dict = {"decks": []}
        self.completed = 0.0


class _DeckProbe:
    """Bound waits on both surfaces and share one socket probe across overlapping polls."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ready: _DeckRead | None = None

    def _poll(self, ready: _DeckRead):
        try:
            source = state()
            decks = _public_decks(source)
            snapshot: dict = {"decks": decks}
            if decks and (mixer := _public_mixer(source, decks)):
                snapshot["mixer"] = mixer
            ready.snapshot = snapshot
        except (ValueError, OSError, OverflowError, TypeError, KeyError, RecursionError, AttributeError):
            # No private bridge details in an unavailable view.
            pass
        finally:
            with self.lock:
                ready.completed = monotonic()
                ready.set()

    def read(self, generation, wait=0.04):
        with self.lock:
            ready = self.ready
            if ready is None or ready.is_set():
                # A previously slow reply can be collected on the next two-second UI tick.
                if ready and ready.generation is generation and monotonic() - ready.completed <= 2.5:
                    self.ready = None
                    return ready.snapshot
                ready = _DeckRead(generation)
                worker = threading.Thread(target=self._poll, args=(ready,), daemon=True, name="mixxx-view")
                worker.start()
                self.ready = ready
        if ready.generation is generation and ready.wait(wait):
            with self.lock:
                if self.ready is ready:
                    self.ready = None
                # Other waiters already own a reference to this exact read.
                return ready.snapshot
        return None


_bridge = _DeckProbe()
