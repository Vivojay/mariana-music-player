"""Generate a timing probe and measure relative skew between two separately recorded outputs."""

import argparse
import bisect
import json
import math
import statistics
import sys
import wave
from array import array
from pathlib import Path

# Irregular spacing identifies markers even when recording starts late or a marker drops.
MARKERS_MS = (500, 1180, 2240, 3050, 4470, 5370, 6600, 7360, 8840, 9800, 11110, 12300)
MIN_MATCHES = 9
MAX_SECONDS = 30


class Inconclusive(ValueError):
    """The capture does not establish a unique measurement."""


def check_rate(rate: int):
    if not 8000 <= rate <= 96000:
        raise ValueError('Supported sample rates are 8000 through 96000 Hz')


def generate(path: Path, rate: int = 48000):
    check_rate(rate)
    # A short, tapered burst gives the DAC and loudspeaker a band-limited timing cue.
    width = round(rate * 0.006)
    burst = array('h', (
        round(8500 * math.sin(math.pi * i / (width - 1)) ** 2 * math.sin(2 * math.pi * 1500 * i / rate))
        for i in range(width)
    ))
    samples = array('h', [0]) * (13 * rate)
    for marker in MARKERS_MS:
        start = round(marker * rate / 1000)
        samples[start:start + width] = burst
    if sys.byteorder == 'big':
        samples.byteswap()
    with path.open('xb') as file, wave.open(file, 'wb') as audio:
        audio.setparams((1, 2, rate, len(samples), 'NONE', 'not compressed'))
        audio.writeframes(samples.tobytes())


def read_stereo(path: Path):
    with wave.open(str(path), 'rb') as audio:
        rate = audio.getframerate()
        check_rate(rate)
        if (audio.getnchannels(), audio.getsampwidth(), audio.getcomptype()) != (2, 2, 'NONE'):
            raise ValueError('Use a stereo, signed 16-bit PCM WAV recorded on one clock')
        length = audio.getnframes()
        if length > rate * MAX_SECONDS:
            raise ValueError(f'Capture exceeds {MAX_SECONDS} seconds')
        samples = array('h')
        samples.frombytes(audio.readframes(length))
    if len(samples) != length * 2:
        raise ValueError('Capture ends before its declared frame count')
    if sys.byteorder == 'big':
        samples.byteswap()
    return rate, samples[::2], samples[1::2]


def detect(channel, rate):
    peak = max(map(abs, channel), default=0)
    if peak >= 32767:
        raise Inconclusive('A channel reaches the PCM clipping limit')
    if peak < 256:
        raise Inconclusive('A channel has insufficient signal')
    noise = statistics.median(abs(value) for value in channel[::max(1, len(channel) // 4096)])
    threshold = max(128, round(peak * 0.2), round(noise * 8))
    release = round(rate * 0.015)
    max_width = round(rate * 0.035)
    candidates = []
    start = None
    last = -release - 1
    for index, value in enumerate(channel):
        if abs(value) < threshold:
            continue
        if index - last > release:
            if start is not None and last - start <= max_width:
                candidates.append(start)
                if len(candidates) > 3 * len(MARKERS_MS):
                    raise Inconclusive('Too many transient candidates')
            start = index
        last = index
    if start is not None and last - start <= max_width:
        candidates.append(start)
    if len(candidates) < MIN_MATCHES:
        raise Inconclusive('Too few distinct marker bursts')
    return candidates


def align(candidates, rate):
    expected = [round(ms * rate / 1000) for ms in MARKERS_MS]
    tolerance = round(rate * 0.015)
    # Try each plausible start time. Multiple seeds can produce the same marker assignment.
    fits = {}
    for event in candidates:
        for marker in expected:
            offset = event - marker
            assignments = []
            for stamp in expected:
                lo = bisect.bisect_left(candidates, offset + stamp - tolerance)
                hi = bisect.bisect_right(candidates, offset + stamp + tolerance)
                if hi - lo > 1:
                    break
                assignments.append(candidates[lo] if hi > lo else None)
            if len(assignments) == len(expected):
                count = sum(value is not None for value in assignments)
                if count >= MIN_MATCHES:
                    fits[tuple(assignments)] = count
    if not fits:
        raise Inconclusive('No consistent alignment with the calibration probe')
    best = max(fits, key=fits.__getitem__)
    for other in fits:
        if any(a is not None and b is not None and a != b for a, b in zip(best, other, strict=True)):
            raise Inconclusive('Multiple plausible marker alignments, check pickup isolation and echoes')
    return best


def analyze(path: Path):
    rate, left, right = read_stereo(path)
    positions = []
    for name, channel in (('left', left), ('right', right)):
        try:
            positions.append(align(detect(channel, rate), rate))
        except Inconclusive as error:
            raise Inconclusive(f'{name}: {error}') from error
    pairs = [(i, a, b) for i, (a, b) in enumerate(zip(*positions, strict=True)) if a is not None and b is not None]
    if len(pairs) < MIN_MATCHES:
        raise Inconclusive('Too few markers were measured on both channels')
    left_samples = [a for _, a, _ in pairs]
    differences = [b - a for _, a, b in pairs]
    drift = statistics.median(
        (differences[j] - differences[i]) / (left_samples[j] - left_samples[i])
        for j in range(1, len(pairs)) for i in range(j)
    )
    reference = left_samples[0]
    intercept = statistics.median(d - drift * (a - reference) for a, d in zip(left_samples, differences, strict=True))
    residuals = sorted(abs(d - intercept - drift * (a - reference)) for a, d in zip(left_samples, differences, strict=True))
    jitter = residuals[math.ceil(0.95 * len(residuals)) - 1]
    scale = 1000 / rate
    return {
        'status': 'measured', 'sample_rate_hz': rate, 'markers_expected': len(MARKERS_MS),
        'markers_paired': len(pairs), 'coverage_percent': round(100 * len(pairs) / len(MARKERS_MS), 2),
        'observed_span_s': (left_samples[-1] - reference) / rate,
        'median_right_minus_left_ms': statistics.median(differences) * scale,
        'first_right_minus_left_ms': differences[0] * scale, 'last_right_minus_left_ms': differences[-1] * scale,
        'relative_drift_ppm': drift * 1_000_000, 'sample_period_ms': scale,
        'residual_p95_ms': jitter * scale, 'repeatability_floor_ms': max(1, jitter) * scale,
        'markers': [{'number': i + 1, 'left_sample': a, 'right_sample': b, 'skew_ms': (b - a) * scale}
                    for i, a, b in pairs],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='action', required=True)
    probe = actions.add_parser('generate', help='Write a new 13-second mono PCM probe WAV')
    probe.add_argument('path', type=Path)
    probe.add_argument('--rate', default=48000, type=int, help='Probe sample rate in Hz (default 48000)')
    capture = actions.add_parser('analyze', help='Report signed right-minus-left delay from one stereo WAV')
    capture.add_argument('path', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == 'generate':
            generate(args.path, args.rate)
            print(json.dumps({'status': 'generated', 'seconds': 13, 'markers': len(MARKERS_MS), 'sample_rate_hz': args.rate}))
        else:
            print(json.dumps(analyze(args.path), indent=2))
    except Inconclusive as error:
        print(json.dumps({'status': 'inconclusive', 'reason': str(error)}))
        return 2
    except (OSError, EOFError, wave.Error, ValueError) as error:
        print(json.dumps({'status': 'error', 'reason': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
