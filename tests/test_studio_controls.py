"""The two Studio surfaces share one backend. No audio device or network needed."""

import json
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from mariana import paired_picture, studio_view
from mariana.database import MarianaDatabase
from mariana.effect_studio import EffectStudio
from mariana.listening_xp import export_xp, totals
from mariana.pulse import Pulse
from mariana.stream_engagement import StreamEngagement
from mariana.studio_jobs import StudioJob
from mariana.video_window_cache import VideoWindowCache
from mariana.voice_actions import Assistant
from mariana.web_session import NativeSession
from tools.artist_totals import ingest


def paired():
    session = NativeSession(trusted=True, share_output=True)
    session.library = list
    token = session.request("pair", session.invite, {"library": True}, [])[1]["token"]
    return session, token


def test_studio_grants_checked_on_return_too():
    session, token = paired()
    session.studio_view = Mock(return_value={"safe": 1})
    assert session.request("studio-fx", "bad", {}, [])[0] == 403
    assert session.request("studio-fx", token, {"extra": 1}, [])[0] == 400
    session.studio_view.assert_not_called()
    for key in studio_view.VIEWS:
        assert session.request("studio-" + key, token, {}, []) == (200, {"safe": 1})
    session.studio_view.side_effect = lambda _: session.review()
    assert session.request("studio-decks", token, {}, [])[0] == 403
    assert session.request("studio-xp", token, {}, [])[0] == 403
    with paired_picture.from_controller(session):
        assert paired_picture.browser() is session
    assert paired_picture.browser() is None


def test_video_window_owned_and_bound(tmp_path):
    session, token = paired()
    cache = VideoWindowCache(tmp_path / "picture")
    try:
        file = cache.allocate()
        with cache.writer(file) as out:
            out.write(b"silent-test")
        assert cache.read_window(file) == b"silent-test"
        with pytest.raises((OSError, ValueError)):
            cache.read_window(tmp_path / "other")
        media = object()
        current = SimpleNamespace(media=media, session_id="first")
        with patch.object(paired_picture, "LocalVideo") as local:
            session.picture = paired_picture.Presentation(tmp_path / "picture", lambda: current, None, media)
        player = local.return_value
        player.snapshot.return_value = current
        player.read_window.side_effect = lambda _: cache.read_window(file)
        player.status.return_value = {
            "handle": file.stem, "position_seconds": 25, "window_start_seconds": 20,
            "playing": True, "playback_rate": 1.0, "resource": "private", "state": "ready",
        }
        code, view = session.request("video-window", token, {}, [])
        assert code == 200 and view["state"] == "ready"
        assert (view["sync"], view["delayMs"]) == ("host", 0)
        assert "private" not in str(view) and file.stem not in str(view)
        query = {"ticket": view["ticket"]}
        assert session.request("video-window", token, query, []) == (200, b"silent-test", "video/mp4")
        assert session.request("video-window", token, {"ticket": "a" * 64}, [])[0] == 409
        current.session_id = "next"
        assert session.request("video-window", token, query, [])[0] == 409
        session.review()
        assert session.picture is None and session.request("video-window", token, {}, [])[0] == 403
        player.read_window.assert_called_once_with(file.stem)
    finally:
        cache.close()


