"""Conservative library profiling from local audio headers, independent of the source URL."""
from __future__ import annotations

import math
import struct
from pathlib import Path
from typing import Any

from mutagen.flac import FLAC, VCFLACDict
from mutagen.mp3 import MP3

# Only materialize textual fields the library actually uses. In particular, never
# serialize ID3 picture bytes or base64-encoded Vorbis pictures as ordinary tags.
ID3_TEXT = {
    "TIT2": "title", "TPE1": "artist", "TALB": "album", "TPE2": "album_artist",
    "TRCK": "track", "TPOS": "disc", "TCON": "genre", "TDRC": "date",
    "TYER": "year", "TPUB": "publisher", "COMM": "comment",
}
TEXT_KEYS = frozenset(ID3_TEXT.values()) | {
    "albumartist", "releaser", "organization", "distributor", "record_label", "label",
    "purl", "webpage_url", "youtube_id", "video_id", "mariana_source_title",
    "mariana_source_artist", "mariana_source_uploader", "mariana_source_channel",
    "mariana_metadata_source", "mariana_metadata_confidence", "explicit", "nsfw",
    "discnumber", "tracknumber", "musicbrainz_albumid", "musicbrainz_releaseid",
    "musicbrainz_recordingid", "musicbrainz album id", "musicbrainz track id",
    "description", "replaygain_track_gain", "replaygain_album_gain",
    "replaygain_track_peak", "replaygain_album_peak", "r128_track_gain", "r128_album_gain",
}
PROBE_TAGS = ",".join(sorted(TEXT_KEYS))


def _mp3_seconds(stream, info, size: int) -> float | None:
    # A bare frame bitrate can give a very wrong length for VBR. Require a
    # frame count AND a byte count matching the finished file, excluding ID3v2.
    if info.sketchy or info.layer != 3 or info.version not in (1, 2, 2.5):
        return None
    offset = int(info.frame_offset)
    if offset:
        header = stream.read(10)
        if len(header) != 10 or not header.startswith(b"ID3") or any(n > 127 for n in header[6:]):
            return None
        length = sum(n << shift for n, shift in zip(header[6:], (21, 14, 7, 0), strict=True))
        if length + 10 != offset:
            return None
    # The Xing/Info record follows the four-byte MPEG header and side information.
    side = (17 if info.channels == 1 else 32) if info.version == 1 else (9 if info.channels == 1 else 17)
    stream.seek(offset + 4 + side)
    raw = stream.read(16)
    if len(raw) != 16:
        return None
    marker, flags, frames, count = struct.unpack(">4sIII", raw)
    if marker not in (b"Xing", b"Info") or flags & 3 != 3 or count != size - offset or frames < 1:
        return None
    seconds = frames * (1152 if info.version == 1 else 576) / info.sample_rate
    if abs(info.length - seconds) > 0.15 or not 7500 <= count * 8 / seconds <= 650000:
        return None
    return seconds


def audio_header_payload(path: Path, media: Any) -> dict[str, Any] | None:
    """Return the library subset of a probe for simple MP3 and native FLAC only."""
    if not isinstance(media, (MP3, FLAC)):
        return None
    try:
        info = media.info
        # FileType describes only the common duration. Both codecs expose more stream fields.
        channels = getattr(info, "channels", 0)
        sample_rate = getattr(info, "sample_rate", 0)
        if not (math.isfinite(info.length) and info.length > 0 and getattr(info, "bitrate", 0) > 0
                and 1 <= channels <= 8 and 0 < sample_rate <= 655350):
            return None
        fields = {}
        size = path.stat().st_size
        with path.open("rb") as stream:
            if isinstance(media, MP3) and path.suffix.lower() == ".mp3":
                kind = "mp3"
                seconds = _mp3_seconds(stream, info, size)
                if seconds is None:
                    return None
                for key, value in (media.tags or {}).items():
                    frame, _, name = key.partition(":")
                    if frame in ("CHAP", "CTOC"):
                        return None
                    tag = name.casefold() if frame == "TXXX" else ID3_TEXT.get(frame)
                    if tag in TEXT_KEYS:
                        fields.setdefault(tag, value)
            elif isinstance(media, FLAC) and path.suffix.lower() == ".flac":
                samples = getattr(info, "total_samples", 0)
                if stream.read(4) != b"fLaC" or media.cuesheet is not None or samples <= 0:
                    return None
                # Require actual audio following the metadata blocks.
                for _ in range(256):
                    block = stream.read(4)
                    if len(block) != 4:
                        return None
                    stream.seek(int.from_bytes(block[1:], "big"), 1)
                    if block[0] & 128:
                        break
                else:
                    return None
                minimum = getattr(info, "min_framesize", None)
                if minimum is None or size - stream.tell() < max(6, minimum) or stream.read(2) not in (b"\xff\xf8", b"\xff\xf9"):
                    return None
                kind, seconds = "flac", samples / sample_rate
                tags = media.tags
                if tags is not None and not isinstance(tags, VCFLACDict):
                    return None
                for key, value in (tags or {}).items():
                    key = key.casefold()
                    if key.startswith(("chapter", "cuesheet")):
                        return None
                    if key in TEXT_KEYS:
                        fields[key] = value
            else:
                return None
        return {
            "format": {"format_name": kind, "duration": seconds,
                       "bit_rate": str(int(size * 8 / seconds)), "tags": fields},
            "streams": [{"codec_type": "audio", "codec_name": kind, "channels": channels,
                         "sample_rate": str(sample_rate)}],
        }
    except (OSError, AttributeError, ValueError, TypeError, OverflowError, ZeroDivisionError):
        return None
