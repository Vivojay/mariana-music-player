"""Bounded FFmpeg downloads for custom, non-DRM media URLs."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

from .download_tags import ArtworkLookup, finish_tags
from .extractor_urls import has_dedicated_extractor
from .media_details import MediaDiagnosticLogger, display_media_error
from .models import MediaRef
from .output_targets import BoundOutputTarget, OutputTargetError, bind_output_target
from .playback import CREATE_NO_WINDOW, find_executable

# Include attached covers while excluding ordinary video. Never map the movie
# itself as album art, and never download a network input twice for a cover.
_AUDIO_WITH_COVER = ["-map", "0:a:0", "-map", "0:v?", "-map", "-0:V?", "-c:v", "copy",
                     "-disposition:v", "attached_pic"]
FORMATS = {
    "mp4": ["-c", "copy"],
    "mp3": [*_AUDIO_WITH_COVER, "-c:a", "libmp3lame", "-q:a", "2"],
    "flac": [*_AUDIO_WITH_COVER, "-c:a", "flac"],
    "wav": ["-vn", "-c:a", "pcm_s16le"],
    "m4a": [*_AUDIO_WITH_COVER, "-c:a", "aac", "-b:a", "256k"],
    "opus": ["-vn", "-c:a", "libopus", "-b:a", "160k"],
}

class DownloadError(RuntimeError):
    def __init__(self, message: str) -> None:
        super().__init__(display_media_error(message))


def YoutubeDL(*args: Any, **kwargs: Any) -> Any:
    """Construct yt-dlp only after a download operation has been requested."""
    from yt_dlp import YoutubeDL as extractor

    return extractor(*args, **kwargs)


def _uses_extractor(url: str) -> bool:
    return has_dedicated_extractor(url)


def _download_extractor_media(
    url: str,
    target: BoundOutputTarget,
    *,
    output_format: str,
    ffmpeg_bin: str | None,
    progress_hook: Callable[[dict[str, Any]], None] | None = None,
    media: MediaRef | None = None,
    artwork_lookup: ArtworkLookup | None = None,
) -> Path:
    """Download an extractor page URL into an isolated staging directory."""
    destination = target.path
    staging = destination.parent / f".{destination.stem}.extract-{uuid.uuid4().hex}"
    temporary: Path | None = None
    staging.mkdir(parents=True, exist_ok=False)
    options = {
        "quiet": True,
        "no_warnings": True,
        "logger": MediaDiagnosticLogger(__name__),
        "noplaylist": True,
        "format": "bestaudio/best",
        "outtmpl": str(staging / "media.%(ext)s"),
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": output_format}],
    }
    if ffmpeg_bin:
        options["ffmpeg_location"] = str(Path(ffmpeg_bin).expanduser())
    if output_format == "mp4":
        options["format"] = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]"
        options["merge_output_format"] = "mp4"
        options["postprocessors"] = []
    if progress_hook is not None:
        options["progress_hooks"] = [progress_hook]
        options["socket_timeout"] = 15
        options["retries"] = 2
    try:
        with YoutubeDL(cast(Any, options)) as downloader:
            info = downloader.extract_info(url, download=True)
        output = staging / f"media.{output_format}"
        if not output.is_file() or output.stat().st_size == 0:
            raise DownloadError("yt-dlp completed without producing a media file")
        finish_tags(output, media, info, artwork_lookup)
        temporary = destination.with_name(
            f".{destination.stem}.{uuid.uuid4().hex}.partial{destination.suffix}"
        )
        output.replace(temporary)
        return target.activate(temporary)
    except OutputTargetError as error:
        raise DownloadError(str(error)) from error
    except DownloadError:
        raise
    except Exception as error:
        raise DownloadError(f"Media-page download failed: {str(error).strip() or type(error).__name__}") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)


def prepare_download_target(
    destination: Path | str,
    *,
    output_format: str = "mp3",
) -> BoundOutputTarget:
    """Normalize and bind a custom-download output before approval."""
    output_format = output_format.lower().lstrip(".")
    if output_format not in FORMATS:
        raise DownloadError(f"Unsupported output format: {output_format}; choose {', '.join(FORMATS)}")
    path = Path(destination).expanduser()
    if path.suffix.lower() != f".{output_format}":
        path = path.with_suffix(f".{output_format}")
    try:
        return bind_output_target(path)
    except OutputTargetError as error:
        raise DownloadError(str(error)) from error


def download_media(
    url: str,
    destination: Path | str,
    *,
    output_format: str = "mp3",
    ffmpeg_bin: str | None = None,
    timeout: float = 1800,
    output_target: BoundOutputTarget | None = None,
    progress_hook: Callable[[dict[str, Any]], None] | None = None,
    media: MediaRef | None = None,
    artwork_lookup: ArtworkLookup | None = None,
) -> Path:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DownloadError("A valid HTTP or HTTPS media URL is required")
    output_format = output_format.lower().lstrip(".")
    if output_format not in FORMATS:
        raise DownloadError(f"Unsupported output format: {output_format}; choose {', '.join(FORMATS)}")
    prepared = prepare_download_target(destination, output_format=output_format)
    if output_target is None:
        if prepared.existed:
            raise DownloadError("Download destination already exists; overwrite approval is required")
        output_target = prepared
    elif output_target.path != prepared.path:
        raise DownloadError("Download destination does not match the approved output")
    try:
        output_target.revalidate()
    except OutputTargetError as error:
        raise DownloadError(str(error)) from error
    destination = output_target.path
    if _uses_extractor(url) or progress_hook is not None:
        return _download_extractor_media(
            url,
            output_target,
            output_format=output_format,
            ffmpeg_bin=ffmpeg_bin,
            progress_hook=progress_hook,
            media=media,
            artwork_lookup=artwork_lookup,
        )
    temporary = destination.with_name(
        f".{destination.stem}.{uuid.uuid4().hex}.partial{destination.suffix}"
    )
    executable = find_executable("ffmpeg", ffmpeg_bin)
    command = [
        executable,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-rw_timeout",
        "30000000",
        "-i",
        url,
        "-map_metadata", "0",
        "-map_chapters", "0",
        *FORMATS[output_format],
        str(temporary),
    ]
    try:
        subprocess.run(
            command,
            capture_output=True,
            timeout=timeout,
            check=True,
            creationflags=CREATE_NO_WINDOW,
        )
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise DownloadError("FFmpeg completed without producing a media file")
        finish_tags(temporary, media, lookup=artwork_lookup)
        try:
            return output_target.activate(temporary)
        except OutputTargetError as error:
            raise DownloadError(str(error)) from error
    except subprocess.TimeoutExpired:
        temporary.unlink(missing_ok=True)
        raise DownloadError(f"Download exceeded the {timeout:g}-second limit") from None
    except (OSError, subprocess.CalledProcessError) as error:
        temporary.unlink(missing_ok=True)
        detail = getattr(error, "stderr", None) or b""
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        raise DownloadError(f"FFmpeg download failed: {str(detail).strip() or error}") from None
    finally:
        temporary.unlink(missing_ok=True)
