from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mariana import mixxx_companion


class MixxxCompanionTests(TestCase):
    def test_only_pinned_binary_and_matching_source_share_the_release_tag(self):
        release = mixxx_companion.DecksRelease("decks-2.5.6-1", "a" * 64)
        artifact = release.manifest()["artifacts"]["win32-x64"]
        self.assertEqual(artifact["sha256"], "a" * 64)
        self.assertEqual(artifact["executables"], {"decks": "mixxx.exe"})
        self.assertEqual(artifact["url"].rsplit("/", 1)[0], release.source_url.rsplit("/", 1)[0])

    def test_no_install_without_a_reviewed_release(self):
        read = Mock()
        with (
            patch.object(mixxx_companion, "platform_key", return_value="win32-x64"),
            self.assertRaisesRegex(ValueError, "verified Mariana Decks release"),
        ):
            mixxx_companion.install(read, None)
        read.assert_not_called()

    def test_install_hands_the_reviewed_pin_to_the_managed_tools_installer(self):
        release = mixxx_companion.DecksRelease("decks-2.5.6-1", "a" * 64)
        target = Path("installed")
        manager = Mock(return_value=SimpleNamespace(install=lambda platform: target))
        read = Mock(return_value="yes")
        with (
            patch.object(mixxx_companion, "platform_key", return_value="win32-x64"),
            patch.object(mixxx_companion, "RELEASE", release),
            patch.object(mixxx_companion, "_paths", return_value=object()),
            patch.object(mixxx_companion, "ToolchainManager", manager),
        ):
            self.assertEqual(mixxx_companion.install(read, None), target / "mixxx.exe")
        self.assertIn(release.source_url, read.call_args.args[0])
