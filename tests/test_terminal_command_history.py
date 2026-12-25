import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from mariana.terminal_history import SessionHistory
from mariana.terminal_player import _Transcript


def test_default_cross_reader_scope_and_private_inputs(tmp_path):
    path = tmp_path / "listener" / "recall.db"
    one, two = SessionHistory(path), SessionHistory(path)
    one.append_string("help")
    assert two.get_strings() == ["help"]
    assert two.clear() and not one.get_strings()
    for text in ("seek +15s", "artist search private name", "/yl https://media.example/?token=secret",
                 "jam login private-id", "tone sine 220 --seconds 2", "secret\nentry"):
        one.append_string(text)
    assert two.get_strings() == ["seek +15s", "tone sine 220 --seconds 2"]
    assert "private" not in path.read_bytes().decode("latin-1")
    assert all(line != "secret\nentry" for line in one.get_strings())
    two.append_string("seek +15s")
    assert two.get_strings()[-1] == "seek +15s"
    assert SessionHistory(tmp_path / "another" / "recall.db").get_strings() == []
    assert two.set_saving(False)
    one.append_string("video open")
    assert SessionHistory(path).get_strings() == []
    assert one.clear() and not one.get_strings()


def test_concurrent_recall_is_bounded(tmp_path):
    path = tmp_path / "history.sqlite3"
    assert SessionHistory(path).set_saving(True)
    def write(start):
        history = SessionHistory(path)
        for n in range(start, start + 60):
            history.append_string(f"seek {n}s")
        assert not history.error
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(write, (1, 61)))
    rows = SessionHistory(path).get_strings()
    assert len(set(rows)) == len(rows) == 100


def test_command_navigation_ignores_command_like_output():
    log = _Transcript()
    log.begin("first")
    log.write("› fake\nend")
    log.begin("second")
    log.write("result")
    second = log.snapshot(-1)[1].text.index("› second")
    assert log.adjacent(0, 1) == second
    assert log.adjacent(second, -1) == 0
    log.clear()
    assert log.adjacent(0, 1) == 0


def test_old_opt_out_and_legacy_rows(tmp_path):
    import sqlite3
    from contextlib import closing
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE preference (id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL)")
        db.execute("CREATE TABLE recent (line TEXT PRIMARY KEY, entered INTEGER NOT NULL)")
        db.execute("INSERT INTO preference VALUES(1,0)")
    one = SessionHistory(path)
    one.append_string("lyrics")
    assert not one.saving and one.get_strings() == ["lyrics"]
    assert SessionHistory(path).get_strings() == []
    assert one.set_saving(True)
    one.append_string("..")
    assert SessionHistory(path).get_strings() == [".."]


def test_search_opt_in_filter_and_clear_across_readers(tmp_path):
    path = tmp_path / "recall.db"
    one, two = SessionHistory(path), SessionHistory(path)
    one.append_string("find Aiyo Ji")
    assert not two.get_strings()
    assert "music searches" in two.manage("searches")
    for line in ("lyrics", "play 41", "queue jump 4", "play current --video", "..", "find ज़िंदगी"):
        one.append_string(line)
    for line in ("media identify key secret", "accounts login id", "play C:\\Songs\\file.mp3",
                 "find https://example.org", "find --token mytoken", "recall searches", "find foo@example.org"):
        one.append_string(line)
    assert two.get_strings() == ["lyrics", "play 41", "queue jump 4", "play current --video", "..", "find ज़िंदगी"]
    assert not any("secret" in line for line in one.get_strings())
    assert "music searches" not in two.manage("on")
    assert "find ज़िंदगी" not in SessionHistory(path).get_strings()
    assert two.clear() and not one.get_strings()
    one.append_string("play 7")
    assert two.get_strings() == ["play 7"]
    assert two.manage("off") and not one.get_strings()
    one.append_string("..")
    assert not two.get_strings()


def test_clear_and_append_on_the_same_clock_tick(tmp_path):
    from unittest.mock import patch

    path = tmp_path / "shared.db"
    one, two = SessionHistory(path), SessionHistory(path)
    with patch("mariana.terminal_history.time.time_ns", return_value=1_700_000_000_000_000_000):
        assert "music searches" in one.manage("searches")
        one.append_string("find Artist")
        one.append_string("find Artist")
        assert two.suggestions("f Art", 5)
        assert two.clear()
        one.append_string("play 7")
        assert one.get_strings() == two.get_strings() == ["play 7"]
        assert not one.suggestions("f Art", 5)
        assert SessionHistory(path).get_strings() == ["play 7"]
        assert two.clear()
        assert one.get_strings() == []
        one.append_string("play 7")
        two.append_string("play 8")
        assert one.get_strings() == two.get_strings() == ["play 7", "play 8"]
        assert two.set_saving(False)
        one.append_string("..")
        assert one.get_strings() == [".."]
        assert not two.get_strings()
        assert not SessionHistory(path).get_strings()
        assert two.clear()
        assert not one.get_strings()


