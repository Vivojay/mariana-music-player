"""Causal pitch analysis and streaming stereo spectral-envelope shifting."""

import math

import numpy as np


VOICE_FRAME = 768
VOICE_HOP = 256


def voice_pitch(samples, rate):
    """Estimate the fundamental of one voiced line by normalized autocorrelation."""
    x = samples - np.mean(samples)
    half = len(x) // 2
    start = max(2, round(rate / 900))
    end = min(half - 1, math.ceil(rate / 70))
    short = x[:half]
    power = np.r_[0., np.cumsum(x * x)]
    if power[half] < .015:
        return None
    lag = np.arange(end + 2)
    corr = np.fft.irfft(np.fft.rfft(x, n=2 * len(x)) *
                        np.fft.rfft(short, n=2 * len(x)).conj())[:end + 2]
    other = power[half + lag] - power[lag]
    score = np.divide(corr, np.sqrt(power[half] * np.maximum(other, .015)),
                      out=np.zeros_like(corr), where=other >= .015)
    peaks = np.flatnonzero((score[start:end+1] > .9) &
                          (score[start:end+1] >= score[start-1:end]) &
                          (score[start:end+1] > score[start+1:end+2]))
    if not len(peaks):
        return None
    i = start + peaks[0]
    a, b, c = score[i-1:i+2]
    lag_at_peak = i + .5 * (c-a) / (2*b-a-c)
    return rate / lag_at_peak


def scale_target(note, key, intervals):
    base = 12 * math.floor((note - key) / 12) + key
    lower = max((base + step for step in intervals if base + step <= note),
                default=base)
    upper = next((base + step for step in intervals if base + step > note), base + 12)
    return lower if note - lower <= upper - note else upper


class FormantShifter:
    """Move the smoothed spectral envelope while keeping the excitation in place."""

    def __init__(self, rate):
        self.rate = rate
        self.size = 2 ** round(math.log2(rate * 2048 / 48000))
        self.hop = self.size // 4
        self.memory = np.zeros(self.size, dtype=np.complex128)
        self.output = np.zeros_like(self.memory)
        index = np.arange(self.size)
        self.window = np.sin(np.pi * (index + .5) / self.size)
        self.bins = np.arange(self.size // 2 + 1)
        hz = self.bins * rate / self.size
        self.band = np.clip((hz - 85) / 160, 0, 1) * np.clip((8500 - hz) / 3200, 0, 1)
        quefrency = np.minimum(index, self.size - index) / rate
        self.lifter = np.clip((.0024 - quefrency) / .0012, 0, 1)
        self.reset()

    def reset(self):
        self.position = 0
        self.memory.fill(0)
        self.output.fill(0)

    def _frame(self, index, semitones):
        frame = np.roll(self.memory, -index) * self.window
        if abs(semitones) >= .001:
            spectrum = np.fft.fft(frame)
            # Pack L/R into one transform. The sum of mirrored bin powers is
            # proportional to linked stereo power, so both channels get the same gain.
            power = np.abs(spectrum[self.bins])**2 + np.abs(spectrum[-self.bins])**2
            log_envelope = .5 * np.log(np.maximum(power, 1e-12))
            cepstrum = np.fft.irfft(log_envelope, n=self.size)
            envelope = np.fft.rfft(cepstrum * self.lifter).real
            warped = np.interp(self.bins * 2 ** (-semitones / 12), self.bins, envelope)
            gain = np.exp(np.clip((warped - envelope) * self.band, -1.38, 1.38))
            spectrum *= np.r_[gain, gain[-2:0:-1]]
            frame = np.fft.ifft(spectrum)
        combined = frame * (self.window * .5)
        split = self.size - index
        self.output[index:] += combined[:split]
        self.output[:index] += combined[split:]

    def process(self, block, semitones):
        result = np.empty_like(block)
        offset = 0
        while offset < len(block):
            index = self.position % self.size
            count = min(len(block) - offset, self.hop - index % self.hop)
            part = block[offset:offset+count]
            section = slice(index, index + count)
            self.memory[section] = part[:, 0] + 1j * part[:, 1]
            result[offset:offset+count, 0] = self.output[section].real
            result[offset:offset+count, 1] = self.output[section].imag
            self.output[section] = 0
            self.position += count
            offset += count
            if self.position % self.hop == 0:
                shift = semitones if np.ndim(semitones) == 0 else semitones[offset - 1]
                self._frame(self.position % self.size, shift)
        return result
