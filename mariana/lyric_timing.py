"""Bounded, data-only imports for listening. These never certify a Karaoke score."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

import yaml

from .karaoke_ttml import _ms
from .models import IdentityStatus, LyricsResult, MediaSource

MAX_BYTES = 768 * 1024
MAX_MS = 86_400_000
_BAD = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")


def _time(t):
    if isinstance(t, str) and re.fullmatch("[0-9]{1,8}", t):
        t = int(t)
    if type(t) is not int or not 0 <= t <= MAX_MS:
        raise ValueError("Invalid lyric clock")
    return t


def _text(s, limit):
    if not isinstance(s, str) or len(s) > limit or _BAD.search(s):
        raise ValueError("Invalid lyric text")
    return s.replace("\t", " ")


def normalize(rows):
    """Preserve exact script and whitespace. Never invent times for missing words."""
    if not isinstance(rows, (list, tuple)) or not 0 < len(rows) <= 3000:
        raise ValueError("Invalid verse count")
    output = []
    # Only a small opaque integer is retained. Singer metadata never enters the UI payload.
    singers = {}
    count = 0
    for row in rows:
        start = _time(row["start_ms"])
        words = []
        last = start
        for w in row.get("words") or []:
            a, b = _time(w["start_ms"]), _time(w["end_ms"])
            text = _text(w["text"], 256)
            if not last <= a < b or len(words) >= 128 or not text:
                raise ValueError("Invalid word interval")
            words.append({"start_ms": a, "end_ms": b, "text": text})
            last = b
        count += len(words)
        if count > 12000:
            raise ValueError("Too many lyric tokens")
        joined = "".join(w["text"] for w in words)
        line = _text(row.get("text", joined), 1800).strip()
        if not words and not line:
            continue
        if words and line != joined.strip():
            # Some exporters omit spaces on the word labels. Recover only whitespace.
            pos = 0
            for w in words:
                token = w["text"].strip()
                leading = pos
                while pos < len(line) and line[pos].isspace():
                    pos += 1
                if not token or not line.startswith(token, pos):
                    raise ValueError("Word and phrase disagree")
                pos += len(token)
                w["text"] = line[leading:pos]
            if pos != len(line):
                raise ValueError("Unaligned words")
        end = row.get("end_ms")
        end = _time(end) if end is not None else (last if words else None)
        if end is not None and (end <= start or end < last):
            raise ValueError("Invalid phrase interval")
        entry = {"start_ms": start, "end_ms": end, "text": line, "words": words}
        singer = row.get("voice", row.get("singer", row.get("agent")))
        if isinstance(singer, str):
            singer = singer.strip().lstrip("#")
            if len(singer) > 128 or _BAD.search(singer) or not singer:
                singer = None
        if type(singer) in (str, int):
            entry["voice"] = singer
        output.append(entry)
    if not output:
        raise ValueError("No usable lyrics")
    output.sort(key=lambda r: r["start_ms"])
    # Bound simultaneous voices and the size of every outgoing projection.
    live = []
    for i, row in enumerate(output):
        if "voice" in row:
            # Assign in playback order so a cache round trip retains the same colors.
            row["voice"] = singers.setdefault(row["voice"], len(singers))
        if row["end_ms"] is None:
            row["end_ms"] = output[i+1]["start_ms"] if i+1 < len(output) else MAX_MS
        live = [v for v in live if v["end_ms"] > row["start_ms"]]
        live.append(row)
        if len(live) > 4 or sum(len(v["text"]) + 1 for v in live) > 2000 or row["end_ms"] <= row["start_ms"]:
            raise ValueError("Too many overlapping lines")
    return tuple(output)


def _lyricsfile(raw):
    # Parse a small YAML subset. BaseLoader keeps literal words like 'No' as strings.
    depth = 0
    loader = getattr(yaml, "CBaseLoader", yaml.BaseLoader)
    for i, event in enumerate(yaml.parse(raw, Loader=loader)):
        if i > 105000 or isinstance(event, yaml.events.AliasEvent) or getattr(event, "anchor", None):
            raise ValueError("Unsupported Lyricsfile")
        if isinstance(event, yaml.events.CollectionStartEvent):
            depth += 1
            if depth > 12:
                raise ValueError("Lyricsfile nesting too deep")
        if isinstance(event, yaml.events.CollectionEndEvent):
            depth -= 1
    rows = yaml.load(raw, Loader=loader)["lines"]
    if not isinstance(rows, list) or len(rows) > 3000:
        raise ValueError("Bad Lyricsfile lines")
    for row in rows:
        # Lyricsfile permits onset-only words. Stop at the next explicit onset or
        # phrase boundary. Without a final boundary keep this phrase line-only.
        words = row.get("words") or []
        if words:
            row.setdefault("start_ms", words[0]["start_ms"])
        for j, word in enumerate(words):
            if "end_ms" not in word:
                boundary = words[j+1]["start_ms"] if j+1 < len(words) else row.get("end_ms")
                if boundary is None:
                    row["words"] = []
                    break
                word["end_ms"] = boundary
    return rows


def _xml(raw):
    if "<!" in raw.upper() or "\x00" in raw:
        raise ValueError("Unsupported declaration")
    return ET.fromstring(raw)


def _ttml(raw):
    """Accept absolute media-clock TTML and explicitly relative span offsets."""
    root = _xml(raw)
    rows = []
    def agent(node, default=None):
        return next((v for k, v in node.attrib.items() if k.split("}")[-1] == "agent"), default)

    stack: list[tuple[ET.Element, str | None]] = [(root, None)]
    while stack:
        p, inherited = stack.pop()
        singer = agent(p, inherited)
        if p.tag.split("}")[-1] != "p":
            stack.extend((child, singer) for child in reversed(p))
            continue
        if "begin" not in p.attrib:
            continue
        if singer is None:
            refs = {agent(child) for child in p if agent(child)}
            if len(refs) == 1:
                singer = refs.pop()
        begin = _ms(p.get("begin"))
        end = _ms(p.get("end")) if p.get("end") else None
        if end is None and p.get("dur"):
            end = begin + _ms(p.get("dur"))
        words = []
        parts = [p.text or ""]
        complete = not (p.text or "").strip()
        for el in p:
            role = next((v for k,v in el.attrib.items() if k.split("}")[-1] == "role"), "")
            if role in {"x-translation", "x-roman", "x-bg", "x-transliteration"}:
                continue
            text = "".join(el.itertext())
            tail = el.tail or ""
            parts.extend((text, tail))
            if not text.strip():
                if tail.strip():
                    complete = False
                if words:
                    words[-1]["text"] += text + tail
                continue
            if not el.get("begin") or not (el.get("end") or el.get("dur")) or tail.strip():
                complete = False
                continue
            a = _ms(el.get("begin"))
            b = _ms(el.get("end")) if el.get("end") else a + _ms(el.get("dur"))
            words.append({"text": text + tail, "start_ms": a, "end_ms": b})
        if words and words[0]["start_ms"] < begin:
            for word in words:
                word["start_ms"] += begin
                word["end_ms"] += begin
        text = "".join(parts).strip()
        if text:
            rows.append({"text": text, "start_ms": begin, "end_ms": end, "voice": singer, "words": words if complete else []})
    return rows


def _qrc(raw):
    root = _xml(raw)
    body = next(node.attrib["LyricContent"] for node in root.iter() if "LyricContent" in node.attrib)
    rows = []
    for match in re.finditer(r"\[(\d{1,8}),(\d{1,8})\]([^\[]+)", body):
        a, length = int(match[1]), int(match[2])
        words = []
        pos = 0
        for token in re.finditer(r"\((\d{1,8}),(\d{1,8})\)", match[3]):
            text = match[3][pos:token.start()]
            pos = token.end()
            t, d = int(token[1]), int(token[2])
            if text and d:
                words.append({"start_ms": t, "end_ms": t+d, "text": text})
        if words:
            rows.append({"start_ms": a, "end_ms": a+length, "words": words})
    return rows


def _lrc(rows):
    for row in rows:
        m, rem = divmod(row["start_ms"], 60000)
        yield f"[{m:02}:{rem//1000:02}.{rem%1000:03}]" + row["text"]


def enrich(result, raw, fmt):
    """Fail down to the provider's ordinary line or plain content on malformed timing."""
    try:
        if fmt == "cache":
            rows = raw
        else:
            if not isinstance(raw, str) or len(raw.encode()) > MAX_BYTES:
                return result
            rows = {"ttml": _ttml, "lyricsfile": _lyricsfile, "qrc": _qrc,
                    "json": lambda value: json.loads(value)["lines"]}[fmt](raw)
        timed = normalize(rows)
        if fmt == "lyricsfile" and result.synced and not any(r["words"] for r in timed):
            return result
        return replace(result, timing=timed, synced="\n".join(_lrc(timed)),
                       plain="\n".join(r["text"] for r in timed))
    except (TypeError, LookupError, ArithmeticError, AttributeError, ValueError, StopIteration,
            ET.ParseError, yaml.YAMLError, RecursionError):
        return result


