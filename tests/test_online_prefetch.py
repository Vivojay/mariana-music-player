"""Online disk prefetch + list --filter coverage."""

from types import SimpleNamespace

import pytest

import main
from mariana.models import MediaCapabilities, MediaRef, MediaSource
from mariana.online_prefetch import (
    OnlinePrefetch,
    matches_filter,
    most_played_stable_ids,
)


def _item(queue_id, source, uri, live=False, finite=True):
    return SimpleNamespace(
        queue_id=queue_id,
        media=MediaRef(
            source,
            uri,
            capabilities=MediaCapabilities(finite=finite, live=live, seekable=not live),
        ),
    )


class _DrainExecutor:
    def submit(self, fn, *args):
        fn(*args)

    def shutdown(self, wait=False, cancel_futures=True):
        return None


def _prefetch(tmp_path, **overrides):
    service = OnlinePrefetch(
        tmp_path / "prefetch",
        resolvers_provider=overrides.get(
            "resolvers_provider",
            lambda: SimpleNamespace(
                resolve=lambda media, force=False: SimpleNamespace(
                    playback_uri="https://media.test/audio",
                    headers={"User-Agent": "test"},
                )
            ),
        ),
        online_provider=overrides.get("online_provider", lambda: True),
    )
    service._executor = _DrainExecutor()
    return service


def test_matches_filter_basics():
    assert matches_filter("Luna Shadows", filt=None) is True
    assert matches_filter("Luna Shadows - Cherry", filt="cherry") is True
    assert matches_filter("Luna Shadows", filt="meg") is False
    assert matches_filter("A", "B", filt="b") is True


def test_most_played_ranks_by_count():
    rows = [
        {"stable_id": "a", "plays": 2},
        {"stable_id": "b", "plays": 9},
    ]
    database = SimpleNamespace(fetchall=lambda *a, **k: [rows[1], rows[0]])
    ranked = most_played_stable_ids(database, limit=5)
    assert ranked[0] == ("b", 9)
    assert (
        most_played_stable_ids(SimpleNamespace(fetchall=lambda *a, **k: (_ for _ in ()).throw(RuntimeError())), limit=3)
        == []
    )


def test_observe_queue_skips_live_local_and_offline(tmp_path):
    service = _prefetch(tmp_path)
    items = [
        _item(1, MediaSource.LOCAL, "C:/a.flac"),
        _item(2, MediaSource.RADIO, "https://radio.test/live", live=True, finite=False),
        _item(3, MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ]
    assert service.observe_queue(items, 1) == 1  # local+live skipped, YT queued
    service2 = _prefetch(tmp_path, online_provider=lambda: False)
    assert service2.observe_queue(items, 1) == 0


def test_full_prefetch_run_caches_and_provider_serves(tmp_path, monkeypatch):
    service = _prefetch(tmp_path)
    payload = b"audio-bytes" * 100

    class _Response:
        def __init__(self, data):
            self._data = data

        def read(self, n):
            chunk, self._data = self._data[:n], self._data[n:]
            return chunk

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr("mariana.online_prefetch.urlopen", lambda *a, **k: _Response(payload))
    media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert service.warm([media]) == 1
    served = service.complete_path_for(media)
    assert served is not None
    with open(served, "rb") as handle:
        assert handle.read() == payload
    assert service.status()["cached_tracks"] == 1
    # Second warm is a no-op (already cached).
    assert service.warm([media]) == 0
    service.close()


def test_lookahead_helper_never_moves_cursor(monkeypatch):
    items = [_item(i, MediaSource.YOUTUBE, f"https://example.test/{i}") for i in (1, 2, 3, 4, 5, 6)]
    monkeypatch.setattr(main.QUEUE, "items", lambda: items)
    monkeypatch.setattr(main.QUEUE, "current", lambda: items[1])
    medias = main._lookahead_queue_medias(4)
    assert [m.original_uri for m in medias] == [f"https://example.test/{i}" for i in (3, 4, 5, 6)]
    # Cursor untouched.
    assert main.QUEUE.current().queue_id == 2


def test_offline_provider_prefers_cached_disk(monkeypatch, tmp_path):
    from mariana.playback import PlaybackController

    cached = tmp_path / "track.media"
    cached.write_bytes(b"fake-audio")
    controller = PlaybackController(
        output_factory=lambda **kwargs: None,
        offline_provider=lambda media: str(cached),
    )
    media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", title="Cached")
    resolved = controller._resolve_with_offline(media)
    assert resolved.playback_uri == str(cached)
    assert resolved.capabilities.finite and resolved.capabilities.seekable

    missing = PlaybackController(
        output_factory=lambda **kwargs: None,
        offline_provider=lambda media: None,
    )
    monkeypatch.setattr(
        missing.resolvers, "resolve", lambda media, force=False: (_ for _ in ()).throw(AssertionError("remote"))
    )
    with pytest.raises(AssertionError):
        missing._resolve_with_offline(media)


def test_favs_and_queue_list_filter(monkeypatch):
    printed = []
    monkeypatch.setattr(main, "IPrint", lambda value="", **kwargs: printed.append(str(value)))
    monkeypatch.setattr(main, "visible", True)

    from mariana.preferences import PreferenceState

    entries = [
        SimpleNamespace(stable_id="a", source=MediaSource.YOUTUBE, uri="https://yt.test/a", availability="x", rating=0),
        SimpleNamespace(stable_id="b", source=MediaSource.YOUTUBE, uri="https://yt.test/b", availability="x", rating=0),
    ]
    monkeypatch.setattr(main.PREFERENCES, "list", lambda state, limit: entries)
    monkeypatch.setattr(main.PREFERENCES, "media", lambda sid: None)
    monkeypatch.setattr(
        main, "_favorite_display_label", lambda entry, media: "Luna Cherry" if entry.stable_id == "a" else "Meg Myers"
    )
    monkeypatch.setattr(main, "_media_listing_fields", lambda media: ("", ""))
    monkeypatch.setattr(main, "_active_media_marker", lambda media: "")
    monkeypatch.setattr(main, "_blocked_label", lambda label, media: label)
    monkeypatch.setattr(main, "_favorite_marker", lambda media: "")
    monkeypatch.setattr(main, "_sound_files", [])
    main.list_preferences(PreferenceState.FAVORITE, ["--filter", "cherry"], default_limit=None)
    assert "Luna Cherry" in printed[-1] and "Meg Myers" not in printed[-1]

    printed.clear()
    items = [_item(1, MediaSource.YOUTUBE, "https://yt.test/a"), _item(2, MediaSource.YOUTUBE, "https://yt.test/b")]
    items[0].priority = items[1].priority = 0
    monkeypatch.setattr(main.QUEUE, "items", lambda: items)
    monkeypatch.setattr(main.QUEUE, "current", lambda: items[0])
    monkeypatch.setattr(
        main, "_media_display_label", lambda media: "cherry waves" if "a" in media.original_uri else "other song"
    )
    monkeypatch.setattr(main, "_preference_markers", lambda media: ("", ""))
    main.queue_command(["list", "--filter", "cherry"])
    assert "cherry waves" in printed[0] and "other song" not in printed[0]
