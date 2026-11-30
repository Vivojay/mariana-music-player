import base64
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from tools import desktop_release as desktop
from tools import promote_desktop_release as publisher

VERSION, COMMIT, TAG = "1.2.3", "d" * 40, "v1.2.3"


def build_targets(root):
    incoming = root / "groups"
    for target, (_, _, feed) in desktop.TARGETS.items():
        names = desktop.expected(target, VERSION)
        source = root / target
        source.mkdir()
        files = []
        for name in names:
            content = name.encode()
            (source / name).write_bytes(content)
            (source / (name + ".blockmap")).write_bytes(b"blocks")
            files.append({"url":name, "size":len(content), "sha512":base64.b64encode(hashlib.sha512(content).digest()).decode()})
        data = {"version":VERSION, "files":files, "path":names[0], "sha512":files[0]["sha512"], "releaseDate":"2026-07-01T00:00:00Z"}
        (source / feed).write_text(yaml.safe_dump(data), encoding="utf-8")
        (source / "builder-debug.yml").write_text("local builder settings", encoding="utf-8")
        if target == "linux-x64":
            for asset in ("SHA256SUMS", "SHA256SUMS.asc"):
                (source / asset).write_bytes(b"signed")
        desktop.stage(source, incoming / ("desktop-" + target), target, VERSION, COMMIT)
    return incoming


def test_four_targets_and_both_mac_updaters(tmp_path):
    groups = build_targets(tmp_path)
    out = tmp_path / "dist"
    desktop.assemble(groups, out, VERSION, COMMIT)
    data = yaml.safe_load((out / "latest-mac.yml").read_text())
    assert data["path"] == desktop.expected("mac-x64", VERSION)[0]
    for arch in ("x64", "arm64"):
        row, = [entry for entry in data["files"] if entry["url"].endswith(f"-{arch}.zip")]
        assert desktop.digest(out / row["url"], "sha512", encoded=True) == row["sha512"]
    for name in ("latest-linux.yml", "latest.yml", "SHA256SUMS", "SHA256SUMS.asc"):
        assert (out / name).is_file()
    assert len(list(out.glob("*.blockmap"))) == 6
    assert not (out / "builder-debug.yml").exists() and not (out / "desktop-build.json").exists()


@pytest.mark.parametrize("problem", ["missing", "digest", "version", "extra", "revision", "external-url"])
def test_incomplete_or_mismatched_release_fails_before_assembly(tmp_path, problem):
    groups = build_targets(tmp_path)
    group = groups / "desktop-mac-arm64"
    feed = group / "latest-mac.yml"
    data = yaml.safe_load(feed.read_text())
    if problem == "missing":
        group.rename(groups / "incomplete")
    elif problem == "digest":
        (group / data["path"]).write_bytes(b"wrong")
    elif problem == "extra":
        (group / "private.debug").write_bytes(b"wrong")
    elif problem == "revision":
        (group / "desktop-build.json").write_text(json.dumps({"version":VERSION, "commit":"f"*40}))
    else:
        if problem == "version":
            data["version"] = "0.0.1"
        else:
            data["files"][0]["url"] = "https://example.invalid/update.zip"
        feed.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        desktop.assemble(groups, tmp_path / "dist", VERSION, COMMIT)
    assert not (tmp_path / "dist").exists()


class ReleaseService:
    def __init__(self, monkeypatch, *, fail_upload=True):
        self.release = None
        self.assets = {}
        self.visibility_changes = []
        self.fail_upload = fail_upload
        self.tag = COMMIT
        monkeypatch.setattr(publisher, "gh", self.upload)
        monkeypatch.setattr(publisher, "api", self.api)

    def api(self, endpoint, *options):
        if "/git/ref/tags/" in endpoint:
            return {"object":{"type":"tag", "sha":"tag-object"}}
        if "/git/tags/" in endpoint:
            return {"object":{"type":"commit", "sha":self.tag}}
        if "--paginate" in options:
            if "/assets?" in endpoint:
                return [[{"name":key, "digest":value} for key, value in self.assets.items()]]
            return [[self.release] if self.release else []]
        if "POST" in options:
            assert "draft=true" in options
            self.release = {"id":1234, "tag_name":TAG, "draft":True, "body":f"<!-- mariana-signed-desktop:{COMMIT} -->"}
        elif "PATCH" in options:
            assert "draft=false" in options
            self.visibility_changes.append(set(self.assets))
            self.release["draft"] = False
        return self.release

    def upload(self, kind, action, tag, *args):
        assert kind == "release" and action == "upload" and tag == TAG and self.release["draft"]
        assert args[-2:] == ("--repo", "owner/repo")
        for name in args[:-2]:
            file = Path(name)
            assert file.name not in self.assets
            self.assets[file.name] = "sha256:" + hashlib.sha256(file.read_bytes()).hexdigest()
            if self.fail_upload:
                self.fail_upload = False
                raise RuntimeError("interrupted upload")


def test_draft_resume_publish_once_and_reject_altered_public_asset(tmp_path, monkeypatch):
    out = tmp_path / "dist"
    desktop.assemble(build_targets(tmp_path), out, VERSION, COMMIT)
    service = ReleaseService(monkeypatch)
    with pytest.raises(RuntimeError, match="interrupted"):
        publisher.promote("owner/repo", TAG, COMMIT, out)
    assert service.release["draft"] and len(service.assets) == 1 and not service.visibility_changes
    publisher.promote("owner/repo", TAG, COMMIT, out)
    publisher.promote("owner/repo", TAG, COMMIT, out)
    assert service.visibility_changes == [{file.name for file in out.iterdir()}]
    service.assets["latest-mac.yml"] = "unexpected"
    with pytest.raises(ValueError, match="Published"):
        publisher.promote("owner/repo", TAG, COMMIT, out)


def test_foreign_draft_and_moved_tag_are_never_modified(tmp_path, monkeypatch):
    out = tmp_path / "dist"
    desktop.assemble(build_targets(tmp_path), out, VERSION, COMMIT)
    service = ReleaseService(monkeypatch)
    service.release = {"id":1234, "draft":True, "tag_name":TAG, "body":"operator draft"}
    with pytest.raises(ValueError, match="unrelated"):
        publisher.promote("owner/repo", TAG, COMMIT, out)
    service.tag = "a" * 40
    with pytest.raises(ValueError, match="tag"):
        publisher.promote("owner/repo", TAG, COMMIT, out)
    assert not service.assets and not service.visibility_changes
