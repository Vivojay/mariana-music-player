"""Online (non-library) ReplayGain background analysis."""

from types import SimpleNamespace

import pytest

from mariana.loudness import LoudnessProfile
from mariana.models import MediaCapabilities, MediaRef, MediaSource
from mariana.online_loudness import OnlineLoudnessAnalyzer, _online_content_signature


def _online_media(source=MediaSource.YOUTUBE, uri="https://www.youtube.com/watch?v=dQw4w9WgXcQ"):
    return MediaRef(source, uri)


def _live_radio():
    return MediaRef(
        MediaSource.RADIO,
        "https://radio.test/live",
        capabilities=MediaCapabilities(finite=False, live=True, seekable=False),
    )


class _Repo:
    def __init__(self, profile=None):
        self.profile = profile
        self.saved = []

    def get(self, _stable_id):
        return self.profile

    def save(self, profile):
        self.saved.append(profile)
        self.profile = profile
        return profile


class _DrainExecutor:
    """Synchronous stand-in so tests don't need real threads."""

    def submit(self, fn, *args):
        fn(*args)

    def shutdown(self, wait=False, cancel_futures=True):
        return None


def _service(repo, **overrides):
    service = OnlineLoudnessAnalyzer(
        repo,
        controller_provider=overrides.get(
            "controller_provider",
            lambda: SimpleNamespace(
                replaygain_enabled=True,
                snapshot=lambda: SimpleNamespace(media=None, position=0.0),
                configure_replaygain=lambda **kwargs: None,
            ),
        ),
        resolvers_provider=overrides.get(
            "resolvers_provider",
            lambda: SimpleNamespace(
                resolve=lambda media, force=False: SimpleNamespace(
                    playback_uri="https://media.test/audio",
                    headers={"User-Agent": "test"},
                )
            ),
        ),
        analyzer_provider=overrides.get(
            "analyzer_provider",
            lambda: SimpleNamespace(
                analyze=lambda paths: {
                    str(p.resolve()) if hasattr(p, "resolve") else str(p): {
                        "track_gain_db": -6.0,
                        "track_peak": 0.9,
                    }
                    for p in paths
                },
            ),
        ),
        enabled_provider=overrides.get("enabled_provider", lambda: True),
    )
    service._executor = _DrainExecutor()
    return service


def test_skips_live_local_and_disabled():
    repo = _Repo()
    service = _service(repo)
    assert service.ensure_for(_live_radio()) is False
    assert service.ensure_for(MediaRef(MediaSource.LOCAL, "C:/t.flac")) is False
    assert service.ensure_for(None) is False
    off = _service(repo, enabled_provider=lambda: False)
    assert off.ensure_for(_online_media()) is False
    assert repo.saved == []


def test_skips_when_profile_already_cached():
    repo = _Repo(LoudnessProfile("x", track_gain_db=-3, track_peak=0.8))
    service = _service(repo)
    assert service.ensure_for(_online_media()) is False
    assert repo.saved == []


def test_full_run_saves_online_profile_and_hot_applies(monkeypatch):
    repo = _Repo()
    refreshed = []
    media = _online_media()
    controller = SimpleNamespace(
        replaygain_enabled=True,
        snapshot=lambda: SimpleNamespace(media=media, position=2.0),
        configure_replaygain=lambda **kwargs: refreshed.append(True),
    )
    service = _service(repo, controller_provider=lambda: controller)
    monkeypatch.setattr(service, "_scan_stream", lambda *args: {"track_gain_db": -6.0, "track_peak": 0.9})
    assert service.ensure_for(media) is True
    assert len(repo.saved) == 1
    saved = repo.saved[0]
    assert saved.stable_id == media.stable_id
    assert saved.track_gain_db == -6.0
    assert saved.source == "online-rsgain"
    assert refreshed == [True]


def test_no_hot_apply_late_in_track(monkeypatch):
    repo = _Repo()
    refreshed = []
    media = _online_media()
    controller = SimpleNamespace(
        replaygain_enabled=True,
        snapshot=lambda: SimpleNamespace(media=media, position=120.0),
        configure_replaygain=lambda **kwargs: refreshed.append(True),
    )
    service = _service(repo, controller_provider=lambda: controller)
    monkeypatch.setattr(service, "_scan_stream", lambda *args: {"track_gain_db": -6.0, "track_peak": 0.9})
    assert service.ensure_for(media) is True
    assert len(repo.saved) == 1
    assert refreshed == []


def test_failure_records_negative_cache_and_never_raises():
    repo = _Repo()
    service = _service(repo, analyzer_provider=lambda: None)
    media = _online_media()
    assert service.ensure_for(media) is True  # job ran synchronously, failed inside
    assert repo.saved == []
    # Second attempt within TTL is skipped without touching backends.
    calls = []
    service._resolvers_provider = lambda: (_ for _ in ()).throw(AssertionError("must not retry"))
    assert service.ensure_for(media) is False
    assert service.observe(None) is False
    service.close()


def test_content_signature_stable_across_url_variants():
    first = MediaRef(MediaSource.YOUTUBE, "https://youtu.be/dQw4w9WgXcQ")
    second = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10")
    assert first.stable_id == second.stable_id
    assert _online_content_signature(first) == _online_content_signature(second) == "youtube:dQw4w9WgXcQ"
