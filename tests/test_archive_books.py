from copy import deepcopy
from urllib.parse import parse_qs, urlsplit

import pytest

from mariana.archive_books import archivebook_command

KEY = "alices_adventures_1003"
RIGHTS = "http://creativecommons.org/licenses/publicdomain/"
RECORD = {"identifier": KEY, "mediatype": "audio", "title": "Alice", "creator": "Lewis Carroll",
          "subject": ["audiobooks", "children"], "licenseurl": RIGHTS}
DETAIL = {"metadata": RECORD, "files": [
    {"name": "alice_10.mp3", "source": "original", "title": "Track ten"},
    {"name": "alice 2.mp3", "source": "original", "track": "2/12", "title": "The pool of tears", "length": "2:15"},
    {"name": "alice 2_64kb.mp3", "source": "derivative", "original": "alice 2.mp3"},
    {"name": "alice01.mp3", "source": "original", "track": "1", "title": "Down the rabbit hole"},
    {"name": "book.zip", "source": "original"},
    {"name": "private.mp3", "source": "original", "private": "true"},
    {"name": "preview.mp3", "source": "derivative", "original": "private.mp3"},
]}


def test_search_filters_on_licence_and_keeps_user_title_inside_the_query():
    urls = []
    def fetch(url):
        urls.append(url)
        return {"response": {"docs": [RECORD, {**RECORD, "identifier": "other", "licenseurl": "https://example.org/"},
                                     {**RECORD, "identifier": "borrow", "access-restricted-item": "true"}]}}
    result = archivebook_command(["search", 'Alice "Edition"', "--page", "2"], None, fetch=fetch)
    fields = parse_qs(urlsplit(urls[0]).query)
    assert fields["q"][0].endswith(r'title:"Alice \"Edition\""')
    assert fields["page"] == ["2"] and fields["rows"] == ["25"]
    assert KEY in result and "other" not in result and "borrow" not in result


def test_browse_play_and_queue_share_catalogued_metadata_and_a_durable_chapter():
    selected = []
    calls = []
    def fetch(url):
        calls.append(url)
        return deepcopy(DETAIL)
    def use(media, play):
        selected.append((media, play))
    result = archivebook_command(["chapters", KEY], use, fetch=fetch)
    assert "1. Down the rabbit hole" in result and "2. The pool of tears" in result
    assert "Track ten" in result and "private.mp3" not in result and "preview.mp3" not in result
    assert "https://creativecommons.org/licenses/publicdomain/" in result and "/details/" + KEY in result
    archivebook_command(["queue", KEY, "2"], use, fetch=fetch)
    archivebook_command(["play", KEY, "2"], use, fetch=fetch)
    (queued, immediate), (played, started) = selected
    assert immediate is False and started is True
    assert played.original_uri == f"https://archive.org/download/{KEY}/alice%202.mp3"
    assert played.stable_id == queued.stable_id and played.duration == 135 and played.artist == "Lewis Carroll"
    assert played.resolver_data["provider_metadata"]["provider"] == "Internet Archive"
    assert calls == [f"https://archive.org/metadata/{KEY}"] * 3


@pytest.mark.parametrize("change", [
    {"identifier": "different"}, {"licenseurl": None}, {"licenseurl": RIGHTS + "?user=1"},
    {"licenseurl": [RIGHTS, "https://example.org/other"]}, {"mediatype": "texts"},
    {"private": True}, {"collection": ["loggedin"]}, {"subject": "music"}, {"rights": "All Rights Reserved"},
])
def test_detail_rechecks_rights_identity_and_public_audio_before_queuing(change):
    data = {**DETAIL, "metadata": {**RECORD, **change}}
    with pytest.raises(ValueError, match="eligible public audiobook"):
        archivebook_command(["play", KEY, "1"], lambda *_: pytest.fail("unexpected playback"), fetch=lambda _: data)


@pytest.mark.parametrize("words", [["play", "../other", "1"], ["queue", KEY, "-1"],
                                    ["search", "--page", "2"], ["chapters", KEY, "0"]])
def test_invalid_reference_or_selection_does_not_contact_provider(words):
    with pytest.raises(ValueError):
        archivebook_command(words, None, fetch=lambda _: pytest.fail("unexpected network access"))


def test_unplayable_and_dark_items_stay_out_of_the_queue():
    for data in ({**DETAIL, "is_dark": True}, {**DETAIL, "files": [
            {"name": "../shared.mp3"}, {"name": "chapters.zip"}, {"name": "%2fpublic.mp3"}]}):
        with pytest.raises(ValueError):
            archivebook_command(["queue", KEY, "1"], None, fetch=lambda _, data=data: data)


def test_track_page_range_is_checked():
    with pytest.raises(ValueError, match="choose|Choose"):
        archivebook_command(["chapters", KEY, "2"], None, fetch=lambda _: DETAIL)


def test_queue_round_trip_keeps_the_book_source_and_stable_track_id(tmp_path):
    from mariana.database import MarianaDatabase
    from mariana.queueing import PersistentQueue

    path = tmp_path / "books.sqlite"
    database = MarianaDatabase(path)
    chosen = []
    try:
        queue = PersistentQueue(database)
        def select(media, play_now):
            assert not play_now
            chosen.append(queue.add(media).media.stable_id)
        archivebook_command(["queue", KEY, "2"], select, fetch=lambda _: DETAIL)
    finally:
        database.close()
    reopened = MarianaDatabase(path)
    try:
        stored, = PersistentQueue(reopened).items()
        assert stored.media.stable_id == chosen[0]
        assert stored.media.resolver_data["archive_book_id"] == KEY
    finally:
        reopened.close()
