"""Offline staged tool and bundle checks for repeated host setup."""

import hashlib
import io
import json
import os
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from mariana import toolchain
from mariana.paths import RuntimePaths
from mariana.toolchain import ToolchainError, ToolchainManager


class LocalToolCacheTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.paths = RuntimePaths(self.root, self.root / "profile")
        self.manifest = self.root / "tools.json"
        self.bootstrap = self.root / "bootstrap.json"
        self.bootstrap.write_text('{"schema":1,"platforms":{}}', encoding="utf-8")
        self.session = MagicMock()
        self.tools = ToolchainManager(self.paths, manifest_path=self.manifest,
                                      bootstrap_manifest_path=self.bootstrap, session=self.session)
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as package:
            package.writestr("bin/rsgain.exe", b"fixture payload")
        self.payload = archive.getvalue()
        self.sha = hashlib.sha256(self.payload).hexdigest()
        response = self.session.get.return_value.__enter__.return_value
        response.iter_content.return_value = [b"", self.payload[:1], self.payload[1:2], self.payload[2:]]
        response.headers = {"content-length": str(len(self.payload))}
        self.enterContext(patch.object(toolchain, "platform_key", return_value="win32-x64"))
        self.enterContext(patch.object(toolchain.platform, "system", return_value="Windows"))
        self.publish("bin/rsgain.exe")

    def publish(self, location):
        url = "https://github.com/Vivojay/mariana-music-player/releases/download/fixture/tool.zip"
        self.manifest.write_text(json.dumps({
            "schema": 1, "toolchain": "fixture", "artifacts": {"win32-x64": {
                "url": url, "archive": "zip", "executables": {"rsgain": location}, "sha256": self.sha,
            }},
        }), encoding="utf-8")

    def upstream(self):
        self.bootstrap.write_text(json.dumps({
            "schema": 1, "bundle": "fixture", "platforms": {"win32-x64": [{
                "name": "rsgain", "url": "https://github.com/complexlogic/rsgain/releases/download/test/tool.zip",
                "archive": "zip", "executables": ["rsgain"], "sha256": self.sha,
            }]},
        }), encoding="utf-8")

    def test_cached_release_installs_repeatedly_without_redownloading(self):
        folder = self.root / "staged tools"
        for _ in range(2):
            result = self.tools.install_missing({"rsgain"}, download_dir=folder)
            self.assertEqual(self.tools.resolve("rsgain"), result["rsgain"])
            self.assertEqual(Path(result["rsgain"]).read_bytes(), b"fixture payload")
        self.session.get.assert_called_once()

    def test_empty_or_incomplete_requests_are_rejected_before_download(self):
        self.assertEqual(self.tools.install_missing(set()), {})
        with self.assertRaisesRegex(ToolchainError, "absolute"):
            self.tools.install_missing({"rsgain"}, download_dir=Path("relative"))
        with self.assertRaisesRegex(ToolchainError, "does not cover"):
            self.tools.install_missing({"decks"})
        self.upstream()
        with self.assertRaisesRegex(ToolchainError, "No verified"):
            self.tools.install_missing({"rsgain", "decks"})
        self.session.get.assert_not_called()

    def test_declared_binary_must_be_present_in_both_install_layouts(self):
        self.publish("missing.exe")
        with self.assertRaisesRegex(ToolchainError, "missing required"):
            self.tools.install_missing({"rsgain"})
        with self.assertRaisesRegex(ToolchainError, "Missing executable"):
            self.tools.install_missing({"rsgain"}, install_dir=self.root / "chosen")
        self.assertIsNone(self.tools.resolve("rsgain"))

    def test_upstream_package_progress_ignores_empty_and_repeated_download_buckets(self):
        self.upstream()
        progress = Mock()
        target = self.tools.install_bootstrap(progress=progress)
        self.assertTrue((target / "source-1" / "bin" / "rsgain.exe").is_file())
        self.assertEqual(progress.call_count, 3)
        self.assertIn("100%", progress.call_args.args[0])
        self.assertEqual(self.tools.install_bootstrap(), target)
        self.session.get.assert_called_once()

    def test_absent_archive_or_incomplete_cache_never_activates_component(self):
        self.upstream()
        with (
            patch.object(self.tools, "_locate_executables", return_value={}),
            self.assertRaisesRegex(ToolchainError, "Missing executables"),
        ):
            self.tools.install_missing({"rsgain"})
        stale = self.paths.tools / "components" / "win32-x64" / self.sha
        stale.mkdir(parents=True)
        with self.assertRaisesRegex(ToolchainError, "Incomplete cached"):
            self.tools.install_missing({"rsgain"})
        self.assertIsNone(self.tools.resolve("rsgain"))

    def test_racing_install_reuses_a_winner_only_when_all_files_match(self):
        self.upstream()
        custom = self.root / "chosen"
        with patch.object(Path, "rename", side_effect=OSError("busy")), self.assertRaisesRegex(OSError, "busy"):
            self.tools.install_missing({"rsgain"}, install_dir=custom)

        def concurrent_install(source, destination):
            shutil.copytree(source, destination)
            raise FileExistsError

        with patch.object(Path, "rename", autospec=True, side_effect=concurrent_install):
            result = self.tools.install_missing({"rsgain"}, install_dir=custom)
        self.assertEqual(Path(result["rsgain"]).read_bytes(), b"fixture payload")
        Path(result["rsgain"]).write_bytes(b"altered payload")
        with self.assertRaisesRegex(ToolchainError, "Another installation"):
            self.tools.install_missing({"rsgain"}, install_dir=custom)
        self.assertEqual(Path(result["rsgain"]).read_bytes(), b"altered payload")

    def test_component_comparison_rejects_missing_directories_and_extra_files(self):
        expected, existing = self.root / "verified", self.root / "existing"
        expected.mkdir()
        self.assertFalse(self.tools._same_component(expected, existing))
        existing.mkdir()
        (existing / "other").touch()
        self.assertFalse(self.tools._same_component(expected, existing))

    def test_failed_first_activation_removes_staging_folder(self):
        pending = self.root / "pending"
        pending.mkdir()
        with (
            patch.object(ToolchainManager, "_replace_path", side_effect=OSError("locked")),
            self.assertRaisesRegex(ToolchainError, "atomically"),
        ):
            self.tools._replace_install(pending, self.root / "active")
        self.assertFalse(pending.exists())

    def test_portable_windows_search_resolves_download_and_environment_overrides(self):
        binary = self.root / "Downloads" / "ffmpeg-tools" / "bin" / "ffmpeg.exe"
        binary.parent.mkdir(parents=True)
        binary.touch()
        runtime = self.root / "runtime"
        runtime.mkdir()
        deno = runtime / "deno.exe"
        deno.touch()
        env = {"PROGRAMFILES": str(self.root), "MARIANA_JAVASCRIPT_RUNTIME": str(runtime)}
        with (
            patch.dict(os.environ, env),
            patch.object(Path, "home", return_value=self.root),
            patch.object(toolchain, "find_managed_executable", return_value=None),
            patch.object(shutil, "which", return_value=None),
        ):
            self.assertIn(binary, toolchain.common_tool_locations("ffmpeg"))
            self.assertEqual(toolchain.find_javascript_runtime(str(runtime)), ("deno", str(deno)))
            self.assertEqual(toolchain.find_javascript_runtime(), ("deno", str(deno)))
