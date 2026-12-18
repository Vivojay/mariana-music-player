"""Fill missing tags on unpublished download outputs. No extractor dumps or URL sidecars."""
from __future__ import annotations

import logging
import math
import os
import shutil
import tempfile
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import asdict
from pathlib import Path
from typing import Any

from mutagen import File
from mutagen.flac import FLAC
from mutagen.id3 import CHAP, ID3, TALB, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus
from mutagen.wave import WAVE

from .chapters import normalize_chapters
from .cover_files import covers, save_id3, tag_copy
from .media_details import trusted_metadata_text
from .models import MediaRef, MediaSource

ArtworkLookup = Callable[[str, str | None], Any]
_LOG = logging.getLogger(__name__)
# Avoid a second large disk write just for optional tags on long videos/books.
_MAX_COPY = 256 * 1024 * 1024
_ID3 = {"title": TIT2, "artist": TPE1, "album": TALB, "albumartist": TPE2,
        "genre": TCON, "date": TDRC, "tracknumber": TRCK, "discnumber": TPOS}
_MP4 = {"title": "©nam", "artist": "©ART", "album": "©alb", "albumartist": "aART",
        "genre": "©gen", "date": "©day", "tracknumber": "trkn", "discnumber": "disk"}


def _text(*candidates: Any) -> str | None:
    for value in candidates:
        if not isinstance(value, str) or len(value) > 1024 or "\0" in value:
            continue
        if result := trusted_metadata_text(value):
            return result
    return None


def _number(value: Any) -> str | None:
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        raw = str(value) if isinstance(value, str) or 0 < value <= 65535 else ""
        if raw.isascii() and raw.isdecimal() and len(raw) <= 5 and 0 < int(raw) <= 65535:
            return str(int(raw))
    return None


def _missing(audio, media: MediaRef | None, source: Mapping[str, Any]) -> dict[str, str]:
    # The uploader may be a label, news outlet or fan. Only use actual artist fields here.
    fields = {
        "title": _text(source.get("track"), media and media.title, source.get("title")),
        "artist": _text(media and media.artist, source.get("artist")),
        "album": _text(media and media.album, source.get("album")),
        "albumartist": _text(source.get("album_artist")),
        "genre": _text(source.get("genre")),
        "date": _number(source.get("release_year")),
        "tracknumber": _number(source.get("track_number")),
        "discnumber": _number(source.get("disc_number")),
    }
    names = _MP4 if isinstance(audio, MP4) else (
        {name: frame.__name__ for name, frame in _ID3.items()} if isinstance(audio, (MP3, WAVE)) else {}
    )
    return {key: value for key, value in fields.items() if value and names.get(key, key) not in (audio.tags or {})}


def _fill(audio, fields, chapters) -> None:
    if audio.tags is None and not isinstance(audio, FLAC):
        audio.add_tags()
    for name, value in fields.items():
        if isinstance(audio.tags, ID3):
            audio.tags.add(_ID3[name](encoding=3, text=[value]))
        elif isinstance(audio, MP4):
            audio[_MP4[name]] = [(int(value), 0)] if name in ("tracknumber", "discnumber") else [value]
        else:
            audio[name] = [value]
    tags = audio.tags
    if isinstance(tags, ID3):
        for number, chapter in enumerate(chapters, 1):
            tags.add(CHAP(element_id=f"ch{number}", start_time=round(1000 * chapter["start_time"]),
                          end_time=round(1000 * chapter["end_time"]), start_offset=0xffffffff,
                          end_offset=0xffffffff, sub_frames=[TIT2(encoding=3, text=[chapter["title"]])]))
        save_id3(audio, tags)
    elif chapters:
        raise ValueError("Chapters require ID3 tags")
    else:
        audio.save()


def _cover(lookup, media, source):
    if not lookup or media is None:
        return None
    url = source.get("thumbnail")
    if not url and media.source == MediaSource.PODCAST:
        url = media.resolver_data.get("artwork")
    try:
        return lookup(media.stable_id, url if isinstance(url, str) else None)
    except Exception:
        _LOG.info("Download artwork unavailable. Keeping existing cover and tags.")
        return None


def finish_tags(path: Path, media: MediaRef | None, extracted: Any = None,
                lookup: ArtworkLookup | None = None) -> None:
    """Optional enrichment on a verified scratch copy, before the bound output is published."""
    pending = None
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_COPY:
            return
        source = extracted if isinstance(extracted, Mapping) else {}
        if media is None and not source:
            return
        audio = File(path, easy=False)
        if not isinstance(audio, (MP3, MP4, FLAC, OggOpus, WAVE)) or audio.info is None:
            return
        length = float(audio.info.length)
        if not math.isfinite(length) or length <= 0:
            return
        fields = _missing(audio, media, source)
        chapters = []
        if isinstance(audio, MP3) and not any(str(k).startswith(("CHAP:", "CTOC:")) for k in audio.tags or {}):
            raw = source.get("chapters") or ([asdict(c) for c in media.chapters] if media else [])
            if isinstance(raw, list) and len(raw) <= 2000 and length < 4294967:
                chapters = [c for c in normalize_chapters(raw, length) if _text(c["title"])]
        art = None if covers(audio) else _cover(lookup, media, source)
        if not fields and not chapters and not art:
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".mariana-tags-", suffix=".tmp", delete=False) as tmp:
            pending = Path(tmp.name)
        shutil.copyfile(path, pending)
        if fields or chapters:
            _fill(File(pending, easy=False), fields, chapters)
        if art:
            tag_copy(pending, art)
        final = File(pending, easy=False)
        if (final is None or type(final) is not type(audio) or final.info is None
                or not math.isfinite(final.info.length) or abs(final.info.length - length) > .05):
            raise ValueError("Tagging changed the audio stream")
        if chapters and (not isinstance(final.tags, ID3) or len(final.tags.getall("CHAP")) != len(chapters)):
            raise ValueError("Incomplete chapter write")
        if _missing(final, media, source):
            raise ValueError("Incomplete tag write")
        if covers(audio) and covers(audio) != covers(final):
            raise ValueError("Existing artwork changed")
        os.replace(pending, path)
        pending = None
    except Exception as error:
        # Never log potentially signed URLs or discard a valid download for optional metadata.
        _LOG.warning("Kept original download after optional tagging failed (%s)", type(error).__name__)
    finally:
        if pending:
            with suppress(OSError):
                pending.unlink(missing_ok=True)
