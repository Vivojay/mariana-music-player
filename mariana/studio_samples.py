"""Profile-local PCM samples and transferable Mariana studio packs."""

from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import wave
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from zipfile import ZIP_STORED, BadZipFile, ZipFile

KINDS = {"sfx", "foley", "one-shot", "loop", "instrument-render", "wavetable"}
MIN_RATE = 8_000
MAX_RATE = 192_000
CHANNEL_COUNTS = (1, 2)
SAMPLE_WIDTHS = (1, 2, 3, 4)
MAX_SAMPLE_BYTES = 32 * 1024 * 1024
MAX_PACK_BYTES = 128 * 1024 * 1024
MAX_PACK_SAMPLES = 256
MAX_MANIFEST_BYTES = 256 * 1024
PACK_FORMAT = "mariana-studio-samples-v1"
SAMPLE_HELP = (
    "soundbank sample add <kind> <name> <input.wav> [tags...] · "
    "soundbank sample list [query] · soundbank sample play <id> · "
    "soundbank sample export <new.zip> [ids...] · soundbank sample import <pack.zip>\n"
    "Kinds: sfx, foley, one-shot, loop, instrument-render, wavetable."
)
_ID = re.compile(r"[0-9a-f]{24}")


@dataclass(frozen=True, slots=True)
class Sample:
    id: str
    name: str
    kind: str
    tags: tuple[str, ...]
    duration: float
    sha256: str


def _label(value: object, limit: int) -> str:
    if isinstance(value, str):
        value = value.strip()
        if value and len(value) <= limit and value.isprintable():
            return value
    raise ValueError(f"Use printable text of at most {limit} characters.")


