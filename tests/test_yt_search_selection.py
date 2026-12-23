"""Offline regressions for YouTube search and the native playback chooser."""

import unittest
from unittest.mock import patch

import main
from beta import YT_query, youtube_media

CHANNEL = {"id": "UCNbv1NND_Q5ww2M30FKwWIA", "url": "https://www.youtube.com/@yeatmusical", "title": "yeat."}
VIDEO = {"id": "abcdefghijk", "title": "First"}
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
SECOND = {"url": "https://youtu.be/12345678901", "title": "Second"}


class YouTubeSelectionTests(unittest.TestCase):
    def test_handle_reads_videos_tab_with_limit_and_profile(self):
        with patch.object(youtube_media, "_extract", return_value={"entries": [VIDEO] * 30}) as extract:
            results = youtube_media.search("@yeatmusical", 15, browser_profile="firefox")
        self.assertEqual(extract.call_args.args, ("https://www.youtube.com/@yeatmusical/videos",))
        options = extract.call_args.kwargs
        self.assertFalse(options["noplaylist"])
        self.assertEqual(options["playlistend"], 15)
        self.assertEqual(options["browser_profile"], "firefox")
        self.assertEqual(len(results), 15)

    def test_normal_text_and_extra_words_stay_search_queries(self):
        with patch.object(youtube_media, "_extract", return_value={"entries": [VIDEO]}) as extract:
            for query in ("Yeat Tennis", "@yeatmusical tennis", "@example/other", "@x?list=1"):
                youtube_media.search(query, 3)
                self.assertEqual(extract.call_args.args, ("ytsearch3:" + query,))

    def test_channel_is_never_passed_to_playback(self):
        with patch.object(youtube_media, "_extract", return_value={"entries": [CHANNEL]}), \
                self.assertRaisesRegex(OSError, "No YouTube results"):
            YT_query.search_youtube("@yeatmusical", 15, display_results=False)

    def test_non_video_and_conflicting_ids_filtered_before_numbering(self):
        entries = [
            CHANNEL, {"id": CHANNEL["id"]}, None, {"id": "PL_invalid_playlist"},
            {"id": "12345678901", "webpage_url": WATCH}, {"url": "https://example.com/"}, VIDEO, SECOND,
        ]
        with patch.object(youtube_media, "_extract", return_value={"entries": entries}):
            rows = YT_query.search_youtube("music", 15, display_results=False)
        self.assertEqual(rows, [(1, "First", WATCH), (2, "Second", "https://www.youtube.com/watch?v=12345678901")])

    def test_one_numbered_result_preserves_presentation(self):
        with (
            patch.object(youtube_media, "_extract", return_value={"entries": [CHANNEL, VIDEO]}),
            patch.object(main, "play_vas_media") as play,
            patch("builtins.input", side_effect=AssertionError("unexpected prompt")),
        ):
            rows = YT_query.search_youtube("@yeatmusical", 15, display_results=False)
            main.choose_media_url(rows, presentation="video")
        play.assert_called_once_with(media_name="First", media_url=WATCH, single_video=True, presentation="video")

    def test_one_unnumbered_result(self):
        with patch.object(youtube_media, "_extract", return_value={"entries": [VIDEO]}), \
                patch.object(main, "play_vas_media") as play:
            main.choose_media_url([YT_query.search_youtube("music")])
        play.assert_called_once_with(media_name="First", media_url=WATCH, single_video=True)

    def test_multiple_choice_and_cancel(self):
        with (
            patch.object(youtube_media, "_extract", return_value={"entries": [SECOND, VIDEO]}),
            patch.object(main, "play_vas_media") as play,
            patch("builtins.input", side_effect=["", "2"]),
        ):
            rows = YT_query.search_youtube("artist", 3, display_results=False)
            main.choose_media_url(rows)
            play.assert_not_called()
            main.choose_media_url(rows)
        play.assert_called_once_with(media_name="First", media_url=WATCH, single_video=False)
