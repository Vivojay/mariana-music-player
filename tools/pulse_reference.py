"""Render a repeatable Pulse fixture and measure a second wet render against it."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from mariana.pulse import Pulse
from mariana.pulse_rack import LANES, configuration, factory_slots, library

RATE = 48_000
TEMPOS = (75, 120, 180)
MAX_LAG = RATE // 10


def fixture(bpm: int) -> np.ndarray:
    """Eight beats of history, followed by four measured beats."""
    if bpm not in TEMPOS:
        raise ValueError("Use 75, 120 or 180 BPM")
    beat = RATE * 60 // bpm
    n = np.arange(12 * beat)
    t = n / RATE
    fraction = (n % beat) / beat
    # A non-repeating sweep makes a short time offset easier to distinguish from whole cycles.
    left = .13 * np.sin(2 * np.pi * (53 * t + 340 * t**2))
    right = .17 * np.cos(2 * np.pi * 311 * t)
    level = np.where(fraction < .5, .4, 1.0)
    clicks = .21 * np.exp(-60 * (fraction % .25)) * np.sin(2 * np.pi * 173 * t)
    audio = np.column_stack((left * level + clicks, right * level - clicks))
    audio[::2*beat, 0] = .85
    audio[beat::2*beat, 1] = -.85
    return audio.astype(np.float32)


def wav(samples: np.ndarray) -> bytes:
    if not np.isfinite(samples).all() or np.max(np.abs(samples)) > 1:
        raise ValueError("Invalid sample or clipping in fixture render")
    encoded = np.rint(samples.astype(np.float64) * (2**23 - 1)).astype("<i4")
    packed = encoded.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((2, 3, RATE, 0, "NONE", "not compressed"))
        stream.writeframes(packed)
    return output.getvalue()


def pcm(content: bytes, frames: int) -> np.ndarray:
    with wave.open(io.BytesIO(content), "rb") as source:
        width = source.getsampwidth()
        if source.getframerate() != RATE or source.getnchannels() != 2 or width not in (2, 3, 4):
            raise ValueError("Use a stereo 48 kHz integer PCM WAV at 16, 24 or 32 bits")
        if source.getnframes() != frames:
            raise ValueError("Render exactly twelve beats with no added tail or trimming")
        raw = source.readframes(frames)
    if len(raw) != frames * width * 2:
        raise ValueError("Incomplete WAV")
    if width == 3:
        channel = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = ((channel[:, 0] | (channel[:, 1] << 8) | (channel[:, 2] << 16)) ^ 0x800000) - 0x800000
    else:
        values = np.frombuffer(raw, dtype=f"<i{width}")
    return values.reshape(-1, 2).astype(np.float32) / float(2 ** (8 * width - 1))


def measure(expected: np.ndarray, observed: np.ndarray) -> dict:
    """A positive lag means the observed render arrives later. Keep the raw error too."""
    if observed.shape != expected.shape or expected.ndim != 2 or expected.shape[1] != 2 or len(expected) < 12:
        raise ValueError("Expected equally long stereo renders")
    if not np.isfinite(expected).all() or not np.isfinite(observed).all():
        raise ValueError("Audio contains non-finite samples")
    first = len(expected) * 2 // 3
    a = expected.astype(np.float64)
    b = observed.astype(np.float64)
    window = min(MAX_LAG, len(a) // 12)
    n = 1 << (2 * len(a) - 1).bit_length()
    x = np.fft.rfft(a - a.mean(axis=0), n, axis=0)
    y = np.fft.rfft(b - b.mean(axis=0), n, axis=0)
    scores = np.fft.irfft(np.sum(y * x.conj(), axis=1), n)
    shifts = np.arange(-window, window + 1)
    score = np.abs(scores[shifts])
    lag = int(shifts[np.argmax(score)]) if score.max() > 1e-12 else None
    offset = lag or 0
    end = min(len(a), len(b) - offset)
    aligned, target = b[first + offset:end + offset], a[first:end]
    diff = aligned - target
    correlations = []
    for index in (0, 1):
        left = target[:, index] - target[:, index].mean()
        right = aligned[:, index] - aligned[:, index].mean()
        energy = np.sqrt(np.sum(left**2) * np.sum(right**2))
        correlations.append(float(np.clip(np.sum(left * right) / energy, -1, 1)) if energy > 1e-12 else None)
    return {"estimatedLagFrames": lag, "atSearchLimit": abs(offset) == window,
            "rawResidualRms": float(np.sqrt(np.mean((a[first:] - b[first:])**2))),
            "alignedFrames": len(aligned), "alignedResidualRms": float(np.sqrt(np.mean(diff**2))),
            "maxAbsoluteError": float(np.max(np.abs(diff))),
            "peakLevelDifference": float(np.max(np.abs(aligned)) - np.max(np.abs(target))),
            "channelCorrelation": correlations}


def save_once(path: Path, content: bytes) -> None:
    try:
        with path.open("xb") as output:
            output.write(content)
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != len(content) or path.read_bytes() != content:
            raise ValueError(f"Preserving existing {path.name}. Choose a different output directory.") from None


def render(folder: Path, bank: int, time_pad: int, volume_pad: int, bpm: int, reference: Path | None = None,
           portable: bool = False) -> dict:
    if not 1 <= bank <= len(library()["banks"]) or not all(0 <= slot <= 36 for slot in (time_pad, volume_pad)):
        raise ValueError("Use bank 1–15 and pad 1–36, or 0 for a dry lane")
    source = wav(fixture(bpm))
    frames = RATE * 60 * 12 // bpm
    bank_data = {lane: [row[2] for row in factory_slots(lane)][(bank - 1) * 36:bank * 36] for lane in LANES}
    knobs = dict(library()["knobs"], sync="now", bpm=bpm, timeSlot=max(0, time_pad - 1),
                 volumeSlot=max(0, volume_pad - 1), timeMix=int(bool(time_pad)), volumeMix=int(bool(volume_pad)))
    engine = Pulse(RATE)
    engine.control({"set": configuration(bank_data, knobs)})
    audio = engine.render(pcm(source, frames), "fixture")
    if engine.status()["fault"]:
        raise ValueError("The native processor fell back to bypass")
    output = wav(audio)
    key = f"b{bank:02d}-t{time_pad:02d}-v{volume_pad:02d}-{bpm}"
    result: dict = {"bank": bank, "timePad": time_pad, "volumePad": volume_pad, "controls": knobs,
              "sampleRate": RATE, "frames": frames, "drySha256": hashlib.sha256(source).hexdigest(),
              "nativeSha256": hashlib.sha256(output).hexdigest()}
    folder.mkdir(parents=True, exist_ok=True)
    save_once(folder / f"dry-{bpm}.wav", source)
    save_once(folder / f"{key}.wav", output)
    if portable:
        process = subprocess.run(["node", str(Path(__file__).with_name("pulse_worklet.mjs")), str(bank),
                                  str(time_pad), str(volume_pad), str(bpm)], check=True, timeout=45,
                                 input=pcm(source, frames).tobytes(), stdout=subprocess.PIPE)
        companion = np.frombuffer(process.stdout, dtype=np.float32).reshape(-1, 2)
        result["portableMeasurement"] = measure(audio, companion)
        result["portableFloatSha256"] = hashlib.sha256(process.stdout).hexdigest()
        key += "-portable"
    if reference is not None:
        if not reference.is_file() or reference.stat().st_size > 8_000_000:
            raise ValueError("Choose a reference WAV smaller than 8 MB")
        content = reference.read_bytes()
        result["referenceSha256"] = hashlib.sha256(content).hexdigest()
        result["measurement"] = measure(pcm(output, frames), pcm(content, frames))
        key += "-" + result["referenceSha256"][:12]
    save_once(folder / f"{key}.json", (json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--bank", type=int, required=True)
    parser.add_argument("--time-pad", type=int, default=0)
    parser.add_argument("--volume-pad", type=int, default=0)
    parser.add_argument("--bpm", type=int, choices=TEMPOS, default=120)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--portable", action="store_true", help="Also compare the AudioWorklet offline with Node")
    args = parser.parse_args()
    try:
        print(json.dumps(render(**vars(args)), indent=2, allow_nan=False))
    except (OSError, ValueError, EOFError, wave.Error, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
