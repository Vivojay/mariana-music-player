"""Manage the current listener's private catalog from a local shell."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .private_catalog import CatalogError, CatalogUnavailable, PrivateCatalog


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="use a separate catalog directory for an isolated test")
    actions = parser.add_subparsers(dest="action", required=True)
    ingest = actions.add_parser("ingest", help="verify a permitted PCM WAV master and store its edition")
    ingest.add_argument("manifest", type=Path)
    ingest.add_argument("asset_id")
    ingest.add_argument("master", type=Path)
    for name, description in (("show", "inspect an available edition"), ("withdraw", "end new streams for an edition")):
        action = actions.add_parser(name, help=description)
        action.add_argument("recording_id")
        action.add_argument("edition_id")
    args = parser.parse_args(argv)
    try:
        root = args.root
        if root is None:
            from .paths import runtime_paths

            root = runtime_paths().state("data", "private-catalog")
        store = PrivateCatalog(root)
        result: dict[str, str | int]
        if args.action == "ingest":
            result = {"status": store.ingest(args.manifest, args.asset_id, args.master)}
        elif args.action == "withdraw":
            store.withdraw(args.recording_id, args.edition_id)
            result = {"status": "withdrawn"}
        else:
            info = store.describe(args.recording_id, args.edition_id)
            result = {
                "status": "available",
                "recording_id": info.recording_id,
                "edition_id": info.edition_id,
                "asset_id": info.asset_id,
                "duration_ms": info.duration_ms,
                "sample_rate": info.sample_rate,
                "channels": info.channels,
                "byte_length": info.byte_length,
            }
    except CatalogUnavailable:
        print(json.dumps({"status": "unavailable"}), file=sys.stderr)
        return 1
    except CatalogError as error:
        print(json.dumps({"status": "error", "message": str(error)}), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print(json.dumps({"status": "error", "message": "Private catalog storage is unavailable."}), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
