"""Pulse FX. Stereo monitor insert with a causal two-bar history and dual tempo envelopes."""
from __future__ import annotations

import importlib
import math
import time
from contextlib import suppress
from dataclasses import dataclass
from itertools import pairwise

import numpy as np

_TABLE = 8192
_BLOCK = 4096


def _number(value, low, high):
    if type(value) not in (float, int) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("Out-of-range pulse control")
    return float(value)


def validate_points(points, maximum):
    if not isinstance(points, list) or not 2 <= len(points) <= 129:
        raise ValueError("Invalid envelope size")
    last = -1
    for row in points:
        if not isinstance(row, list) or len(row) != 3 or row[2] not in ("line", "hold", "smooth", "in", "out"):
            raise ValueError("Invalid envelope point")
        x = _number(row[0], 0, 1)
        _number(row[1], 0, maximum)
        if x - last < .0001:
            raise ValueError("Envelope points must be ordered")
        last = x
    if points[0][0] != 0 or last != 1:
        raise ValueError("Incomplete envelope")


def _curve(points, maximum):
    validate_points(points, maximum)
    # Compile once on the control thread. No Python loop over audio frames.
    table = np.empty(_TABLE + 1, dtype=np.float64)
    table[-1] = points[-1][1]
    jumps = []
    for left, right in pairwise(points):
        start, end = (math.ceil(p[0] * _TABLE) for p in (left, right))
        t = (np.arange(start, end) / _TABLE - left[0]) / (right[0] - left[0])
        mode = left[2]
        if mode == "smooth":
            t = t * t * (3 - 2 * t)
        elif mode == "in":
            t = t * t
        elif mode == "out":
            t = t * (2 - t)
        elif mode == "hold":
            t = 0
            jumps.append(end - 1)
        table[start:end] = left[1] + (right[1] - left[1]) * t
    slopes = np.diff(table)
    slopes[jumps] = 0
    return np.stack((table[:-1], slopes))


@dataclass(frozen=True, slots=True, eq=False)
class Plan:
    values: dict
    delay: np.ndarray
    gain: np.ndarray
    spb: float
    grid: int


def validate_controls(config):
    if type(config) is not dict:
        raise ValueError("Missing settings")
    ranges = {"bpm": (40, 240), "phase": (-4, 4), "timeMix": (0, 1), "volumeMix": (0, 1),
              "attack": (0, 500), "release": (0, 1000), "tension": (-1, 1), "scratch": (0, 8)}
    flags = {"hold", "declick", "dc", "hq", "compensate"}
    if set(config) != set(ranges) | flags | {"time", "volume", "timeSlot", "volumeSlot", "sync", "beats"}:
        raise ValueError("Unexpected settings")
    for k, span in ranges.items():
        _number(config[k], *span)
    if any(type(config[k]) is not bool for k in flags):
        raise ValueError("Invalid switch")
    for k in ("timeSlot", "volumeSlot"):
        if type(config[k]) is not int or not 0 <= config[k] < 36:
            raise ValueError("Invalid slot")
    if type(config["beats"]) is not int or config["beats"] not in (1, 2, 4, 8):
        raise ValueError("Invalid cycle")
    if config["sync"] not in ("now", "beat", "bar"):
        raise ValueError("Invalid sync")


def compile_plan(config, rate):
    validate_controls(config)
    delay = _curve(config["time"], 8)
    gain = _curve(config["volume"], 1)
    return Plan(config.copy(), delay, gain, rate * 60 / config["bpm"], {"now": 0, "beat": 1, "bar": 4}[config["sync"]])


def _slew(values, last, attack, release, rate):
    if not attack and not release:
        return values
    steps = np.arange(1, len(values) + 1, dtype=float)
    if attack:
        up = steps * (1000 / (rate * attack))
        values = np.minimum(np.minimum.accumulate(values - up), last) + up
    if release:
        down = steps * (1000 / (rate * release))
        values = np.maximum(np.maximum.accumulate(values + down), last) - down
    return values


