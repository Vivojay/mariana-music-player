"""Persistent, sequential, resumable YouTube audio download jobs."""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict
from functools import partial
from pathlib import Path
from typing import Any, Protocol, cast
from urllib.parse import parse_qs, urlparse

from beta.youtube_media import integration_options

from .chapters import normalize_chapters
from .database import MarianaDatabase
from .download_tags import ArtworkLookup, finish_tags
from .media_details import MediaDiagnosticLogger, deduplicate_media_title, display_media_error, trusted_metadata_text
from .models import DownloadItem, DownloadJob, DownloadState, MediaRef, MediaSource, canonical_uri
from .output_targets import BoundOutputTarget, OutputTargetError, bind_output_target
from .sources import sanitized_resolver_data

WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}

_OUTPUT_TARGET_METADATA = "_mariana_internal_output_target"
# yt-dlp calls the file-access delay with a zero-based keyword argument n.
# Keep waits finite and separate from network retries and job attempts.
_FILE_WAITS = (.125, .25, .5, 1., 1.5, 1.5, 1.5, 1.5, 1.5, 1.5)
_WINDOWS = os.name == "nt"


def _sharing_violation(error: Exception) -> bool:
    # yt-dlp wraps the OSError in a DownloadError after exhausting its retries.
    return getattr(error, "winerror", None) in (32, 33) or bool(re.search(r"\[WinError 3[23]\]", str(error)))


class _FileLogger(MediaDiagnosticLogger):
    def error(self, message: str) -> None:
        if re.search(r"\[WinError 3[23]\]", message):
            message = "Windows still has a download file open. Check the job status before trying again."
        super().error(message)


class DownloadJobError(RuntimeError):
    pass


class DownloadInterrupted(RuntimeError):
    pass


def YoutubeDL(*args: Any, **kwargs: Any) -> Any:
    """Construct yt-dlp on the download worker rather than during application startup."""
    from yt_dlp import YoutubeDL as extractor

    return extractor(*args, **kwargs)


class Downloader(Protocol):
    def __enter__(self) -> Downloader: ...

    def __exit__(self, *_args: Any) -> bool | None: ...

    def extract_info(self, url: str, *, download: bool) -> dict[str, Any]: ...


def sanitize_component(value: str, *, fallback: str = "Unknown") -> str:
    normalized = unicodedata.normalize("NFKC", value).strip()
    normalized = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", normalized)
    normalized = re.sub(r"\s+", " ", normalized).rstrip(" .")
    if not normalized:
        normalized = fallback
    if normalized.upper() in WINDOWS_RESERVED_NAMES:
        normalized = f"_{normalized}"
    return normalized[:180].rstrip(" .") or fallback


def canonical_youtube_url(value: str) -> tuple[str, str]:
    canonical = canonical_uri(MediaSource.YOUTUBE, value)
    parsed = urlparse(canonical)
    host = (parsed.hostname or "").casefold()
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
    elif host == "youtu.be":
        video_id = parsed.path.strip("/").split("/", 1)[0]
    else:
        video_id = ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,20}", video_id):
        raise DownloadJobError("A canonical YouTube video URL is required")
    return f"https://www.youtube.com/watch?v={video_id}", video_id


def _first_trusted_download_value(*values: Any, youtube_id: str) -> str | None:
    return next(
        (trusted for value in values if (trusted := trusted_metadata_text(value, youtube_id=youtube_id))),
        None,
    )


