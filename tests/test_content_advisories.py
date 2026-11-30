"""Declared advisories retain their source and never overwrite listener notes."""

import pytest

from mariana.content_advisories import advisory_rows, save_listener_advisory, source_advisories
from mariana.database import MarianaDatabase
from mariana.media_details import normalized_provider_metadata
from mariana.models import MediaRef, MediaSource
from mariana.podcast_feeds import episode_media, parse_podcast_feed


def test_rss_episode_override_unknown_and_channel_fallback():
    declarations = ["false", "unrated", None, "TRUE"]
    items = []
    for index, declaration in enumerate(declarations):
        tag = f"<i:explicit>{declaration}</i:explicit>" if declaration else ""
        items.append(f'<item><guid>{index}</guid>{tag}<enclosure url="https://example.org/{index}.mp4" '
                     'type="video/mp4"/></item>')
    rss = ('<rss version="2.0" xmlns:i="http://www.itunes.com/dtds/podcast-1.0.dtd"><channel>'
           '<title>Podcast</title><i:explicit>yes</i:explicit>' + ''.join(items) + '</channel></rss>')
    episodes = parse_podcast_feed(rss.encode(), "https://example.org/feed")
    labels = [source_advisories(episode_media(record)) for record in episodes]
    assert [label["explicit"] for label in labels] == ["clean", "unknown", "explicit", "explicit"]
    assert [label["provenance"] for label in labels] == ["publisher-feed", "unknown", "publisher-feed", "publisher-feed"]


def test_provider_age_and_access_status_are_independent_of_explicit_and_nsfw():
    raw = {"minimum_age": 18, "visibility": "private", "is_live": True, "untrusted": "secret"}
    media = MediaRef(MediaSource.URL, "https://example.org/watch")
    media.resolver_data["provider_metadata"] = normalized_provider_metadata(raw)
    assert source_advisories(media) == {
        "minimum_age": 18, "explicit": "unknown", "nsfw": "unknown", "provenance": "provider-metadata",
    }
    raw.update(content_advisory=False, nsfw_advisory=True)
    media.resolver_data["provider_metadata"] = normalized_provider_metadata(raw)
    assert source_advisories(media)["explicit"] == "clean"
    assert source_advisories(media)["nsfw"] == "flagged"
    assert source_advisories(None)["provenance"] == "unknown"
    assert normalized_provider_metadata({"minimum_age": 0, "content_advisory": "unrated", "nsfw_advisory": []}) == {}


def test_listener_label_roundtrip_and_clear_preserve_publisher_and_other_axis(tmp_path):
    path = tmp_path / "listener.db"
    media = MediaRef(MediaSource.PODCAST, "https://example.org/talk.mp3", resolver_data={"explicit": False})
    with MarianaDatabase(path) as db:
        save_listener_advisory(db, media.stable_id, "explicit", "explicit")
        save_listener_advisory(db, media.stable_id, "nsfw", "flagged")
    with MarianaDatabase(path) as db:
        rows = dict(advisory_rows(db, media, {}))
        assert (rows["Explicit content"], rows["My explicit-content label"]) == ("clean", "explicit")
        assert rows["NSFW"] == "unknown"
        assert rows["My NSFW label"] == "flagged"
        other = MediaRef(MediaSource.LOCAL, str(tmp_path / "other.mp4"))
        assert "My NSFW label" not in dict(advisory_rows(db, other, {}))
        with pytest.raises(ValueError, match="media advisory set"):
            save_listener_advisory(db, media.stable_id, "nsfw", "typo")
        save_listener_advisory(db, media.stable_id, "nsfw", "clear")
        rows = dict(advisory_rows(db, media, {}))
        assert "My NSFW label" not in rows
        assert rows["My explicit-content label"] == "explicit"


def test_embedded_audio_and_video_metadata_leave_unreported_values_unknown():
    local = MediaRef(MediaSource.LOCAL, "example.mp4", resolver_data={
        "embedded_advisories": {"nsfw_advisory": "flagged"},
    })
    assert source_advisories(local) == {
        "explicit": "unknown", "nsfw": "flagged", "minimum_age": None, "provenance": "embedded-tag",
    }
    assert source_advisories(local, {"content_advisory": "explicit"})["explicit"] == "explicit"
    assert source_advisories(MediaRef(MediaSource.LOCAL, "unknown.mp3"))["provenance"] == "unknown"


def test_native_inspection_and_label_command(monkeypatch, tmp_path):
    import main

    media = MediaRef(MediaSource.PODCAST, "https://example.org/a.mp3", resolver_data={"explicit": True})
    info = {"library_id": media.stable_id, "canonical_path": media.original_uri, "metadata": {}}
    with MarianaDatabase(tmp_path / "commands.db") as db:
        monkeypatch.setattr(main, "DATABASE", db)
        monkeypatch.setattr(main, "_media_info", lambda args: (media, info))
        monkeypatch.setattr(main, "IPrint", lambda *args, **kwargs: None)
        assert main.media_command(["advisory", "current"])["Explicit content"] == "explicit"
        rows = main.media_command(["advisory", "set", "nsfw", "flagged", "current"])
        assert rows["My NSFW label"] == "flagged"
        assert "My NSFW label" not in main.media_command(["advisory", "set", "nsfw", "clear"])
