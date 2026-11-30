"""Resume a verified desktop draft and make it public only when every asset is present."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def gh(*args):
    return subprocess.check_output(["gh", *map(str, args)], text=True)


def api(endpoint, *options):
    return json.loads(gh("api", endpoint, *options))


def pages(endpoint):
    return [item for page in api(endpoint, "--paginate", "--slurp") for item in page]


def tag_commit(repo, tag):
    obj = api(f"repos/{repo}/git/ref/tags/{tag}")["object"]
    while obj["type"] == "tag":
        obj = api(f"repos/{repo}/git/tags/{obj['sha']}")["object"]
    return obj["sha"] if obj["type"] == "commit" else None


def promote(repo, tag, commit, folder):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]+)?", tag):
        raise ValueError("Invalid release tag")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or tag_commit(repo, tag) != commit:
        raise ValueError("Release tag no longer points to the validated commit")
    expected = {}
    for file in folder.iterdir():
        with file.open("rb") as stream:
            expected[file.name] = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    if not {"latest.yml", "latest-linux.yml", "latest-mac.yml"} <= expected.keys():
        raise ValueError("Incomplete desktop release")
    marker = f"<!-- mariana-signed-desktop:{commit} -->"
    release_path = f"repos/{repo}/releases"
    releases = [r for r in pages(release_path + "?per_page=100") if r["tag_name"] == tag]
    if len(releases) > 1:
        raise ValueError("Multiple releases use this tag")
    release = releases[0] if releases else api(
        release_path, "--method", "POST", "-f", f"tag_name={tag}", "-f", f"target_commitish={commit}",
        "-f", f"name={tag}", "-f", f"body={marker}", "-F", "draft=true", "-F", "generate_release_notes=true",
    )
    endpoint = f"{release_path}/{release['id']}"
    def uploaded():
        return {row["name"]: row.get("digest") for row in pages(endpoint + "/assets?per_page=100")}
    current = uploaded()
    if not release["draft"]:
        if current != expected:
            raise ValueError("Published release already exists with different assets")
        return
    if marker not in (release.get("body") or "") or any(expected.get(k) != v for k, v in current.items()):
        raise ValueError("Refusing to replace an unrelated or unrecognized draft release")
    missing = sorted(expected.keys() - current.keys())
    if missing:
        gh("release", "upload", tag, *(folder / name for name in missing), "--repo", repo)
    if uploaded() != expected or tag_commit(repo, tag) != commit:
        raise ValueError("Release verification failed. The draft remains unpublished")
    api(endpoint, "--method", "PATCH", "-F", "draft=false")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    promote(os.environ["GITHUB_REPOSITORY"], os.environ["MARIANA_RELEASE_TAG"],
            os.environ["MARIANA_RELEASE_COMMIT"], args.folder)


if __name__ == "__main__":
    main()