def resolved_download_metadata(item: DownloadItem, extracted: dict[str, Any]) -> dict[str, Any]:
    """Prefer cached source/catalog metadata, replacing only low-confidence placeholders."""
    metadata = dict(item.metadata)
    video_id = str(metadata.get("video_id") or extracted.get("id") or item.media.resolver_data.get("video_id") or "")
    title = _first_trusted_download_value(
        metadata.get("source_title"),
        metadata.get("title"),
        item.media.title,
        extracted.get("track"),
        extracted.get("title"),
        youtube_id=video_id,
    )
    artist = _first_trusted_download_value(
        metadata.get("source_artist"),
        metadata.get("artist"),
        item.media.artist,
        extracted.get("artist"),
        extracted.get("uploader"),
        extracted.get("channel"),
        youtube_id=video_id,
    )
    uploader = _first_trusted_download_value(extracted.get("uploader"), youtube_id=video_id)
    channel = _first_trusted_download_value(extracted.get("channel"), youtube_id=video_id)
    metadata["video_id"] = video_id
    if title:
        metadata["title"] = title
        metadata["source_title"] = title
    if artist:
        metadata["artist"] = artist
        metadata["source_artist"] = artist
    if uploader:
        metadata["source_uploader"] = uploader
    if channel:
        metadata["source_channel"] = channel
    chapter_sources = (
        extracted.get("chapters"),
        metadata.get("chapters"),
        [asdict(chapter) for chapter in item.media.chapters],
    )
    duration = extracted.get("duration") or metadata.get("duration") or item.media.duration
    chapters = next(
        (normalized for value in chapter_sources if (normalized := normalize_chapters(value, duration))),
        [],
    )
    if chapters:
        metadata["chapters"] = chapters
    else:
        metadata.pop("chapters", None)
    metadata["metadata_source"] = "youtube-download"
    metadata["metadata_confidence"] = "trusted" if title else "placeholder"
    return metadata


