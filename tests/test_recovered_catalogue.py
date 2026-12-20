"""A catalogue lookup must remain offline and separate from starting playback."""
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from mariana.command_catalog import COMMAND_CATALOG, CommandRisk, serialize_command_catalog, validate_command_catalog
from mariana.database import MarianaDatabase
from mariana.entertainment_catalog import BY_ID, ENTRIES
from mariana.radio import RadioCatalog


class CatalogueRecovery(unittest.TestCase):
    def test_station_ids_are_shared_and_favourites_survive_reseeding(self):
        with TemporaryDirectory() as folder, MarianaDatabase(Path(folder) / "catalogue.db") as db:
            requests = Mock()
            radio = RadioCatalog(db, session=requests)
            self.assertEqual(radio.get("wfmu").endpoints, [BY_ID["wfmu"].endpoint])
            radio.favorite("wfmu")
            radio.seed()
            again = RadioCatalog(db, session=requests)
            self.assertTrue(again.get("wfmu").favorite)
            self.assertEqual(again.get("groove-salad").station_id, "somafm-groove-salad")
            self.assertEqual(again.get("secret-agent").station_id, "somafm-secret-agent")
            ids = [station.station_id for station in again.list()]
            self.assertEqual(len(ids), len(set(ids)))
            for entry in ENTRIES:
                if entry.kind == "station" and entry.native:
                    self.assertIn(entry.station_id, ids)
                if entry.kind == "programme":
                    self.assertNotIn(entry.id, ids)
            self.assertFalse(requests.mock_calls)

    def test_catalogue_command_forms_are_discoverable_and_read_only(self):
        validate_command_catalog()
        specs = {row.canonical: row for row in COMMAND_CATALOG}
        for route in ("home search", "home details"):
            self.assertEqual(specs[route].risk, CommandRisk.READ_ONLY)
            self.assertTrue(specs[route].forms)

    def test_command_catalogue_text_has_no_private_path_or_url(self):
        for include in (False, True):
            data = json.dumps(serialize_command_catalog(include_compatibility=include), ensure_ascii=False)
            self.assertIsNone(re.search(r"https?://|[a-z]:[\\/]|\\\\", data, re.IGNORECASE))

    def test_cli_catalogue_search_details_and_explicit_playback(self):
        import main

        with (patch.object(main, "IPrint") as output, patch.object(main, "HOMEPAGE") as home,
              patch.object(main, "_apply_selected_media") as select, patch.object(main, "_advanced_scoped_search") as other):
            found = main.advanced_search_command(["find", "--in", "catalogue", "language:de"])
            self.assertEqual([entry.id for entry in found], ["kulturfragen"])
            self.assertEqual(len(main.advanced_search_command(["find", "--in", "catalog", "SomaFM", "1"])), 1)
            self.assertEqual(main.advanced_search_command(["find", "--in", "catalogue", "SomaFM", "0"]), [])
            hits = main.home_command(["search", "category:World & Languages"])
            self.assertEqual([item.id for item in hits], ["kulturfragen"])
            self.assertEqual(len(main.home_command(["search"])), len(ENTRIES))
            self.assertEqual(main.home_command(["search", "nothing-to-match-1234"]), [])
            self.assertEqual(main.home_command(["details", "circle-round"])["publisher"], "WBUR")
            self.assertEqual(main.home_command(["details", "CATALOGUE:WFMU"])["command"], "radio play wfmu")
            self.assertEqual(json.loads(output.call_args.args[0])["id"], "wfmu")
            for args in (["details"], ["details", "bad-id"], ["details", "wfmu", "extra"], ["search", "token:x"]):
                with self.assertRaises(ValueError):
                    main.home_command(args)
            for args in ([".find"], ["/find"], ["find", "--regex"], ["find", "--fuzzy"]):
                with self.assertRaises(ValueError):
                    main.advanced_search_command([*args, "--in", "catalogue", "KEXP"])
            self.assertFalse(home.mock_calls)
            select.assert_not_called()
            other.assert_not_called()
