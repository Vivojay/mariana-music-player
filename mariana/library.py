"""Incremental, resumable indexing for the user-managed ``lib.lib`` roots."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from mutagen import File as MutagenFile  # pyright: ignore[reportMissingImports]
from mutagen import MutagenError  # pyright: ignore[reportMissingImports]

from .audio_headers import PROBE_TAGS, audio_header_payload
from .chapters import normalize_chapters
from .content_advisories import declared_metadata
from .database import MarianaDatabase
from .identity import IdentificationError, IdentificationService, fingerprint_file
from .loudness import (
    LoudnessError,
    LoudnessProfile,
    LoudnessRepository,
    RSGainAnalyzer,
    album_identity,
    profile_from_tags,
)
from .media_details import extract_youtube_id, trusted_metadata_text
from .models import MediaCapabilities, MediaChapter, MediaRef, MediaSource
from .playback import CREATE_NO_WINDOW, find_executable

APP_DIR = Path(__file__).resolve().parents[1]
DEFAULT_LIBRARY_FILE = APP_DIR / "lib.lib"
PROBE_VERSION = 3
_REMOVED_ROOT = "removed from configured roots"
_SCAN_BATCH_SIZE = 256
# Some demuxers report the audio stream but omit the text in its ID3 chunk,
# MP4 atoms or Vorbis comments. Keep this list limited to public text fields.
_NATIVE_TAG_FIELDS = {
    "tit2": "title", "©nam": "title", "title": "title",
    "tpe1": "artist", "©art": "artist", "artist": "artist",
    "talb": "album", "©alb": "album", "album": "album",
    "tcon": "genre", "©gen": "genre", "genre": "genre",
}


class LibraryError(RuntimeError):
    pass


def _musicbrainz_details(identity: dict[str, Any]) -> dict[str, str]:
    """Project recording credits and credits for each performed work separately."""
    if identity.get("status") != "identified":
        return {}
    recording = (identity.get("metadata") or {}).get("musicbrainz") or {}
    details = {}
    credit = "".join(
        (part.get("name") or (part.get("artist") or {}).get("name") or "") + (part.get("joinphrase") or "")
        for part in recording.get("artist-credit") or []
    ).strip()
    if credit:
        details["musicbrainz_recording_artist"] = credit
    genres = [item["name"] for item in recording.get("genres") or [] if item.get("name") and item.get("count", 0) >= 0]
    if genres:
        details["musicbrainz_genres"] = ", ".join(dict.fromkeys(genres))
    works = [
        relation["work"] for relation in recording.get("relations") or []
        if relation.get("type") == "performance" and relation.get("work")
    ]
    roles = {"composer": "composer", "lyricist": "lyricist", "writer": "songwriter"}
    contributions: dict[str, list[str]] = {}
    for work in works:
        for relation in work.get("relations") or []:
            role = roles.get(relation.get("type"))
            name = relation.get("target-credit") or (relation.get("artist") or {}).get("name")
            if role and name:
                label = f"{name} ({work['title']})" if len(works) > 1 and work.get("title") else name
                contributions.setdefault(role, []).append(label)
    for role, names in contributions.items():
        details[f"musicbrainz_{role}"] = ", ".join(dict.fromkeys(names))
    return details


@dataclass(frozen=True, slots=True)
class ScanResult:
    scan_id: str
    discovered: int
    changed: int
    unavailable_roots: int
    errors: int


@dataclass(frozen=True, slots=True)
class LibraryJob:
    job_id: int
    library_id: str
    stage: str
    path: Path
    attempts: int
    full_scan: bool = False


@dataclass(frozen=True, slots=True)
class LibraryRenameTarget:
    """Immutable filesystem identity captured before rename confirmation."""

    library_id: str
    path: Path
    file_signature: tuple[int, int, int, int]


def path_key(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(os.fspath(path))).casefold()


def parse_library_file(path: Path | str = DEFAULT_LIBRARY_FILE) -> list[Path]:
    source = Path(path)
    if not source.is_file():
        return []
    roots: list[Path] = []
    seen: set[str] = set()
    for raw in source.read_text(encoding="utf-8-sig").splitlines():
        value = raw.strip()
        if not value or value.startswith("#"):
            continue
        value = re.sub(r"%([^%]+)%", lambda match: os.environ.get(match.group(1), match.group(0)), value)
        expanded = Path(os.path.expandvars(os.path.expanduser(value))).absolute()
        key = path_key(expanded)
        if key not in seen:
            seen.add(key)
            roots.append(expanded)
    return roots


def root_kind(path: Path) -> str:
    value = str(path)
    if value.startswith(("\\\\", "//")):
        return "network"
    if sys.platform == "win32":
        try:
            import ctypes

            drive_type = ctypes.windll.kernel32.GetDriveTypeW(path.anchor)
            if drive_type == 2:
                return "removable"
            if drive_type == 4:
                return "network"
        except (AttributeError, OSError):
            pass
    else:
        try:
            import psutil

            resolved = path.resolve()
            partitions = sorted(psutil.disk_partitions(all=True), key=lambda item: len(item.mountpoint), reverse=True)
            partition = next(
                (item for item in partitions if resolved == Path(item.mountpoint) or Path(item.mountpoint) in resolved.parents),
                None,
            )
            if partition:
                network_types = {"nfs", "nfs4", "cifs", "smbfs", "sshfs", "afpfs", "davfs", "fuse.sshfs"}
                if partition.fstype.casefold() in network_types or "remote" in partition.opts.casefold():
                    return "network"
                if sys.platform == "darwin" and partition.mountpoint.startswith("/Volumes/"):
                    return "removable"
                if sys.platform.startswith("linux") and partition.mountpoint.startswith(("/media/", "/run/media/")):
                    return "removable"
        except (ImportError, OSError):
            pass
    return "local"


def file_key(stat: os.stat_result) -> str | None:
    device = getattr(stat, "st_dev", 0)
    inode = getattr(stat, "st_ino", 0)
    return f"{device}:{inode}" if inode else None


def directory_status(path: Path) -> tuple[bool, str | None]:
    """Return directory availability without letting an inaccessible root abort startup."""
    try:
        return path.is_dir(), None
    except OSError as error:
        return False, f"root unavailable: {error}"


def content_signature(path: Path, size: int, chunk_size: int = 65_536) -> str:
    digest = hashlib.sha256()
    digest.update(str(size).encode("ascii"))
    with path.open("rb") as stream:
        digest.update(stream.read(chunk_size))
        if size > chunk_size:
            stream.seek(max(0, size - chunk_size))
            digest.update(stream.read(chunk_size))
    return digest.hexdigest()


def _safe_text(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "text"):
        value = value.text
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(item) for item in value if item is not None)
    text = str(value).strip()
    return text or None


def _complete_album_group(rows: list[Any]) -> bool:
    """Require explicit track totals before applying album gain to a group."""
    if len(rows) < 2:
        return False
    seen: set[tuple[int, int]] = set()
    totals: dict[int, int] = {}
    for row in rows:
        metadata = json.loads(row["metadata_json"] or "{}")
        track_text = str(metadata.get("track") or "")
        disc_text = str(metadata.get("disc") or "1")
        track_parts = track_text.split("/", 1)
        disc_parts = disc_text.split("/", 1)
        try:
            track = int(track_parts[0])
            total = int(track_parts[1])
            disc = int(disc_parts[0])
        except (IndexError, TypeError, ValueError):
            return False
        if track < 1 or total < 1 or track > total or (disc, track) in seen:
            return False
        seen.add((disc, track))
        if disc in totals and totals[disc] != total:
            return False
        totals[disc] = total
    return all(sum(item_disc == disc for item_disc, _ in seen) == total for disc, total in totals.items())


class LibraryCatalog:
    def __init__(
        self,
        database: MarianaDatabase,
        *,
        library_file: Path | str = DEFAULT_LIBRARY_FILE,
        supported_extensions: Iterable[str] = (),
        ffmpeg_bin: str | None = None,
        fpcalc_bin: str | None = None,
        identity_service: IdentificationService | None = None,
        online_enrichment: bool = False,
        rsgain_bin: str | None = None,
        analyze_loudness: bool = False,
        managed_roots: Callable[[], Iterable[tuple[Path, str]]] | None = None,
    ) -> None:
        self.database = database
        self.library_file = Path(library_file)
        self.supported_extensions = {
            extension.casefold() if str(extension).startswith(".") else f".{str(extension).casefold()}"
            for extension in supported_extensions
        }
        self.ffmpeg_bin = ffmpeg_bin
        self.fpcalc_bin = fpcalc_bin
        self.identity_service = identity_service
        self.online_enrichment = online_enrichment
        self.loudness = LoudnessRepository(database)
        self.rsgain = RSGainAnalyzer(rsgain_bin)
        self.analyze_loudness = analyze_loudness
        self.managed_roots = managed_roots or (lambda: ())
        self._scan_lock = threading.Lock()
        self.completed_scan_id: str | None = None
        self._reader_lock = threading.Lock()
        self._reader_counts = {"mutagen": 0, "ffprobe": 0}

    def roots(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.database.fetchall("SELECT * FROM library_roots ORDER BY path_key")]

    def sync_roots(self) -> list[dict[str, Any]]:
        configured = [(root, "library-file") for root in parse_library_file(self.library_file)]
        configured.extend((Path(root), origin) for root, origin in self.managed_roots())
        configured_keys = {path_key(root) for root, _origin in configured}
        now = time.time()
        with self.database.transaction() as connection:
            for root, origin in configured:
                key = path_key(root)
                root_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
                available, error = directory_status(root)
                connection.execute(
                    "INSERT INTO library_roots(root_id, path, path_key, kind, origin, available, last_seen, error) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(path_key) DO UPDATE SET "
                    "path=excluded.path, kind=excluded.kind, available=excluded.available, "
                    "origin=excluded.origin, last_seen=COALESCE(excluded.last_seen, library_roots.last_seen), "
                    "error=excluded.error",
                    (root_id, str(root), key, root_kind(root), origin, int(available), now if available else None, error),
                )
            if configured_keys:
                placeholders = ",".join("?" for _ in configured_keys)
                connection.execute(
                    f"UPDATE library_roots SET available=0, error=? "
                    f"WHERE path_key NOT IN ({placeholders})",
                    (_REMOVED_ROOT, *configured_keys),
                )
            else:
                connection.execute("UPDATE library_roots SET available=0, error=?", (_REMOVED_ROOT,))
        return self.roots()

    def _walk(self, root: Path) -> Iterable[tuple[Path, os.stat_result]]:
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                entries = list(os.scandir(directory))
            except OSError as error:
                raise LibraryError(f"Cannot scan {directory}: {error}") from error
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    path = Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        if path.name == ".mariana-partials" or re.fullmatch(r"\..+\.extract-[0-9a-f]{32}", path.name):
                            continue
                        name = path.name.casefold()
                        if (name in {".venv", "site-packages", "dist-packages", "node_modules", ".pytest_cache"}
                                or re.fullmatch(r"\.test-tmp(?:-\d+)?|pytest-of-.+", name)
                                or (path / "pyvenv.cfg").is_file()):
                            continue
                        pending.append(path)
                    elif entry.is_file(follow_symlinks=False):
                        if path.name.startswith(".") and re.search(r"\.[0-9a-f]{32}\.partial\.[^.]+$", path.name):
                            continue
                        if not self.supported_extensions or path.suffix.casefold() in self.supported_extensions:
                            yield path, entry.stat(follow_symlinks=False)
                except OSError:
                    continue

    def _schedule(self, connection, library_id: str, stage: str, priority: int = 0) -> None:
        now = time.time()
        connection.execute(
            "INSERT INTO library_jobs(library_id, stage, status, priority, created_at, updated_at) "
            "VALUES(?, ?, 'pending', ?, ?, ?) ON CONFLICT(library_id, stage) DO UPDATE SET "
            "status='pending', priority=excluded.priority, attempts=0, lease_owner=NULL, lease_until=NULL, "
            "next_retry=0, error_code=NULL, error_text=NULL, updated_at=excluded.updated_at",
            (library_id, stage, priority, now, now),
        )

    def _discover_file(
        self,
        root_id: str,
        path: Path,
        stat: os.stat_result,
        generation: str,
        full: bool,
    ) -> tuple[bool, str]:
        key = path_key(path)
        existing = self.database.fetchone("SELECT * FROM library_files WHERE path_key=?", (key,))
        changed = full or existing is None or existing["size"] != stat.st_size or existing["mtime_ns"] != stat.st_mtime_ns
        now = time.time()
        if existing and not changed:
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE library_files SET state='available', missing_since=NULL, root_id=?, scan_generation=?, updated_at=? "
                    "WHERE library_id=?",
                    (root_id, generation, now, existing["library_id"]),
                )
                if int(existing["probe_version"] or 0) < PROBE_VERSION:
                    self._schedule(connection, existing["library_id"], "probe", priority=100)
            return False, existing["library_id"]

        identity = file_key(stat)
        moved = self.database.fetchone(
            "SELECT * FROM library_files WHERE file_key=? ORDER BY updated_at DESC LIMIT 1", (identity,)
        ) if identity else None
        signature = content_signature(path, stat.st_size)
        if moved is None:
            candidates = self.database.fetchall(
                "SELECT * FROM library_files WHERE root_id=? AND content_signature=? AND size=? "
                "AND scan_generation<>? ORDER BY updated_at DESC",
                (root_id, signature, stat.st_size, generation),
            )
            moved = next(
                (candidate for candidate in candidates if not Path(candidate["canonical_path"]).is_file()),
                None,
            )
        row = existing or moved
        library_id = row["library_id"] if row else uuid.uuid4().hex
        with self.database.transaction() as connection:
            if moved and moved["path_key"] != key:
                connection.execute("DELETE FROM library_files WHERE path_key=? AND library_id<>?", (key, library_id))
            connection.execute(
                "INSERT INTO library_files(library_id, root_id, canonical_path, path_key, file_key, "
                "content_signature, size, mtime_ns, extension, state, scan_generation, metadata_json, "
                "features_json, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 'available', ?, '{}', '{}', ?) "
                "ON CONFLICT(library_id) DO UPDATE SET root_id=excluded.root_id, canonical_path=excluded.canonical_path, "
                "path_key=excluded.path_key, file_key=excluded.file_key, content_signature=excluded.content_signature, "
                "size=excluded.size, mtime_ns=excluded.mtime_ns, extension=excluded.extension, state='available', "
                "missing_since=NULL, scan_generation=excluded.scan_generation, fingerprint=NULL, "
                "fingerprint_duration=NULL, updated_at=excluded.updated_at",
                (
                    library_id,
                    root_id,
                    str(path.absolute()),
                    key,
                    identity,
                    signature,
                    stat.st_size,
                    stat.st_mtime_ns,
                    path.suffix.casefold(),
                    generation,
                    now,
                ),
            )
            self._schedule(connection, library_id, "probe", priority=100)
        return True, library_id

    def _discover_batch(
        self, root_id: str, entries: list[tuple[Path, os.stat_result]], generation: str, full: bool,
    ) -> int:
        keys = [path_key(path) for path, _ in entries]
        if full or len(set(keys)) != len(keys):
            return sum(self._discover_file(root_id, path, stat, generation, full)[0] for path, stat in entries)

        pending = []
        seen = []
        needs_probe = []
        now = time.time()
        placeholders = ",".join("?" for _ in keys)
        with self.database.transaction() as connection:
            indexed = {
                row["path_key"]: row
                for row in connection.execute(
                    "SELECT library_id,path_key,size,mtime_ns,probe_version FROM library_files "
                    f"WHERE path_key IN ({placeholders})", keys,
                )
            }
            for key, (path, stat) in zip(keys, entries, strict=True):
                row = indexed.get(key)
                if row is None or row["size"] != stat.st_size or row["mtime_ns"] != stat.st_mtime_ns:
                    pending.append((path, stat))
                    continue
                seen.append((root_id, generation, now, row["library_id"]))
                if int(row["probe_version"] or 0) < PROBE_VERSION:
                    needs_probe.append(row["library_id"])
            connection.executemany(
                "UPDATE library_files SET state='available',missing_since=NULL,root_id=?,scan_generation=?,updated_at=? "
                "WHERE library_id=?", seen,
            )
            for library_id in needs_probe:
                self._schedule(connection, library_id, "probe", priority=100)
        return sum(self._discover_file(root_id, path, stat, generation, full)[0] for path, stat in pending)

    def scan(self, mode: str = "changed") -> ScanResult:
        if mode not in {"changed", "full"}:
            raise LibraryError("Library scan mode must be 'changed' or 'full'")
        # The watcher and a manual reload must not replace each other's scan markers.
        with self._scan_lock:
            self.completed_scan_id = None
            result = self._scan(mode)
            if not result.errors:
                self.completed_scan_id = result.scan_id
            return result

    def scanned_media(
        self, previous: str | None, members: tuple[tuple[str, str], ...],
    ) -> tuple[str | None, list[MediaRef] | None]:
        """Return a changed, completed library view. Never wait for an active directory walk."""
        if previous == self.completed_scan_id or not self._scan_lock.acquire(blocking=False):
            return previous, None
        try:
            if self.completed_scan_id is None:
                return previous, None
            rows = self.database.fetchall(
                "SELECT library_id, canonical_path FROM library_files WHERE state='available' ORDER BY path_key"
            )
            current = tuple((r["library_id"], r["canonical_path"]) for r in rows)
            return self.completed_scan_id, None if current == members else self.media_refs()
        finally:
            self._scan_lock.release()

    def _scan(self, mode: str) -> ScanResult:
        scan_id = uuid.uuid4().hex
        now = time.time()
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO library_scan_runs(scan_id, mode, status, started_at) VALUES(?, ?, 'running', ?)",
                (scan_id, mode, now),
            )
        discovered = changed = unavailable = errors = 0
        for root in self.sync_roots():
            if root["error"] == _REMOVED_ROOT:
                continue
            root_path = Path(root["path"])
            available, availability_error = directory_status(root_path)
            if not available:
                unavailable += 1
                with self.database.transaction() as connection:
                    connection.execute(
                        "UPDATE library_roots SET available=0, error=?, backoff_until=? WHERE root_id=?",
                        (availability_error or "root unavailable", now + 60, root["root_id"]),
                    )
                continue
            # Scan markers are shared with other processes. Only retire a row we saw
            # at the start of this walk, never a path we visited or another scan updated.
            unseen = {
                row["path_key"]: (row["library_id"], row["scan_generation"])
                for row in self.database.fetchall(
                    "SELECT library_id, path_key, scan_generation FROM library_files "
                    "WHERE root_id=? AND state='available'", (root["root_id"],),
                )
            }
            entries = []
            try:
                for entry in self._walk(root_path):
                    unseen.pop(path_key(entry[0]), None)
                    discovered += 1
                    entries.append(entry)
                    if len(entries) == _SCAN_BATCH_SIZE:
                        changed += self._discover_batch(root["root_id"], entries, scan_id, mode == "full")
                        entries.clear()
            except LibraryError as error:
                if entries:
                    changed += self._discover_batch(root["root_id"], entries, scan_id, mode == "full")
                errors += 1
                with self.database.transaction() as connection:
                    connection.execute(
                        "UPDATE library_roots SET available=0, error=? WHERE root_id=?",
                        (str(error), root["root_id"]),
                    )
                continue
            if entries:
                changed += self._discover_batch(root["root_id"], entries, scan_id, mode == "full")
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE library_roots SET available=1, last_seen=?, last_scan=?, backoff_until=NULL, error=NULL "
                    "WHERE root_id=?",
                    (time.time(), time.time(), root["root_id"]),
                )
                if unseen:
                    finished = time.time()
                    connection.executemany(
                        "UPDATE library_files SET state='missing', missing_since=COALESCE(missing_since, ?), updated_at=? "
                        "WHERE library_id=? AND path_key=? AND root_id=? AND state='available' AND scan_generation IS ?",
                        [(finished, finished, identity, key, root["root_id"], generation)
                         for key, (identity, generation) in unseen.items()],
                    )
        with self.database.transaction() as connection:
            # A removed root can still exist on disk. Retain its catalog IDs for re-inclusion.
            connection.execute(
                "UPDATE library_files SET state='missing', missing_since=COALESCE(missing_since, ?), updated_at=? "
                "WHERE state='available' AND root_id IN (SELECT root_id FROM library_roots WHERE error=?)",
                (time.time(), time.time(), _REMOVED_ROOT),
            )
            connection.execute(
                "UPDATE library_scan_runs SET status='complete', discovered=?, changed=?, unavailable_roots=?, "
                "errors=?, finished_at=? WHERE scan_id=?",
                (discovered, changed, unavailable, errors, time.time(), scan_id),
            )
        return ScanResult(scan_id, discovered, changed, unavailable, errors)

    def paths(self, *, include_missing: bool = False) -> list[str]:
        condition = "" if include_missing else "WHERE state='available'"
        return [
            row["canonical_path"]
            for row in self.database.fetchall(
                f"SELECT canonical_path FROM library_files {condition} ORDER BY path_key"
            )
        ]

    def _trusted_download_metadata(self, path: Path, youtube_id: str | None) -> dict[str, Any]:
        """Return only safe metadata from a completed Mariana download with strong provenance."""
        output_path = str(path.resolve())
        canonical_url = f"https://www.youtube.com/watch?v={youtube_id}" if youtube_id else ""
        rows = self.database.fetchall(
            "SELECT output_path,metadata_json FROM download_items "
            "WHERE state='completed' AND (output_path=? OR canonical_url=?) "
            "ORDER BY CASE WHEN output_path=? THEN 0 ELSE 1 END,item_id DESC LIMIT 20",
            (output_path, canonical_url, output_path),
        )
        for row in rows:
            metadata = json.loads(row["metadata_json"] or "{}")
            if "output_stat" in metadata and row["output_path"] == output_path:
                try:
                    current = path.stat()
                except OSError:
                    continue
                if metadata["output_stat"] != [current.st_size, current.st_mtime_ns]:
                    continue
            if (
                metadata.get("metadata_source") != "youtube-download"
                or metadata.get("metadata_confidence") != "trusted"
            ):
                continue
            stored_id = str(metadata.get("video_id") or metadata.get("youtube_id") or "")
            if stored_id and not re.fullmatch(r"[A-Za-z0-9_-]{11}", stored_id):
                continue
            candidate_id = stored_id or extract_youtube_id(metadata, row["output_path"])
            if youtube_id and candidate_id != youtube_id:
                continue
            title = trusted_metadata_text(
                metadata.get("source_title") or metadata.get("title"),
                youtube_id=candidate_id,
            )
            if not title:
                continue
            artist = trusted_metadata_text(
                metadata.get("source_artist")
                or metadata.get("artist")
                or metadata.get("source_uploader")
                or metadata.get("source_channel"),
                youtube_id=candidate_id,
            )
            result: dict[str, Any] = {
                "title": title,
                "source_title": title,
                "metadata_source": "youtube-download",
                "metadata_confidence": "trusted",
            }
            if artist:
                result.update({"artist": artist, "source_artist": artist})
            for key in ("source_uploader", "source_channel"):
                if value := trusted_metadata_text(metadata.get(key), youtube_id=candidate_id):
                    result[key] = value
            if candidate_id:
                result["youtube_id"] = candidate_id
            if chapters := normalize_chapters(metadata.get("chapters"), metadata.get("duration")):
                result["chapters"] = chapters
            return result
        return {}

    def _metadata_with_download_source(self, path: Path, metadata: dict[str, Any]) -> dict[str, Any]:
        youtube_id = extract_youtube_id(metadata, path.name)
        trusted = self._trusted_download_metadata(path, youtube_id)
        if not trusted:
            return metadata
        return {**metadata, **trusted}

    def media_refs(self) -> list[MediaRef]:
        result = []
        for row in self.database.fetchall(
            "SELECT library_id, canonical_path, metadata_json, content_signature, fingerprint "
            "FROM library_files WHERE state='available' ORDER BY path_key"
        ):
            metadata = json.loads(row["metadata_json"] or "{}")
            chapters = normalize_chapters(metadata.get("chapters"), metadata.get("duration"))
            result.append(
                MediaRef(
                    MediaSource.LOCAL,
                    row["canonical_path"],
                    stable_id=row["library_id"],
                    title=metadata.get("title"),
                    artist=metadata.get("artist"),
                    album=metadata.get("album"),
                    duration=metadata.get("duration"),
                    resolver_data={
                        "library_id": row["library_id"],
                        "content_id": row["content_signature"],
                        "fingerprint": row["fingerprint"],
                        "embedded_advisories": declared_metadata(metadata.get("content_advisory"), metadata.get("nsfw_advisory")),
                    },
                    provenance="library",
                    capabilities=MediaCapabilities(downloadable=False, metadata_available=bool(metadata)),
                    chapters=[MediaChapter.from_dict(item) for item in chapters],
                )
            )
        return result

    def lease_jobs(self, stage: str, limit: int, owner: str, lease_seconds: float = 180) -> list[LibraryJob]:
        now = time.time()
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE library_jobs SET status='pending', lease_owner=NULL, lease_until=NULL "
                "WHERE status='running' AND lease_until<?",
                (now,),
            )
            rows = connection.execute(
                "SELECT j.job_id, j.library_id, j.stage, j.attempts, f.canonical_path, r.mode AS scan_mode "
                "FROM library_jobs j JOIN library_files f ON f.library_id=j.library_id "
                "LEFT JOIN library_scan_runs r ON r.scan_id=f.scan_generation "
                "WHERE j.stage=? AND j.status IN ('pending', 'failed') AND j.next_retry<=? "
                "AND f.state='available' ORDER BY j.priority DESC, j.job_id LIMIT ?",
                (stage, now, max(0, limit)),
            ).fetchall()
            ids = [row["job_id"] for row in rows]
            for job_id in ids:
                connection.execute(
                    "UPDATE library_jobs SET status='running', lease_owner=?, lease_until=?, updated_at=? WHERE job_id=?",
                    (owner, now + lease_seconds, now, job_id),
                )
        return [
            LibraryJob(row["job_id"], row["library_id"], row["stage"], Path(row["canonical_path"]),
                       row["attempts"], row["scan_mode"] == "full")
            for row in rows
        ]

    def _complete(self, job: LibraryJob) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE library_jobs SET status='complete', lease_owner=NULL, lease_until=NULL, "
                "error_code=NULL, error_text=NULL, updated_at=? WHERE job_id=?",
                (time.time(), job.job_id),
            )

    def _fail(self, job: LibraryJob, code: str, error: BaseException) -> None:
        attempts = job.attempts + 1
        delay = min(3600, 2 ** min(attempts, 10))
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE library_jobs SET status='failed', attempts=?, lease_owner=NULL, lease_until=NULL, "
                "next_retry=?, error_code=?, error_text=?, updated_at=? WHERE job_id=?",
                (attempts, time.time() + delay, code, str(error)[:1000], time.time(), job.job_id),
            )

    def _ffprobe_payload(self, job: LibraryJob) -> dict[str, Any]:
        ffprobe = find_executable("ffprobe", self.ffmpeg_bin)
        try:
            result = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration,format_name,bit_rate:stream=codec_type,codec_name,sample_rate,channels,duration:"
                    f"format_tags={PROBE_TAGS}:stream_tags={PROBE_TAGS}:stream_disposition=attached_pic:"
                    "chapter=start_time,end_time:chapter_tags=title",
                    "-of",
                    "json",
                    str(job.path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                check=True,
                creationflags=CREATE_NO_WINDOW,
            )
            return json.loads(result.stdout or "{}")
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
            raise LibraryError(f"FFprobe failed for {job.path}: {error}") from error

    def _probe(self, job: LibraryJob) -> None:
        try:
            mutagen = MutagenFile(job.path, easy=False)
        except (MutagenError, OSError, ValueError, EOFError, OverflowError):
            mutagen = None
        payload = None if job.full_scan else audio_header_payload(job.path, mutagen)
        reader = "mutagen" if payload is not None else "ffprobe"
        if payload is None:
            payload = self._ffprobe_payload(job)
        format_info = payload.get("format") or {}
        streams = payload.get("streams") or []
        audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
        tags = {str(key).casefold(): _safe_text(value) for key, value in (format_info.get("tags") or {}).items()}
        for key, value in (audio.get("tags") or {}).items():
            if text := _safe_text(value):
                tags[str(key).casefold()] = text
        loudness_tags: dict[str, Any] = dict(tags)
        embedded_lyrics = None
        artwork = bool(getattr(mutagen, "pictures", None)) or any(
            (stream.get("disposition") or {}).get("attached_pic") == 1 for stream in streams
        )
        try:
            for key, value in (getattr(mutagen, "tags", {}) or {}).items():
                lowered = str(key).casefold()
                loudness_tags[str(key)] = value
                field = _NATIVE_TAG_FIELDS.get(lowered)
                if reader == "ffprobe" and field and not tags.get(field):
                    native = getattr(value, "text", value)
                    if isinstance(native, (list, tuple)):
                        native = next((item for item in native if isinstance(item, str) and item.strip()), None)
                    if isinstance(native, str) and len(native) <= 1024:
                        tags[field] = trusted_metadata_text(native)
                if any(marker in lowered for marker in ("uslt", "sylt", "lyrics")):
                    embedded_lyrics = embedded_lyrics or _safe_text(value)
                if lowered.startswith(("apic", "covr", "metadata_block_picture", "coverart")):
                    artwork = True
        except (MutagenError, OSError, ValueError):
            pass
        raw_duration = format_info.get("duration") or audio.get("duration")
        try:
            duration = float(raw_duration) if raw_duration is not None and raw_duration != "N/A" else None
        except (TypeError, ValueError):
            duration = None
        youtube_id = extract_youtube_id(tags, job.path.name)
        source_title = trusted_metadata_text(tags.get("mariana_source_title"), youtube_id=youtube_id)
        source_artist = trusted_metadata_text(tags.get("mariana_source_artist"), youtube_id=youtube_id)
        source_uploader = trusted_metadata_text(tags.get("mariana_source_uploader"), youtube_id=youtube_id)
        source_channel = trusted_metadata_text(tags.get("mariana_source_channel"), youtube_id=youtube_id)
        metadata = {
            "title": source_title or tags.get("title"),
            "artist": source_artist or source_uploader or source_channel or tags.get("artist"),
            "album": tags.get("album"),
            "album_artist": tags.get("album_artist") or tags.get("albumartist"),
            "releaser": tags.get("releaser") or tags.get("organization"),
            "distributor": tags.get("distributor"),
            "publisher": tags.get("publisher"),
            "label": tags.get("label") or tags.get("record_label"),
            "youtube_id": youtube_id,
            "webpage_url": tags.get("purl") or tags.get("webpage_url"),
            "source_title": source_title,
            "source_artist": source_artist,
            "source_uploader": source_uploader,
            "source_channel": source_channel,
            "metadata_source": tags.get("mariana_metadata_source"),
            "metadata_confidence": tags.get("mariana_metadata_confidence"),
            **declared_metadata(tags.get("explicit"), tags.get("nsfw")),
            "comment": tags.get("comment") or tags.get("description"),
            "disc": tags.get("disc") or tags.get("discnumber"),
            "release_mbid": tags.get("musicbrainz_albumid") or tags.get("musicbrainz_releaseid") or tags.get("musicbrainz album id"),
            "recording_mbid": tags.get("musicbrainz_recordingid") or tags.get("musicbrainz track id"),
            "metadata_reader": reader,
            "genre": tags.get("genre"),
            "date": tags.get("date") or tags.get("year"),
            "track": tags.get("track") or tags.get("tracknumber"),
            "duration": duration,
            "format": format_info.get("format_name"),
            "bit_rate": format_info.get("bit_rate"),
            "codec": audio.get("codec_name"),
            "sample_rate": audio.get("sample_rate"),
            "channels": audio.get("channels"),
            "artwork_embedded": artwork,
            "chapters": normalize_chapters(payload.get("chapters"), duration),
        }
        metadata = self._metadata_with_download_source(job.path, metadata)
        metadata["chapters"] = normalize_chapters(metadata.get("chapters"), duration)
        library_row = self.database.fetchone(
            "SELECT content_signature FROM library_files WHERE library_id=?", (job.library_id,)
        )
        loudness_profile = profile_from_tags(
            job.library_id,
            loudness_tags,
            metadata=metadata,
            content_signature=library_row["content_signature"] if library_row else None,
        )
        features = {
            key: metadata[key]
            for key in ("artist", "album", "genre", "date", "duration", "codec")
            if metadata.get(key) is not None
        }
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE library_files SET metadata_json=?, embedded_lyrics=?, features_json=?, probe_version=?, "
                "updated_at=? WHERE library_id=?",
                (
                    json.dumps(metadata, ensure_ascii=False, sort_keys=True),
                    embedded_lyrics,
                    json.dumps(features, ensure_ascii=False, sort_keys=True),
                    PROBE_VERSION,
                    time.time(),
                    job.library_id,
                ),
            )
            self._schedule(connection, job.library_id, "fingerprint", priority=50)
            if self.analyze_loudness and loudness_profile is None:
                self._schedule(connection, job.library_id, "loudness", priority=25)
            capabilities = MediaCapabilities(downloadable=False, metadata_available=True)
            connection.execute(
                "INSERT INTO media_items(stable_id, source, original_uri, title, artist, album, duration, "
                "capabilities_json, resolver_json, chapters_json, provenance, updated_at) "
                "VALUES(?, 'local', ?, ?, ?, ?, ?, ?, ?, ?, 'library', ?) "
                "ON CONFLICT(stable_id) DO UPDATE SET original_uri=excluded.original_uri, "
                "title=excluded.title, artist=excluded.artist, album=excluded.album, duration=excluded.duration, "
                "capabilities_json=excluded.capabilities_json, resolver_json=excluded.resolver_json, "
                "chapters_json=excluded.chapters_json, provenance='library', updated_at=excluded.updated_at",
                (
                    job.library_id,
                    str(job.path),
                    metadata.get("title"),
                    metadata.get("artist"),
                    metadata.get("album"),
                    duration,
                    capabilities.to_json(),
                    json.dumps(
                        {
                            "library_id": job.library_id,
                            "tags": {key: value for key, value in metadata.items() if key in {"genre", "date"} and value},
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    json.dumps(metadata["chapters"], ensure_ascii=False, sort_keys=True),
                    time.time(),
                ),
            )
        if loudness_profile is not None:
            self.loudness.save(loudness_profile)
        with self._reader_lock:
            self._reader_counts[reader] += 1

    def _fingerprint(self, job: LibraryJob) -> None:
        duration, fingerprint = fingerprint_file(job.path, self.fpcalc_bin)
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE library_files SET fingerprint=?, fingerprint_duration=?, updated_at=? WHERE library_id=?",
                (fingerprint, duration, time.time(), job.library_id),
            )
            if self.online_enrichment and self.identity_service:
                self._schedule(connection, job.library_id, "enrich", priority=10)

    def _enrich(self, job: LibraryJob) -> None:
        if not self.online_enrichment or not self.identity_service:
            return
        row = self.database.fetchone("SELECT * FROM library_files WHERE library_id=?", (job.library_id,))
        if not row or not row["fingerprint"]:
            raise LibraryError("Fingerprint is unavailable for online enrichment")
        metadata = json.loads(row["metadata_json"] or "{}")
        media = MediaRef(
            MediaSource.LOCAL,
            row["canonical_path"],
            stable_id=row["library_id"],
            title=metadata.get("title"),
            artist=metadata.get("artist"),
            album=metadata.get("album"),
            duration=metadata.get("duration"),
            provenance="library",
        )
        identity = self.identity_service.identify_fingerprint(
            media,
            float(row["fingerprint_duration"]),
            row["fingerprint"],
        )
        self.identity_service.lyrics(media, identity)

    def _loudness(self, job: LibraryJob) -> None:
        row = self.database.fetchone("SELECT * FROM library_files WHERE library_id=?", (job.library_id,))
        if not row:
            raise LibraryError("Library item disappeared before loudness analysis")
        if reused := self.loudness.by_content(row["content_signature"]):
            self.loudness.save(LoudnessProfile(
                **{
                    **asdict(reused),
                    "stable_id": job.library_id,
                    "source": "content-cache",
                    "scanned_at": time.time(),
                }
            ))
            return
        metadata = json.loads(row["metadata_json"] or "{}")
        key = album_identity(metadata)
        group = [row]
        if key:
            candidates = self.database.fetchall(
                "SELECT * FROM library_files WHERE state='available' AND library_id<>? ORDER BY path_key",
                (job.library_id,),
            )
            group.extend(
                candidate
                for candidate in candidates
                if album_identity(json.loads(candidate["metadata_json"] or "{}")) == key
            )
        complete_album = _complete_album_group(group)
        paths = [Path(item["canonical_path"]) for item in group]
        results = self.rsgain.analyze(paths, album=complete_album)
        saved = 0
        for item, path in zip(group, paths, strict=True):
            values = results.get(str(path.resolve()))
            if not values:
                continue
            self.loudness.save(LoudnessProfile(
                stable_id=item["library_id"],
                content_signature=item["content_signature"],
                album_key=key,
                track_gain_db=values.get("track_gain_db"),
                track_peak=values.get("track_peak"),
                album_gain_db=values.get("album_gain_db") if complete_album else None,
                album_peak=values.get("album_peak") if complete_album else None,
                source="rsgain-3.7",
                complete_album=complete_album and values.get("album_gain_db") is not None,
                scanned_at=time.time(),
            ))
            saved += 1
        if not saved:
            raise LibraryError("rsgain returned no matching file results")

    def process_jobs(self, stage: str, *, limit: int = 1, owner: str | None = None) -> int:
        if stage not in {"probe", "fingerprint", "loudness", "enrich"}:
            raise LibraryError(f"Unknown profiling stage: {stage}")
        owner = owner or f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
        jobs = self.lease_jobs(stage, limit, owner)
        for job in jobs:
            try:
                if stage == "probe":
                    self._probe(job)
                elif stage == "fingerprint":
                    self._fingerprint(job)
                elif stage == "loudness":
                    self._loudness(job)
                else:
                    self._enrich(job)
            except (LibraryError, LoudnessError, IdentificationError, OSError) as error:
                self._fail(job, stage, error)
            else:
                self._complete(job)
        return len(jobs)

    @staticmethod
    def _loudness_candidates(mode: str, library_id: str | None) -> tuple[str, tuple[str, ...]]:
        if mode not in {"changed", "full"}:
            raise LibraryError("loudness scan mode must be changed or full")
        parameters: list[str] = []
        where = "f.state='available'"
        if library_id:
            where += " AND f.library_id=?"
            parameters.append(library_id)
        if mode == "changed":
            where += " AND (l.stable_id IS NULL OR l.content_signature IS NOT f.content_signature OR l.error_text IS NOT NULL)"
        return ("FROM library_files f LEFT JOIN loudness_profiles l ON l.stable_id=f.library_id "
                f"WHERE {where}", tuple(parameters))

    def loudness_scan_needs_analyzer(self, mode: str, library_id: str | None = None) -> bool:
        """Use cached signatures to decide whether a foreground scan needs installation."""
        selection, params = self._loudness_candidates(mode, library_id)
        # A targeted rescan drops its own profile. A duplicate's profile is still reusable.
        ignore = " AND c.stable_id<>?" if library_id else ""
        if library_id:
            params += (library_id,)
        return self.database.fetchone(
            f"SELECT 1 {selection} AND NOT EXISTS (SELECT 1 FROM loudness_profiles c "
            "WHERE c.content_signature=f.content_signature AND f.content_signature<>'' AND c.error_text IS NULL"
            f"{ignore}) LIMIT 1", params,
        ) is not None

    def schedule_loudness(self, mode: str = "changed", library_id: str | None = None) -> int:
        selection, params = self._loudness_candidates(mode, library_id)
        rows = self.database.fetchall(f"SELECT f.library_id {selection}", params)
        with self.database.transaction() as connection:
            for row in rows:
                self._schedule(connection, row["library_id"], "loudness", priority=25)
                connection.execute(
                    "UPDATE library_jobs SET status='pending', attempts=0, next_retry=0, lease_owner=NULL, "
                    "lease_until=NULL, error_code=NULL, error_text=NULL, updated_at=? "
                    "WHERE library_id=? AND stage='loudness'",
                    (time.time(), row["library_id"]),
                )
        return len(rows)

    def status(self) -> dict[str, Any]:
        with self._reader_lock:
            readers = self._reader_counts.copy()
        files = self.database.fetchone(
            "SELECT COUNT(*) total, SUM(state='available') available, SUM(state='missing') missing FROM library_files"
        )
        jobs = self.database.fetchall("SELECT stage, status, COUNT(*) count FROM library_jobs GROUP BY stage, status")
        latest = self.database.fetchone("SELECT * FROM library_scan_runs ORDER BY started_at DESC LIMIT 1")
        return {
            "files": dict(files) if files else {"total": 0, "available": 0, "missing": 0},
            "jobs": [dict(row) for row in jobs],
            "metadata_readers": readers,
            "scan": dict(latest) if latest else None,
        }

    def errors(self) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.database.fetchall(
                "SELECT j.job_id, j.library_id, j.stage, j.attempts, j.error_code, j.error_text, "
                "f.canonical_path FROM library_jobs j JOIN library_files f ON f.library_id=j.library_id "
                "WHERE j.status='failed' ORDER BY j.updated_at DESC"
            )
        ]

    def jobs_for(self, library_id: str) -> list[dict[str, Any]]:
        return [
            dict(row)
            for row in self.database.fetchall(
                "SELECT stage,status,attempts,next_retry,error_text FROM library_jobs WHERE library_id=? ORDER BY stage",
                (library_id,),
            )
        ]

    def retry(self, library_id: str | None = None) -> int:
        with self.database.transaction() as connection:
            if library_id:
                cursor = connection.execute(
                    "UPDATE library_jobs SET status='pending', next_retry=0, lease_owner=NULL, lease_until=NULL, "
                    "error_code=NULL, error_text=NULL WHERE library_id=? AND status='failed'",
                    (library_id,),
                )
            else:
                cursor = connection.execute(
                    "UPDATE library_jobs SET status='pending', next_retry=0, lease_owner=NULL, lease_until=NULL, "
                    "error_code=NULL, error_text=NULL WHERE status='failed'"
                )
        return cursor.rowcount

    def clean_missing(self) -> int:
        with self.database.transaction() as connection:
            cursor = connection.execute("DELETE FROM library_files WHERE state='missing'")
        return cursor.rowcount

    def mark_missing(self, library_id: str) -> None:
        now = time.time()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE library_files SET state='missing', missing_since=COALESCE(missing_since, ?), "
                "updated_at=? WHERE library_id=?",
                (now, now, library_id),
            )
            if cursor.rowcount != 1:
                raise LibraryError(f"Unknown library item: {library_id}")

    @staticmethod
    def _rename_signature(file_stat: os.stat_result) -> tuple[int, int, int, int]:
        return (
            int(getattr(file_stat, "st_dev", 0)),
            int(getattr(file_stat, "st_ino", 0)),
            int(file_stat.st_size),
            int(file_stat.st_mtime_ns),
        )

    def bind_rename(self, library_id: str) -> LibraryRenameTarget:
        """Bind one available library row to its current path and file identity."""
        row = self.database.fetchone("SELECT * FROM library_files WHERE library_id=?", (library_id,))
        if not row or row["state"] != "available":
            raise LibraryError(f"Available library item not found: {library_id}")
        source = Path(row["canonical_path"])
        try:
            file_stat = source.stat()
        except OSError as error:
            raise LibraryError("Only available, non-symlink media files can be renamed") from error
        if not source.is_file() or source.is_symlink():
            raise LibraryError("Only available, non-symlink media files can be renamed")
        return LibraryRenameTarget(
            str(row["library_id"]),
            source.resolve(),
            self._rename_signature(file_stat),
        )

    def rename_bound(self, target: LibraryRenameTarget, filename: str) -> Path:
        """Rename exactly one confirmed target, refusing any intervening change."""
        try:
            current = self.bind_rename(target.library_id)
        except LibraryError as error:
            raise LibraryError("Rename target changed after confirmation; run the command again") from error
        if current != target:
            raise LibraryError("Rename target changed after confirmation; run the command again")
        source = current.path
        if Path(filename).name != filename or not filename.strip():
            raise LibraryError("The replacement must be a filename, not a path")
        destination = source.with_name(filename)
        if destination.suffix.casefold() != source.suffix.casefold():
            raise LibraryError("Renaming cannot change the media extension")
        if destination.exists() and path_key(destination) != path_key(source):
            raise LibraryError(f"A file already exists at {destination}")
        if path_key(destination) == path_key(source):
            return source

        try:
            source.replace(destination)
            stat = destination.stat()
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE library_files SET canonical_path=?, path_key=?, file_key=?, size=?, mtime_ns=?, "
                    "updated_at=? WHERE library_id=?",
                    (
                        str(destination.absolute()),
                        path_key(destination),
                        file_key(stat),
                        stat.st_size,
                        stat.st_mtime_ns,
                        time.time(),
                        target.library_id,
                    ),
                )
                connection.execute(
                    "UPDATE media_items SET original_uri=?, updated_at=? WHERE stable_id=?",
                    (str(destination.absolute()), time.time(), target.library_id),
                )
        except Exception as error:
            if destination.exists() and not source.exists():
                try:
                    destination.replace(source)
                except OSError as rollback_error:
                    raise LibraryError(
                        f"Rename failed and the original filename could not be restored: {rollback_error}"
                    ) from error
            raise LibraryError(f"Could not rename indexed media: {error}") from error
        return destination

    def rename(self, library_id: str, filename: str) -> Path:
        """Rename one immediately bound occurrence for non-interactive callers."""
        return self.rename_bound(self.bind_rename(library_id), filename)

    def verify(self) -> dict[str, Any]:
        integrity = self.database.fetchone("PRAGMA integrity_check")
        missing = [path for path in self.paths() if not Path(path).is_file()]
        return {"database": integrity[0] if integrity else "unknown", "unavailable_paths": missing}

    def info(self, value: str) -> dict[str, Any] | None:
        if len(value) == 32 and value.isalnum():
            row = self.database.fetchone("SELECT * FROM library_files WHERE library_id=?", (value,))
        elif value.isdigit():
            rows = self.database.fetchall(
                "SELECT * FROM library_files WHERE state='available' ORDER BY path_key LIMIT 1 OFFSET ?",
                (int(value) - 1,),
            )
            row = rows[0] if rows else None
        else:
            row = self.database.fetchone("SELECT * FROM library_files WHERE path_key=?", (path_key(value),))
        if not row:
            return None
        result = dict(row)
        metadata = json.loads(result.pop("metadata_json") or "{}")
        result["metadata"] = self._metadata_with_download_source(
            Path(result["canonical_path"]),
            metadata,
        )
        if result.get("fingerprint"):
            match = self.database.fetchone(
                "SELECT identity_json FROM track_identities WHERE stable_id=? AND fingerprint=?",
                (result["library_id"], result["fingerprint"]),
            )
            if match:
                result["metadata"].update(_musicbrainz_details(json.loads(match["identity_json"])))
        result["features"] = json.loads(result.pop("features_json") or "{}")
        profile = self.loudness.get(result["library_id"])
        result["loudness"] = asdict(profile) if profile else None
        return result
