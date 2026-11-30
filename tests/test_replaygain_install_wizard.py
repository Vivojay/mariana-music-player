"""The foreground ReplayGain command installs an analyzer only for work that needs it."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import main
from mariana.database import MarianaDatabase
from mariana.library import LibraryCatalog
from mariana.loudness import LoudnessError, LoudnessProfile, MissingRSGain


class ReplayGainSetupTests(unittest.TestCase):
    def test_catalog_decides_using_existing_content_signatures(self):
        with tempfile.TemporaryDirectory() as directory, MarianaDatabase(Path(directory) / "library.db") as db:
            catalog = LibraryCatalog(db)
            self.assertFalse(catalog.loudness_scan_needs_analyzer("full"))
            with db.transaction() as connection:
                connection.execute(
                    "INSERT INTO library_roots(root_id,path,path_key,kind) VALUES('root','/test','/test','directory')"
                )
                connection.execute(
                    "INSERT INTO library_files(library_id,root_id,canonical_path,path_key,content_signature,"
                    "size,mtime_ns,extension,updated_at) VALUES('track','root','/test/a','/test/a','signature',1,1,'wav',1)"
                )
            self.assertTrue(catalog.loudness_scan_needs_analyzer("changed"))
            catalog.loudness.save(LoudnessProfile("track", content_signature="signature", track_gain_db=1))
            self.assertFalse(catalog.loudness_scan_needs_analyzer("full"))
            self.assertTrue(catalog.loudness_scan_needs_analyzer("full", "track"))
            catalog.loudness.save(LoudnessProfile("duplicate", content_signature="signature", track_gain_db=1))
            self.assertFalse(catalog.loudness_scan_needs_analyzer("full", "track"))

    def test_missing_then_installed_uses_verified_path_and_schedules_once(self):
        library = Mock()
        library.rsgain.resolve.side_effect = MissingRSGain("missing")
        library.loudness_scan_needs_analyzer.return_value = True
        analyzer = Mock()
        path = Path.cwd() / "mariana-tools" / "bin" / "rsgain"
        analyzer.verify.return_value = (str(path), "rsgain 3.7")

        def approve(app, label, resume):
            self.assertEqual((app, label), ("rsgain", "rsgain"))
            return resume(path)

        with (patch.object(main, "LIBRARY", library), patch.object(main, "LIBRARY_SERVICE") as service,
              patch.object(main, "RSGainAnalyzer", return_value=analyzer),
              patch.object(main, "_install_and_resume", side_effect=approve) as offer,
              patch.object(main, "save_user_settings") as save, patch.object(main, "SETTINGS", {}),
              patch.object(main, "MEDIA_TOOLS", {}), patch.object(main, "IPrint")):
            main.replaygain_command(["scan", "full"])
            self.assertIs(library.rsgain, analyzer)
            self.assertEqual(main.MEDIA_TOOLS["rsgain bin"], str(path.parent))
            analyzer.verify.assert_called_once_with()
            save.assert_called_once()
            self.assertEqual(offer.call_count, 1)
            service.enable_loudness.assert_called_once_with()
            library.schedule_loudness.assert_called_once_with("full")

    def test_explicit_verification_offers_setup_but_status_is_read_only(self):
        library = Mock()
        library.rsgain.verify.side_effect = MissingRSGain("missing")
        with (patch.object(main, "LIBRARY", library), patch.object(main, "IPrint"),
              patch.object(main, "_install_rsgain_and_resume", side_effect=lambda resume: resume(("bin", "3.7"))) as offer):
            main.replaygain_command(["status"])
            offer.assert_not_called()
            self.assertEqual(main.replaygain_command(["verify"]), ("bin", "3.7"))
            offer.assert_called_once_with(main._verify_replaygain)

    def test_cancelled_rescan_preserves_current_profile(self):
        library = Mock()
        library.info.return_value = {"library_id": "chosen", "canonical_path": "/music/chosen.wav"}
        library.rsgain.resolve.side_effect = MissingRSGain("missing")
        with (patch.object(main, "LIBRARY", library), patch.object(main, "IPrint"),
              patch.object(main, "_install_and_resume", return_value="rsgain setup cancelled.") as offer):
            main.replaygain_command(["rescan", "chosen"])
            library.loudness_scan_needs_analyzer.assert_called_once_with("full", "chosen")
            self.assertEqual(offer.call_count, 1)
            library.loudness.delete.assert_not_called()
            library.schedule_loudness.assert_not_called()

    def test_cached_scan_and_analyzer_errors_do_not_offer_install(self):
        library = Mock()
        library.rsgain.resolve.side_effect = MissingRSGain("missing")
        library.loudness_scan_needs_analyzer.return_value = False
        with (patch.object(main, "LIBRARY", library), patch.object(main, "LIBRARY_SERVICE"),
              patch.object(main, "IPrint"), patch.object(main, "_install_and_resume") as offer):
            main.replaygain_command(["scan"])
            library.schedule_loudness.assert_called_once_with("changed")
            library.rsgain.verify.side_effect = LoudnessError("unreadable version")
            with self.assertRaisesRegex(LoudnessError, "unavailable"):
                main.replaygain_command(["verify"])
            main.replaygain_command(["status"])
            offer.assert_not_called()
