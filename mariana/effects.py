"""Session-local stereo monitor effects. One callback owns each processor."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np

from .fx_presets import CHOICE_ALIASES, CHOICES, CONTROLS, PRESET_GROUPS, SCALES
from .vocal_fx import VOICE_FRAME, VOICE_HOP, FormantShifter, scale_target
from .vocal_fx import voice_pitch as _voice_pitch

LIMITS = {key: (lo, hi) for key, (lo, hi, _default) in CONTROLS.items()}
MAX_LAYERS = 4
# (delay in seconds, same-channel gain, opposite-channel gain)
IMPULSE_RESPONSE = (
    (.004, .25, .02), (.011, .19, -.04), (.019, -.16, .11),
    (.027, .14, .04), (.039, -.11, -.08), (.061, .09, .07),
    (.083, .07, -.05), (.112, -.05, .04), (.156, .035, .028),
    (.207, -.023, .02), (.267, .017, -.012), (.337, .01, .009),
)


@dataclass(frozen=True)
class Rack:
    chorus: float = 0
    delay: float = 0
    room: float = 0
    drive: float = 0
    tremolo: float = 0
    robot: float = 0
    deess: float = 0
    pitch: float = 0
    tune: float = 0
    formant: float = 0
    retune_ms: float = 35
    tune_key: int = 0
    tune_scale: int = 0
    preserve_formants: int = 0
    vocoder: float = 0
    tapestop: float = 0
    bitcrush: float = 0
    reverb: float = 0
    convolve: float = 0
    noise: float = 0
    wobble: float = 0
    loss: float = 0
    chorus_rate: float = .72
    chorus_depth: float = 4
    delay_time: float = 225
    delay_repeats: float = 56
    room_size: float = 100
    reverb_decay: float = 1.8
    convolve_size: float = 100
    width: float = 100
    mix: float = 100
    gain: float = 0


PRESETS = {name: Rack(**values) for group in PRESET_GROUPS.values() for name, values in group.items()}


@dataclass(frozen=True)
class EffectLayer:
    name: str
    rack: Rack
    bypass: bool = False


def rack_active(rack: Rack) -> bool:
    controls = ("chorus_rate", "chorus_depth", "delay_time", "delay_repeats",
                "room_size", "convolve_size", "reverb_decay", "mix", "retune_ms",
                *CHOICES)
    return bool(rack.mix and any(
        getattr(rack, key) != default for key, (_, _, default) in CONTROLS.items() if key not in controls
    ))


def peak(block):
    return float(np.max(np.abs(block), initial=0))


class EffectChain:
    def __init__(self, layers, rate):
        self.processors = tuple(
            (index, EffectProcessor(layer.rack, rate))
            for index, layer in enumerate(layers, 1) if not layer.bypass and rack_active(layer.rack)
        )
        self.peaks = ()

    @property
    def tuning(self):
        return tuple((index, processor.tuning, processor.pitch_adjust)
                     for index, processor in self.processors if processor.rack.tune)

    @property
    def fault(self):
        return any(processor.fault for _, processor in self.processors)

    def render(self, block, session):
        return self._process(block, lambda proc, samples: proc.render(samples, session))

    def process(self, block):
        return self._process(block, lambda proc, samples: proc.process(samples))

    def _process(self, block, apply):
        meters = []
        for index, processor in self.processors:
            before = peak(block)
            block = apply(processor, block)
            meters.append((index, before, peak(block)))
        self.peaks = tuple(meters)
        return block


def setting(rack: Rack, key: str, text: str) -> Rack:
    key = key.replace("-", "_")
    if key not in LIMITS:
        raise ValueError("Choose an FX control: " + ", ".join(LIMITS))
    lo, hi = LIMITS[key]
    if key in CHOICES:
        name = text.strip().casefold().replace("♯", "#").replace("♭", "b").replace(" ", "-")
        choices = CHOICES[key]
        names = {choice.casefold(): i for i, choice in enumerate(choices)}
        value = names.get(name, CHOICE_ALIASES[key].get(name, name))
    else:
        value = text
    try:
        value = float(value)
    except (TypeError, ValueError):
        value = math.nan
    if key in CHOICES:
        if not math.isfinite(value) or not value.is_integer() or not lo <= value <= hi:
            raise ValueError(f"{key.replace('_', '-')} accepts: {', '.join(CHOICES[key])}")
        value = int(value)
    elif not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{key.replace('_', '-')} accepts values from {lo:g} to {hi:g}")
    return replace(rack, **{key: value})


class FilterVocoder:
    """Eight modulator band envelopes drive matching synthetic carrier bands."""
    def __init__(self, rate):
        try:
            from scipy.signal import butter, lfilter, sosfilt
        except ImportError as exc:
            raise ValueError("The vocoder requires SciPy in this Python environment.") from exc
        self.rate = rate
        self.filter = sosfilt
        self.smooth = lfilter
        self.alpha = math.exp(-1 / (.009 * rate))
        edges = np.geomspace(110, min(8000, .42 * rate), 9)
        self.bands = [np.asarray(butter(2, (lo, hi), btype="bandpass", fs=rate, output="sos"))
                      for lo, hi in pairwise(edges)]
        self.states = [np.zeros((len(sos), 2, 2)) for sos in self.bands]
        self.energy = np.zeros((len(self.bands), 1))

    def process(self, block, stamp):
        carrier = 2 * np.mod(stamp * (110 / self.rate), 1.) - 1
        modulator = np.mean(block, axis=1)
        pair = np.column_stack((modulator, carrier))
        result = np.zeros(len(block))
        for i, sos in enumerate(self.bands):
            band, self.states[i] = self.filter(sos, pair, axis=0, zi=self.states[i])
            envelope, self.energy[i] = self.smooth([1-self.alpha], [1, -self.alpha],
                                                    np.abs(band[:, 0]), zi=self.energy[i])
            result += envelope * band[:, 1] * 5
        return result[:, None]


class FeedbackReverb:
    """Parallel stereo combs with a bounded, alternating crossfeed."""
    def __init__(self, rate, decay):
        self.delays = [
            (np.zeros((max(1, round(rate * seconds)), 2), dtype=np.float32),
             10**(-3 * seconds / decay))
            for seconds in (.0297, .0371, .0411, .0437)
        ]

    def reset(self):
        for memory, _ in self.delays:
            memory.fill(0)

    def process(self, block, stamp):
        wet = np.zeros_like(block)
        for lane, (memory, feedback) in enumerate(self.delays):
            target = block[:, ::-1] if lane % 2 else block
            length = len(memory)
            for start in range(0, len(block), length):
                end = min(start + length, len(block))
                cursor = (stamp[start:end] + lane) % length
                tail = memory[cursor]
                memory[cursor] = target[start:end] + feedback * tail
                wet[start:end] += tail * (.22 if lane % 2 else .27)
        return wet


class EffectProcessor:
    """Process fixed-length blocks; parameter changes are prepared off the callback."""
    def __init__(self, rack: Rack, rate: int = 48000):
        self.rack = rack
        self.rate = rate
        self.position = 0
        self.phase = 0.
        self.grain = .045
        self.pitch_adjust = 0.
        self.buffer = np.zeros((math.ceil(rate * 1.36) + 4096, 2), np.float32)
        self.track_voice = bool(rack.pitch or rack.tune)
        self.decimation = max(1, round(rate / 12000))
        self.next_analysis = VOICE_FRAME * self.decimation
        self.retune_decay = math.exp(-1000 / (rate * rack.retune_ms)) if rack.retune_ms else 0.
        self.scale_intervals = tuple(SCALES.values())[rack.tune_scale]
        self.tuning = None
        self.correction_target = 0.
        self.formants = FormantShifter(rate) if rack.formant or (
            rack.preserve_formants and (rack.pitch or rack.tune)) else None
        self.shaped = np.zeros_like(self.buffer) if self.formants else self.buffer
        self.temporal = np.zeros_like(self.buffer) if self.formants else self.buffer
        self.formant_dry = (np.zeros((self.formants.size + 2048, 2), np.float32)
                            if self.formants and rack.mix != 100 else None)
        self.crush_sample = np.zeros(2, dtype=np.float32)
        self.vocoder = FilterVocoder(rate) if rack.vocoder else None
        self.reverb = FeedbackReverb(rate, rack.reverb_decay) if rack.reverb else None
        self.deesser = None
        if rack.deess:
            from .deesser import VoiceDeEsser
            self.deesser = VoiceDeEsser("strong", rate)
        self.fault = False

    def render(self, block, session):
        if getattr(self, "_session", None) != session:
            self._session = session
            self.position = 0
            self.next_analysis = VOICE_FRAME * self.decimation
            self.phase = self.pitch_adjust = self.correction_target = 0.
            self.grain = .045
            self.tuning = None
            self.buffer.fill(0)
            if self.formants:
                self.formants.reset()
                self.shaped.fill(0)
                self.temporal.fill(0)
            if self.formant_dry is not None:
                self.formant_dry.fill(0)
            self.crush_sample.fill(0)
            if self.reverb:
                self.reverb.reset()
            if self.deesser:
                self.deesser.process(block[:0], None)
            if self.vocoder:
                self.vocoder.energy.fill(0)
                for state in self.vocoder.states:
                    state.fill(0)
        return self.process(block)

    def process(self, block):
        if self.fault or not len(block):
            return block
        try:
            chunks = []
            offset = 0
            while offset < len(block):
                count = min(2048, len(block) - offset)
                if self.track_voice:
                    if self.position == self.next_analysis:
                        self._analyse_voice()
                        self.next_analysis += VOICE_HOP * self.decimation
                    count = min(count, self.next_analysis - self.position)
                chunks.append(self._block(block[offset:offset+count]))
                offset += count
            result = chunks[0] if len(chunks) == 1 else np.concatenate(chunks)
            if not np.isfinite(result).all():
                raise ValueError("Non-finite effect output")
            return np.clip(result, -1., 1.).astype(np.float32, copy=False)
        except Exception:
            self.fault = True
            return block

    def _analyse_voice(self):
        step = self.decimation
        positions = self.position + np.arange(-VOICE_FRAME * step, 0)
        history = self.buffer[positions % len(self.buffer)].reshape(VOICE_FRAME, step, 2)
        frequency = _voice_pitch(history.mean(axis=(1, 2)), self.rate / step)
        if frequency is None:
            self.correction_target = 0.
            self.tuning = None
            return
        note = 69 + 12 * math.log2(frequency / 440.)
        target = scale_target(note, self.rack.tune_key, self.scale_intervals)
        if self.tuning is not None:
            previous = self.tuning[1]
            if abs(previous - note) <= abs(target - note) + .15:
                target = previous
        self.correction_target = (target - note) * self.rack.tune / 100
        self.tuning = (frequency, target)
        # Whole periods between the read heads keep voiced harmonics in phase.
        self.grain = 2 * max(1, round(.045 * frequency / 2)) / frequency

    def _pitch_shift(self, count):
        if not self.rack.tune:
            return self.rack.pitch
        prior = self.pitch_adjust
        decay = self.retune_decay ** np.arange(1, count + 1)
        correction = self.correction_target + (prior - self.correction_target) * decay
        self.pitch_adjust = float(correction[-1])
        return self.rack.pitch + correction

    def _block(self, block):
        rack = self.rack
        scale = self.rate
        stamp = self.position + np.arange(len(block))
        self.position += len(block)
        size = len(self.buffer)
        x = block
        if self.deesser is not None:
            wet = rack.deess / 100
            x = (1-wet) * x + wet * self.deesser.process(x, 1)
        if self.vocoder is not None:
            wet = rack.vocoder / 100
            x = (1-wet) * x + wet * self.vocoder.process(x, stamp)
        self.buffer[stamp % size] = x

        history = self.shaped

        def tap(seconds):
            index = stamp - seconds * scale
            lo = np.floor(index).astype(np.int64)
            frac = (index-lo)[:, None]
            return history[lo % size] * (1-frac) + history[(lo+1) % size] * frac

        shift = self._pitch_shift(len(x))
        if self.formants:
            x = self.formants.process(x, rack.formant - shift)
            self.shaped[stamp % size] = x
        if rack.pitch or rack.tune:
            # Pair two delay grains with complementary raised-cosine windows.
            drift = (1 - 2 ** (shift / 12)) / (self.grain * scale)
            if rack.tune:
                steps = np.r_[0., np.cumsum(drift)]
                phase = (self.phase + steps[:-1]) % 1
                self.phase = (self.phase + steps[-1]) % 1
            else:
                phase = (self.phase + drift * np.arange(len(x))) % 1
                self.phase = (self.phase + drift * len(x)) % 1
            weight = np.sin(np.pi * phase)[:, None] ** 2
            x = weight * tap(.002 + self.grain * phase) + (1-weight) * tap(.002 + self.grain * ((phase+.5) % 1))
        if self.formants:
            self.temporal[stamp % size] = x
            history = self.temporal
        if rack.chorus:
            depth = rack.chorus_depth / 1000
            phase = stamp * 2*np.pi * rack.chorus_rate / scale
            left = tap(.019 + depth*np.sin(phase))
            right = tap(.023 + 1.25*depth*np.sin(phase * (.87/.72)))
            wet = rack.chorus / 155
            x = (1-wet)*x + wet*np.column_stack((left[:, 0], right[:, 1]))
        if rack.delay:
            interval = rack.delay_time / 1000
            repeats = rack.delay_repeats / 100
            x = x + .5 * rack.delay / 100 * (
                tap(interval) + repeats*tap(2*interval) + .89*repeats**2*tap(3*interval)
            )
        if rack.room:
            space = rack.room_size / 100
            reflections = (.34*tap(.031*space) + .25*tap(.051*space)[:, ::-1] + .20*tap(.079*space)
                           + .15*tap(.109*space)[:, ::-1] + .10*tap(.167*space) + .075*tap(.251*space)[:, ::-1])
            x = x + rack.room / 100 * reflections
        if rack.convolve:
            response = np.zeros_like(x)
            for offset, same, cross in IMPULSE_RESPONSE:
                delayed = tap(offset * rack.convolve_size / 100)
                response += same * delayed + cross * delayed[:, ::-1]
            blend = rack.convolve / 100
            x = x * (1-blend) + response * blend
        if rack.wobble:
            phase = stamp * 2*np.pi / scale
            offset = .008 + rack.wobble/100 * (.004*np.sin(.57*phase) + .002*np.sin(5.9*phase))
            blend = rack.wobble / 100
            x = x*(1-blend) + tap(offset)*blend
        if rack.loss:
            softened = (tap(.00018) + tap(.00037) + tap(.00063)) / 3
            x = x * (1-rack.loss/150) + softened * (rack.loss/150)
        if self.reverb:
            blend = rack.reverb / 100
            x = x*(1-blend) + self.reverb.process(x, stamp)*blend
        if rack.robot:
            mix = rack.robot / 100
            x = x * ((1-mix) + mix * np.sin(stamp*2*np.pi*37/scale))[:, None]
        if rack.tremolo:
            x = x * (1 - rack.tremolo/200 * (1-np.cos(stamp*2*np.pi*5/scale)))[:, None]
        if rack.tapestop:
            duration = .10 + .90 * rack.tapestop / 100
            elapsed = np.minimum(stamp / scale, duration)
            x = tap(.5 * elapsed**2 / duration) * (1-elapsed/duration)[:, None]
        if rack.drive:
            gain = 1 + rack.drive*.055
            x = np.tanh(x * gain) / math.tanh(gain)
        if rack.bitcrush:
            amount = rack.bitcrush / 100
            hold = 1 + math.floor(15 * amount + .5)
            levels = 2 ** (15 - math.floor(12 * amount + .5))
            capture = stamp - stamp % hold - stamp[0]
            quantized = np.floor(x[np.maximum(0, capture)] * levels + .5) / levels
            quantized[capture < 0] = self.crush_sample
            self.crush_sample[:] = quantized[-1]
            x = (1 - amount) * x + amount * quantized
        if rack.noise:
            random = (stamp.astype(np.uint64) * 1664525 + 1013904223) & 0xffffffff
            # Integer avalanche keeps the texture deterministic across blocks.
            random = ((random ^ (random >> 16)) * 0x45d9f3b) & 0xffffffff
            random = (random ^ (random >> 16)) / 2147483648 - 1
            x = x + random[:, None] * (rack.noise / 100 * .025)
        if rack.width != 100:
            centre = x.mean(axis=1, keepdims=True)
            x = centre + (x-centre) * (rack.width / 100)
        x = x * 10**(rack.gain / 20)
        if rack.mix == 100:
            return x
        if self.formant_dry is not None and self.formants is not None:
            size = len(self.formant_dry)
            self.formant_dry[stamp % size] = block
            block = self.formant_dry[(stamp - self.formants.size) % size]
        return block + (x - block) * (rack.mix / 100)
