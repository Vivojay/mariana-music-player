"""Host-only relay installation fixtures. Never start a tunnel or fetch a release."""
import hashlib
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mariana import relay_setup as relay


class RelaySetup(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.tools = Path(work.name) / "profile tools"
        self.enterContext(patch.object(relay, "runtime_paths", return_value=SimpleNamespace(tools=self.tools)))
        self.enterContext(patch.dict(os.environ, {"MARIANA_RELAY": "auto", "MARIANA_E2E": ""}))

    def test_mapping_and_pins(self):
        self.assertEqual(relay._asset("Windows", "AMD64"), "cloudflared-windows-amd64.exe")
        self.assertEqual(relay._asset("Linux", "aarch64"), "cloudflared-linux-arm64")
        self.assertEqual(relay._asset("Darwin", "x86_64"), "cloudflared-darwin-amd64.tgz")
        self.assertRaises(ValueError, relay._asset, "Linux", "unknown")
        for name, (size, digest) in relay.ASSETS.items():
            self.assertNotIn("/", name)
            self.assertGreater(size, 0)
            self.assertEqual(len(bytes.fromhex(digest)), 32)

    def test_install_hash_before_run_and_reuse(self):
        asset = "cloudflared-windows-amd64.exe"
        payload = b"disposable test fixture"
        size = len(payload)
        with (
            patch.object(relay, "_asset", return_value=asset),
            patch.dict(relay.ASSETS, {asset: (size, hashlib.sha256(payload).hexdigest())}),
            patch.object(relay, "_fetch", side_effect=lambda _, target: target.write_bytes(payload)),
            patch.object(relay, "_probe") as check,
        ):
            dest = Path(relay.install())
            check.assert_called_once()
            self.assertTrue(dest.is_relative_to(self.tools))
            self.assertEqual(relay._managed(asset), str(dest))
            with patch.object(relay, "_fetch", side_effect=lambda _, target: target.write_bytes(b"x" * size)):
                self.assertRaisesRegex(ValueError, "checksum", relay.install)
            check.assert_called_once()
            self.assertEqual(dest.read_bytes(), payload)
            dest.write_bytes(b"partial")
            self.assertRaisesRegex(ValueError, "size", relay._managed, asset)

    def test_archive_only_reads_named_regular_binary(self):
        asset = "cloudflared-darwin-arm64.tgz"
        file = self.tools.parent / asset
        with tarfile.open(file, "w:gz") as package:
            for name in ("../outside", "cloudflared"):
                member = tarfile.TarInfo(name)
                member.size = 4
                package.addfile(member, io.BytesIO(b"test"))
        pin = file.stat().st_size, hashlib.sha256(file.read_bytes()).hexdigest()
        with patch.dict(relay.ASSETS, {asset: pin}):
            self.assertEqual(relay._payload(asset, file), b"test")
        self.assertFalse((file.parent / "outside").exists())

    def test_first_boot_defer_then_first_public_use(self):
        answer = Mock(side_effect=["n", "y"])
        with (
            patch.object(relay.sys, "stdin", SimpleNamespace(isatty=lambda: True)),
            patch.object(relay, "client", return_value=None),
            patch.object(relay, "install") as setup,
        ):
            self.assertFalse(relay.offer(onboarding=True, ask=answer, report=Mock()))
            setup.assert_not_called()
            self.assertTrue(relay.offer(ask=answer, report=Mock()))
            setup.assert_called_once()
            self.assertEqual(answer.call_count, 2)

    def test_no_interaction_without_host_and_no_forced_provider_change(self):
        ask = Mock()
        with patch.object(relay.sys, "stdin", None), patch.object(relay, "install") as setup:
            self.assertFalse(relay.offer(ask=ask))
            with patch.dict(os.environ, {"MARIANA_RELAY": "tmole"}):
                self.assertFalse(relay.offer(consent=True, ask=ask))
            ask.assert_not_called()
            setup.assert_not_called()

    def test_existing_client_or_optional_failure(self):
        with (
            patch.object(relay, "client", return_value="existing"),
            patch.object(relay, "_probe") as probe,
            patch.object(relay, "install") as setup,
        ):
            self.assertTrue(relay.offer(consent=True, report=Mock()))
            probe.assert_called_once()
            setup.assert_not_called()
        with patch.object(relay, "client", return_value=None), patch.object(relay, "install", side_effect=OSError):
            self.assertFalse(relay.offer(consent=True, report=Mock()))
