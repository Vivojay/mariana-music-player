"""Named forwarding resolves real graph snapshots before handing off playback."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from mariana.database import MarianaDatabase
from mariana.forwarding import ForwardGraph, describe_route, edit_graph

LOCAL = "library:" + "a" * 32
VIDEO = "youtube:abcdefghijk"


@pytest.fixture
def database(tmp_path):
    db = MarianaDatabase(tmp_path / "listener.db")
    yield db
    db.close()


def test_shortest_terminal_and_lexical_tie_are_stable_across_reopen(database):
    # A lexical first neighbour is a longer path; two different shortest paths converge.
    for source, target in [("music", "a"), ("a", "b"), ("b", "record"), ("music", "y"),
                           ("music", "m"), ("y", "record"), ("m", "record"), ("music", "unbound")]:
        edit_graph(database, "add", source, target)
    edit_graph(database, "bind", "music", VIDEO)
    edit_graph(database, "bind", "record", LOCAL)
    with_db = MarianaDatabase(database.path)
    try:
        graph = ForwardGraph.load(with_db)
        assert graph.resolve("@Music") == (["music", "m", "record"], LOCAL)
        assert describe_route(*graph.resolve("music")) == f"@music -> @m -> @record [{LOCAL}]"
        output = graph.view("music")
        assert "* @music -> @m" in output and "* @m -> @record" in output
        assert "  @music -> @y" in output and "@unbound = (unbound)" in output
        edit_graph(with_db, "bind", "unbound", VIDEO)
        assert ForwardGraph.load(database).resolve("music") == (["music", "unbound"], VIDEO)
    finally:
        with_db.close()


def test_cycle_or_invalid_endpoint_preserves_previous_snapshot(database):
    edit_graph(database, "add", "intro", "outro")
    edit_graph(database, "bind", "outro", VIDEO)
    previous = ForwardGraph.load(database)
    for source, target in [("outro", "intro"), ("solo", "solo")]:
        with pytest.raises(ValueError, match="cycle"):
            edit_graph(database, "add", source, target)
    with pytest.raises(ValueError, match="indexed recording"):
        edit_graph(database, "bind", "outro", "https://example.test/secret?token=never-store")
    assert ForwardGraph.load(database) == previous


def test_unbinding_and_removing_routes_and_profile_isolation(database, tmp_path):
    edit_graph(database, "add", "a", "b")
    edit_graph(database, "add", "a", "b")
    edit_graph(database, "bind", "a", LOCAL)
    edit_graph(database, "bind", "b", VIDEO)
    edit_graph(database, "unbind", "b")
    with pytest.raises(ValueError, match="No bound terminal"):
        ForwardGraph.load(database).resolve("a")
    second = MarianaDatabase(tmp_path / "another.db")
    try:
        assert ForwardGraph.load(second).view() == "No media forwarding rules or bindings."
    finally:
        second.close()
    edit_graph(database, "remove", "a", "b")
    assert ForwardGraph.load(database).resolve("a") == (["a"], LOCAL)


def test_concurrent_edits_from_separate_connections_preserve_every_rule(database):
    def bind(index):
        db = MarianaDatabase(database.path)
        try:
            edit_graph(db, "add", "song", f"mix{index}")
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(bind, range(12)))
    assert set(ForwardGraph.load(database).edges["song"]) == {f"mix{i}" for i in range(12)}


def test_cli_forwards_canonical_media_and_keeps_queries_out_of_storage(database, monkeypatch):
    import main

    lines, plays = [], []
    monkeypatch.setattr(main, "DATABASE", database)
    monkeypatch.setattr(main, "IPrint", lambda msg, **_: lines.append(msg))
    monkeypatch.setattr(main, "_ensure_media_playable", lambda media: media)
    monkeypatch.setattr(main, "play_vas_media", lambda url, **_: plays.append(url))
    main.process("forward bind short https://youtu.be/abcdefghijk?feature=share")
    main.process("forward add show short")
    main.process("play @show")
    assert plays == ["https://www.youtube.com/watch?v=abcdefghijk"]
    assert any("@show -> @short [youtube:abcdefghijk]" in line for line in lines)
    assert "feature" not in repr(ForwardGraph.load(database))

    def blocked(_):
        raise ValueError("This recording is blocked")

    monkeypatch.setattr(main, "_ensure_media_playable", blocked)
    main.process("forward play show")
    assert len(plays) == 1


@pytest.mark.parametrize("command", ["play @evening", "forward play evening"])
def test_forward_play_handles_youtube_timeout_and_accepts_next_command(database, monkeypatch, command):
    import main
    from beta import youtube_media
    from mariana.sources import YouTubeResolver

    edit_graph(database, "bind", "song", VIDEO)
    edit_graph(database, "add", "evening", "song")
    lines, errors = [], []
    monkeypatch.setattr(main, "DATABASE", database)
    monkeypatch.setattr(main, "IPrint", lambda message, **_: lines.append(message))
    monkeypatch.setattr(main, "SAY", lambda **kwargs: errors.append(kwargs["display_message"]))
    monkeypatch.setattr(main, "_ensure_media_playable", lambda media: media)

    def timeout(*args, **kwargs):
        raise TimeoutError("The playback metadata lookup timed out.")

    monkeypatch.setattr(youtube_media, "resolve_stream", timeout)
    monkeypatch.setattr(main, "play_vas_media", lambda url, *, single_video, media_ref: YouTubeResolver().resolve(media_ref))

    assert main.process(command) is None
    assert errors == ["YouTube took too long to open this recording. Try playing it again."]
    assert main.process("forward resolve evening") is None
    assert lines == [f"@evening -> @song [{VIDEO}]"] * 2


def test_cli_forwards_indexed_recording_after_library_order_changes(database, tmp_path, monkeypatch):
    import main
    from mariana.models import MediaRef, MediaSource

    audio = tmp_path / "song.mp3"
    audio.touch()
    identity = LOCAL.split(":")[1]
    with database.transaction() as connection:
        connection.execute("INSERT INTO library_roots(root_id,path,path_key,kind) VALUES('r',?,?,?)",
                           (str(tmp_path), str(tmp_path), "directory"))
        connection.execute(
            "INSERT INTO library_files(library_id,root_id,canonical_path,path_key,size,mtime_ns,extension,updated_at) "
            "VALUES(?,'r',?,?,0,0,'.mp3',0)", (identity, str(audio), str(audio)),
        )
    selection = [MediaRef(MediaSource.LOCAL, str(audio), stable_id=identity, provenance="library")]
    plays, lines = [], []
    monkeypatch.setattr(main, "DATABASE", database)
    monkeypatch.setattr(main, "IPrint", lambda msg, **_: lines.append(msg))
    monkeypatch.setattr(main, "_library_media", lambda index: selection[index - 1])
    monkeypatch.setattr(main, "_indexed_local_playback_media", lambda media: media)
    monkeypatch.setattr(main, "_ensure_media_playable", lambda media: media)
    monkeypatch.setattr(main, "play_local_default_player", lambda path, _, media: plays.append((path, media.stable_id)))
    main.process("forward bind intro 1")
    selection.clear()
    main.process("play @intro")
    assert plays == [(str(audio), identity)]
    assert any(f"@intro [{LOCAL}]" in line for line in lines)
    audio.unlink()
    main.process("play @intro")
    assert len(plays) == 1
    assert str(tmp_path) not in ForwardGraph.load(database).view()


def test_visual_viewgraph_uses_same_route_and_replaces_snapshot(database, tmp_path, monkeypatch):
    import main

    monkeypatch.setattr(main, "DATABASE", database)
    monkeypatch.setattr(main, "RUNTIME_PATHS", replace(main.RUNTIME_PATHS, data=tmp_path))
    pages = []
    monkeypatch.setattr(main.webbrowser, "open", lambda url: pages.append(url) or True)
    edit_graph(database, "bind", "end", VIDEO)
    edit_graph(database, "add", "show", "end")
    main.forward_command(["viewgraph", "show"])
    assert pages == []
    main.forward_command(["viewgraph", "show", "--visual"])
    page = main.RUNTIME_PATHS.temporary / "media-forwarding.html"
    assert pages == [page.as_uri()]
    assert "@show -&gt; @end [youtube:abcdefghijk]" in page.read_text(encoding="utf-8")
    edit_graph(database, "remove", "show", "end")
    with pytest.raises(ValueError, match="No bound terminal"):
        main.forward_command(["viewgraph", "show", "--visual"])
    assert len(pages) == 1
    main.forward_command(["viewgraph", "--visual"])
    assert "@show" not in page.read_text(encoding="utf-8")
