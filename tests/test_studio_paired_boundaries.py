"""Session ownership, v1 projection contracts and paired closure races."""

import http.client
import io
import json
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mariana import paired_picture, studio_api, web_session, web_transport
from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState
from mariana.video import VideoUnavailable
from mariana.web_session import NativeSession, make_server, serve_session, terminal_control

ASSETS = Path(__file__).resolve().parents[1] / "web/player"


class PairedAdapters(unittest.TestCase):
    def setUp(self):
        self.time = 0.
        self.session = NativeSession(clock=lambda: self.time)
        self.session.library = list
        self.token = self.session.request("pair", self.session.invite, {"library": True}, [])[1]["token"]
        self.session.approve(share_output=True)

    def request(self, route, **fields):
        return self.session.request(route, self.token, fields, [])

    def test_projection_types_and_redaction(self):
        session = self.session
        session.playback = {"queue_position": 2, "queue_count": 5, "queue_order": "artist-fair", "queue_repeat": "one",
                            "volume": 0, "muted": True, "advisories": {"explicit": "explicit", "nsfw": "unflagged",
                            "provenance": "publisher-feed", "minimum_age": 16, "notes": "PRIVATE"},
                            "title": "PRIVATE", "media_id": "PRIVATE", "occurrence": "PRIVATE",
                            "chapter_markers": [{"start_time": 12, "end_time": 30, "title": "PRIVATE"}]}
        status, contract = self.request("studio/v1/schema")
        self.assertEqual(status, 200)
        self.assertEqual(set(contract["responses"]), set(contract["responseFields"]))
        payloads = {}
        for index, (path, schema) in enumerate(contract["responses"].items(), 1):
            if index % studio_api.BURST == 0:
                self.time += studio_api.PERIOD
            code, reply = self.request(path.removeprefix("/api/"))
            self.assertEqual(code, 200, path)
            self.assertEqual(set(reply), set(schema["required"]))
            self.assertEqual(set(reply), set(schema["properties"]))
            self.assertFalse(schema["additionalProperties"])
            self.assertNotIn("PRIVATE", json.dumps(reply, allow_nan=False))
            payloads[path.rsplit("/", 1)[1]] = reply
        self.assertEqual(payloads["queue"], {"version": 1, "position": 2, "count": 5,
                                             "order": "artist-fair", "repeat": "one"})
        self.assertEqual(payloads["mixer"], {"version": 1, "volumePercent": 0, "muted": True})
        self.assertEqual(payloads["advisories"], {"version": 1, "explicit": "explicit", "nsfw": "unflagged",
                                                  "provenance": "publisher-feed", "minimumAge": 16})
        for route, key, fields in (("chapters", "segments", ["startSeconds", "endSeconds"]),
                                   ("filters", "filters", ["id", "label", "kind"])):
            schema = contract["responses"]["/api/studio/v1/" + route]["properties"][key]
            self.assertEqual(schema["type"], "array")
            self.assertEqual(schema["items"]["required"], fields)
            self.assertFalse(schema["items"]["additionalProperties"])

    def test_invalid_snapshots_cannot_escape_as_paths_or_false_flags(self):
        self.session.playback = {"volume": True, "muted": 1, "queue_order": "PRIVATE", "queue_repeat": [],
                                 "queue_position": -1, "queue_count": 2**61, "advisories": "PRIVATE"}
        for route in ("queue", "mixer"):
            response = self.request("studio/v1/" + route)[1]
            self.assertEqual(response.pop("version"), 1)
            self.assertTrue(all(value is None for value in response.values()))
        expected = {"version": 1, "explicit": "unknown", "nsfw": "unknown", "provenance": "unknown", "minimumAge": None}
        self.assertEqual(self.request("studio/v1/advisories")[1], expected)
        for value in (True, 0, 100, None, 5.5):
            self.session.playback["advisories"] = {"minimum_age": value, "explicit": {}, "provenance": "PRIVATE"}
            self.assertEqual(self.request("studio/v1/advisories")[1], expected)

    def test_only_owner_can_narrow_or_restore_adapters(self):
        output = []
        session = self.session
        for invalid in ("web services unknown", "web services allow random", "web services deny"):
            self.assertTrue(terminal_control(session, invalid, output.append))
            self.assertEqual(session.service_routes, studio_api.ROUTES)
        self.assertTrue(terminal_control(session, "web services deny mixer", output.append))
        self.assertTrue(terminal_control(session, "web services deny mixer", output.append))
        self.assertTrue(terminal_control(session, "web services", output.append))
        self.assertIn("Denied: mixer", output[-1])
        self.assertEqual(session.service_revision, 1)
        self.assertEqual(self.request("studio/v1/mixer")[0], 403)
        self.assertEqual(self.request("command", command="web services allow mixer")[0], 400)
        self.assertFalse(session.queued())
        hidden = "/api/studio/v1/mixer"
        self.assertNotIn(hidden, self.request("studio/v1/services")[1]["paths"])
        schema = self.request("studio/v1/schema")[1]
        for name in ("responseFields", "responses"):
            self.assertNotIn(hidden, schema[name])
        session.review()
        session.approve(True)
        self.assertEqual(self.request("studio/v1/mixer")[0], 403)
        session.services("deny all")
        for route in studio_api.ROUTES:
            self.assertEqual(self.request(route)[0], 403)
        session.services("allow mixer")
        self.assertEqual(self.request("studio/v1/mixer")[0], 200)
        self.assertEqual(self.request("studio/v1/voice")[0], 403)
        session.services("allow all")
        session.approve(False)
        self.assertEqual(self.request("studio/v1/mixer")[0], 403)

    def test_deny_then_restore_invalidates_outstanding_projection(self):
        started, release = threading.Event(), threading.Event()
        replies = []

        def blocked(*args, **kwargs):
            started.set()
            release.wait(3)
            return {"private": True}

        with patch.object(studio_api, "describe", side_effect=blocked):
            caller = threading.Thread(target=lambda: replies.append(self.request("studio/v1/mixer")))
            caller.start()
            try:
                self.assertTrue(started.wait(2))
                self.session.services("deny mixer")
                self.session.services("allow mixer")
            finally:
                release.set()
                caller.join(3)
        self.assertEqual(replies, [(403, {"error": "Service permissions changed."})])
        self.assertEqual(self.request("studio/v1/mixer")[0], 200)

    def test_picture_cleanup_and_browser_close(self):
        session = self.session
        released = threading.Event()
        picture = session.picture = Mock(occurrence="old")
        picture.player.close.side_effect = released.set
        session.publish_playback({"occurrence": "old"})
        state = self.request("state")[1]
        self.assertEqual((state["picture"], state["pictureRevision"]), (True, 0))
        session.publish_playback({"occurrence": "new"})
        self.assertTrue(released.wait(2))
        self.assertIsNone(session.picture)
        self.assertIsNone(self.request("state")[1]["pictureRevision"])
        self.assertEqual(self.request("video-window")[0], 400)
        self.assertEqual(session.picture_revision, 1)
        released.clear()
        session.picture = picture
        self.assertEqual(self.request("close"), (200, {"closed": True}))
        self.assertTrue(released.wait(2))
        self.assertIsNone(session.picture)
        self.assertFalse(session.trusted)

    def test_browser_only_routes_and_async_context_cleanup(self):
        session = self.session
        local = MediaRef(MediaSource.LOCAL, "private.mp4")
        snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=local, session_id="old")
        with paired_picture.from_controller(session):
            with patch.object(paired_picture, "LocalVideo") as player:
                player.return_value.snapshot.return_value = snapshot
                player.return_value.request.return_value = {"state": "preparing"}
                reply = paired_picture.show(session, None, lambda: snapshot, None, local, "video")
                self.assertEqual(reply, {"state": "preparing"})
                self.assertIs(paired_picture.browser(), session)
                player.return_value.status.return_value = {"state": "ready", "handle": "private"}
                with self.assertRaisesRegex(ValueError, "Window changed"):
                    session.picture.read("unknown")
                player.return_value.snapshot.return_value = PlaybackSnapshot(PlaybackState.PLAYING, media=local, session_id="new")
                self.assertEqual(self.request("video-window")[0], 409)
                self.assertEqual(paired_picture.show(session, None, None, None, None, "audio"), {"state": "off"})
                player.return_value.close.assert_called_once()
            with self.assertRaises(VideoUnavailable):
                paired_picture.show(session, None, None, None, MediaRef(MediaSource.RADIO, "private"), "video")
            session.review()
            with self.assertRaises(VideoUnavailable):
                paired_picture.show(session, None, None, None, local, "video")
        self.assertIsNone(paired_picture.browser())

    def test_approved_readers_and_in_flight_changes(self):
        session = self.session
        session.playback = {"media_id": "x", "occurrence": "song", "cover_key": "song"}
        session.homepage_media = lambda item: {"id": item}
        session.homepage = lambda shared: {"shared": shared}
        session.collections = Mock()
        session.collections.read.side_effect = ValueError("bad page")
        session.stream_page = Mock(side_effect=[{"seconds": 1}, OSError()])
        session.history_page = Mock(side_effect=[{"rows": []}, ValueError()])
        self.assertEqual(self.request("homepage-media")[0], 400)
        self.assertEqual(self.request("homepage-media", id=3), (200, {"id": 3}))
        self.assertEqual(self.request("homepage"), (200, {"shared": True}))
        self.assertEqual(self.request("collections")[0], 400)
        session.collections.read.side_effect = None
        session.collections.read.return_value = {"lists": []}
        self.assertEqual(self.request("collections"), (200, {"lists": []}))
        self.assertEqual(self.request("stream-times")[0], 409)
        self.assertEqual(self.request("stream-times", media_id="x"), (200, {"seconds": 1}))
        self.assertEqual(self.request("stream-times", media_id="x")[0], 400)
        self.assertEqual(self.request("history"), (200, {"rows": []}))
        self.assertEqual(self.request("history")[0], 400)
        session.share_library = False
        for route in ("collections", "history", "stream-times"):
            self.assertEqual(self.request(route)[0], 403)
        for command in ("history", "recent", "hist", "recents"):
            self.assertEqual(self.request("command", command=command)[0], 400)
        session.share_library = True
        self.assertEqual(self.request("current-image", key="song")[0], 403)
        session.current_cover = Mock(return_value=None)
        self.assertEqual(self.request("current-image", key="song")[0], 404)
        session.current_cover.side_effect = lambda key: session.playback.update(cover_key="new")
        self.assertEqual(self.request("current-image", key="song")[0], 409)
        session.homepage_image = lambda key: (b"image", "image/png")
        self.assertEqual(self.request("homepage-image", key="a"), (200, b"image", "image/png"))
        self.assertEqual(self.request("homepage-image", key="a", extra=1)[0], 400)
        self.assertEqual(session.request("homepage-image", "bad", {}, [])[0], 403)
        session.homepage_image = lambda key: setattr(self, "time", 93)
        self.assertEqual(self.request("homepage-image", key="a")[0], 410)
        self.assertEqual(self.request("homepage-image", key="a")[0], 410)

    def test_similarity_rechecks_selection_and_expiry_after_query(self):
        session = self.session
        session.playback = {"occurrence": "song"}
        self.assertEqual(self.request("similarity")[0], 404)
        session.similarity = Mock(return_value={"rows": []})
        session.library_path = lambda n: "private"
        for data in ({"number": True}, {"number": 1, "key": "bad"}, {"limit": 0}):
            self.assertEqual(self.request("similarity", **data)[0], 400)
        self.assertEqual(self.request("similarity", number=1, key="0" * 64)[0], 409)
        self.assertEqual(self.request("similarity", number=1, key=session.library_key("private"))[0], 200)
        with session.similarity_lock:
            self.assertEqual(self.request("similarity", occurrence="song")[0], 409)
        session.similarity.side_effect = ValueError("Index unavailable")
        self.assertEqual(self.request("similarity", occurrence="song")[0], 400)
        session.similarity.side_effect = lambda *_: session.playback.update(occurrence="new")
        self.assertEqual(self.request("similarity", occurrence="song")[0], 409)
        session.similarity.side_effect = lambda *_: setattr(self, "time", 100)
        self.assertEqual(self.request("similarity", occurrence="new")[0], 410)
        self.assertEqual(self.request("similarity", occurrence="new")[0], 410)

    def test_http_contract_and_disappearing_host(self):
        available = Mock(return_value=True)
        with make_server(self.session, ASSETS, [], available) as server:
            thread = threading.Thread(target=lambda: server.serve_forever(.01), daemon=True)
            thread.start()
            port = server.server_port

            def send(method="POST", path="/api/studio/v1/queue", content="{}", **headers):
                client = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    client.request(method, path, content, headers={
                        "Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json",
                        "Authorization": "Bearer " + self.token, **headers})
                    response = client.getresponse()
                    self.assertEqual(response.getheader("Cache-Control"), "no-store")
                    response.read()
                    return response.status
                finally:
                    client.close()

            try:
                self.assertEqual(send("GET", "/?view=flow"), 200)
                self.assertEqual(send("GET", "/api/studio/v1/services"), 404)
                self.assertEqual(send("GET", "/companion.js", Host="wrong"), 403)
                self.assertEqual(send(path="/api/studio/v1/unknown"), 404)
                self.assertEqual(send(content=""), 413)
                self.assertEqual(send(content="[]"), 400)
                self.assertEqual(send(content="{"), 400)
                self.assertEqual(send(), 200)
                available.side_effect = [True, False]
                self.assertEqual(send(), 410)
            finally:
                server.shutdown()
                thread.join(2)

    def test_queue_validation_and_ownership(self):
        session = self.session
        session.finish("no job")
        session.job_progress("no job")
        self.assertIsNone(session.job)
        self.assertEqual(self.request("unknown")[0], 404)
        self.assertEqual(self.request("control", action="volume", value=12)[0], 404)
        self.assertEqual(self.request("command", command="play 2", libraryKey="bad")[0], 400)
        session.controls = True
        self.assertEqual(self.request("control", action="volume", value=12, libraryKey="bad")[0], 400)
        self.assertEqual(self.request("command", command="video open")[0], 202)
        session.finish("done", styled="formatted")
        self.assertEqual(session.job["ansiOutput"], "formatted")
        self.assertEqual(self.request("browser-ack", id="a" * 16)[0], 200)
        self.assertEqual(self.request("command", command='""')[0], 400)
        session.token = None
        for action in (session.approve, lambda: session.push_browser("clear"), lambda: session.library_key("x")):
            with self.assertRaises(ValueError):
                action()
        messages = []
        terminal_control(session, "web help", messages.append)
        self.assertIn("web services", messages[0])
        with self.assertRaises(ValueError):
            web_session.assist_command({"line": "bad\n", "cursor": 0})

    def test_review_status_and_private_output_from_other_threads(self):
        local, shared = io.StringIO(), io.StringIO()
        stream = web_session._PublishedOutput(local, shared)
        stream.writelines(["owner", " output"])
        other = threading.Thread(target=stream.write, args=(" private",))
        other.start()
        other.join(2)
        self.assertEqual(local.getvalue(), "owner output private")
        self.assertEqual(shared.getvalue(), "owner output")
        self.assertEqual(stream.tell(), local.tell())

    def test_origin_is_scoped_to_browser_commands_including_typed_controls(self):
        session = self.session
        origins = []
        receipts = []
        commands = iter([("command", {"command": "video open"}), ("control", {"action": "mute", "value": True}),
                         ("control", {"action": "volume", "value": 50}), ("command", {"command": "cancel"}),
                         ("command", {"command": "long"}), ("terminal", "video open"), ("terminal", "web close")])

        def read_terminal(active, draft):
            self.assertTrue(active())
            if session.job:
                receipts.append(session.job["output"])
                session.job = None
            route, value = next(commands)
            if route == "terminal":
                return True, value
            self.assertEqual(self.request(route, **value)[0], 202)
            return False, draft

        def command(line):
            origins.append((line, paired_picture.browser()))
            if line == "cancel":
                raise KeyboardInterrupt
            if line == "long":
                print("x" * 32100)
            return True

        def control(intent):
            origins.append((intent.action, paired_picture.browser()))
            return {"ok": intent.action == "mute", "error": "Control refused."}

        with (patch.object(web_session, "NativeSession", return_value=session), patch.object(web_session, "make_server"),
              patch("sys.stdout", new_callable=io.StringIO)):
            serve_session(assets=ASSETS, catalog=[], project=dict, dispatch=command, control=control,
                          terminal_read=read_terminal, available=lambda: True, open_browser=lambda _: None,
                          write=lambda _: None, trusted=True, share_output=True, library=list)
        self.assertEqual(origins, [("video open", session), ("mute", session), ("volume", session), ("cancel", session),
                                   ("long", session), ("video open", None)])
        self.assertEqual(receipts[1:4], ["Control applied.", "Control refused.", "Command cancelled in the terminal."])
        self.assertTrue(receipts[4].startswith("[Earlier output trimmed.]"))
        self.assertIsNone(paired_picture.browser())

    def test_review_revalidates_library_and_collection_targets(self):
        session = self.session
        records = ["original"]
        session.library_path = lambda _: records[0]
        collections = Mock()
        collections.command.side_effect = ["play 1", ValueError("Gone"), "play 2", "play 3", "play 4", "play 4"]
        session.collections = collections
        commands = iter([{"command": "play 1", "libraryKey": session.library_key(records[0])},
                         {"command": "play 1", "collectionAction": {}}, {"command": "play 2", "collectionAction": {}},
                         {"command": "play 4", "collectionAction": {}}, {"command": "home picks"}])
        receipts = []
        dispatch = Mock()

        def read_terminal(active, draft):
            if session.job:
                receipts.append(session.job["output"])
            command = next(commands, None)
            if not command:
                return True, "web close"
            if command["command"] == "home picks":
                session.share_library = False
            self.assertEqual(self.request("command", **command)[0], 202)
            records[0] = "replacement"
            return False, draft

        with patch.object(web_session, "NativeSession", return_value=session), patch.object(web_session, "make_server"):
            serve_session(assets=ASSETS, catalog=[], project=dict, dispatch=dispatch, terminal_read=read_terminal,
                          available=lambda: True, open_browser=lambda _: None, write=lambda _: None, library=list,
                          library_path=session.library_path, collections=collections)
        dispatch.assert_called_once_with("play 4")
        self.assertIn("library changed", receipts[0])
        for index in (1, 2):
            self.assertIn("collection changed", receipts[index])
        self.assertIn("Library browsing", receipts[-1])


