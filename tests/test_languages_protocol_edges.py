"""Translation privacy, scheduling and cached language selection without network I/O."""

import json
import unittest
from concurrent.futures import Future
from unittest.mock import MagicMock, Mock, patch

from mariana import lyric_languages as languages

URL = "https://translate.example.org/api"


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.lyrics = Mock()
        self.lyrics.language_source.return_value = "original"
        self.database = object()
        self.queue = languages.Languages()
        self.addCleanup(self.queue.pool.shutdown)
        self.cache = Mock(db=self.database)
        self.cache.get.return_value = None
        self.queue.cache = self.cache
        self.providers = self.enterContext(patch.object(languages, "providers", return_value=[URL]))
        self.submit = self.enterContext(patch.object(self.queue.pool, "submit"))

    def request(self, target="fr", start=True):
        return self.queue.request(self.lyrics, self.database, "track", "ticket", target, start)

    def test_http_body_limit_and_output_validation(self):
        for status, body, expected in (
            (503, b"", None), (200, b"x" * 512001, None),
            (200, b'{"translatedText":"   "}', None), (200, b'{"translatedText":"  text  "}', "text"),
            (200, json.dumps({"translatedText": "a" * 64001}).encode(), None),
        ):
            response = MagicMock()
            answer = response.__enter__.return_value
            answer.status_code = status
            answer.iter_content.return_value = [body[:10], body[10:]]
            with self.subTest(status=status, length=len(body)), patch("requests.post", return_value=response) as post:
                self.assertEqual(languages.translate(URL, "original", "fr"), expected)
                self.assertFalse(post.call_args.kwargs["allow_redirects"])
                self.assertEqual(post.call_args.kwargs["json"]["target"], "fr")

    def test_local_script_conversion_never_enqueues_or_sends_lyrics(self):
        with self.assertRaisesRegex(ValueError, "Unknown language"):
            self.request("unknown")
        with patch.object(languages, "romanize", side_effect=["converted", "original"]):
            self.assertEqual(self.request("latin")["languageText"], "converted")
            with self.assertRaisesRegex(ValueError, "script"):
                self.request("latin")
        self.providers.assert_not_called()
        self.providers.return_value = []
        self.assertEqual(self.request(), {"ok": True, "languageText": "", "pending": False})
        self.submit.assert_not_called()

    def test_three_pending_jobs_coalesce_repeated_requests_and_limit_new_targets(self):
        jobs = [Future() for _ in range(3)]
        self.submit.side_effect = jobs
        for target in ("fr", "fr", "ja", "hi"):
            self.assertTrue(self.request(target)["pending"])
        self.assertEqual(self.submit.call_count, 3)
        with self.assertRaisesRegex(ValueError, "busy"):
            self.request("ar")
        jobs[0].set_result("first")
        self.assertEqual(self.request(start=False)["languageText"], "first")
        self.assertFalse(self.request(start=False)["pending"])
        self.cache.get.return_value = "saved"
        self.assertEqual(self.request(start=False)["languageText"], "saved")

    def test_explicit_retry_after_failure_revalidates_lyrics_and_caches_success(self):
        def complete(work):
            job = Future()
            job.set_result(work())
            return job

        self.submit.side_effect = complete
        self.providers.return_value = [URL, URL + "/backup"]
        with patch.object(languages, "translate", side_effect=[OSError(), None, "translated"]) as translate:
            self.assertTrue(self.request()["pending"])
            self.cache.put.assert_not_called()
            self.assertTrue(self.request()["pending"])
            self.assertEqual(translate.call_count, 3)
            self.assertEqual(self.cache.put.call_args.args[2:], ("translated", 30 * 86400))
            self.cache.get.return_value = "translated"
            self.assertEqual(self.request(start=False)["languageText"], "translated")
            self.assertFalse(self.queue.jobs)

    def test_track_change_skips_provider(self):
        self.submit.return_value = Future()
        self.assertTrue(self.request()["pending"])
        self.lyrics.language_source.side_effect = ValueError("stale")
        with patch.object(languages, "translate") as translate:
            self.assertEqual(self.submit.call_args.args[0](), "")
            translate.assert_not_called()
