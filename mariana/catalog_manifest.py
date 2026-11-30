"""Offline validation and local download preflight for a first-party catalog edition."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any, BinaryIO

MANIFEST_LIMIT = 256 * 1024
MAX_TIME_MS = (1 << 53) - 1
TOKEN = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
USES = frozenset({"local_playback", "stream", "download"})
ROLES = frozenset({"audio", "video", "audiovisual"})


class ManifestError(ValueError):
    """A stable, path-free validation or preflight error."""


def _record(value: object, keys: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() != keys:
        raise ManifestError("missing or unsupported manifest fields")
    return value


def _rows(value: object, minimum: int, maximum: int) -> list[Any]:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ManifestError("invalid list or item count")
    return value


def _id(value: object) -> str:
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ManifestError("invalid catalog identifier")
    return value


def _integer(value: object, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ManifestError("integer outside permitted range")
    return value


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ManifestError("duplicate manifest field")
        obj[key] = value
    return obj


@dataclass(frozen=True)
class CatalogAsset:
    asset_id: str
    role: str
    sha256: str
    byte_length: int
    duration_ms: int
    grant_ref: str
    permissions: frozenset[str]
    anchors: tuple[tuple[int, int], ...]

    def asset_time_ms(self, edition_ms: int) -> Fraction | None:
        """Interpolate within the declared alignment span, retaining exact fractional milliseconds."""
        for (e0, a0), (e1, a1) in pairwise(self.anchors):
            if e0 <= edition_ms <= e1:
                return a0 + Fraction((edition_ms - e0) * (a1 - a0), e1 - e0)
        return None


@dataclass(frozen=True)
class CatalogEdition:
    recording_id: str
    edition_id: str
    duration_ms: int
    preferred_regions: tuple[tuple[int, int], ...]
    assets: tuple[CatalogAsset, ...]


def _parse_asset(value: object, edition_duration: int) -> CatalogAsset:
    row = _record(value, {"asset_id", "role", "sha256", "byte_length", "duration_ms", "rights", "anchors"})
    role = _id(row["role"])
    digest = row["sha256"]
    if role not in ROLES or not isinstance(digest, str) or not SHA256.fullmatch(digest):
        raise ManifestError("invalid asset role or SHA-256")
    length = _integer(row["byte_length"], 1, (1 << 63) - 1)
    duration = _integer(row["duration_ms"], 1, MAX_TIME_MS)
    rights = _record(row["rights"], {"grant_ref", "permissions"})
    permissions = _rows(rights["permissions"], 1, len(USES))
    uses = frozenset(_id(p) for p in permissions)
    if len(uses) != len(permissions) or not uses <= USES:
        raise ManifestError("invalid asset permissions")
    anchors: list[tuple[int, int]] = []
    for anchor in _rows(row["anchors"], 2, 4096):
        edition, asset = _rows(anchor, 2, 2)
        point = (_integer(edition, 0, edition_duration), _integer(asset, 0, duration))
        if anchors and (point[0] <= anchors[-1][0] or point[1] <= anchors[-1][1]):
            raise ManifestError("alignment anchors must advance on both timelines")
        anchors.append(point)
    return CatalogAsset(_id(row["asset_id"]), role, digest, length, duration, _id(rights["grant_ref"]), uses, tuple(anchors))


def parse_manifest(payload: bytes) -> CatalogEdition:
    if len(payload) > MANIFEST_LIMIT:
        raise ManifestError("manifest exceeds size limit")
    try:
        data = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=_unique_fields)
    except ManifestError:
        raise
    except (ValueError, RecursionError):
        raise ManifestError("invalid manifest JSON") from None
    root = _record(data, {"schema_version", "recording_id", "edition_id", "duration_ms", "preferred_regions", "assets"})
    if type(root["schema_version"]) is not int or root["schema_version"] != 1:
        raise ManifestError("unsupported manifest version")
    duration = _integer(root["duration_ms"], 1, MAX_TIME_MS)
    regions: list[tuple[int, int]] = []
    for value in _rows(root["preferred_regions"], 0, 256):
        start, end = _rows(value, 2, 2)
        bounds = (_integer(start, 0, duration), _integer(end, 0, duration))
        if bounds[0] >= bounds[1] or (regions and bounds[0] < regions[-1][1]):
            raise ManifestError("preferred regions must be ordered, nonempty and disjoint")
        regions.append(bounds)
    assets = tuple(_parse_asset(row, duration) for row in _rows(root["assets"], 1, 64))
    if len({a.asset_id for a in assets}) != len(assets) or len({a.sha256 for a in assets}) != len(assets):
        raise ManifestError("duplicate asset identity or digest")
    return CatalogEdition(_id(root["recording_id"]), _id(root["edition_id"]), duration, tuple(regions), assets)


def _regular(path: Path) -> BinaryIO:
    # A replacement FIFO must never make an explicitly selected local file block the CLI.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    if not stat.S_ISREG(path.stat().st_mode):
        raise ManifestError("a regular file is required")
    fd = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ManifestError("a regular file is required")
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def load_manifest(path: Path) -> CatalogEdition:
    try:
        with _regular(path) as stream:
            return parse_manifest(stream.read(MANIFEST_LIMIT + 1))
    except OSError:
        raise ManifestError("manifest could not be read") from None


def _identity(info: os.stat_result) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _matches(asset: CatalogAsset, path: Path) -> bool:
    with _regular(path) as stream:
        before = os.fstat(stream.fileno())
        if before.st_size != asset.byte_length:
            return False
        # Bound reading to the expected length even if a writer is still appending.
        digest = hashlib.sha256()
        remaining = asset.byte_length
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                raise ManifestError("candidate changed during verification")
            remaining -= len(block)
            digest.update(block)
        # Compare handle metadata to handle metadata. Windows can report
        # different stat fields when querying the same file by path.
        with _regular(path) as current:
            if (not before.st_ino or _identity(before) != _identity(os.fstat(current.fileno()))
                    or _identity(before) != _identity(os.fstat(stream.fileno()))):
                raise ManifestError("candidate changed during verification")
    return digest.hexdigest() == asset.sha256


def preflight(edition: CatalogEdition, asset_id: str, candidates: list[Path]) -> str:
    asset = next((item for item in edition.assets if item.asset_id == asset_id), None)
    if asset is None:
        raise ManifestError("asset absent from this edition")
    if "download" not in asset.permissions:
        raise ManifestError("manifest grants no download permission for this asset")
    unreadable = False
    for path in candidates:
        try:
            if _matches(asset, path):
                return "already-present"
        except (ManifestError, OSError):
            unreadable = True
    return "inconclusive" if unreadable else "no-exact-match"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "Invalid catalog command. Run with --help for usage.\n")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(prog="python -m mariana.catalog_manifest", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a local catalog edition")
    validate.add_argument("manifest", type=Path)
    check = commands.add_parser("preflight", help="compare one authorized download with local candidate files")
    check.add_argument("manifest", type=Path)
    check.add_argument("asset_id")
    check.add_argument("candidates", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        edition = load_manifest(args.manifest)
        if args.command == "validate":
            result = {"status": "valid", "asset_count": len(edition.assets)}
        else:
            result = {"status": preflight(edition, args.asset_id, args.candidates)}
        print(json.dumps(result))
        return 3 if result["status"] == "inconclusive" else 0
    except ManifestError as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