def _sample(raw: bytes, name: object, kind: object, tags: object) -> Sample:
    title = _label(name, 120)
    category = _label(kind, 32).casefold()
    if category not in KINDS or not isinstance(tags, (tuple, list)) or len(tags) > 24:
        raise ValueError("Choose a supported sample kind and at most 24 tags.")
    clean_tags = tuple(sorted({_label(tag, 60) for tag in tags}, key=lambda tag: (tag.casefold(), tag)))
    if len(raw) > MAX_SAMPLE_BYTES:
        raise ValueError("A studio sample must be at most 32 MiB.")
    try:
        with wave.open(io.BytesIO(raw), "rb") as audio:
            frames = audio.getnframes()
            rate = audio.getframerate()
            channels = audio.getnchannels()
            width = audio.getsampwidth()
            if not (frames and MIN_RATE <= rate <= MAX_RATE and channels in CHANNEL_COUNTS and width in SAMPLE_WIDTHS):
                raise ValueError("Use a non-empty mono or stereo PCM WAV at 8–192 kHz.")
            bytes_per_frame = channels * width
            if frames > len(raw) // bytes_per_frame or len(audio.readframes(frames)) != frames * bytes_per_frame:
                raise ValueError("The WAV sample is truncated.")
    except (EOFError, wave.Error) as error:
        raise ValueError("Use a readable PCM WAV sample.") from error
    digest = hashlib.sha256(raw).hexdigest()
    identity = hashlib.sha256(json.dumps(
        [digest, title, category, clean_tags], ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()[:24]
    return Sample(identity, title, category, clean_tags, frames / rate, digest)


def _manifest(archive: ZipFile) -> list:
    names = archive.namelist()
    if len(names) != len(set(names)) or len(names) > MAX_PACK_SAMPLES + 1 or "manifest.json" not in names:
        raise ValueError("Invalid studio pack file list.")
    if archive.getinfo("manifest.json").file_size > MAX_MANIFEST_BYTES or sum(
        entry.file_size for entry in archive.infolist()
    ) > MAX_PACK_BYTES + MAX_MANIFEST_BYTES:
        raise ValueError("The studio pack exceeds the import size limit.")
    data = json.loads(archive.read("manifest.json"))
    if not isinstance(data, dict) or data.get("format") != PACK_FORMAT:
        raise ValueError("Expected a Mariana studio sample pack.")
    items = data.get("samples")
    if not isinstance(items, list) or not items or len(items) != len(names) - 1:
        raise ValueError("Invalid studio pack manifest.")
    return items


class StudioSamples:
    def __init__(self, database: Path):
        self.database = database

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        self.database.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database)
        try:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS samples (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "kind TEXT NOT NULL, tags TEXT NOT NULL, duration REAL NOT NULL, "
                "sha256 TEXT NOT NULL, audio BLOB NOT NULL)"
            )
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _put(connection: sqlite3.Connection, sample: Sample, raw: bytes) -> None:
        connection.execute(
            "INSERT INTO samples VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
            (sample.id, sample.name, sample.kind, json.dumps(sample.tags), sample.duration, sample.sha256, raw),
        )

    def add(self, source: Path, name: str, kind: str, tags: list[str]) -> Sample:
        with source.open("rb") as stream:
            raw = stream.read(MAX_SAMPLE_BYTES + 1)
        sample = _sample(raw, name, kind, tags)
        with self._connect() as connection:
            self._put(connection, sample, raw)
        return sample

    def find(self, query: str = "") -> list[Sample]:
        needle = query.casefold().strip()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, name, kind, tags, duration, sha256 FROM samples ORDER BY name COLLATE NOCASE, id"
            ).fetchall()
        samples = [Sample(row[0], row[1], row[2], tuple(json.loads(row[3])), row[4], row[5]) for row in rows]
        return [sample for sample in samples if needle in " ".join(
            (sample.id, sample.name, sample.kind, *sample.tags),
        ).casefold()]

    @staticmethod
    def _audio(connection: sqlite3.Connection, identity: str) -> bytes:
        row = connection.execute("SELECT audio FROM samples WHERE id = ?", (identity,)).fetchone()
        if row is None:
            raise ValueError(f"No studio sample has ID {identity}.")
        return bytes(row[0])

    def get(self, identity: str) -> tuple[Sample, bytes]:
        samples = self.find(identity)
        sample = next((item for item in samples if item.id == identity), None)
        if sample is None:
            raise ValueError(f"No studio sample has ID {identity}.")
        with self._connect() as connection:
            return sample, self._audio(connection, identity)

    def export_pack(self, destination: Path, identities: list[str]) -> int:
        all_samples = {sample.id: sample for sample in self.find()}
        selection = list(dict.fromkeys(identities)) or list(all_samples)
        if any(identity not in all_samples for identity in selection):
            raise ValueError("An export ID is missing. Run soundbank sample list.")
        if not selection or len(selection) > MAX_PACK_SAMPLES:
            raise ValueError("Choose between 1 and 256 samples to export.")
        manifest = json.dumps({
            "format": PACK_FORMAT, "samples": [asdict(all_samples[identity]) for identity in selection],
        }, ensure_ascii=False).encode("utf-8")
        if len(manifest) > MAX_MANIFEST_BYTES:
            raise ValueError("Choose fewer samples to keep pack metadata within the size limit.")
        output = destination.open("xb")
        try:
            with output, self._connect() as connection, ZipFile(output, "w", compression=ZIP_STORED) as archive:
                size = 0
                archive.writestr("manifest.json", manifest)
                for identity in selection:
                    data = self._audio(connection, identity)
                    size += len(data)
                    if size > MAX_PACK_BYTES:
                        raise ValueError("Choose fewer samples. A studio pack is limited to 128 MiB.")
                    archive.writestr(f"samples/{identity}.wav", data)
        except (OSError, ValueError, sqlite3.Error):
            destination.unlink()
            raise
        return len(selection)

    def import_pack(self, source: Path) -> int:
        if source.stat().st_size > MAX_PACK_BYTES + 2 * MAX_MANIFEST_BYTES:
            raise ValueError("The studio pack exceeds the import size limit.")
        try:
            with ZipFile(source) as archive, self._connect() as connection:
                items = _manifest(archive)
                seen: set[str] = set()
                available = set(archive.namelist())
                for item in items:
                    identity = item.get("id") if isinstance(item, dict) else None
                    if not isinstance(identity, str) or not _ID.fullmatch(identity) or identity in seen:
                        raise ValueError("Invalid or duplicate studio sample ID.")
                    entry = f"samples/{identity}.wav"
                    if entry not in available or archive.getinfo(entry).file_size > MAX_SAMPLE_BYTES:
                        raise ValueError("A studio sample is missing or larger than 32 MiB.")
                    raw = archive.read(entry)
                    sample = _sample(raw, item.get("name"), item.get("kind"), item.get("tags"))
                    if sample.id != identity or sample.sha256 != item.get("sha256"):
                        raise ValueError(f"Studio sample {identity} failed its integrity check.")
                    self._put(connection, sample, raw)
                    seen.add(identity)
        except (BadZipFile, RuntimeError, UnicodeError) as error:
            raise ValueError("Could not read the studio sample pack.") from error
        return len(seen)