def test_profile_and_idempotent_artist_aggregation(tmp_path):
    artist = str(uuid4())
    credit = {"artist": {"id": artist, "name": "Test"}}
    identity = {"metadata": {"musicbrainz": {"artist-credit": [credit, credit]}}}
    with closing(MarianaDatabase(tmp_path / "profile.db")) as db, closing(sqlite3.connect(":memory:")) as global_db:
        with db.transaction() as connection:
            connection.execute("INSERT INTO track_identities(stable_id,identity_json,updated_at) VALUES(?,?,1)",
                               ("song", json.dumps(identity)))
        ledger = StreamEngagement(db, 48000, background=False)
        ledger.submit("song", "a", 48000 * 59)
        assert totals(ledger)["xp"] == 0
        ledger.submit("song", "b", 48000 * 2)
        ledger.submit("another", "c", 48000 * 60)
        for _ in range(2):
            result = totals(ledger)
            assert result["xp"] == 2 and result["artists"][0]["xp"] == 1
        snapshot = json.loads(export_xp(ledger, tmp_path).read_text())
        assert "song" not in str(snapshot) and "Test" not in str(snapshot)
        assert ingest(global_db, snapshot)[0]["seconds"] == 61
        assert ingest(global_db, snapshot)[0]["seconds"] == 61
        assert ingest(global_db, {**snapshot, "artists": {artist: 10}})[0]["seconds"] == 61
        assert ingest(global_db, {**snapshot, "profile": "a" * 32})[0]["xp"] == 2
        with pytest.raises(ValueError):
            ingest(global_db, {**snapshot, "artists": {artist: -1}})
        ledger.close()


def test_no_arbitrary_voice_commands_or_replay():
    now = [0]
    voice = Assistant(clock=lambda: now[0])
    execute = Mock()
    with pytest.raises(ValueError):
        voice.preview("next song; delete everything", "a")
    voice.preview("Mariana next song.", "a")
    assert voice.view(None, "a")["action"] == "next"
    assert voice.view(None, "b")["action"] is None
    voice.handle("confirm", None, "a", execute)
    assert voice.view(None, "a")["action"] is None
    voice.handle("confirm", None, "a", execute)
    execute.assert_called_once_with("next")
    voice.preview("pause", "a")
    with pytest.raises(ValueError):
        voice.handle("confirm", None, "b", execute)
    voice.preview("pause", "a")
    now[0] += 31
    with pytest.raises(ValueError):
        voice.handle("confirm", None, "a", execute)
    execute.assert_called_once()


def test_background_job_is_single_flight():
    task = StudioJob()
    event = threading.Event()
    assert "background" in task.start(lambda: event.wait(2), grace=0)
    assert task.start(lambda: None) == "Already running."
    event.set()
    task.thread.join(timeout=1)
    assert task.status() == "finished"
    with pytest.raises(ValueError):
        task.start(lambda: int("invalid"), grace=2)
    assert task.status() == "failed"


def test_controls_come_from_authoritative_rack(tmp_path, monkeypatch):
    audio = SimpleNamespace(pulse=Pulse(), monitor_effect=None)
    fx = EffectStudio(lambda: audio, None, tmp_path)
    info = studio_view.studio_view("fx", fx, None)
    assert len(info["controls"]) == 54 and sum(map(len, info["groups"].values())) == 89
    assert set(info["controls"]) <= set(info["layers"][0]["values"])
    assert len(studio_view.studio_view("pulse", fx, None)["banks"]) == 15
    monkeypatch.setattr(studio_view, "state", lambda: {"decks": [{"deck": 1, "playing": True, "path": "hidden"}]})
    deck = studio_view.studio_view("decks", fx, None)["decks"][0]
    assert "path" not in deck and deck["playing"]
    with pytest.raises(ValueError):
        studio_view.studio_view("arbitrary", fx, None)


def test_artist_service_aggregates_distinct_contributors(tmp_path, monkeypatch):
    import hashlib
    from io import BytesIO

    from tools.artist_service import application

    artist = str(uuid4())
    keys = ["a" * 40, "b" * 40]
    monkeypatch.setenv("MARIANA_XP_DATABASE", str(tmp_path / "test.db"))
    monkeypatch.setenv("MARIANA_XP_KEYS", ",".join(hashlib.sha256(k.encode()).hexdigest() for k in keys))

    def call(key, snapshot=None):
        response = Mock()
        data = json.dumps(snapshot).encode()
        body = application({"HTTP_AUTHORIZATION": "Bearer " + key, "CONTENT_TYPE": "application/json",
                            "REQUEST_METHOD": "POST" if snapshot else "GET", "CONTENT_LENGTH": str(len(data)),
                            "PATH_INFO": "/v1/credits" if snapshot else "/v1/artists/" + artist,
                            "wsgi.input": BytesIO(data)}, response)
        return int(response.call_args.args[0].split()[0]), json.loads(body[0]) if body[0] else None

    sample = {"version": 1, "artists": {artist: 100}}
    assert call("x" * 40, sample)[0] == 403
    assert call(keys[0], {**sample, "profile": "spoof"})[0] == 400
    for key in [*keys, keys[0]]:
        assert call(key, sample)[0] == 204
    assert call(keys[0]) == (200, {"artist": artist, "seconds": 200, "xp": 3})


