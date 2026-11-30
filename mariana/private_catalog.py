"""Owner-local catalog for private, edition-addressed PCM masters."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
import struct
import tempfile
import wave
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path
from typing import IO, BinaryIO

from mariana.catalog_manifest import MANIFEST_LIMIT, SHA256, CatalogAsset, ManifestError, parse_manifest


class CatalogError(ValueError):
    """A catalog operation could not be completed."""


class CatalogUnavailable(CatalogError):
    """The requested edition is absent or withdrawn."""


@dataclass(frozen=True)
class EditionInfo:
    recording_id: str
    edition_id: str
    asset_id: str
    duration_ms: int
    byte_length: int
    sha256: str
    sample_rate: int
    channels: int
    sample_width: int


_INFO_COLUMNS = "recording_id, edition_id, asset_id, duration_ms, byte_length, sha256, sample_rate, channels, sample_width"
_SCHEMA = """
    CREATE TABLE IF NOT EXISTS editions (
        recording_id TEXT NOT NULL, edition_id TEXT NOT NULL, asset_id TEXT NOT NULL,
        duration_ms INTEGER NOT NULL, byte_length INTEGER NOT NULL, sha256 TEXT NOT NULL,
        sample_rate INTEGER NOT NULL, channels INTEGER NOT NULL, sample_width INTEGER NOT NULL,
        manifest BLOB NOT NULL, withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
        PRIMARY KEY(recording_id, edition_id)
    )
