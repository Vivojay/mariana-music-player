"""Offline acceptance for chosen ReplayGain package and application directories."""
import hashlib
import io
import json
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from mariana import toolchain
from mariana.paths import RuntimePaths


@pytest.fixture
def component(tmp_path, monkeypatch):
    source = io.BytesIO()
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("bin/rsgain.exe", b"public executable")
        archive.writestr("bin/runtime.dll", b"pinned dependency")
    package = source.getvalue()
    digest = hashlib.sha256(package).hexdigest()
    manifest = tmp_path / "bootstrap.json"
    manifest.write_text(json.dumps({"schema": 1, "platforms": {"win32-x64": [{
        "name": "rsgain", "url": "https://github.com/complexlogic/rsgain/releases/download/test/rsgain.zip",
        "archive": "zip", "executables": ["rsgain"], "sha256": digest,
    }]}}))
    session = MagicMock()
    response = session.get.return_value.__enter__.return_value
    response.headers = {}
    response.iter_content.return_value = [package]
    manager = toolchain.ToolchainManager(RuntimePaths(tmp_path, tmp_path / "listener"),
                                         bootstrap_manifest_path=manifest, session=session)
    monkeypatch.setattr(toolchain.platform, "system", lambda: "Windows")
    monkeypatch.setattr(toolchain, "platform_key", lambda: "win32-x64")
    return manager, package, digest


def test_choose_both_folders_and_reuse_offline_after_restart(tmp_path, component):
    manager, package, _ = component
    downloads = tmp_path / "saved packages"
    apps = tmp_path / "local apps"
    apps.mkdir()
    other = apps / "other app.exe"
    other.write_bytes(b"personal file")
    paths = manager.install_missing({"rsgain"}, download_dir=downloads, install_dir=apps)
    exe = Path(paths["rsgain"])
    assert exe.is_relative_to(apps)
    assert exe.with_name("runtime.dll").read_bytes() == b"pinned dependency"
    assert exe.read_bytes() == b"public executable"
    assert (downloads / "rsgain.zip").read_bytes() == package
    manager.session.get.assert_called_once()
    fresh = toolchain.ToolchainManager(manager.paths, bootstrap_manifest_path=manager.bootstrap_manifest_path,
                                       session=MagicMock())
    assert fresh.install_missing({"rsgain"}, download_dir=downloads, install_dir=apps) == paths
    fresh.session.get.assert_not_called()
    # The install-and-resume command persists this executable's parent in listener settings.
    assert Path(toolchain.find_tool_executable("rsgain", str(exe.parent))) == exe
    assert other.read_bytes() == b"personal file"


def test_download_only_uses_managed_installation_and_keeps_archive(tmp_path, component):
    manager, package, _ = component
    downloads = tmp_path / "retained"
    exe = Path(manager.install_missing({"rsgain"}, download_dir=downloads)["rsgain"])
    assert exe.is_relative_to(manager.paths.tools)
    assert (downloads / "rsgain.zip").read_bytes() == package


def test_install_only_rejects_conflicting_install_and_leaves_files_alone(tmp_path, component):
    manager, _, _ = component
    apps = tmp_path / "applications"
    exe = Path(manager.install_missing({"rsgain"}, install_dir=apps)["rsgain"])
    dll = exe.with_name("runtime.dll")
    dll.write_bytes(b"changed callback")
    with pytest.raises(toolchain.ToolchainError, match="Choose a different folder"):
        manager.install_missing({"rsgain"}, install_dir=apps)
    assert dll.read_bytes() == b"changed callback"
    assert not list(apps.rglob("*.zip"))
    assert not manager.paths.tools.exists()


def test_release_only_custom_paths_preserve_bundle_relative_file_map(tmp_path, component):
    manager, package, digest = component
    manager.bootstrap_manifest_path.write_text(json.dumps({"schema": 1, "platforms": {}}))
    manager.manifest_path = tmp_path / "release.json"
    manager.manifest_path.write_text(json.dumps({"schema": 1, "toolchain": "pilot", "artifacts": {
        "win32-x64": {"url": "https://github.com/Vivojay/mariana-music-player/releases/download/test/toolset.zip",
                      "sha256": digest, "archive": "zip", "executables": {"rsgain": "bin/rsgain.exe"}},
    }}))
    downloads = tmp_path / "keep"
    apps = tmp_path / "apps"
    assert Path(manager.install_missing({"rsgain"}, download_dir=downloads, install_dir=apps)["rsgain"]).is_relative_to(apps)
    assert (downloads / "toolset.zip").read_bytes() == package
    assert not (manager.paths.tools / "current.json").exists()


def test_verified_cache_failure_does_not_replace_an_unrelated_download(tmp_path, component):
    manager, _, _ = component
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "rsgain.zip").write_bytes(b"my own archive")
    apps = tmp_path / "apps"
    with pytest.raises(ValueError):
        manager.install_missing({"rsgain"}, download_dir=downloads, install_dir=apps)
    assert not any(apps.iterdir())
    assert (downloads / "rsgain.zip").read_bytes() == b"my own archive"
    manager.session.get.assert_not_called()


def test_changed_archive_cannot_reach_extraction(tmp_path, component, monkeypatch):
    manager, _, _ = component
    cached = tmp_path / "rsgain.zip"
    cached.write_bytes(b"archive replaced after download verification")
    monkeypatch.setattr(manager, "_retain_download", lambda *_args, **_kwargs: cached)
    apps = tmp_path / "apps"
    with pytest.raises(toolchain.ToolchainError, match="changed before extraction"):
        manager.install_missing({"rsgain"}, download_dir=tmp_path, install_dir=apps)
    assert not list(apps.iterdir())