def test_real_controller_video_contains_no_audio_or_raw_locator(tmp_path):
    import shutil
    import subprocess
    import time

    from mariana.models import MediaRef, MediaSource, PlaybackSnapshot, PlaybackState

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("Requires FFmpeg and FFprobe")
    path = tmp_path / "private-name.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:size=160x96:duration=2",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "2", "-c:v", "mpeg4", "-c:a", "aac",
                    str(path)], check=True, timeout=15)
    media = MediaRef(MediaSource.LOCAL, str(path))
    state = PlaybackSnapshot(PlaybackState.PLAYING, media=media, session_id="occurrence")
    session, token = paired()
    paired_picture.show(session, tmp_path / "frames", lambda: state, lambda name: name, media, "video")
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            code, info = session.request("video-window", token, {}, [])
            assert code == 200 and str(path) not in str(info)
            if info["state"] != "preparing":
                break
            time.sleep(.05)
        assert info["state"] == "ready", session.picture.player.status()
        code, content, mime = session.request("video-window", token, {"ticket": info["ticket"]}, [])
        assert (code, mime) == (200, "video/mp4")
        output = tmp_path / "browser.mp4"
        output.write_bytes(content)
        result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                                 str(output)], capture_output=True, check=True, timeout=15)
        assert result.stdout.strip() == b"video"
    finally:
        session.picture.player.close()


def test_web_command_targets_browser_and_next_host_command_is_native(monkeypatch):
    import main
    from mariana.models import MediaRef, MediaSource

    session, _ = paired()
    media = MediaRef(MediaSource.LOCAL, "item.mp4")
    emit, show = Mock(), Mock(return_value={"state": "preparing"})
    controller = SimpleNamespace(snapshot=lambda: SimpleNamespace(media=media))
    monkeypatch.setattr(main, "vas", SimpleNamespace(controller=controller))
    monkeypatch.setattr(main, "DESKTOP_CONTROL", SimpleNamespace(enabled=True, emit=emit))
    monkeypatch.setattr(main, "VIDEO", Mock())
    monkeypatch.setattr(main, "IPrint", Mock())
    monkeypatch.setattr(main, "_ensure_media_playable", Mock())
    monkeypatch.setattr(paired_picture, "show", show)
    with paired_picture.from_controller(session):
        main.video_command(["open"])
        assert show.call_args.args[-2:] == (media, "video")
        main.video_command(["close"])
        assert show.call_args.args[-1] == "audio"
    emit.assert_not_called()
    main.video_command(["open"])
    emit.assert_called_once_with("video-window", {"open": True})
    assert show.call_count == 2


def test_slow_mixxx_connect_keeps_input_available(monkeypatch):
    import main
    from mariana import mixxx_companion, studio_jobs

    task = StudioJob()
    gate = threading.Event()
    connect = Mock(side_effect=lambda: gate.wait(5))
    monkeypatch.setattr(studio_jobs, "mixxx", task)
    monkeypatch.setattr(mixxx_companion, "connect", connect)
    monkeypatch.setattr(main, "IPrint", Mock())
    try:
        assert "background" in main.dj_command(["mixxx", "setup"])
        assert "running" in main.dj_command(["mixxx", "setup"])
        assert "running" in main.dj_command(["mixxx", "jobs"])
    finally:
        gate.set()
        task.thread.join(timeout=1)
    connect.assert_called_once()