class Pulse:
    """One writer publishes immutable plans. The audio callback exclusively owns DSP state."""
    def __init__(self, rate=48000):
        self.rate = rate
        self.target = self.active = None
        self._stamp = None
        self._ring = None
        self._fault = False
        self._meter = {}
        self._touch_time = 0.0
        self._epoch = 0
        self._midi = None
        self._queued = None

    def control(self, data):
        if not isinstance(data, dict):
            raise ValueError("Invalid action")
        if data == {"op": "ports"} or set(data) == {"midi"}:
            return self._port(data.get("midi", "list"))
        if data == {"op": "align"}:
            target = self.target
            if target is None or self.active is None:
                return self.status()
            offset = round((self._position / target.spb + 4) % 8 - 4, 5)
            aligned = Plan(dict(target.values, phase=offset), target.delay, target.gain, target.spb, target.grid)
            self.target = aligned
            return dict(self.status(), alignment=offset)
        if set(data) == {"set"}:
            plan = compile_plan(data["set"], self.rate)
            if self._ring is None:
                self._ring = np.zeros((self.rate * 12 + _BLOCK + 16, 2), dtype=np.float32)
                self._loop = np.zeros((self.rate * 6 + 2, 2), dtype=np.float32)
            self._fault = False
            self._touch_time = time.monotonic()
            self.target = plan
        elif data == {"op": "off"}:
            self.target = None
            self._epoch += 1
            self._fault = False
        elif data == {"op": "keep"}:
            self._touch_time = time.monotonic()
        elif data != {"op": "status"}:
            raise ValueError("Unknown action")
        result = self.status()
        if self._midi is not None and data.get("op") in ("status", "keep"):
            notes = []
            try:
                for _ in range(64):
                    event = self._midi.get_message()
                    if not event:
                        break
                    msg = event[0]
                    if len(msg) == 3 and msg[0] & 240 == 144 and msg[2] and 24 <= msg[1] < 96:
                        notes.append(msg[1])
            except Exception:
                self.close()
                result["midiError"] = True
            result["notes"] = notes
        return result

    def close(self):
        port, self._midi = self._midi, None
        if port is not None:
            with suppress(Exception):
                port.close_port()

    def _port(self, choice):
        if type(choice) is int and choice == -1:
            self.close()
            return self.status()
        try:
            rtmidi = importlib.import_module("rtmidi")
            port = rtmidi.MidiIn()
            names = [str(name)[:96] for name in port.get_ports()[:32]]
            if choice == "list":
                return dict(self.status(), ports=names)
            if type(choice) is not int or not 0 <= choice < len(names):
                raise ValueError("Unknown MIDI input")
            self.close()
            port.ignore_types(sysex=True, timing=True, active_sense=True)
            port.open_port(choice)
            self._midi = port
            return self.status()
        except Exception:
            return dict(self.status(), midiError=True)

    def status(self):
        target = self.target
        return {"enabled": target is not None, "fault": self._fault,
                "pending": target is not None and self.active is not target,
                **(self._meter if target is not None else {})}

    def _reset(self, stamp, position):
        self._stamp = stamp
        self._written = 0
        self._position = max(0, round(position * self.rate))
        self._last_delay = 0.0
        self._last_gain = 1.0
        self._held = self._held_at = 0
        self._queued = None
        self.active = None
        self._tail = np.zeros(2)
        self._bias = np.zeros(2)
        self._fade = 0

    def render(self, samples, stamp, position=0.0):
        target = self.target
        if target is None:
            self.active = self._stamp = None
            return samples
        try:
            key = (stamp, self._epoch)
            if key != self._stamp:
                self._reset(key, position)
            pending = self._queued
            if self.active is not target and (pending is None or pending[0] is not target):
                c = target.values
                changed = self.active and any(self.active.values[k] != c[k] for k in ("timeSlot", "volumeSlot"))
                when = self._position
                if changed and target.grid:
                    beat = self._position / target.spb - c["phase"]
                    when = round((math.ceil(beat / target.grid - 1e-8) * target.grid + c["phase"]) * target.spb)
                self._queued = (target, when)
            start = 0
            parts = []
            while start < len(samples):
                if self._queued and self._position >= self._queued[1]:
                    self.active, self._queued = self._queued[0], None
                n = min(_BLOCK, len(samples) - start)
                if self._queued:
                    n = min(n, self._queued[1] - self._position)
                parts.append(self._block(samples[start:start+n], self.active))
                start += n
                self._position += n
            return parts[0] if len(parts) == 1 else np.concatenate(parts)
        except Exception:
            # No exception may escape into PortAudio. Bypass until explicitly re-enabled.
            self.target = self.active = self._stamp = None
            self._fault = True
            return samples

    def _read(self, buf, address, now, hq):
        base = np.floor(address).astype(np.int64)
        fraction = address - base
        size = len(buf)
        if not hq:
            left = buf[base % size]
            return left + (buf[(base + 1) % size] - left) * fraction[:, None]
        # Windowed sinc, eight taps. Clamp at the live write head.
        taps = np.arange(-3, 5)
        positions = np.clip(base[:, None] + taps, max(0, self._written - (size - _BLOCK)), now[:, None])
        distance = fraction[:, None] - taps
        weights = np.sinc(distance) * np.sinc(distance * .25)
        weights /= weights.sum(axis=1, keepdims=True)
        return np.einsum("ij,ijk->ik", weights, buf[positions % size])

    def _block(self, dry, plan):
        c, spb = plan.values, plan.spb
        n, start, ring = len(dry), self._written, self._ring
        if ring is None:
            raise RuntimeError("Pulse history is unavailable")
        now = start + np.arange(n)
        ring[now % len(ring)] = dry
        beat = (self._position + np.arange(n)) / spb - c["phase"]
        phase = (beat / c["beats"]) % 1
        address_grid = phase * _TABLE
        indexes = address_grid.astype(np.int64) % _TABLE
        fraction = address_grid - np.floor(address_grid)
        shift = round(c["attack"] * .0005 * self.rate / spb / c["beats"] * _TABLE) if c["compensate"] else 0
        live = time.monotonic() - self._touch_time < 2
        scratch = c["scratch"] if live else 0
        offsets = (indexes + shift) % _TABLE
        lag = np.minimum(8, plan.delay[0, offsets] + plan.delay[1, offsets] * fraction + scratch) * spb
        available = lag <= now
        address = np.where(available, now - lag, now)
        wet = self._read(ring, address, now, c["hq"])
        bar = round(spb * 4)
        was_held = self._held
        if c["hold"] and live and not self._held and start >= bar:
            self._held, self._held_at = bar, start
            self._loop[:bar] = ring[np.arange(start - bar, start) % len(ring)]
        if not live or not c["hold"]:
            self._held = 0
        if self._held:
            wet = self._loop[(now - self._held_at) % self._held]
        values = plan.gain[0, indexes] + plan.gain[1, indexes] * fraction
        if c["tension"]:
            values = np.clip(values, 0, 1) ** (2.0 ** (2 * c["tension"]))
        gain = _slew(values, self._last_gain, c["attack"], c["release"], self.rate)
        out = dry + (wet - dry) * c["timeMix"]
        out *= (1.0 + (gain - 1.0) * c["volumeMix"])[:, None]
        used = now - address
        if c["declick"]:
            jumps = np.abs(np.diff(used, prepend=self._last_delay)) > max(16, self.rate * .0008)
            jumps |= np.abs(np.diff(gain, prepend=self._last_gain)) > .15
            if self._held:
                jumps |= (now - self._held_at) % self._held == 0
            if was_held != self._held:
                jumps[0] = True
            ramp = max(1, round(.003 * self.rate))
            if self._fade:
                count = min(self._fade, n)
                mix = 1 + (np.arange(count)[:, None] - self._fade) / ramp
                out[:count] = self._anchor + (out[:count] - self._anchor) * mix
                self._fade -= count
            for edge in np.flatnonzero(jumps)[:64]:
                edge = int(edge)
                self._fade = ramp
                self._anchor = out[edge-1].copy() if edge else self._tail
                count = min(ramp, n-edge)
                mix = np.arange(count)[:, None] / ramp
                out[edge:edge+count] = self._anchor + (out[edge:edge+count] - self._anchor) * mix
                self._fade -= count
        else:
            self._fade = 0
        self._tail = out[-1].copy()
        self._last_delay, self._last_gain = used[-1], gain[-1]
        if c["dc"]:
            decay = np.exp(-2 * math.pi * 12 / self.rate)
            powers = decay ** np.arange(1, n+1)
            bias = powers[:, None] * (self._bias + (1-decay) * np.cumsum(out / powers[:, None], axis=0))
            self._bias = bias[-1]
            out -= bias
        else:
            self._bias.fill(0)
        self._written += n
        self._meter = {"phase": float(phase[-1]), "history": min(8.0, self._written / spb),
                           "delay": float(used[-1] / spb), "level": float(gain[-1]),
                           "input": float(np.max(np.abs(dry))), "output": float(np.max(np.abs(out))),
                           "hold": bool(self._held), "timeSlot": c["timeSlot"], "volumeSlot": c["volumeSlot"]}
        return out.astype(np.float32)