class TypedControls(unittest.TestCase):
    def setUp(self):
        self.media = MediaRef(MediaSource.LOCAL, "private")
        self.snapshot = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media, session_id="current")
        self.playback = {"media_id": self.media.stable_id, "occurrence": "current", "seekable": True,
                         "duration_seconds": 100, "state": "playing",
                         "chapter_markers": [{"start_time": 0, "index": 1}, {"start_time": 10, "index": 2}]}
        self.dispatch = Mock()

    def prepare(self, action, value=None, *, global_control=False):
        return web_transport.prepare({"action": action, "value": value,
                                      "occurrence": None if global_control else "current"}, self.playback)

    def apply(self, intent):
        return web_transport.apply(intent, snap=lambda: self.snapshot, dispatch=self.dispatch,
                                   control=lambda method, payload: (method, payload))

    def test_source_labels_use_declared_book_sources(self):
        self.assertEqual(web_transport.source_label(MediaRef(MediaSource.CATALOG, "x")), "Mariana catalog")
        for key, expected in (("archive_book_id", "Internet Archive"), ("librivox_book_id", "LibriVox")):
            media = MediaRef(MediaSource.PODCAST, "private", resolver_data={key: "secret"})
            self.assertEqual(web_transport.source_label(media), f"Audiobook · {expected}")

    def test_bad_controls_never_dispatch(self):
        with self.assertRaises(ValueError):
            web_transport.prepare({"action": "play", "command": "video open"}, self.playback)
        for action, value in (("shuffle", True), ("repeat", "one"), ("chapter-like", -1), ("chapter-like", 4),
                              ("mute", True), ("speed", True), ("rating", 6), ("favorite", 3)):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.prepare(action, value)
        self.playback["duration_seconds"] = float("inf")
        with self.assertRaises(ValueError):
            self.prepare("seek", float("inf"))
        self.dispatch.assert_not_called()

    def test_typed_controls_keep_the_recording_and_origin(self):
        target = {"media_id": self.media.stable_id}
        for action, value, method, payload in (
            ("chapter-like", 10, "chapter.like", {"start": 10, "liked": True}),
            ("chapter-unlike", 10, "chapter.like", {"start": 10, "liked": False}),
            ("replay", None, "playback.replay", {}), ("favorite", None, "favorite.toggle", {}),
            ("rating", 0, "rating.set", {"rating": 0}), ("play", None, "playback.play", {"origin": "web"}),
            ("seek", 10.5, "playback.seek", {"target_seconds": 10.5, "origin": "web"}),
        ):
            self.assertEqual(self.apply(self.prepare(action, value)), (method, {**target, **payload}))
        self.assertEqual(self.apply(self.prepare("speed", 1.25)), {"ok": True})
        self.dispatch.assert_called_once_with("speed 1.25")
        self.dispatch.reset_mock()
        self.assertEqual(self.apply(self.prepare("mute", False, global_control=True)), {"ok": True})
        self.dispatch.assert_not_called()
        self.assertEqual(self.apply(self.prepare("mute", True, global_control=True)), {"ok": True})
        self.dispatch.assert_called_once_with("m")
