"""Exercise private catalog ingest, playback reads, seeking and withdrawal with generated stereo tones."""

import argparse
import hashlib
import http.client
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import wave
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

RECORDING = "pilot-tones"
EDITION = "stereo-v1"
ASSET = "master"
RATE = 24000
SECONDS = 6
ROOT = Path(__file__).resolve().parents[1]


def make_fixture(directory: Path) -> tuple[Path, Path]:
    """Create a deterministic PCM master and v1 edition manifest under a new directory."""
    directory.mkdir(mode=0o700)
    pcm = bytearray(RATE * SECONDS * 4)
    for frame in range(RATE * SECONDS):
        section, beat = divmod(frame, RATE)
        envelope = min(240, beat, RATE - 1 - beat)
        values = []
        for freq in (220 + 30 * section, 330 + 40 * section):
            phase = (beat * freq) % RATE
            triangle = 4 * abs(phase - RATE // 2) - RATE
            values.append(triangle * envelope * 4000 // (RATE * 240))
        struct.pack_into("<hh", pcm, frame * 4, *values)
    master = directory / "master.wav"
    with master.open("xb") as file, wave.open(file, "wb") as audio:
        audio.setparams((2, 2, RATE, RATE * SECONDS, "NONE", "not compressed"))
        audio.writeframes(pcm)
    duration = SECONDS * 1000
    manifest = {
        "schema_version": 1,
        "recording_id": RECORDING,
        "edition_id": EDITION,
        "duration_ms": duration,
        "preferred_regions": [],
        "assets": [{
            "asset_id": ASSET,
            "role": "audio",
            "sha256": hashlib.sha256(master.read_bytes()).hexdigest(),
            "byte_length": master.stat().st_size,
            "duration_ms": duration,
            "rights": {"grant_ref": "generated-pilot-tones", "permissions": ["local_playback", "stream"]},
            "anchors": [[0, 0], [duration, duration]],
        }],
    }
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path, master


def operator(storage: Path, expected: str, *args: str, success: bool = True) -> None:
    command = [sys.executable, "-m", "mariana.catalog_operator", "--root", str(storage), *args]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
    reply = json.loads((result.stdout or result.stderr).strip())
    if (result.returncode == 0) != success or reply.get("status") != expected:
        raise RuntimeError(f"Catalog operator {args[0]} returned an unexpected result (expected {expected}).")


def read_stream(url: str, *, byte_range: str | None = None) -> tuple[int, str | None, bytes]:
    target = urlsplit(url)
    if target.scheme != "http" or target.hostname != "127.0.0.1":
        raise RuntimeError("The pilot expected a private IPv4 loopback stream.")
    request_path = target.path + ("?" + target.query if target.query else "")
    headers = {"Range": byte_range} if byte_range is not None else {}
    with closing(http.client.HTTPConnection(target.hostname, target.port, timeout=10)) as connection:
        connection.request("GET", request_path, headers=headers)
        with connection.getresponse() as response:
            return response.status, response.getheader("Content-Range"), response.read()


def decode_excerpt(ffmpeg: str, url: str) -> subprocess.CompletedProcess[bytes]:
    command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", "2", "-i", url,
               "-t", "0.25", "-map", "0:a:0", "-f", "s16le", "pipe:1"]
    try:
        return subprocess.run(command, capture_output=True, timeout=15, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError("FFmpeg timed out reading the pilot stream.") from None


def run_smoke(directory: Path, ffmpeg: str | None) -> None:
    from mariana.private_catalog import CatalogUnavailable, PrivateCatalog
    from mariana.private_catalog_stream import CatalogStream

    manifest, master = make_fixture(directory / "source")
    storage = directory / "catalog"
    ingest_args = ("ingest", str(manifest), ASSET, str(master))
    operator(storage, "ingested", *ingest_args)
    operator(storage, "already-present", *ingest_args)
    operator(storage, "available", "show", RECORDING, EDITION)
    original = master.read_bytes()
    master.unlink()  # Force reads from catalog storage.

    with closing(CatalogStream(PrivateCatalog(storage))) as server:
        url = server.url_for(RECORDING, EDITION)
        status, _, body = read_stream(url)
        if status != 200 or body != original:
            raise RuntimeError("Reading the catalog edition did not return the complete original WAV.")

    with closing(CatalogStream(PrivateCatalog(storage))) as restarted:
        url = restarted.url_for(RECORDING, EDITION)
        with io.BytesIO(original) as buffer, wave.open(buffer, "rb") as source:
            source.setpos(RATE * 2)
            expected_frames = source.readframes(RATE // 4)
            offset = buffer.tell() - len(expected_frames)
        last = offset + len(expected_frames) - 1
        status, content_range, frames = read_stream(url, byte_range=f"bytes={offset}-{last}")
        if (status != 206 or content_range != f"bytes {offset}-{last}/{len(original)}"
                or frames != expected_frames or not any(frames)):
            raise RuntimeError("A seek to two seconds did not return the expected PCM frames.")
        if ffmpeg is not None:
            decoded = decode_excerpt(ffmpeg, url)
            if decoded.returncode != 0 or decoded.stdout != expected_frames:
                raise RuntimeError("The FFmpeg seek did not reproduce the expected 6,000 stereo frames.")
        operator(storage, "withdrawn", "withdraw", RECORDING, EDITION)
        status, _, _ = read_stream(url, byte_range=f"bytes={offset}-{last}")
        if status != 404:
            raise RuntimeError("The previous playback URL still responded to a fresh seek after withdrawal.")
        if ffmpeg is not None:
            denied = decode_excerpt(ffmpeg, url)
            if denied.returncode == 0 or denied.stdout or b"404" not in denied.stderr:
                raise RuntimeError("Expected FFmpeg to receive HTTP 404 and decode zero bytes after withdrawal.")
    operator(storage, "unavailable", "show", RECORDING, EDITION, success=False)
    with closing(CatalogStream(PrivateCatalog(storage))) as reopened:
        try:
            reopened.url_for(RECORDING, EDITION)
        except CatalogUnavailable:
            return
        raise RuntimeError("A restarted player issued a fresh stream for the withdrawn edition.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog="Run from the repository root with "
                                     "python -m tools.catalog_pilot_smoke. The default smoke uses isolated "
                                     "temporary storage and requires no sound device.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--fixture", type=Path, metavar="NEW_DIRECTORY",
                       help="write master.wav and manifest.json for an interactive test and exit")
    modes.add_argument("--ffmpeg", action="store_true",
                       help="also perform a sample-exact seek and verify denied replay with FFmpeg on PATH")
    args = parser.parse_args()
    try:
        if args.fixture is not None:
            manifest, master = make_fixture(args.fixture)
            print(f"Created {manifest} and {master} for {RECORDING}/{EDITION}.")
        else:
            ffmpeg = shutil.which("ffmpeg") if args.ffmpeg else None
            if args.ffmpeg and ffmpeg is None:
                raise RuntimeError("--ffmpeg requires an FFmpeg executable on PATH.")
            with tempfile.TemporaryDirectory(prefix="mariana-catalog-pilot-") as directory:
                run_smoke(Path(directory), ffmpeg)
            print("PASS: fresh ingest, duplicate ingest, complete WAV, seek after restart, withdrawal and denied replay.")
            if ffmpeg is not None:
                print("PASS: FFmpeg seek yielded 6,000 matching stereo frames, and withdrawn playback yielded none.")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"Catalog pilot failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
