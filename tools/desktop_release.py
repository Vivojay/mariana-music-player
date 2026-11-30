"""Stage the configured signed installers and verify a complete multi-platform updater feed."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

TARGETS = {
    "win-x64": ("windows-x64", ("exe",), "latest.yml"),
    "linux-x64": ("linux-x64", ("AppImage",), "latest-linux.yml"),
    "mac-x64": ("macos-x64", ("zip", "dmg"), "latest-mac.yml"),
    "mac-arm64": ("macos-arm64", ("zip", "dmg"), "latest-mac.yml"),
}


def digest(path, algorithm, *, encoded=False):
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, algorithm)
    return base64.b64encode(checksum.digest()).decode("ascii") if encoded else checksum.hexdigest()


def expected(target, version):
    suffix, extensions, _ = TARGETS[target]
    return [f"Mariana-{version}-{suffix}.{extension}" for extension in extensions]


def assets(folder, target, version):
    names = expected(target, version)
    result = [*names, TARGETS[target][2]]
    result.extend(f"{name}.blockmap" for name in names if (folder / f"{name}.blockmap").exists())
    if target == "linux-x64":
        result.extend(["SHA256SUMS", "SHA256SUMS.asc"])
    for name in result:
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Missing or invalid {target} release file: {name}")
    return result


def metadata(folder, target, version):
    names = expected(target, version)
    data = yaml.safe_load((folder / TARGETS[target][2]).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != version:
        raise ValueError(f"The {target} updater version must be {version}")
    entries = data.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"Missing {target} updater files")
    seen = {}
    for row in entries:
        name = row.get("url") if isinstance(row, dict) else None
        if not isinstance(name, str) or name not in names or name in seen:
            raise ValueError(f"Unexpected or duplicate artifact in {target} updater")
        artifact = folder / name
        if (row.get("sha512") != digest(artifact, "sha512", encoded=True)
                or ("size" in row and row["size"] != artifact.stat().st_size)):
            raise ValueError(f"Incorrect updater checksum or size for {name}")
        seen[name] = row["sha512"]
    # The actual updater downloads ZIP on macOS, NSIS on Windows and AppImage on Linux.
    if names[0] not in seen or data.get("path") != names[0] or data.get("sha512") != seen[names[0]]:
        raise ValueError(f"Missing or mismatched {target} primary update")
    return data


def copy_asset(source, destination):
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def stage(source, output, target, version, revision):
    names = assets(source, target, version)
    metadata(source, target, version)
    output.mkdir(parents=True, exist_ok=False)
    for name in names:
        copy_asset(source / name, output / name)
    (output / "desktop-build.json").write_text(json.dumps({"target":target, "version":version, "commit":revision}),
                                               encoding="utf-8")


def assemble(source, output, version, revision):
    expected_groups = {f"desktop-{target}" for target in TARGETS}
    if {item.name for item in source.iterdir()} != expected_groups:
        raise ValueError("All four desktop target groups are required")
    copies = {}
    mac = []
    for target in TARGETS:
        folder = source / f"desktop-{target}"
        names = assets(folder, target, version)
        build = json.loads((folder / "desktop-build.json").read_text(encoding="utf-8"))
        if build != {"target":target, "version":version, "commit":revision}:
            raise ValueError(f"Release source mismatch for {target}")
        if {item.name for item in folder.iterdir()} != {*names, "desktop-build.json"}:
            raise ValueError(f"Unexpected files in {target} release group")
        info = metadata(folder, target, version)
        if target.startswith("mac-"):
            mac.append(info)
            names.remove("latest-mac.yml")
        for name in names:
            if name in copies:
                raise ValueError(f"Release asset name collision: {name}")
            copies[name] = folder / name
    # Electron's MacUpdater chooses ZIPs by arm64 in the published filename. The legacy
    # top-level path/hash stay paired with the x64 ZIP for older Intel installations.
    x64, arm64 = mac
    ignored = {"files", "path", "sha512", "releaseDate"}
    if {k: v for k, v in x64.items() if k not in ignored} != {k: v for k, v in arm64.items() if k not in ignored}:
        raise ValueError("Mac updater settings differ across architectures")
    data = {**x64, "files": [*x64["files"], *arm64["files"]]}
    output.mkdir(parents=True, exist_ok=False)
    for name, path in copies.items():
        copy_asset(path, output / name)
    (output / "latest-mac.yml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["stage", "assemble"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--target", choices=TARGETS)
    args = parser.parse_args()
    version = json.loads(Path("package.json").read_text(encoding="utf-8"))["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?", version):
        parser.error("Invalid package version")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if args.operation == "stage":
        if not args.target:
            parser.error("stage requires --target")
        stage(args.source, args.output, args.target, version, revision)
    else:
        assemble(args.source, args.output, version, revision)


if __name__ == "__main__":
    main()
