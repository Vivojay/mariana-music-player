"""Offline Matrix command contracts including homeservers without format=event."""

import json
import unittest
from unittest.mock import MagicMock, Mock, patch

from mariana import fan_polls, fanrooms, jams

ORIGIN = "https://matrix.example.org"
ROOM = "!j:test"
HOST = "@host:test"
GUEST = "@guest:test"
MEMBERSHIP = {"joined_rooms": [ROOM]}
INFO = {"type": jams.ROOM_TYPE, jams.HOST: HOST}
CUE = {"action": "play", "seconds": 12.5, "title": "Song"}
EVENT = {
    "type": jams.CUE,
    "sender": HOST,
    "event_id": "$cue",
    "state_key": "",
    "room_id": ROOM,
    "content": CUE,
    "origin_server_ts": 1_000_000,
}


class MatrixCommands(unittest.TestCase):
    def setUp(self):
        self.store = Mock()
        self.store.get.return_value = json.dumps([ORIGIN, "fixture", HOST])
        self.request = Mock()

    def jam(self, *args, replies=()):
        self.request.side_effect = replies
        return jams.run(args, request=self.request, secrets=self.store, clock=lambda: 1004.25)

    def room(self, *args, replies=()):
        return self.jam(args[0], ROOM, *args[1:], replies=[MEMBERSHIP, INFO, None, *replies])

    def fan(self, *args, replies=()):
        self.request.side_effect = replies
        return fanrooms.run(args, request=self.request, secrets=self.store)

    def test_browser_login_verifies_account_and_logout_preserves_new_session(self):
        login = Mock(return_value="fixture")
        self.request.return_value = {"user_id": HOST}
        result = jams.run(["LOGIN", ORIGIN], request=self.request, secrets=self.store, login=login)
        login.assert_called_once_with(ORIGIN, self.request)
        self.request.assert_called_once_with(ORIGIN, "fixture", "GET", "account/whoami")
        self.assertIn(HOST, result["message"])
        self.assertEqual(json.loads(self.store.set.call_args.args[1]), [ORIGIN, "fixture", HOST])
        self.store.get.side_effect = [self.store.get.return_value, "changed"]
        self.jam("logout", replies=[{}])
        self.store.delete.assert_not_called()
        self.store.get.side_effect = None
        self.jam("logout", replies=[{}])
        self.store.delete.assert_called_once_with("current-account")

    def test_absent_and_inaccessible_store(self):
        self.assertIn("jam create", self.jam()["message"])
        self.assertIn("fanroom login", self.fan())
        with self.assertRaisesRegex(ValueError, "Usage"):
            self.jam("login")
        self.store.get.return_value = None
        for command, operation in ((self.jam, "create"), (self.fan, "rooms")):
            with self.assertRaisesRegex(ValueError, "login"):
                command(operation)
        self.store.get.side_effect = jams.PairingError()
        with self.assertRaisesRegex(ValueError, "credential store"):
            self.jam("create", "New")
        self.request.assert_not_called()

    def test_private_room_permissions_and_invites(self):
        self.assertEqual(self.jam("create", "Mix", "night", replies=[{"room_id": ROOM}])["room_id"], ROOM)
        body = self.request.call_args.kwargs["json"]
        self.assertEqual((body["name"], body["visibility"], body["preset"]), ("Mix night", "private", "private_chat"))
        self.assertEqual(body["creation_content"], INFO)
        self.assertEqual(body["power_level_content_override"]["events"], {jams.CUE: 100, jams.SUGGEST: 0})
        self.assertEqual(self.jam("invites", replies=[{"rooms": {"invite": {ROOM: {}}}}])["message"], ROOM)
        self.assertEqual(self.request.call_args.kwargs["params"]["timeout"], 0)
        self.assertEqual(self.jam("join", "#mix:test", replies=[{"room_id": ROOM}])["room_id"], ROOM)
        self.assertEqual(self.jam("rooms", replies=[MEMBERSHIP]), {"message": ROOM})
        self.jam("invite", ROOM, GUEST, replies=[MEMBERSHIP, INFO, {}])
        self.assertEqual(self.request.call_args.kwargs["json"], {"user_id": GUEST})
        members = self.jam("members", ROOM, replies=[MEMBERSHIP, INFO, {"joined": {HOST: {}, GUEST: {}}}])
        self.assertEqual(members["message"], f"{GUEST}\n{HOST} (host)")

    def test_bad_room_state_stops_command(self):
        for args, replies, message in (
            (("create", "Name"), [{}], "unconfirmed"),
            (("invites",), [{"rooms": []}], "invalid invitations"),
            (("suggest", ROOM, "Song"), [{}], "Join this room"),
            (("members", ROOM), [MEMBERSHIP, {}], "not a Mariana jam"),
            (("members", ROOM), [MEMBERSHIP, INFO, {}], "invalid membership"),
            (("cue", ROOM, "play", "1", "Song"), [MEMBERSHIP, {**INFO, jams.HOST: GUEST}, None], "Only the host"),
            (("suggest", ROOM, "Song"), [MEMBERSHIP, INFO, {}], "encryption"),
            (("bogus",), [], "jam login"),
            (("cue", ROOM), [MEMBERSHIP, INFO, None], "jam login"),
        ):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, message):
                self.jam(*args, replies=replies)

    def test_only_confirmed_valid_cues_are_reported_as_sent(self):
        result = self.room("cue", "play", "12.5", " Song ", replies=[{"event_id": "$cue"}])
        self.assertEqual(result["cue"], CUE)
        self.assertEqual(self.request.call_args.kwargs["json"], CUE)
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            self.room("cue", "pause", "1", "Song", replies=[{}])
        for seconds in ("nan", "inf", "-1", "864001"):
            with self.subTest(seconds=seconds), self.assertRaisesRegex(ValueError, "position"):
                self.room("cue", "play", seconds, "Song")
        for title in (" ", "x" * 201, "a\nb"):
            with self.assertRaisesRegex(ValueError, "printable"):
                self.room("suggest", title)
        self.assertEqual(self.room("suggest", "A", "song", replies=[{"event_id": "$s"}])["message"], "Sent $s")
        self.assertEqual(self.request.call_args.kwargs["json"], {"title": "A song"})

    def test_current_and_live_sync_verify_both_server_formats(self):
        self.assertNotIn("cue", self.room("current", replies=[None]))
        fixed = self.room("current", replies=[{"event_id": "$cue"}, EVENT])
        self.assertEqual(fixed["cue"], CUE)
        self.assertTrue(self.request.call_args.args[-1].endswith("/event/%24cue"))
        live = self.room("sync", replies=[CUE, {"chunk": [None, {}, EVENT]}])
        self.assertEqual(live["cue"], {**CUE, "seconds": 16.75})
        params = self.request.call_args.kwargs["params"]
        self.assertEqual(json.loads(params["filter"]), {"types": [jams.CUE], "senders": [HOST]})
        for action in ("pause", "seek", "play"):
            content = {**CUE, "action": action}
            event = {**EVENT, "content": content, "origin_server_ts": 1_005_000 if action == "play" else 1}
            self.assertEqual(self.room("sync", replies=[event, event])["cue"], content)

    def test_unverifiable_cues_never_reach_player(self):
        for replies, reason in (
            ([{"event_id": 7}], "valid Matrix event ID"),
            ([EVENT, {**EVENT, "event_id": "$other"}], "could not be verified"),
            ([CUE, {"chunk": None}], "room host"),
            ([CUE, {"chunk": [{**EVENT, "sender": GUEST}]}], "room host"),
            ([EVENT, {**EVENT, "room_id": "!other"}], "room host"),
            ([EVENT, {**EVENT, "state_key": "x"}], "room host"),
            ([EVENT, {**EVENT, "origin_server_ts": True}], "timestamp"),
        ):
            with self.subTest(replies=replies), self.assertRaisesRegex(ValueError, reason):
                self.room("sync", replies=replies)

    def test_timeline_filters_non_host_cues_and_invalid_events(self):
        suggestion = {"type": jams.SUGGEST, "sender": GUEST, "content": {"title": "Next"}}
        chunk = [suggestion, {}, None, {**EVENT, "content": {}}, {**EVENT, "sender": GUEST}, EVENT]
        actual = self.room("timeline", replies=[{"chunk": chunk}])["message"]
        self.assertEqual(actual, f"Host cue · play at 12.5s · Song\n{GUEST} suggested Next")
        with self.assertRaisesRegex(ValueError, "timeline"):
            self.room("timeline", replies=[{}])

    def test_fanroom_timeline_renders_reactions_and_polls_without_controls(self):
        chunk = [
            None, {}, {"type": "irrelevant", "content": {}},
            {"type": "m.reaction", "content": {"m.relates_to": {"event_id": "$v", "key": "+1"}}},
            {"type": fan_polls.START, "content": {fan_polls.TEXT: "Best\ntrack?"}},
        ]
        text = self.fan("read", ROOM, replies=[{"chunk": chunk}])
        self.assertEqual(len(text.splitlines()), 2)
        self.assertLess(text.index("[Poll] Best track?"), text.index("[Reaction +1 to $v]"))

    def test_empty_thread_page_and_invalid_cursor(self):
        parent = {"type": "m.room.message", "sender": HOST, "event_id": "$r",
                  "content": {"msgtype": "m.text", "body": "Original"}}
        page = self.fan("thread", ROOM, "$r", "page2", replies=[parent, {"chunk": []}])
        self.assertIn("Thread replies on this page: 0", page)
        self.assertNotIn("Earlier replies", page)
        self.assertEqual(self.request.call_args.kwargs["params"]["from"], "page2")
        with self.assertRaisesRegex(ValueError, "cursor"):
            self.fan("thread", ROOM, "$r", "bad\nkey", replies=[parent])
        with self.assertRaisesRegex(ValueError, "invalid thread"):
            self.fan("thread", ROOM, "$r", replies=[parent, {}])

    def test_invalid_input_and_unconfirmed_fanroom_requests(self):
        for args, replies, message in (
            (("join", "invalid"), [], "Matrix ID"),
            (("join", ROOM), [{}], "confirm"),
            (("rooms",), [{}], "room list"),
            (("read",), [], "fanroom login"),
            (("read", ROOM, "51"), [], "message limit"),
            (("read", ROOM), [{}], "invalid timeline"),
            (("wait", ROOM), [{}], "cursor"),
            (("wait", ROOM), [{"next_batch": "a"}, {"rooms": []}], "sync response"),
            (("post", ROOM, "msg"), [None, {}], "uncertain"),
            (("post", ROOM, " "), [], "room message"),
            (("post", ROOM), [], "fanroom login"),
            (("thread-post", ROOM, "$r", " "), [], "threaded reply"),
            (("report", ROOM, "$r", " "), [], "reason"),
            (("react", ROOM, "$r", "x" * 33), [None], "reaction"),
        ):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, message):
                self.fan(*args, replies=replies)
        for timeline in ([], {"events": {}}):
            response = {"rooms": {"join": {ROOM: {"timeline": timeline}}}}
            with self.assertRaisesRegex(ValueError, "timeline"):
                self.fan("wait", ROOM, replies=[{"next_batch": "s"}, response])

    def test_malformed_credentials_never_sent_or_stored(self):
        for record in ([ORIGIN], [ORIGIN, "bad token", HOST]):
            self.store.get.return_value = json.dumps(record)
            with self.assertRaisesRegex(ValueError, "Saved Matrix login"):
                self.fan("rooms")
        with self.assertRaisesRegex(ValueError, "invalid access token"):
            fanrooms.login_to_homeserver(ORIGIN, prompt=lambda _: "", request=self.request, secrets=self.store)
        self.request.assert_not_called()
        self.request.side_effect = None
        self.request.return_value = {}
        with self.assertRaisesRegex(ValueError, "identify"):
            fanrooms.login_to_homeserver(ORIGIN, prompt=lambda _: "fixture", request=self.request, secrets=self.store)
        self.store.set.assert_not_called()

    def test_matrix_requires_object_responses(self):
        response = MagicMock()
        response.__enter__.return_value.iter_content.return_value = [b"[]"]
        with patch.object(fanrooms.requests, "request", return_value=response), self.assertRaisesRegex(
            ValueError, "Invalid Matrix response"
        ):
            fanrooms._request(ORIGIN, "", "GET", "sync")