def local_timing(media):
    if media.source != MediaSource.LOCAL:
        return None
    audio = Path(media.original_uri)
    for suffix, fmt in ((".lyricsfile.yaml", "lyricsfile"), (".ttml", "ttml"), (".mariana-words.json", "json")):
        path = audio.with_suffix(suffix)
        try:
            if path.is_symlink() or not path.is_file():
                continue
            with path.open("rb") as f:
                payload = f.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                continue
            raw = payload.decode("utf-8-sig")
            if fmt == "json":
                import hashlib
                doc = json.loads(raw)
                stat = audio.stat()
                if doc.get("signature") != [stat.st_size, stat.st_mtime_ns]:
                    continue
                with audio.open("rb") as f:
                    if doc.get("sample") != hashlib.sha256(f.read(65536)).hexdigest():
                        continue
            credit = "Local alignment · estimated" if fmt == "json" else "Local " + fmt.upper()
            result = enrich(LyricsResult(IdentityStatus.IDENTIFIED, provider="local-timing",
                                         attribution=credit), raw, fmt)
            if result.timing:
                return result
        except (ValueError, AttributeError, OSError, RecursionError):
            continue
    return None


def word_sync(result):
    return any(row["words"] for row in result.timing)


def expanded_lines(rows):
    """Emit cues at voice changes and explicit rests, including overlapping duets."""
    from .lyrics_timeline import TimedLyricLine
    starts = {}
    ends = set()
    # Allocate once for the whole phrase, independent of seeks and its changing row index.
    # Keep unlabelled backing parts away from the colors of named singers.
    distinct = {r["voice"] for r in rows if "voice" in r}
    reserved = {voice % 16 for voice in distinct}
    fallback = sorted(range(16), key=lambda slot: slot in reserved)
    slots = []
    colored = set()
    live = []
    for i, r in enumerate(rows):
        live = [j for j in live if rows[j]["end_ms"] > r["start_ms"]]
        used = {slots[j] for j in live}
        preferred = r.get("voice", fallback[0]) % 16
        slot = preferred if preferred not in used else next(k for k in fallback if k not in used)
        slots.append(slot)
        if live:
            colored.update(live)
            colored.add(i)
        if len(distinct) > 1 and "voice" in r:
            colored.add(i)
        live.append(i)
        starts.setdefault(r["start_ms"], []).append(i)
        if r["end_ms"] < MAX_MS:
            ends.add(r["end_ms"])
    live = []
    for t in sorted(starts.keys() | ends):
        live = [i for i in live if rows[i]["end_ms"] > t] + starts.get(t, [])
        voices = tuple(slots[i] for i in live if i in colored)
        text = "\n".join(rows[i]["text"].replace("\n", " ") for i in live)
        lanes = tuple(tuple(rows[i]["words"]) for i in live) if all(rows[i]["words"] for i in live) else ()
        yield TimedLyricLine(t, text, lanes, voices)


def enhanced_line(start, text):
    """Enhanced LRC with explicit word boundaries, including a final end marker."""
    from .lyrics_timeline import TimedLyricLine
    ticks = list(re.finditer(r"<(\d{1,4}:[0-5]\d(?:\.\d{1,3})?)>", text))
    if not ticks:
        return TimedLyricLine(start, text)
    stripped = re.sub(r"<\d{1,4}:[0-5]\d(?:\.\d{1,3})?>", "", text).strip()
    if len(ticks) > 129 or text[ticks[-1].end():].strip():
        return TimedLyricLine(start, stripped)
    try:
        words = []
        pos, a = 0, start
        for tick in ticks:
            value = text[pos:tick.start()]
            b = _ms(tick[1])
            if value:
                words.append({"start_ms": a, "end_ms": b, "text": value})
            a, pos = b, tick.end()
        row = normalize([{"start_ms": start, "text": stripped, "words": words}])[0]
        if words:
            return TimedLyricLine(start, stripped, (tuple(row["words"]),))
    except (ValueError, IndexError):
        pass
    return TimedLyricLine(start, stripped)