def test_recall_order_survives_clock_rollback_and_reopen(tmp_path):
    from unittest.mock import patch

    path = tmp_path / "recall.db"
    first = SessionHistory(path)
    with patch("mariana.terminal_history.time.time_ns", return_value=2_000_000_000):
        first.append_string("play 1")
        first.append_string("play 2")
    with patch("mariana.terminal_history.time.time_ns", return_value=1_000_000_000):
        second = SessionHistory(path)
        second.append_string("play 1")
        assert first.get_strings() == second.get_strings() == ["play 2", "play 1"]
        assert second.clear()
        SessionHistory(path).append_string("play 3")
        assert first.get_strings() == second.get_strings() == ["play 3"]


def test_prompt_restarts_draft_cursor_and_edit_without_dispatch(tmp_path):
    import os
    from unittest.mock import patch

    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from mariana.terminal_prompt import TerminalCommandReader
    up, down, left = "\x1b[A", "\x1b[B", "\x1b[D"
    for desktop in ("0", "1"):
        path = tmp_path / (desktop + ".db")
        with patch.dict(os.environ, MARIANA_DESKTOP=desktop), create_pipe_input() as source, \
                patch("mariana.terminal_prompt.SessionHistory", side_effect=lambda path=path: SessionHistory(path)):
            def submit(keys):
                reader = TerminalCommandReader(input=source, output=DummyOutput())
                source.send_text(keys + "\r")
                return reader.session.prompt()
            assert submit("lyrics") == "lyrics"
            assert submit("..") == ".."
            assert submit(up) == ".."
            assert submit(up * 3) == "lyrics"
            assert submit("abc" + left + up + down + "X") == "abXc"
            assert submit(up + " status") == "lyrics status"
            assert submit("ly" + up + down) == "ly"
            assert SessionHistory(path).get_strings() == ["..", "lyrics", "lyrics status"]


def test_paired_recall_is_distinct_and_requires_all_grants(tmp_path):
    from dataclasses import replace
    from unittest.mock import patch

    from mariana.paths import runtime_paths
    from mariana.web_session import NativeSession
    paths = replace(runtime_paths(), data=tmp_path)
    with patch("mariana.paths.runtime_paths", return_value=paths):
        host = SessionHistory(paths.state("terminal", "history.sqlite3"))
        host.append_string("lyrics")
        def pair(library=True):
            session = NativeSession()
            session.library = list
            token = session.request("pair", session.invite, {"library": library}, [])[1]["token"]
            return session, lambda action="status": session.request("recall", token, {"action": action}, [])
        session, read = pair()
        assert read()[0] == 403
        session.approve()
        assert read()[0] == 403
        session.approve(share_output=True)
        assert read()[1]["lines"] == []
        assert session.request("recall", "wrong", {}, [])[0] == 403
        assert read("searches")[0] == 400
        for command, typed in (("play 4",True),("..",False),("find test",True)):
            assert session.request("command",session.token,{"command":command,"remember":typed},[])[0]==202
            assert session.take() == command
            session.remember_completed()
            session.finish("Done")
        assert read()[1]["lines"] == ["play 4"]
        session.review()
        assert read()[0] == 403
        other, denied = pair(False)
        other.approve(share_output=True)
        assert denied()[0] == 403
        other, restored = pair()
        other.approve(share_output=True)
        assert restored()[1]["lines"] == ["play 4"]
        assert restored("clear")[1]["lines"] == []
        assert host.get_strings() == ["lyrics"]


def test_simultaneous_readers_preserve_each_saved_command(tmp_path):
    path = tmp_path / "shared.sqlite3"

    def save(start):
        history = SessionHistory(path)
        for index in range(start, start + 10):
            history.append_string(f"seek {index}s")
            assert not history.error

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(save, (1, 11, 21, 31)))
    assert set(SessionHistory(path).get_strings()) == {f"seek {index}s" for index in range(1, 41)}


def test_short_lived_writer_does_not_drop_saved_recall(tmp_path, monkeypatch):
    history = SessionHistory(tmp_path / "recall.sqlite3")
    assert history.set_saving(True)
    connected = threading.Event()
    connect = history._connect

    def signal_connect(**kwargs):
        db = connect(**kwargs)
        connected.set()
        return db

    monkeypatch.setattr(history, "_connect", signal_connect)
    lock = sqlite3.connect(history.path)
    try:
        lock.execute("BEGIN IMMEDIATE")
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(history.append_string, "queue list")
            try:
                assert connected.wait(2)
                time.sleep(.4)
            finally:
                lock.rollback()
            pending.result(timeout=3)
    finally:
        lock.close()
    assert history.error == ""
    assert SessionHistory(history.path).get_strings() == ["queue list"]
