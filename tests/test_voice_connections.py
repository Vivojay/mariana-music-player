"""Consent, cancellation and provider requests with fake browser and credential storage."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from mariana import account_services as api
from mariana import connection_setup as wizard
from mariana import connections as accounts
from mariana.account_services import AccountError


class ConnectionsTests(unittest.TestCase):
    def setUp(self):
        self.data = {}
        self.db = SimpleNamespace(get_state=self.data.get, set_state=self.data.__setitem__)
        self.grants = {}
        self.vault = SimpleNamespace(get=self.grants.get, set=self.grants.__setitem__, delete=self.grants.pop)
        self.hub = accounts.Accounts(self.db, self.vault, port=0)
        self.enterContext(patch.object(accounts, "_instance", self.hub))
        self.enterContext(patch.object(api, "settings", return_value=("app", "fixture")))
        self.open = self.enterContext(patch("webbrowser.open", return_value=True))
        self.request = self.enterContext(patch.object(requests, "request"))
        self.response = self.request.return_value
        self.response.status_code = 200
        self.marker = self.enterContext(patch.object(wizard.connector_registration, "marker")).return_value
        self.marker.is_file.return_value = False
        self.dispatch = Mock()

    def cli(self, *args):
        return accounts.command(list(args), self.db)

    def setup_service(self, args, *answers):
        with patch("builtins.input", side_effect=answers):
            return wizard.setup(args, self.db, self.dispatch)

    def test_guided_choices_and_cancel_never_dispatch_unreviewed_arguments(self):
        for args, answer in (([], ""), (["karaoke"], ""), (["audiobooks"], ""), (["youtube"], ""),
                             (["youtube"], "link"), (["youtube"], "cancelled")):
            if answer == "cancelled":
                with self.assertRaisesRegex(ValueError, "Choose one"):
                    self.setup_service(args, answer)
            else:
                self.assertIn("cancelled", self.setup_service(args, answer, ""))
        for args in (["unknown"], ["youtube", "extra"]):
            with self.assertRaises(ValueError):
                self.setup_service(args)
        with self.assertRaisesRegex(ValueError, "title"):
            self.setup_service(["podcasts"], 'quote" and extra commands')
        self.dispatch.assert_not_called()
        self.assertIn("karaoke status", self.setup_service([], "Karaoke practice", "1"))
        self.dispatch.assert_called_once_with("karaoke demo")
        self.assertIn("podbean", self.setup_service(["podcasts"], "Next song"))
        self.dispatch.assert_called_with('podbean search "Next song"')

    def test_public_link_and_registration_are_explicit(self):
        channel = "UC" + "v" * 22
        self.assertIn("Saved public profile", self.setup_service(["youtube"], "link", channel))
        self.assertIn("Opened", self.setup_service(["youtube"], "open"))
        self.open.assert_called_once_with("https://music.youtube.com/channel/" + channel)
        self.assertIn("public profiles", self.cli("list"))
        self.assertIn("Saved", self.setup_service(["listenbrainz"], "link", "listener"))
        self.assertFalse(self.grants)
        self.assertIsNone(self.hub.public("youtube"))
        with patch.object(api, "settings", return_value=("", "")), patch("builtins.print"), \
                patch.object(wizard.connector_registration, "save") as save, \
                patch.object(wizard, "secret_input", side_effect=["", "client", "", "client", "secret"]):
            for _ in range(2):
                self.assertIn("cancelled", self.setup_service(["youtube"], "register"))
            save.assert_not_called()
            self.assertIn("keychain", self.setup_service(["youtube"], "register"))
            save.assert_called_once_with("youtube", "client", "secret")
        self.marker.is_file.return_value = True
        with patch.object(wizard.connector_registration, "forget") as forget:
            self.assertIn("Removed", self.setup_service(["youtube"], "forget-registration"))
            forget.assert_called_once_with("youtube")

    def test_rejected_callback_consumes_only_its_pending_attempt(self):
        pending = {"provider": "youtube", "state": "single-use", "deadline": float("inf")}
        self.hub.pending = pending
        callback = self.hub.callback_handler(pending, "localhost")
        request = Mock(path="/accounts/callback?state=single-use&error=access_denied")
        request.server.server_port = 12345
        request.headers = {"Host": "localhost:12345"}
        callback.do_GET(request)
        self.assertIn(b"declined", request.wfile.write.call_args.args[0])
        self.assertIsNone(self.hub.pending)
        callback.do_GET(request)
        self.assertEqual(request.send_error.call_args.args[0], 400)
        self.hub.pending = pending
        self.assertIn("cancelled", self.setup_service(["youtube"], "cancel"))
        self.request.assert_not_called()
        self.assertFalse(self.grants)

    def test_cancellable_sign_in_hides_urls_and_denials(self):
        self.response.json.return_value = {"token": "PRIVATE"}
        self.assertIn("accounts finish", self.setup_service(["lastfm"], "connect"))
        self.assertIn("PRIVATE", self.open.call_args.args[0])
        self.assertNotIn("PRIVATE", self.setup_service(["lastfm"], "list"))
        with self.assertRaisesRegex(AccountError, "in progress"):
            self.cli("connect", "youtube")
        with self.assertRaisesRegex(AccountError, "confirm"):
            self.cli("finish", "lastfm")
        self.assertIn("cancelled", self.setup_service(["lastfm"], "cancel"))
        self.open.side_effect = OSError("browser absent")
        with self.assertRaisesRegex(AccountError, "default browser"):
            self.cli("connect", "lastfm")
        self.assertIsNone(self.hub.pending)
        with self.assertRaisesRegex(AccountError, "default browser"):
            self.cli("open", "youtube")
        self.response.json.return_value = {}
        with self.assertRaisesRegex(AccountError, "request"):
            self.cli("connect", "lastfm")
        self.assertIn("accounts list", self.cli("help"))

    def test_cancel_expire_and_disconnect_drop_unfinished_sign_ins(self):
        self.response.json.return_value = {"token": "request"}
        self.cli("connect", "lastfm")
        self.hub.pending["deadline"] = -1
        self.assertIn("expired", self.cli("list"))
        self.cli("connect", "lastfm")
        self.grants["lastfm"] = "older"
        self.cli("disconnect", "lastfm")
        self.assertIsNone(self.hub.pending)
        self.assertFalse(self.grants)
        for args in (("cancel", "lastfm"), ("verify", "youtube"), ("unknown", "youtube"), ("open",),
                     ("list", "youtube", "extra"), ("activity", "listenbrainz")):
            with self.assertRaises(AccountError):
                self.cli(*args)
        self.assertEqual(self.request.call_count, 2)

    def test_refresh_must_preserve_subject_and_refresh_grant(self):
        person = {"id": "UC" + "x" * 22, "name": "Someone"}
        different = {"id": "UC" + "y" * 22, "name": "Other"}
        expired = {"access_token": "old", "expires_in": 0}
        with self.assertRaisesRegex(AccountError, "lifetime"):
            self.hub.save("youtube", {**expired, "expires_in": "unknown"}, person)
        self.hub.save("youtube", expired, person)
        with self.assertRaisesRegex(AccountError, "expired"):
            self.cli("verify", "youtube")
        self.hub.save("youtube", {**expired, "refresh_token": "refresh"}, person)
        with patch.object(api, "tokens", return_value={"access_token": "new"}), \
                patch.object(api, "identity", side_effect=[different, person, person, different]):
            with self.assertRaisesRegex(AccountError, "different identity"):
                self.cli("verify", "youtube")
            self.assertEqual(json.loads(self.grants["youtube"])["access_token"], "old")
            self.assertIn("verified", self.setup_service(["youtube"], "verify"))
            self.assertEqual(json.loads(self.grants["youtube"])["refresh_token"], "refresh")
            with self.assertRaisesRegex(AccountError, "changed"):
                self.cli("verify", "youtube")
        listing = self.cli("list")
        self.assertIn("verified as Someone", listing)
        self.assertNotIn("refresh", listing)
        self.grants["youtube"] = "{"
        with self.assertRaisesRegex(AccountError, "unreadable"):
            self.cli("verify", "youtube")

    def test_lastfm_identity_matches_case_insensitively(self):
        self.hub.save("lastfm", {"access_token": "mock"}, {"id": "Listener", "name": "Listener"})
        self.response.json.return_value = {"user": {"name": "listener"}}
        self.assertIn("verified", self.cli("verify", "lastfm"))
        self.response.json.return_value = {"user": {"name": "other"}}
        with self.assertRaisesRegex(AccountError, "verify"):
            self.cli("verify", "lastfm")
        self.response.json.return_value = {"recenttracks": {"track": []}}
        self.assertEqual(self.cli("activity", "lastfm"), "No entries.")

    def test_loopback_binding_and_keyring_errors_do_not_launch_browser(self):
        self.hub.vault = None
        with patch("mariana.paired_trust.KeyringPairingSecrets", return_value=self.vault), \
                patch.object(accounts, "ThreadingHTTPServer", side_effect=OSError("occupied")), \
                self.assertRaisesRegex(AccountError, "port is busy"):
            self.cli("connect", "youtube")
        self.vault.get = Mock(side_effect=OSError("private"))
        with self.assertRaisesRegex(AccountError, "credential store"):
            self.cli("connect", "youtube")
        self.open.assert_not_called()
        self.assertIsNone(self.hub.pending)
        with patch.object(accounts, "_instance", None):
            self.assertIs(accounts.hub(self.db).db, self.db)
            self.assertIs(accounts.hub(), accounts.hub(self.db))
        with patch.object(accounts, "_instance", None), patch("mariana.database.MarianaDatabase", return_value=self.db), \
                patch("mariana.paths.runtime_paths", return_value=SimpleNamespace(database="fixture")):
            self.assertIs(accounts.hub().db, self.db)

    def test_provider_protocol_stops_at_invalid_responses(self):
        self.response.status_code = 302
        with self.assertRaisesRegex(AccountError, "HTTP 302"):
            api.identity("youtube", "private")
        self.assertFalse(self.request.call_args.kwargs["allow_redirects"])
        self.response.status_code = 200
        self.response.json.side_effect = [ValueError(), [], {}, {}, {"error": 14}, {"error": 5}]
        checks = [(api.identity, ("youtube", "mock"), "unreadable"), (api.identity, ("youtube", "mock"), "unexpected"),
                  (api.tokens, ("youtube",), "access token"), (api.identity, ("youtube", "mock"), "identity"),
                  (api.last_request, ("auth.getToken",), "Approve"), (api.last_request, ("auth.getToken",), "declined")]
        for function, args, message in checks:
            with self.assertRaisesRegex(AccountError, message):
                function(*args)

    def test_read_only_provider_collections_never_store_browser_credentials(self):
        self.assertNotIn("scope=", api.authorize("soundcloud", "http://localhost", "state", "verifier"))
        self.response.json.return_value = {"id": 12, "permalink": "listener", "username": "Listener"}
        self.assertEqual(api.identity("soundcloud", "fixture")["id"], "12")
        for provider, response in (("soundcloud", {"collection": [{"title": "Chill"}]}),
                                   ("spotify", {"items": [{"name": "Chill"}]}),
                                   ("youtube", {"items": [{"snippet": {"title": "Chill"}}]})):
            self.response.json.return_value = response
            self.hub.save(provider, {"access_token": "PRIVATE"}, {"id": "id", "name": "Listener"})
            self.assertEqual(self.cli("activity", provider), "Chill")
            self.assertEqual(self.request.call_args.args[0], "GET")
            self.assertNotIn("PRIVATE", self.cli("list"))
        with self.assertRaisesRegex(AccountError, "identity only"):
            api.listening("musicbrainz", {"access_token": "fixture"})
