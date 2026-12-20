"""Data-only lyric imports and independently timed karaoke score checks."""

import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from mariana import karaoke_ttml as ttml
from mariana import lyric_timing as timing
from mariana.models import IdentityStatus, LyricsResult, MediaRef, MediaSource

ROOT = '<tt xmlns="http://www.w3.org/ns/ttml" xmlns:m="http://www.w3.org/ns/ttml#metadata">'
WORD = '<span begin="0s" end="1s">word</span>'
DIGEST = "d" * 64


class KaraokeImportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.one = self.root / "one.ttml"
        self.two = self.root / "two.ttml"

    def document(self, body, *, duration="4s", path=None):
        (path or self.one).write_text(f'{ROOT}<body dur="{duration}">{body}</body></tt>', encoding="utf-8")

    def test_media_clock_bounds_and_rounding(self):
        self.assertEqual(ttml._ms("01:02:03.0005"), 3723001)
        self.assertEqual(ttml._ms("0.5ms"), 1)
        for invalid in (None, "00:60:01", "1h", "86401s"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ttml._ms(invalid)

    def test_invalid_document_and_excessive_nesting(self):
        with self.assertRaisesRegex(ValueError, "existing"):
            ttml.attributed_lyrics(self.one)
        cases = (
            (" " * (ttml.MAX_BYTES + 1), "2 MiB"),
            ("<tt/>", "media-clock"),
            (ROOT + "</tt>", "lyric body"),
            (ROOT + "<body>" + "<div>" * 17 + "</div>" * 17 + "</body></tt>", "nested"),
            (ROOT + "<body>" + "<p/>" * 10001 + "</body></tt>", "verse count"),
            (ROOT + "<m:agent/><body><p> </p></body></tt>", "No vocalist"),
        )
        for raw, reason in cases:
            self.one.write_text(raw, encoding="utf-8")
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                ttml.attributed_lyrics(self.one)

    def test_reject_mislabelled_unsupported_or_uncovered_scores(self):
        phrase = '<p begin="0s" dur="4s">{}</p>'
        with self.assertRaisesRegex(ValueError, "duration"):
            ttml.compare(self.one, self.two, DIGEST, None)
        self.one.write_text(ROOT + "<body/></tt>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "explicitly cover"):
            ttml.compare(self.one, self.two, DIGEST, 4000)
        cases = (
            ('<p begin="0s" end="5s"/>', "outside its parent"),
            ("<div>" * 13 + "</div>" * 13, "nested"),
            ('<div timeContainer="seq"/>', "container"),
            ('<div m:agent="first second"/>', "Multiple agent"),
            (phrase.format("<p/>"), "cannot nest"),
            ("<p/>", "explicit timing"),
            ('<p begin="0s" dur="4s" m:role="x-instrumental">sing</p>', "must contain no"),
            (phrase.format(WORD.replace("word", "two words")), "single word"),
            (phrase.format(WORD + " tail"), "Untimed"),
            (phrase.format('<span begin="3s" end="4s">word</span>'), "gap"),
            (phrase.format(WORD), "unexplained tail"),
            ('<p begin="3s" dur="1s">' + WORD + "</p>", "Unknown time"),
            ('<p begin="0s" dur="4s" m:role="x-instrumental"/>', "No word-timed"),
        )
        for body, reason in cases:
            self.document(body)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                ttml.compare(self.one, self.two, DIGEST, 4000)

    def test_comparison_requires_same_duration_and_all_words_in_both_directions(self):
        def phrase(first_end, extra=""):
            return f'<p begin="0s" end="{first_end}"><span begin="0s" end="{first_end}">One</span>{extra}</p>'

        self.document(phrase("1s"), duration="1s")
        self.document(phrase("1.1s"), duration="1.1s", path=self.two)
        with self.assertRaisesRegex(ValueError, "same timeline"):
            ttml.compare(self.one, self.two, DIGEST, 1000)
        extra = '<span begin="900ms" end="1s">More</span>'
        self.document(phrase("1s", extra).replace('end="1s">One', 'end="900ms">One'), duration="1s", path=self.two)
        with self.assertRaisesRegex(ValueError, "uncorroborated"):
            ttml.compare(self.one, self.two, DIGEST, 1000)
        self.document(phrase("1s").replace('begin="0s" end="1s">One', 'begin="50ms" end="1s">One'),
                      duration="1s", path=self.two)
        score = ttml.compare(self.one, self.two, DIGEST, 1000)
        self.assertAlmostEqual(score.score, 0.95)
        self.assertEqual(score.starts, [0])
        self.assertEqual(score.duration, 1000)


class LyricTimingTests(unittest.TestCase):
    def setUp(self):
        self.original = LyricsResult(IdentityStatus.IDENTIFIED, plain="Plain", synced="[00:00.00]Plain")

    def test_reject_invalid_text_clocks_alignment_and_polyphony(self):
        word = {"start_ms": 0, "end_ms": 100, "text": "One"}
        row = {"start_ms": 0, "text": "One", "words": [word]}
        words = [{"start_ms": i, "end_ms": i + 1, "text": "a"} for i in range(128)]
        for rows, error in (
            ([], "verse count"),
            ([{**row, "start_ms": True}], "clock"),
            ([{**row, "text": "a\x00b"}], "lyric text"),
            ([{**row, "text": "One more"}], "Unaligned"),
            ([{**row, "end_ms": 99}], "phrase interval"),
            ([{"start_ms": 0, "text": "  "}], "No usable"),
            ([row] * 5, "overlapping"),
            ([{"start_ms": 0, "words": words}] * 94, "Too many lyric tokens"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                timing.normalize(rows)

    def test_missing_word_end_and_invalid_singer_preserve_line_text(self):
        lines = [
            {"start_ms": 0, "text": "No", "singer": "#", "end_ms": 20},
            {"text": "Yes", "words": [{"text": "Yes", "start_ms": 20, "end_ms": 40}]},
            {"text": "Once", "words": [{"text": "Once", "start_ms": 50}]},
        ]
        result = timing.enrich(self.original, json.dumps({"lines": lines}), "lyricsfile")
        self.assertEqual(result.plain, "No\nYes\nOnce")
        self.assertNotIn("voice", result.timing[0])
        self.assertEqual(result.timing[1]["words"][0]["end_ms"], 40)
        self.assertFalse(result.timing[2]["words"])
        self.assertEqual(list(timing.expanded_lines(result.timing))[-1].text, "Once")
        self.assertIs(timing.enrich(self.original, "[" * 14 + "]" * 14, "lyricsfile"), self.original)

    def test_ttml_relative_word_offsets_whitespace_and_unaligned_lines(self):
        raw = """
        <tt><body>
          <p>No time</p>
          <p begin="0s"><span role="x-translation">Ignore</span></p>
          <p begin="1s" dur="2s"><span> </span><span agent="#a" begin="0s" dur="1s">First</span><span> </span><span
             agent="#a" begin="1s" dur="1s">next</span><span role="x-bg">Ignored</span></p>
          <p begin="3s" end="4s"><span/>Tail only</p>
          <p begin="4s" end="5s"><span>Unaligned</span></p>
        </body></tt>"""
        result = timing.enrich(self.original, raw, "ttml")
        self.assertEqual(result.plain, "First next\nTail only\nUnaligned")
        first, second, third = result.timing
        self.assertEqual(first["voice"], 0)
        self.assertEqual([(w["text"], w["start_ms"], w["end_ms"]) for w in first["words"]],
                         [("First ", 1000, 2000), ("next", 2000, 3000)])
        self.assertFalse(second["words"])
        self.assertFalse(third["words"])

    def test_qrc_drops_zero_duration_tokens_and_enhanced_lrc_keeps_explicit_start(self):
        raw = '<q LyricContent="[0,200]Skip(0,0)[200,100]Sing(200,100)"/>'
        result = timing.enrich(self.original, raw, "qrc")
        self.assertEqual(result.plain, "Sing")
        self.assertEqual(result.synced, "[00:00.200]Sing")
        cue = timing.enhanced_line(0, "<00:00.250>Word<00:01>")
        self.assertEqual(cue.lanes[0][0]["start_ms"], 250)
        self.assertFalse(timing.enhanced_line(0, "<00:01>").lanes)

    def test_local_timing_precedence_and_recording_binding(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        track = root / "local.wav"
        track.write_bytes(b"source")
        media = MediaRef(MediaSource.LOCAL, str(track))
        track.with_suffix(".lyricsfile.yaml").write_bytes(b" " * (timing.MAX_BYTES + 1))
        xml = track.with_suffix(".ttml")
        xml.write_text("<tt/>", encoding="utf-8")
        doc = {"signature": [track.stat().st_size, track.stat().st_mtime_ns], "sample": "old",
               "lines": [{"start_ms": "123", "text": "Estimated"}]}
        sidecar = track.with_suffix(".mariana-words.json")
        sidecar.write_text(json.dumps(doc), encoding="utf-8")
        self.assertIsNone(timing.local_timing(media))
        doc["sample"] = hashlib.sha256(track.read_bytes()).hexdigest()
        sidecar.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual(timing.local_timing(media).plain, "Estimated")
        xml.write_text('<tt><p begin="1s">Published</p></tt>', encoding="utf-8")
        self.assertEqual(timing.local_timing(media).plain, "Published")
