from types import SimpleNamespace

import pytest

from mariana import extractor_urls
from mariana.extractor_urls import extractor_command, extractor_key_for_url, has_dedicated_extractor


def test_installed_ytdlp_registry_recognizes_non_youtube_media_pages():
    assert extractor_key_for_url("https://soundcloud.com/artist/track") == "Soundcloud"
    assert extractor_key_for_url("https://www.dailymotion.com/video/x9abc") == "Dailymotion"
    assert has_dedicated_extractor("https://vimeo.com/123456")


def test_extractor_classification_preserves_direct_and_credentialed_url_safety():
    assert not has_dedicated_extractor("https://media.example.test/song.mp3")
    assert not has_dedicated_extractor("https://user:password@soundcloud.com/artist/track")
    assert not has_dedicated_extractor("file:///private/song.mp3")


def test_registry_commands_filter_and_paginate_installed_names(monkeypatch):
    names = [f"Show{i:02d}" for i in range(27)]
    extractors = [SimpleNamespace(ie_key=lambda name=name: name) for name in [*names, "Show00"]]
    monkeypatch.setattr(extractor_urls, "_dedicated_extractors", lambda: extractors)

    first = extractor_command(["list", "sHoW"]).splitlines()
    second = extractor_command(["list", "show", "--page", "2"]).splitlines()
    assert first[0] == "Installed dedicated extractors: 27. Matches: 27. Page 1/2."
    assert first[1:] + second[1:] == names
    assert "Matches: 0." in extractor_command(["list", "no match"])
    for args in (["list", "--page", "0"], ["list", "--page", "3"], ["list", "--page"], ["list", "--unknown"]):
        with pytest.raises(ValueError):
            extractor_command(args)


def test_registry_commands_match_without_fetching_or_echoing_a_link(monkeypatch):
    provider = SimpleNamespace(ie_key=lambda: "PublicShow", suitable=lambda url: url.startswith("https://shows.test/"))
    monkeypatch.setattr(extractor_urls, "_dedicated_extractors", lambda: [provider])

    reply = extractor_command(["match", "https://shows.test/one?session=private-value"])
    assert "PublicShow" in reply and "private-value" not in reply
    assert "direct media" in extractor_command(["match", "https://media.test/track.mp3"])
    for invalid in ("file:///music", "https://user@shows.test/one", "https://shows.test:65536/one", "https://["):
        with pytest.raises(ValueError, match=r"HTTP\(S\) URL"):
            extractor_command(["match", invalid])