class DownloadManager:
    def __init__(
        self,
        database: MarianaDatabase,
        *,
        ffmpeg_bin: str | None = None,
        browser_profile: str | None = None,
        on_update: Callable[[dict[str, Any]], None] | None = None,
        downloader_factory: Callable[[dict[str, Any]], Downloader] | None = None,
        autostart: bool = True,
        artwork_lookup: ArtworkLookup | None = None,
    ) -> None:
        self.database = database
        self.artwork_lookup = artwork_lookup
        self.ffmpeg_bin = ffmpeg_bin
        self.browser_profile = browser_profile
        self.on_update = on_update
        self.downloader_factory = downloader_factory or cast(Any, YoutubeDL)
        self._closing = threading.Event()
        self._wake = threading.Event()
        self._active_job: str | None = None
        self._last_progress: dict[int, tuple[float, float]] = {}
        self._transfer: dict[int, dict[str, float | None]] = {}
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE download_jobs SET state='queued',current_position=NULL,updated_at=? "
                "WHERE state='running'",
                (time.time(),),
            )
            connection.execute(
                "UPDATE download_items SET state='queued',updated_at=? WHERE state='running'",
                (time.time(),),
            )
        self._thread = threading.Thread(
            target=self._worker,
            name="mariana-download-worker",
            daemon=True,
        )
        if autostart:
            self._thread.start()

    @staticmethod
    def _safe_media(media: MediaRef) -> tuple[MediaRef, str, str]:
        if media.source != MediaSource.YOUTUBE:
            raise DownloadJobError("YouTube audio downloads require a YouTube media item")
        canonical, video_id = canonical_youtube_url(media.original_uri)
        payload = media.to_dict()
        payload["original_uri"] = canonical
        payload["resolver_data"] = sanitized_resolver_data(media.resolver_data)
        payload["resolver_data"]["youtube"] = True
        payload["resolver_data"]["video_id"] = video_id
        return MediaRef.from_dict(payload), canonical, video_id

    def create(
        self,
        media_items: list[MediaRef],
        *,
        kind: str = "track",
        quality: str = "best",
        destination: Path | str,
        album_id: str | None = None,
        metadata: list[dict[str, Any]] | None = None,
        missing_only: bool = False,
        output_targets: list[BoundOutputTarget] | None = None,
        output_format: str = "mp3",
    ) -> DownloadJob:
        if output_format not in {"mp3", "mp4"} or (kind == "album" and output_format != "mp3"):
            raise DownloadJobError("Choose MP3 audio or MP4 video for a single track")
        if kind not in {"track", "album"}:
            raise DownloadJobError("Download job kind must be track or album")
        if quality not in {"best", "worst"}:
            raise DownloadJobError("Download quality must be best or worst")
        if not media_items:
            raise DownloadJobError("The download job contains no media")
        if metadata is not None and len(metadata) != len(media_items):
            raise DownloadJobError("Download metadata does not align with media items")
        destination_path = Path(destination).expanduser().resolve()
        destination_path.mkdir(parents=True, exist_ok=True)
        approved_targets = {str(target.path): target for target in output_targets or []}
        if len(approved_targets) != len(output_targets or []):
            raise DownloadJobError("Download output approvals contain duplicate destinations")
        job_id = uuid.uuid4().hex
        items = []
        expected_paths: set[str] = set()
        for position, media in enumerate(media_items, 1):
            safe_media, canonical, video_id = self._safe_media(media)
            item_metadata = dict(metadata[position - 1] if metadata else {})
            item_metadata.pop("download_format", None)
            if output_format == "mp4":
                item_metadata["download_format"] = output_format
            item_metadata["video_id"] = video_id
            expected = self.expected_output(destination_path, safe_media, item_metadata)
            expected = self._safe_output_path(destination_path, expected)
            if missing_only and expected.is_file():
                continue
            key = str(expected)
            if key in expected_paths:
                raise DownloadJobError("Selected downloads resolve to the same output file")
            expected_paths.add(key)
            target = approved_targets.get(key)
            try:
                if target is None:
                    target = bind_output_target(expected)
                    if target.existed:
                        raise DownloadJobError(
                            "Download output already exists; overwrite approval is required"
                        )
                target.revalidate()
            except OutputTargetError as error:
                raise DownloadJobError(str(error)) from error
            item_metadata[_OUTPUT_TARGET_METADATA] = target.to_dict()
            items.append((position, safe_media, canonical, item_metadata, expected))
        if not items:
            raise DownloadJobError("All selected downloads already exist")
        now = time.time()
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO download_jobs(job_id,kind,state,quality,destination,album_id,total_items,"
                "created_at,updated_at) VALUES(?,?,'queued',?,?,?,?,?,?)",
                (
                    job_id,
                    kind,
                    quality,
                    str(destination_path),
                    album_id,
                    len(items),
                    now,
                    now,
                ),
            )
            for item_position, media, canonical, item_metadata, expected in items:
                connection.execute(
                    "INSERT INTO download_items(job_id,position,canonical_url,media_json,state,output_path,"
                    "metadata_json,updated_at) VALUES(?,?,?,?,'queued',?,?,?)",
                    (
                        job_id,
                        item_position,
                        canonical,
                        json.dumps(media.to_dict(), ensure_ascii=False, sort_keys=True),
                        str(expected),
                        json.dumps(item_metadata, ensure_ascii=False, sort_keys=True),
                        now,
                    ),
                )
        self._wake.set()
        self._emit(job_id)
        return self.job(job_id)

    def bind_output_targets(
        self,
        media_items: list[MediaRef],
        *,
        destination: Path | str,
        metadata: list[dict[str, Any]] | None = None,
        missing_only: bool = False,
    ) -> list[BoundOutputTarget]:
        """Bind the predictable outputs that a command can approve before queueing."""
        if metadata is not None and len(metadata) != len(media_items):
            raise DownloadJobError("Download metadata does not align with media items")
        destination_path = Path(destination).expanduser().resolve()
        destination_path.mkdir(parents=True, exist_ok=True)
        targets: list[BoundOutputTarget] = []
        paths: set[str] = set()
        for position, media in enumerate(media_items, 1):
            safe_media, _canonical, video_id = self._safe_media(media)
            item_metadata = dict(metadata[position - 1] if metadata else {})
            item_metadata["video_id"] = video_id
            expected = self._safe_output_path(
                destination_path,
                self.expected_output(destination_path, safe_media, item_metadata),
            )
            if missing_only and expected.is_file():
                continue
            key = str(expected)
            if key in paths:
                raise DownloadJobError("Selected downloads resolve to the same output file")
            paths.add(key)
            try:
                targets.append(bind_output_target(expected))
            except OutputTargetError as error:
                raise DownloadJobError(str(error)) from error
        return targets

    @staticmethod
    def _safe_output_path(destination: Path, output: Path) -> Path:
        root = destination.resolve()
        target = output.resolve(strict=False)
        if not target.is_relative_to(root) or target == root:
            raise DownloadJobError("Download output escaped the selected destination")
        return target

    @staticmethod
    def expected_output(destination: Path, media: MediaRef, metadata: dict[str, Any]) -> Path:
        video_id = sanitize_component(str(metadata.get("video_id") or media.resolver_data.get("video_id") or "video"))
        trusted_title = _first_trusted_download_value(
            metadata.get("source_title"),
            metadata.get("title"),
            media.title,
            youtube_id=video_id,
        )
        trusted_artist = _first_trusted_download_value(
            metadata.get("source_artist"),
            metadata.get("artist"),
            media.artist,
            youtube_id=video_id,
        )
        title = sanitize_component(
            deduplicate_media_title(
                trusted_title or "YouTube audio",
                creator=trusted_artist,
                youtube_id=video_id,
            )
        )
        artist = sanitize_component(trusted_artist or "Unknown Artist")
        album = metadata.get("album")
        album_artist = metadata.get("album_artist") or artist
        extension = "mp4" if metadata.get("download_format") == "mp4" else "mp3"
        if album:
            disc = max(1, int(metadata.get("disc_number") or 1))
            track = max(1, int(metadata.get("track_number") or metadata.get("position") or 1))
            filename = f"{disc:02d}-{track:02d} {artist} - {title} [{video_id}].{extension}"
            return (
                destination
                / sanitize_component(str(album_artist))
                / sanitize_component(str(album))
                / filename
            )
        return destination / f"{artist} - {title} [{video_id}].{extension}"

    @staticmethod
    def _job(row) -> DownloadJob:
        return DownloadJob(
            job_id=str(row["job_id"]),
            kind=str(row["kind"]),
            state=DownloadState(row["state"]),
            quality=str(row["quality"]),
            destination=str(row["destination"]),
            album_id=row["album_id"],
            total_items=int(row["total_items"]),
            completed_items=int(row["completed_items"]),
            current_position=row["current_position"],
            error=row["error"],
            created_at=float(row["created_at"]),
            updated_at=float(row["updated_at"]),
        )

    @staticmethod
    def _item(row) -> DownloadItem:
        return DownloadItem(
            item_id=int(row["item_id"]),
            job_id=str(row["job_id"]),
            position=int(row["position"]),
            media=MediaRef.from_dict(json.loads(row["media_json"])),
            state=DownloadState(row["state"]),
            progress=float(row["progress"]),
            output_path=row["output_path"],
            error=row["error"],
            attempts=int(row["attempts"]),
            metadata=json.loads(row["metadata_json"] or "{}"),
        )

    def job(self, job_id: str) -> DownloadJob:
        row = self.database.fetchone("SELECT * FROM download_jobs WHERE job_id=?", (job_id,))
        if not row:
            raise DownloadJobError(f"Unknown download job: {job_id}")
        return self._job(row)

    def items(self, job_id: str) -> list[DownloadItem]:
        self.job(job_id)
        return [
            self._item(row)
            for row in self.database.fetchall(
                "SELECT * FROM download_items WHERE job_id=? ORDER BY position", (job_id,)
            )
        ]

    def status(self, job_id: str | None = None) -> list[dict[str, Any]]:
        if job_id:
            jobs = [self.job(job_id)]
        else:
            jobs = [
                self._job(row)
                for row in self.database.fetchall(
                    "SELECT * FROM download_jobs ORDER BY created_at DESC LIMIT 20"
                )
            ]
        return [
            self._status_payload(job)
            for job in jobs
        ]

    def _status_payload(self, job: DownloadJob) -> dict[str, Any]:
        payload = asdict(job)
        payload["state"] = job.state.value
        payload["items"] = []
        for item in self.items(job.job_id):
            item_payload = asdict(item)
            item_payload["state"] = item.state.value
            item_payload["media"] = item.media.to_dict()
            item_payload["metadata"].pop(_OUTPUT_TARGET_METADATA, None)
            item_payload["transfer"] = self._transfer.get(cast(int, item.item_id)) if item.state == DownloadState.RUNNING else None
            payload["items"].append(item_payload)
        return payload

    def pause(self, job_id: str) -> DownloadJob:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE download_jobs SET state='paused',updated_at=? "
                "WHERE job_id=? AND state IN ('queued','running','failed')",
                (time.time(), job_id),
            )
            if not cursor.rowcount:
                current = self.job(job_id)
                if current.state != DownloadState.PAUSED:
                    raise DownloadJobError(f"Download job cannot be paused from {current.state.value}")
        self._wake.set()
        self._emit(job_id)
        return self.job(job_id)

    def resume(self, job_id: str) -> DownloadJob:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE download_jobs SET state='queued',error=NULL,updated_at=? "
                "WHERE job_id=? AND state IN ('paused','failed')",
                (time.time(), job_id),
            )
            if not cursor.rowcount:
                current = self.job(job_id)
                if current.state != DownloadState.QUEUED:
                    raise DownloadJobError(f"Download job cannot be resumed from {current.state.value}")
            connection.execute(
                "UPDATE download_items SET state='queued',error=NULL,updated_at=? "
                "WHERE job_id=? AND state IN ('failed','running')",
                (time.time(), job_id),
            )
        self._wake.set()
        self._emit(job_id)
        return self.job(job_id)

    def cancel(self, job_id: str) -> DownloadJob:
        with self.database.transaction() as connection:
            cursor = connection.execute(
                "UPDATE download_jobs SET state='cancelled',current_position=NULL,updated_at=? "
                "WHERE job_id=? AND state NOT IN ('completed','cancelled')",
                (time.time(), job_id),
            )
            if not cursor.rowcount:
                current = self.job(job_id)
                if current.state != DownloadState.CANCELLED:
                    raise DownloadJobError(f"Download job cannot be cancelled from {current.state.value}")
            connection.execute(
                "UPDATE download_items SET state='cancelled',updated_at=? "
                "WHERE job_id=? AND state NOT IN ('completed','cancelled')",
                (time.time(), job_id),
            )
        self._wake.set()
        self._emit(job_id)
        return self.job(job_id)

    def _emit(self, job_id: str) -> None:
        if self.on_update:
            with suppress(Exception):
                self.on_update(self.status(job_id)[0])

    def _worker(self) -> None:
        while not self._closing.is_set():
            row = self.database.fetchone(
                "SELECT job_id FROM download_jobs WHERE state='queued' ORDER BY created_at LIMIT 1"
            )
            if not row:
                self._wake.wait(0.5)
                self._wake.clear()
                continue
            self._run_job(str(row["job_id"]))

    def _run_job(self, job_id: str) -> None:
        self._active_job = job_id
        try:
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE download_jobs SET state='running',error=NULL,updated_at=? "
                    "WHERE job_id=? AND state='queued'",
                    (time.time(), job_id),
                )
            for item in self.items(job_id):
                state = self.job(job_id).state
                if state != DownloadState.RUNNING or self._closing.is_set():
                    break
                if item.state == DownloadState.COMPLETED:
                    continue
                self._run_item(item)
                if self.job(job_id).state != DownloadState.RUNNING:
                    break
            with self.database.transaction() as connection:
                remaining = connection.execute(
                    "SELECT COUNT(*) AS count FROM download_items WHERE job_id=? AND state!='completed'",
                    (job_id,),
                ).fetchone()["count"]
                state = connection.execute(
                    "SELECT state FROM download_jobs WHERE job_id=?", (job_id,)
                ).fetchone()["state"]
                if not remaining and state == "running":
                    connection.execute(
                        "UPDATE download_jobs SET state='completed',current_position=NULL,"
                        "completed_items=total_items,updated_at=? WHERE job_id=?",
                        (time.time(), job_id),
                    )
                elif self._closing.is_set() and state == "running":
                    connection.execute(
                        "UPDATE download_jobs SET state='queued',current_position=NULL,updated_at=? WHERE job_id=?",
                        (time.time(), job_id),
                    )
        finally:
            self._active_job = None
            self._emit(job_id)

    def _interrupted(self, job_id: str) -> bool:
        if self._closing.is_set():
            return True
        row = self.database.fetchone("SELECT state FROM download_jobs WHERE job_id=?", (job_id,))
        return not row or row["state"] != "running"

    def _progress_hook(self, item: DownloadItem, payload: dict[str, Any]) -> None:
        if self._interrupted(item.job_id):
            raise DownloadInterrupted("Download was paused, cancelled, or interrupted")
        def number(value: object) -> float | None:
            if (
                isinstance(value, (int, float)) and not isinstance(value, bool)
                and 0 <= value <= 1e15 and math.isfinite(value)
            ):
                return float(value)
            return None

        downloaded = number(payload.get("downloaded_bytes")) or 0
        total = number(payload.get("total_bytes")) or number(payload.get("total_bytes_estimate")) or 0
        progress = min(1.0, max(0.0, downloaded / total)) if total else item.progress
        now = time.monotonic()
        previous_progress, previous_time = self._last_progress.get(cast(int, item.item_id), (-1.0, 0.0))
        if progress - previous_progress < 0.01 and now - previous_time < 0.5 and payload.get("status") != "finished":
            return
        self._last_progress[cast(int, item.item_id)] = (progress, now)
        self._transfer[cast(int, item.item_id)] = {
            "downloaded_bytes": downloaded, "total_bytes": total or None,
            "speed_bytes_per_second": number(payload.get("speed")),
            "eta_seconds": number(payload.get("eta")),
        }
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE download_items SET progress=?,updated_at=? WHERE item_id=?",
                (progress, time.time(), item.item_id),
            )
        self._emit(item.job_id)

    def _file_delay(self, job_id: str, n: int) -> float:
        if self._interrupted(job_id):
            raise DownloadInterrupted("File wait interrupted")
        return _FILE_WAITS[min(max(n, 0), len(_FILE_WAITS) - 1)]

    def _move_staged_file(self, job_id: str, source: Path, temporary: Path) -> None:
        # This is a private move, before BoundOutputTarget validates publication.
        # Never retry the write to an approved output or change its binding.
        for index in range(len(_FILE_WAITS) + 1):
            try:
                source.replace(temporary)
                return
            except OSError as error:
                if index == len(_FILE_WAITS) or getattr(error, "winerror", None) not in (32, 33):
                    raise
                self._closing.wait(self._file_delay(job_id, index))
                if self._interrupted(job_id):
                    raise DownloadInterrupted("File wait interrupted") from error

    def _options(self, item: DownloadItem, staging: Path, quality: str) -> dict[str, Any]:
        metadata = item.metadata
        video_id = str(metadata.get("video_id") or item.media.resolver_data.get("video_id") or "")
        title = _first_trusted_download_value(
            metadata.get("source_title"),
            metadata.get("title"),
            item.media.title,
            youtube_id=video_id,
        )
        artist = _first_trusted_download_value(
            metadata.get("source_artist"),
            metadata.get("artist"),
            item.media.artist,
            youtube_id=video_id,
        )
        tags = {
            "title": title,
            "artist": artist,
            "album": metadata.get("album") or item.media.album,
            "album_artist": metadata.get("album_artist"),
            "track": metadata.get("track_number"),
            "disc": metadata.get("disc_number"),
            "musicbrainz_recordingid": metadata.get("recording_mbid"),
            "musicbrainz_albumid": metadata.get("release_mbid"),
            "purl": item.media.original_uri,
            "youtube_id": video_id,
            "mariana_source_title": title,
            "mariana_source_artist": artist,
            "mariana_metadata_source": "youtube-download" if title else None,
            "mariana_metadata_confidence": "trusted" if title else "placeholder",
        }
        post_args = []
        for key, value in tags.items():
            if value is not None:
                post_args.extend(("-metadata", f"{key}={value}"))
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "logger": _FileLogger(__name__),
            "noplaylist": True,
            "format": f"{quality}audio/{quality}",
            # Keep YouTube CDN reads bounded like playback's HTTP transport.
            "http_chunk_size": 1024 * 1024,
            "outtmpl": str(staging / f"item-{item.position}.%(ext)s"),
            "continuedl": True,
            "progress_hooks": [lambda payload: self._progress_hook(item, payload)],
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                },
                {"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": True},
            ],
            "postprocessor_args": {"FFmpegMetadata": post_args},
        }
        options.update(integration_options(self.browser_profile))
        if _WINDOWS:
            options["file_access_retries"] = len(_FILE_WAITS)
            options["retry_sleep_functions"] = {
                **options.get("retry_sleep_functions", {}),
                "file_access": partial(self._file_delay, item.job_id),
            }
        if metadata.get("download_format") == "mp4":
            options["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]"
            options["merge_output_format"] = "mp4"
            options["postprocessors"] = [{"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": True}]
        if self.ffmpeg_bin:
            options["ffmpeg_location"] = os.path.expanduser(self.ffmpeg_bin)
        return options

    def _run_item(self, item: DownloadItem) -> None:
        job = self.job(item.job_id)
        destination = Path(job.destination)
        staging = destination / ".mariana-partials" / item.job_id
        staging.mkdir(parents=True, exist_ok=True)
        with self.database.transaction() as connection:
            connection.execute(
                "UPDATE download_items SET state='running',attempts=attempts+1,error=NULL,updated_at=? "
                "WHERE item_id=?",
                (time.time(), item.item_id),
            )
            connection.execute(
                "UPDATE download_jobs SET current_position=?,updated_at=? WHERE job_id=?",
                (item.position, time.time(), item.job_id),
            )
        temporary: Path | None = None
        try:
            with self.downloader_factory(self._options(item, staging, job.quality)) as downloader:
                info = downloader.extract_info(item.media.original_uri, download=True)
            outputs = [
                path
                for path in staging.glob(f"item-{item.position}.*")
                if path.is_file() and not path.name.endswith((".part", ".ytdl"))
            ]
            extension = ".mp4" if item.metadata.get("download_format") == "mp4" else ".mp3"
            output = next((path for path in outputs if path.suffix.casefold() == extension), None)
            if output is None or output.stat().st_size == 0:
                raise DownloadJobError(f"yt-dlp completed without producing an {extension[1:].upper()} file")
            metadata = resolved_download_metadata(item, info)
            final = self.expected_output(destination, item.media, metadata)
            final = self._safe_output_path(destination, final)
            final.parent.mkdir(parents=True, exist_ok=True)
            raw_target = item.metadata.get(_OUTPUT_TARGET_METADATA)
            try:
                approved = (
                    BoundOutputTarget.from_dict(raw_target)
                    if isinstance(raw_target, dict)
                    else None
                )
                if approved is not None and approved.path == final:
                    target = approved
                else:
                    target = bind_output_target(final)
                    if target.existed:
                        raise DownloadJobError(
                            "Download output already exists and was not approved for overwrite"
                        )
            except OutputTargetError as error:
                raise DownloadJobError(str(error)) from error
            finish_tags(output, item.media, info, self.artwork_lookup)
            if self._interrupted(item.job_id):
                raise DownloadInterrupted()
            details = output.stat()
            metadata["output_stat"] = [details.st_size, details.st_mtime_ns]
            temporary = final.with_name(f".{final.name}.{uuid.uuid4().hex}.tmp")
            self._move_staged_file(item.job_id, output, temporary)
            try:
                target.activate(temporary)
            except OutputTargetError as error:
                raise DownloadJobError(str(error)) from error
            metadata.pop(_OUTPUT_TARGET_METADATA, None)
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE download_items SET state='completed',progress=1,output_path=?,metadata_json=?,"
                    "error=NULL,updated_at=? WHERE item_id=?",
                    (
                        str(final),
                        json.dumps(metadata, ensure_ascii=False, sort_keys=True),
                        time.time(),
                        item.item_id,
                    ),
                )
                connection.execute(
                    "UPDATE download_jobs SET completed_items=completed_items+1,updated_at=? WHERE job_id=?",
                    (time.time(), item.job_id),
                )
        except DownloadInterrupted:
            state = self.job(item.job_id).state
            next_state = "cancelled" if state == DownloadState.CANCELLED else "queued"
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE download_items SET state=?,updated_at=? WHERE item_id=? AND state='running'",
                    (next_state, time.time(), item.item_id),
                )
        except Exception as error:
            if _sharing_violation(error):
                message = ("Windows kept a download file locked. Close any preview or app using it, "
                           "keep the partial files and resume this job when the lock clears.")
            else:
                message = display_media_error(str(error).strip() or type(error).__name__)
            with self.database.transaction() as connection:
                connection.execute(
                    "UPDATE download_items SET state='failed',error=?,updated_at=? WHERE item_id=?",
                    (message, time.time(), item.item_id),
                )
                connection.execute(
                    "UPDATE download_jobs SET state='failed',error=?,current_position=NULL,updated_at=? "
                    "WHERE job_id=? AND state='running'",
                    (message, time.time(), item.job_id),
                )
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            self._last_progress.pop(cast(int, item.item_id), None)
            self._transfer.pop(cast(int, item.item_id), None)
            try:
                if staging.is_dir() and not any(staging.iterdir()):
                    staging.rmdir()
            except OSError:
                pass
            self._emit(item.job_id)

    def wait(self, job_id: str, timeout: float = 30) -> DownloadJob:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.job(job_id)
            if job.state in {DownloadState.COMPLETED, DownloadState.FAILED, DownloadState.CANCELLED}:
                return job
            time.sleep(0.01)
        raise TimeoutError(f"Download job {job_id} did not finish within {timeout:g} seconds")

    def close(self) -> None:
        self._closing.set()
        self._wake.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