def test_studio_catalogues_match_playable_choices_and_custom_banks(tmp_path):
    from mariana.pulse_rack import presets, slug
    from mariana.wavetables import names
    from mariana.web_session import STUDIO_PATHS

    audio = SimpleNamespace(pulse=Pulse(), monitor_effect=None)
    fx = EffectStudio(lambda: audio, None, tmp_path)
    session, token = paired()
    session.studio_view = lambda key: studio_view.studio_view(key, fx, None)
    for kind in ("presets", "tables"):
        route = "studio-" + kind
        assert "/api/" + route in STUDIO_PATHS
        assert session.request(route, "wrong", {}, [])[0] == 403
        assert session.request(route, token, {"url": "https://example.test/"}, [])[0] == 400
    tables = session.request("studio-tables", token, {}, [])[1]["families"]
    assert [key for group in tables.values() for key in group] == names()
    pad_groups = session.request("studio-presets", token, {}, [])[1]
    for lane in ("time", "volume"):
        codes = [slot["id"] for group in pad_groups[lane] for slot in group["slots"]]
        assert codes == [slug(row["name"]) for row in presets(lane)]
        assert len(set(codes)) == 216
        assert all(code and len(code) <= 48 for code in codes)
    for index in range(1, 16):
        fx.command(["pulse", "bank", str(index)])
        snapshot = session.request("studio-pulse", token, {}, [])[1]
        assert all(index in values for values in snapshot["matches"].values())
        assert snapshot["enabled"] is False
    fx.command(["pulse", "assign", "time", "1", "straight"])
    snapshot = session.request("studio-pulse", token, {}, [])[1]
    assert snapshot["matches"]["time"] == []
    assert 15 in snapshot["matches"]["volume"]
    session.review()
    assert session.request("studio-tables", token, {}, [])[0] == 403


def test_web_play_suppresses_host_auto_open_even_after_dispatch(tmp_path, monkeypatch):
    import main
    from mariana.models import MediaRef, MediaSource
    from mariana.video import LocalVideo, VideoUnavailable

    session, _ = paired()
    media = MediaRef(MediaSource.LOCAL, "movie.mp4", resolver_data={"has_video_track": True})
    host = LocalVideo(tmp_path, lambda: None, lambda _value: None, enabled=lambda: True)
    monkeypatch.setattr(host, "request", Mock())
    monkeypatch.setattr(host, "_emit", Mock())
    monkeypatch.setattr(main, "VIDEO", host)
    show = Mock()
    monkeypatch.setattr(paired_picture, "show", show)
    output = Mock()
    monkeypatch.setattr(main, "IPrint", output)
    try:
        with paired_picture.from_controller(session):
            main._expect_video(media, "video")
        # Playback can notify the observer from a different thread, after dispatch.
        assert host.activate(media, None) is None
        assert not host.auto_open_local(media)
        host.request.assert_not_called()
        with paired_picture.from_controller(session):
            main._finish_cli_video_request(media, None)
            assert show.call_args.args[-2:] == (media, "video")
            show.side_effect = VideoUnavailable("Only this picture failed")
            main._finish_cli_video_request(media, "video")
            assert output.call_args.args[0] == "Only this picture failed"
        main._expect_video(media, None)
        assert host.auto_open_local(media)
    finally:
        host.close()


def test_setup_status_does_not_wait_for_bridge(monkeypatch):
    from mariana import studio_jobs

    probe = Mock(side_effect=AssertionError("Do not wait for the bridge during setup"))
    monkeypatch.setattr(studio_view, "state", probe)
    monkeypatch.setattr(studio_jobs.mixxx, "active", lambda: True)
    assert studio_view.studio_view("decks", None, None) == {"setup": "running", "decks": []}
    probe.assert_not_called()


