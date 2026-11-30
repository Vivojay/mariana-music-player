"""Exercise the default WinGet route through the same host recovery as custom folders."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import external_app_setup as setup
from mariana import mixxx_windows_installer as msi


class WinGetNetworkTests(unittest.TestCase):
    def test_default_install_forbidden_can_continue_from_verified_local_msi(self):
        plan = setup.InstallPlan("mixxx", "WinGet", "WinGet install")
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / msi.MSI_FILENAME
            source.touch()
            exe = Path(temp) / "mixxx.exe"
            probe = Mock(side_effect=[None, None, exe])
            read = Mock(return_value=str(source))
            with (patch.object(setup, "_install_method", return_value=(plan, ("winget", "install"))),
                  patch.object(msi, "supports_windows_msi", return_value=True),
                  patch.object(setup, "find_external_app", probe),
                  patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0x80190193 - (1 << 32))),
                  patch.object(msi, "install_windows_msi") as install):
                self.assertEqual(setup.install_reviewed_app(plan, lambda _: None, read, {}), exe)
            self.assertIn(msi.MSI_SHA256, read.call_args.args[0])
            self.assertEqual(install.call_args.kwargs["local_msi"], source)
            install.assert_called_once()

    def test_cancellation_integrity_and_inapplicable_arch_remain_terminal(self):
        with patch.object(msi, "supports_windows_msi", return_value=True):
            for code in (1602, 0x8A150011, 0x800B0109):
                with self.subTest(code=code):
                    self.assertIsInstance(setup._install_failure("WinGet", code, ""), setup.ExternalAppError)
        with patch.object(msi, "supports_windows_msi", return_value=False):
            self.assertIsInstance(setup._install_failure("WinGet", 0x80190193, ""), setup.ExternalAppError)
