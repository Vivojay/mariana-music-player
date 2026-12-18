"""Opt-in local timing for one recording. Never overwrite a file or edit media."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from importlib import import_module
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mariana.lyric_timing import MAX_BYTES, normalize
from mariana.lyrics_timeline import parse_lrc


def _milliseconds(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 86400:
        raise ValueError("Invalid segment time")
    return round(value * 1000)


def convert(segments):
    """An incomplete alignment falls back to its full phrase with line timing."""
    if not isinstance(segments, list) or len(segments) > 3000:
        raise ValueError("Expected up to 3000 WhisperX segments")
    rows = []
    for segment in segments:
        row = {"start_ms": _milliseconds(segment["start"]), "end_ms": _milliseconds(segment["end"]),
                   "text": segment["text"].strip(), "words": []}
        if not row["text"]:
            continue
        try:
            row["words"] = [{"text": w["word"], "start_ms": _milliseconds(w["start"]),
                                 "end_ms": _milliseconds(w["end"])} for w in segment.get("words", [])]
            normalize([row])
        except (KeyError, TypeError, AttributeError, ValueError):
            row["words"] = []
        rows.append(row)
    return normalize(rows)


def signature(audio):
    stat = audio.stat()
    with audio.open("rb") as f:
        return {"signature": [stat.st_size, stat.st_mtime_ns],
                "sample": hashlib.sha256(f.read(65536)).hexdigest()}


def _read(path, limit=MAX_BYTES):
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Input timing file is too large")
    return data.decode("utf-8-sig")


def segments_from_lrc(path, duration):
    timeline = parse_lrc(_read(path), stable_id="alignment")
    starts = [max(0, (line.start_ms + timeline.source_offset_ms) / 1000) for line in timeline.lines]
    if not starts:
        return []
    return [{"text": line.text, "start": start, "end": min(end, duration)}
            for line, start, end in zip(timeline.lines, starts, [*starts[1:], duration], strict=True)
            if line.text.strip() and start < min(end, duration)]


def align(args):
    if args.transcript:
        return json.loads(_read(args.transcript, 8 * 1024 * 1024))["segments"]
    whisperx = import_module("whisperx")
    audio = whisperx.load_audio(str(args.audio))
    language = args.language
    if args.lrc:
        if not language:
            raise ValueError("Give the LRC language, for example --language hi")
        segments = segments_from_lrc(args.lrc, len(audio)/16000)
    else:
        model = whisperx.load_model(args.model, args.device, language=language,
                                    compute_type="int8" if args.device == "cpu" else "float16")
        transcript = model.transcribe(audio, batch_size=4)
        language = transcript["language"]
        segments = transcript["segments"]
        del model
    model, info = whisperx.load_align_model(language_code=language, device=args.device)
    return whisperx.align(segments, model, info, audio, args.device, return_char_alignments=False)["segments"]


def run(args):
    output = args.audio.with_suffix(".mariana-words.json")
    if not args.audio.is_file() or output.exists() or output.is_symlink():
        raise ValueError("Provide an existing recording with no alignment sidecar")
    before = signature(args.audio)
    rows = convert(align(args))
    data = json.dumps({**before, "lines": rows}, separators=(",", ":"), ensure_ascii=False).encode()
    if signature(args.audio) != before or len(data) > MAX_BYTES:
        raise ValueError("Recording changed or alignment too large")
    with output.open("xb") as f:
        try:
            f.write(data)
            f.flush()
        except OSError:
            f.close()
            output.unlink(missing_ok=True)
            raise
    return output, sum(bool(row["words"]) for row in rows), len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--transcript", type=Path, help="Import existing WhisperX JSON, without loading a model")
    source.add_argument("--lrc", type=Path, help="Align existing line-timed LRC, with --language")
    parser.add_argument("--language")
    parser.add_argument("--model", default="small")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    options = parser.parse_args()
    print(f"[{time.time_ns()//1000000}] START local alignment", flush=True)
    try:
        path, words, total = run(options)
        print(f"Saved {path} · {words}/{total} lines with word timing")
    except (ImportError, ValueError, OSError, LookupError, TypeError, RuntimeError, AttributeError) as exc:
        parser.error(str(exc))
    finally:
        print(f"[{time.time_ns()//1000000}] END local alignment")