def test_controller_cannot_trigger_host_midi_or_voice(monkeypatch):
    import main
    from mariana import voice_actions

    assistant = Mock()
    monkeypatch.setattr(voice_actions, "assistant", assistant)
    session, _ = paired()
    with paired_picture.from_controller(session):
        for speech in ("start", "record", "stop", "canary", "cancel", "confirm", "listen"):
            with pytest.raises(ValueError, match="native host"):
                main.speech_command([speech])
        for words in (["midi", "setup"], ["external", "foreground"]):
            with pytest.raises(ValueError, match="native terminal"):
                main.dj_command(["mixxx", *words], native_terminal=True)
    assistant.handle.assert_not_called()
    assistant.listen.assert_not_called()


def test_global_xp_withdrawal_only_removes_the_current_contributor(tmp_path, monkeypatch):
    import hashlib
    from io import BytesIO

    from tools.artist_service import application

    artist = str(uuid4())
    users = ["c" * 40, "d" * 40]
    monkeypatch.setenv("MARIANA_XP_DATABASE", str(tmp_path / "global.db"))
    monkeypatch.setenv("MARIANA_XP_KEYS", ",".join(hashlib.sha256(k.encode()).hexdigest() for k in users))

    def request(user, method, payload=None):
        reply = Mock()
        body = b"" if payload is None else json.dumps(payload).encode()
        result = application({
            "REQUEST_METHOD": method, "HTTP_AUTHORIZATION": "Bearer " + user,
            "PATH_INFO": "/v1/artists/" + artist if method == "GET" else "/v1/credits",
            "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body),
        }, reply)
        return int(reply.call_args.args[0][:3]), json.loads(result[0]) if result[0] else None

    assert request(users[0], "GET") == (200, {"artist": artist, "seconds": 0, "xp": 0})
    for seconds, user in enumerate(users, 1):
        assert request(user, "POST", {"artists": {artist: seconds * 3600}, "version": 1})[0] == 204
    assert request("a" * 40, "DELETE")[0] == 403
    assert request(users[0], "DELETE", {"profile": users[1]})[0] == 400
    assert request(users[0], "GET")[1]["xp"] == 180
    for _ in range(2):
        assert request(users[0], "DELETE") == (204, None)
        assert request(users[1], "GET") == (200, {"artist": artist, "seconds": 7200, "xp": 120})


def test_xp_client_limits_and_confirmation(monkeypatch):
    from unittest.mock import MagicMock

    import requests

    import main
    from mariana import listening_xp

    client = MagicMock()
    monkeypatch.setattr(requests, "Session", lambda: client)
    monkeypatch.setenv("MARIANA_XP_TOKEN", "a" * 40)
    monkeypatch.setenv("MARIANA_XP_ORIGIN", "https://ledger.example.test")
    fake = client.__enter__.return_value
    answer = fake.get.return_value.__enter__.return_value
    answer.status_code = 200
    artist = str(uuid4())
    answer.iter_content.return_value = [json.dumps({"artist": artist, "seconds": 3600, "xp": 999}).encode()]
    assert "1.00 h · 60 XP" in listening_xp.artist_total(artist)
    assert fake.get.call_args.args == ("https://ledger.example.test/v1/artists/" + artist,)
    assert fake.get.call_args.kwargs["allow_redirects"] is False
    for content in (b"x" * 1025, b"{}", b"false", json.dumps({"artist": artist, "seconds": True}).encode()):
        answer.iter_content.return_value = [content]
        with pytest.raises(ValueError):
            listening_xp.artist_total(artist)
    with pytest.raises(ValueError):
        main.streams_command(["withdraw-xp"])
    with paired_picture.from_controller(paired()[0]), pytest.raises(ValueError):
        main.streams_command(["withdraw-xp", "confirm"])
    fake.delete.assert_not_called()
    monkeypatch.setattr(main, "IPrint", Mock())
    fake.delete.return_value.__enter__.return_value.status_code = 204
    main.streams_command(["withdraw-xp", "confirm"])
    assert fake.delete.call_args.args == ("https://ledger.example.test/v1/credits",)
    assert fake.delete.call_args.kwargs["allow_redirects"] is False
