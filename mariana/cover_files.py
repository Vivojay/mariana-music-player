"""Embed an explicitly requested front cover on a verified working copy."""
from __future__ import annotations

import base64
import hashlib
import io
import os
import shutil
import stat
import tempfile
from contextlib import suppress
from pathlib import Path

from mutagen import File
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from PIL import Image

from .artwork import ArtworkCancelled


def signature(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or path.is_symlink():
        raise ValueError("Only regular local files can be tagged")
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def check(cancel):
    if cancel.is_set():
        raise ArtworkCancelled("Song changed")


def convert_image(art):
    with Image.open(io.BytesIO(art.data)) as source:
        source.load()
        width, height = source.size
        if art.mime_type in ("image/jpeg", "image/png") and len(art.data) <= 3 * 1024 * 1024:
            return art.data, art.mime_type, width, height
        source.thumbnail((1400, 1400))
        out = io.BytesIO()
        source.convert("RGB").save(out, format="JPEG", quality=93)
        return out.getvalue(), "image/jpeg", *source.size


def covers(audio):
    tags = audio.tags
    if isinstance(audio, FLAC):
        return [p.data for p in audio.pictures]
    if isinstance(tags, ID3):
        return [p.data for p in tags.getall("APIC")]
    if isinstance(audio, MP4):
        return [bytes(p) for p in (tags or {}).get("covr", ())]
    if isinstance(audio, (OggVorbis, OggOpus)):
        if tags and "coverart" in tags:
            return [b"legacy"]
        return [Picture(base64.b64decode(p)).data for p in (tags or {}).get("metadata_block_picture", ())]
    return []


def save_id3(audio, tags: ID3) -> None:
    # Save through the container so WAV/AIFF chunk boundaries are updated too.
    audio.save(v2_version=3 if tags.version[1] == 3 else 4)


def tag_copy(target, art):
    audio = File(target, easy=False)
    if audio is None or covers(audio):
        return False
    # Avoid rewriting extended tag standards through an unrelated container.
    if audio.tags is None and not isinstance(audio, FLAC):
        audio.add_tags()
    data, mime, width, height = convert_image(art)
    duration = float(audio.info.length)
    if isinstance(audio.tags, ID3):
        audio.tags.add(APIC(encoding=0, mime=mime, type=3, desc="Front cover", data=data))
        save_id3(audio, audio.tags)
    elif isinstance(audio, MP4):
        if audio.tags is None:
            raise ValueError("Missing MP4 tags")
        fmt = MP4Cover.FORMAT_JPEG if mime == "image/jpeg" else MP4Cover.FORMAT_PNG
        audio.tags["covr"] = [MP4Cover(data, imageformat=fmt)]
        audio.save()
    elif isinstance(audio, (FLAC, OggVorbis, OggOpus)):
        pic = Picture()
        pic.type, pic.mime, pic.desc = 3, mime, "Front cover"
        pic.width, pic.height, pic.depth, pic.data = width, height, 24, data
        if isinstance(audio, FLAC):
            audio.add_picture(pic)
        else:
            audio["metadata_block_picture"] = [base64.b64encode(pic.write()).decode("ascii")]
        audio.save()
    else:
        return False
    verify = File(target, easy=False)
    if (verify is None or data not in covers(verify)
            or abs(float(verify.info.length) - duration) > .05):
        raise ValueError("Cover verification failed")
    return True


def embed(path, expected, art, backup_dir, cancel):
    """Never edit in place or overwrite an existing picture. Preserve the original outside the library."""
    path, backup_dir = Path(path), Path(backup_dir)
    check(cancel)
    if signature(path) != expected or path.stat().st_nlink != 1:
        return "changed"
    if path.suffix.lower() not in {".mp3",".flac",".m4a",".m4b",".mp4",".ogg",".oga",".opus",".wav",".aif",".aiff"}:
        return "cached"
    if not path.stat().st_mode & stat.S_IWUSR or not os.access(path, os.W_OK):
        return "readonly"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".mariana-", suffix=path.suffix, dir=path.parent, delete=False) as tmp:
            temporary = Path(tmp.name)
            digest = hashlib.sha256()
            with path.open("rb") as src:
                while chunk := src.read(1024 * 1024):
                    check(cancel)
                    digest.update(chunk)
                    tmp.write(chunk)
        check(cancel)
        if signature(path) != expected or not tag_copy(temporary, art):
            return "cached"
        with temporary.open("r+b") as stream:
            os.fsync(stream.fileno())
        shutil.copymode(path, temporary)
        check(cancel)
        if signature(path) != expected:
            return "changed"
        backup_dir.mkdir(exist_ok=True, parents=True)
        backup = backup_dir / (digest.hexdigest() + ".original")
        if not backup.exists():
            with tempfile.NamedTemporaryFile(dir=backup_dir, delete=False) as out:
                pending = Path(out.name)
            try:
                with path.open("rb") as src, pending.open("wb") as dst:
                    while chunk := src.read(1024 * 1024):
                        check(cancel)
                        dst.write(chunk)
                    dst.flush()
                    os.fsync(dst.fileno())
                check(cancel)
                if signature(path) != expected:
                    return "changed"
                os.replace(pending, backup)
            finally:
                pending.unlink(missing_ok=True)
        if backup.is_symlink() or backup.stat().st_size != expected[2]:
            return "cached"
        with backup.open("rb") as original:
            if hashlib.file_digest(original, "sha256").digest() != digest.digest():
                return "cached"
        check(cancel)
        if signature(path) != expected:
            return "changed"
        os.replace(temporary, path)
        return "embedded"
    except PermissionError:
        return "locked"
    finally:
        if temporary:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)