""".strip()


def _regular(path: Path) -> BufferedReader:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise CatalogError("A regular catalog file is required.")
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise CatalogError("A regular catalog file is required.")
        return open(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _verify_wav(stream: IO[bytes], asset: CatalogAsset) -> tuple[int, int, int]:
    stream.seek(0)
    with wave.open(stream, "rb") as audio:
        rate, channels, width = audio.getframerate(), audio.getnchannels(), audio.getsampwidth()
        frames = audio.getnframes()
        if (audio.getcomptype() != "NONE" or width not in (1, 2, 3, 4) or not frames or not rate
                or abs(frames * 1000 - asset.duration_ms * rate) * 2 > rate):
            raise CatalogError("Expected a nonempty integer PCM WAV with the declared duration.")
        remaining = frames * channels * width
        while remaining:
            block = audio.readframes(min(frames, max(1, 65536 // (channels * width))))
            if not block:
                raise CatalogError("The PCM data is truncated.")
            remaining -= len(block)
            if remaining < 0:
                raise CatalogError("The PCM data contains an incomplete frame.")
        if audio.readframes(1):
            raise CatalogError("The PCM data contains an incomplete frame.")
    return rate, channels, width


def _copy_master(source: Path, output: IO[bytes], asset: CatalogAsset) -> tuple[int, int, int]:
    digest = hashlib.sha256()
    with _regular(source) as incoming:
        remaining = asset.byte_length
        if os.fstat(incoming.fileno()).st_size != remaining:
            raise CatalogError("Master length differs from its manifest.")
        while remaining:
            block = incoming.read(min(remaining, 1024 * 1024))
            if not block:
                raise CatalogError("The master changed during ingest.")
            output.write(block)
            digest.update(block)
            remaining -= len(block)
        if incoming.read(1) or digest.hexdigest() != asset.sha256:
            raise CatalogError("Master digest differs from its manifest.")
    output.flush()
    os.fsync(output.fileno())
    try:
        return _verify_wav(output, asset)
    except (wave.Error, EOFError, RuntimeError, struct.error):
        raise CatalogError("The selected audio is not a supported PCM WAV.") from None


class PrivateCatalog:
    """A private directory belonging to one OS user. A recording/edition pair binds one pilot master."""

    def __init__(self, root: Path):
        self.root = Path(root).absolute()
        self._index = self.root / "catalog.sqlite3"
        try:
            self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = self.root.lstat()
            if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and (
                info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077
            )):
                raise CatalogError("Choose a catalog directory private to the current OS user.")
            flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            if self._index.is_symlink():
                raise CatalogError("Invalid catalog index.")
            fd = os.open(self._index, flags, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise CatalogError("Invalid catalog index.")
            finally:
                os.close(fd)
            with self._database() as db:
                db.execute(_SCHEMA)
        except OSError:
            raise CatalogError("Private catalog storage could not be opened.") from None

    @contextmanager
    def _database(self) -> Iterator[sqlite3.Connection]:
        try:
            with closing(sqlite3.connect(self._index, timeout=30)) as db, db:
                yield db
        except (sqlite3.Error, OSError):
            raise CatalogError("Private catalog storage is unavailable.") from None

    def _blob(self, digest: str) -> Path:
        if not SHA256.fullmatch(digest):
            raise CatalogError("Invalid catalog index.")
        # Private objects must stay outside the ordinary media-library extension set.
        return self.root / (digest + ".blob")

    def _publish_blob(self, temp: Path, digest: str) -> None:
        # Called under the catalog write transaction. A failed commit leaves at most
        # an unindexed object, so retries can validate and reuse it.
        dest = self._blob(digest)
        if dest.exists():
            with _regular(dest) as existing:
                if hashlib.file_digest(existing, "sha256").hexdigest() != digest:
                    raise CatalogError("Stored master failed integrity verification.")
            return
        os.replace(temp, dest)
        if os.name == "posix":
            directory = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)

    def ingest(self, manifest: Path, asset_id: str, master: Path) -> str:
        """Verify and persist one original master. A withdrawn identity stays withdrawn."""
        try:
            with _regular(Path(manifest)) as stream:
                payload = stream.read(MANIFEST_LIMIT + 1)
            edition = parse_manifest(payload)
            asset = next((a for a in edition.assets if a.asset_id == asset_id), None)
            if asset is None or asset.role != "audio" or not {"local_playback", "stream"} <= asset.permissions:
                raise CatalogError("An audio asset with both local playback and streaming permission is required.")
            if (asset.duration_ms != edition.duration_ms or asset.anchors[0] != (0, 0)
                    or asset.anchors[-1] != (asset.duration_ms, asset.duration_ms)
                    or any(e != a for e, a in asset.anchors)):
                raise CatalogError("The pilot master must share the full edition timeline.")
            reference = (edition.recording_id, edition.edition_id)
            # Skip reading the submitted master for a known withdrawn edition.
            # The write transaction checks again in case withdrawal races with copying.
            with self._database() as db:
                if db.execute(
                    "SELECT 1 FROM editions WHERE recording_id=? AND edition_id=? AND withdrawn=1", reference,
                ).fetchone():
                    raise CatalogUnavailable("The edition is unavailable.")
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".ingest-", delete_on_close=False) as stage:
                rate, channels, width = _copy_master(Path(master), stage.file, asset)
                stage.close()  # Windows needs the staging handle closed before rename.
                with self._database() as db:
                    db.execute("BEGIN IMMEDIATE")
                    previous = db.execute(
                        "SELECT asset_id, manifest, withdrawn FROM editions WHERE recording_id=? AND edition_id=?",
                        reference,
                    ).fetchone()
                    if previous:
                        if previous[2]:
                            raise CatalogUnavailable("The edition is unavailable.")
                        if previous[0] != asset_id or parse_manifest(previous[1]) != edition:
                            raise CatalogError("The edition already has a different master or declaration.")
                    self._publish_blob(Path(stage.name), asset.sha256)
                    if previous:
                        return "already-present"
                    db.execute(
                        f"INSERT INTO editions ({_INFO_COLUMNS}, manifest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (*reference, asset_id, asset.duration_ms, asset.byte_length, asset.sha256,
                         rate, channels, width, payload),
                    )
                return "ingested"
        except ManifestError as exc:
            raise CatalogError(str(exc)) from None
        except OSError:
            raise CatalogError("The master or manifest could not be ingested.") from None

    @staticmethod
    def _active(db: sqlite3.Connection, recording_id: str, edition_id: str) -> EditionInfo:
        row = db.execute(
            f"SELECT {_INFO_COLUMNS} FROM editions WHERE recording_id=? AND edition_id=? AND withdrawn=0",
            (recording_id, edition_id),
        ).fetchone()
        if row is None:
            raise CatalogUnavailable("The edition is unavailable.")
        return EditionInfo(*row)

    def describe(self, recording_id: str, edition_id: str) -> EditionInfo:
        with self._database() as db:
            return self._active(db, recording_id, edition_id)

    def open_audio(self, recording_id: str, edition_id: str) -> tuple[EditionInfo, BinaryIO]:
        """Authorize a fresh read and return an open seekable handle owned by the caller."""
        with self._database() as db:
            db.execute("BEGIN")
            info = self._active(db, recording_id, edition_id)
            stream = _regular(self._blob(info.sha256))
            try:
                if os.fstat(stream.fileno()).st_size != info.byte_length:
                    raise CatalogError("Stored master length differs from its manifest.")
                return info, stream
            except BaseException:
                stream.close()
                raise

    def withdraw(self, recording_id: str, edition_id: str) -> None:
        with self._database() as db:
            result = db.execute("UPDATE editions SET withdrawn=1 WHERE recording_id=? AND edition_id=?",
                                (recording_id, edition_id))
            if not result.rowcount:
                raise CatalogUnavailable("The edition is unavailable.")
