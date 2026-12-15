"""Stage the custom Windows companion, including matching source, from Mariana's build workflow."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
REPO = "Vivojay/mariana-music-player"
WORKFLOW = "mariana-decks-windows.yml"
BRANCH = "decks-build-preview"
NAME = "mariana-decks-unsigned-windows-candidate"
BINARY = "mariana-decks-win-x64.zip"
SOURCE = "mariana-decks-source.zip"
LOCATION = ROOT / "build" / "mariana-companions"
REQUIRED = ("mixxx.exe", "LICENSE", "README-Mariana-Decks.md", "skins/MarianaStudio/skin.xml",
            "skins/MarianaDreamscape/skin.xml", SOURCE)
REFERENCE = (49547689269, 16883352191, "5033dbdd59bb62bc62c4468cc0366717294ea28fed6b4f5dfd6487053f865ac4")


def api(path):
    data = subprocess.check_output(["gh", "api", "repos/" + REPO + "/" + path])
    return json.loads(data)


def resolve():
    runs = api(f"actions/workflows/{WORKFLOW}/runs?branch={BRANCH}&status=success&per_page=30")
    for run in runs["workflow_runs"]:
        if (run["event"] not in ("push", "workflow_dispatch") or run["head_branch"] != BRANCH
                or run["head_repository"]["full_name"].lower() != REPO.lower()
                or run["conclusion"] != "success"):
            continue
        for item in api(f"actions/runs/{run['id']}/artifacts")["artifacts"]:
            if item["name"] == NAME and not item["expired"]:
                digest = item.get("digest") or ""
                if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
                    raise ValueError("GitHub did not provide an artifact digest.")
                return run["id"], item["id"], digest.split(":")[1]
    raise ValueError("No successful Decks Windows build with a retained candidate. Re-run the Decks workflow.")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unpack(candidate, out, expected):
    if digest(candidate) != expected:
        raise ValueError("The candidate archive differs from GitHub's SHA-256.")
    with zipfile.ZipFile(candidate) as outer:
        if sorted(outer.namelist()) != sorted([BINARY, SOURCE, "SHA256SUMS"]):
            raise ValueError("Unexpected Decks candidate contents.")
        checks = dict((name, value) for value, name in
                      (line.split() for line in outer.read("SHA256SUMS").decode("ascii").splitlines()))
        for name in (BINARY, SOURCE):
            with outer.open(name) as src, (out/name).open("wb") as dest:
                shutil.copyfileobj(src, dest)
            if digest(out/name) != checks[name].lower():
                raise ValueError(f"Invalid inner archive: {name}")
    with zipfile.ZipFile(out/BINARY) as binary:
        for member in binary.infolist():
            path = PurePosixPath(member.filename.replace("\\", "/"))
            if (path.is_absolute() or ".." in path.parts or ":" in member.filename
                    or stat.S_ISLNK(member.external_attr >> 16) or (out / path).resolve() == out.resolve()):
                raise ValueError("Unexpected companion archive path.")
        binary.extractall(out)
    (out/BINARY).unlink()
    if not all((out/name).is_file() for name in REQUIRED):
        raise ValueError("Incomplete Mariana Decks application, skins or source archive.")


def stage(archive=None, refresh=False):
    LOCATION.mkdir(parents=True, exist_ok=True)
    active = LOCATION / "active.json"
    if not refresh and archive is None and active.exists():
        cached = json.loads(active.read_text())
        key = cached.get("sha256", "")
        if re.fullmatch("[0-9a-f]{64}", key) and all((LOCATION/key/n).is_file() for n in REQUIRED):
            return LOCATION/key
    run, artifact, sha = REFERENCE if archive else resolve()
    destination = LOCATION / sha
    with tempfile.TemporaryDirectory(dir=LOCATION) as temp:
        work = Path(temp)
        if archive or not destination.is_dir():
            candidate = Path(archive) if archive else work / "candidate.zip"
            if not archive:
                print(f"Downloading Mariana Decks from successful run {run}…", flush=True)
                with candidate.open("wb") as stream:
                    subprocess.run(["gh", "api", f"repos/{REPO}/actions/artifacts/{artifact}/zip"],
                                   check=True, stdout=stream)
            unpacked = work / "payload"
            unpacked.mkdir()
            unpack(candidate, unpacked, sha)
            (unpacked/"mariana-decks.json").write_text(json.dumps({"run":run, "artifact":artifact, "sha256":sha}))
            if not destination.exists():
                try:
                    unpacked.rename(destination)
                except OSError:
                    if not destination.is_dir():
                        raise
        if not all((destination/name).is_file() for name in REQUIRED):
            raise ValueError("Incomplete staged Decks installation.")
        pointer = work / "active.json"
        pointer.write_text(json.dumps({"sha256": sha}))
        os.replace(pointer, active)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Original Actions ZIP from the cited run, for offline staging")
    parser.add_argument("--refresh", action="store_true", help="Resolve a new successful workflow run")
    parser.add_argument("--copy-to", type=Path, help="Include the selected companion alongside the packaged app")
    args = parser.parse_args()
    try:
        selected = stage(args.archive, args.refresh)
        if args.copy_to:
            shutil.copytree(selected, args.copy_to)
        print(f"Staged Mariana Decks: {selected}")
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        raise SystemExit(f"Decks staging failed: {error}") from None
