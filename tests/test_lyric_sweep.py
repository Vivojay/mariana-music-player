"""Offline timing, cache, cancellation and sharing regressions."""
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, Mock, patch

from mariana.database import MarianaDatabase
from mariana.identity import IdentificationService, LRCLIBClient
from mariana.listening_cache import Superseded, lookup_scope, meter
from mariana.lyric_aliases import aliases
from mariana.lyric_lookup import cleaned
from mariana.lyric_timing import enrich, local_timing, word_sync
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.lyrics_timeline import parse_lrc, timeline_from_result
from mariana.models import (
    IdentityStatus,
    LyricsResult,
    MediaRef,
    MediaSource,
    PlaybackSnapshot,
    PlaybackState,
    TrackIdentity,
)
from mariana.web_session import NativeSession
from tools import align_lyrics

YAML = """version: '1.0'
lines:
  - text: टिम टिम
    start_ms: 500
    end_ms: 1900
    words:
      - {text: टिम, start_ms: 500}
      - {text: टिम, start_ms: 1100}
"""
TTML = """<tt xmlns="http://www.w3.org/ns/ttml"><body><div>
<p begin="1s" end="3s"><span begin="1s" end="2s">One</span> <span begin="2s" end="3s">two</span></p>
<p begin="2s" end="4s"><span begin="2s" end="4s">Three</span></p></div></body></tt>"""
QRC = '<QrcInfos><Lyric_1 LyricContent="[1000,1500]One (1000,750)two(1750,750)"/></QrcInfos>'
BASE = LyricsResult(IdentityStatus.IDENTIFIED, plain="Existing line", synced="[00:00]Existing line", provider="LRCLIB")
RECORD = {"trackName": "Fixture", "artistName": "Test band", "duration": 235, "hasWordSync": True, "lyricsfile": YAML}


class TimingTests(TestCase):
    def test_lyricsfile_onsets_and_spacing(self):
        result = LRCLIBClient._result(RECORD, .9)
        self.assertEqual(result.plain, 'टिम टिम')
        self.assertEqual([w["end_ms"] for w in result.timing[0]["words"]], [1100, 1900])
        self.assertEqual(result.timing[0]["words"][1]["text"], " टिम")
        self.assertFalse(word_sync(LRCLIBClient._result({**RECORD,"hasWordSync":False}, 1)))

    def test_unsafe_or_incomplete_timing_retains_text(self):
        for bad in ("lines: &x [*x]", "lines: [[]]", "lines: !!python/object:object {}",
                    YAML.replace("1100","200"), YAML.replace("टिम टिम","Wrong"),
                    YAML.replace("    end_ms: 1900",""), "x"*800000):
            self.assertIs(enrich(BASE,bad,"lyricsfile"), BASE)
        self.assertIs(enrich(BASE,'<!DOCTYPE test>'+TTML,"ttml"), BASE)

    def test_overlap_rest_and_offset(self):
        timeline = timeline_from_result("fixture", enrich(BASE, TTML, "ttml"))
        self.assertEqual(timeline.cursor(2.4).active.text, "One two\nThree")
        self.assertEqual(len(timeline.cursor(2.4).active.lanes), 2)
        self.assertEqual(timeline.cursor(2.4, user_offset_ms=500).active.text, "One two")
        self.assertEqual(timeline.cursor(3).active.text, "Three")
        self.assertFalse(timeline.cursor(4).active.lanes)
        self.assertIsNone(timeline.cursor(.4).active)

    def test_enhanced_and_incomplete_lrc(self):
        sample = parse_lrc("[offset:+500]\n[00:01]One <00:01.50>two<00:02>\n[00:03]No <00:04>end",stable_id="a")
        self.assertIsNone(sample.cursor(1.2).active)
        self.assertEqual(sample.cursor(1.5).active.lanes[0][0]["end_ms"],1500)
        self.assertEqual(sample.cursor(4).active.text,"No end")
        self.assertFalse(sample.cursor(4).active.lanes)

    def test_promotional_text_stays_out_of_words(self):
        result = enrich(BASE, TTML.replace("Three","Downloaded From iSongsPK.in"),"ttml")
        self.assertNotIn("iSongs",str(cleaned(result).timing))

    def test_spelling_variant_requires_choice_and_budget(self):
        self.assertIn("akhiyan milaun kabhi",aliases("AKHIYAAN MILAOON KABHI"))
        self.assertIn("अइयो जी",aliases("Aiyo Ji"))
        self.assertFalse(aliases("Ordinary Words"))
        client = LRCLIBClient()
        client._get = Mock(side_effect=lambda _, params: [
            {**RECORD,"trackName":params["track_name"]}] if params.get("track_name") == "अइयो जी" else [])
        result = client.find(TrackIdentity(IdentityStatus.NO_MATCH,title="Aiyo Ji",duration=235))
        self.assertEqual(result.status,IdentityStatus.AMBIGUOUS)
        self.assertTrue(result.choices[0].summary()["wordTimed"])
        self.assertLessEqual(client._get.call_count,5)

    def test_live_projection_and_hide(self):
        service = Mock()
        service.lyrics.return_value = enrich(BASE,TTML,"ttml")
        player = LyricsPresentationService(service)
        self.addCleanup(player.close)
        media = MediaRef(MediaSource.LOCAL, "fixture.mp3", title="Fixture", duration=235)
        snap = PlaybackSnapshot(PlaybackState.PLAYING, media=media, duration=235, position=2.4)
        player.update_playback(snap)
        player.request(media_id=media.stable_id, extras=True)
        self.assertTrue(player.wait_for_idle(2))
        self.assertEqual(len(player.projection()["word_lanes"]), 2)
        self.assertEqual(len(player.set_offset(media.stable_id,500)["word_lanes"]),1)
        self.assertFalse(player.update_playback(replace(snap,position=.3))["word_lanes"])
        self.assertTrue(player.projection()["word_timed"])
        hidden = player.hide()
        self.assertFalse(hidden["extras"])
        self.assertFalse(hidden["word_lanes"])
        service.lyrics.assert_called_once()


class StorageTests(TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.audio = self.root/"fixture.mp3"
        self.audio.write_bytes(b"audio")
        self.media = MediaRef(MediaSource.LOCAL,str(self.audio),title="Fixture",duration=235)
        self.identity = TrackIdentity(IdentityStatus.IDENTIFIED, title="Fixture", artist="Test band",duration=235)
        self.get = Mock(return_value=RECORD)
        self.start()

    def start(self):
        self.db = MarianaDatabase(self.root / "test.db")
        self.addCleanup(self.db.close)
        self.service = IdentificationService(self.db, lrclib=LRCLIBClient(session=Mock()))
        self.service.lrclib._get_one = self.get

    @patch("mariana.identity.MutagenFile", return_value=None)
    def test_restart_no_requests_and_bad_refresh_preserves_words(self, _):
        with meter(False) as totals:
            hot = self.service.lyrics(self.media,self.identity)
        self.assertTrue(word_sync(hot))
        self.assertEqual(totals,{"hits":0,"http":1})
        self.db.close()
        self.start()
        with meter(False) as totals:
            saved = self.service.lyrics(self.media,self.identity)
        self.assertEqual(saved.timing,hot.timing)
        self.assertEqual(totals,{"hits":1,"http":0})
        self.get.return_value = {"trackName": "Fixture", "artistName": "Test band", "plainLyrics": "Plain"}
        with lookup_scope(lambda:True,refresh=True):
            self.assertTrue(word_sync(self.service.lyrics(self.media,self.identity,refresh=True)))
        self.assertEqual(self.get.call_count,2)

    def test_manual_choice_scoped_to_chapter_and_file(self):
        song = replace(self.identity, metadata={"chapter_ms": 9982})
        self.service.remember_lyrics(self.media,song,enrich(BASE,TTML,"ttml"))
        self.db.close()
        self.start()
        with meter(False) as totals:
            saved = self.service.lyrics(self.media,song)
        self.assertEqual(saved.lookup_info["source"],"Saved selection")
        self.assertTrue(word_sync(saved))
        self.assertEqual(totals,{"http":0,"hits":1})
        self.assertIsNone(self.service._saved_lyrics(self.service._pick_key(self.media,self.identity)))
        self.audio.write_bytes(b"new content")
        self.assertIsNone(self.service._saved_lyrics(self.service._pick_key(self.media,song)))

    def test_local_import_and_stale_alignment(self):
        path = self.root/"mock.json"
        path.write_text(json.dumps({"segments":[{"text": "One two", "start": 0, "end": 2, "words": [
            {"word": "One", "start": 0, "end": 1},{"word": "two", "start": 1, "end": 2}]},
            {"text": "Incomplete", "start": 3, "end": 4, "words": [{"word": "Missing"}]}]}))
        options = SimpleNamespace(audio=self.audio,transcript=path)
        output, words, total = align_lyrics.run(options)
        self.assertEqual((words,total),(1,2))
        self.assertEqual(local_timing(self.media).timing[0]["words"][1]["text"]," two")
        with self.assertRaises(ValueError):
            align_lyrics.run(options)
        self.audio.write_bytes(b"different")
        self.assertIsNone(local_timing(self.media))
        self.assertTrue(output.exists())

    def test_optional_provider_skips_without_consent_and_caches_401_and_qrc(self):
        session = self.service.other_lyrics.session = MagicMock()
        def response(status, data):
            item = MagicMock()
            item.__enter__.return_value = item
            item.status_code = status
            item.iter_content.return_value = [json.dumps({"lyrics":data}).encode()]
            return item
        session.get.side_effect = [response(401, None),response(200,QRC)]
        with meter(False):
            self.assertIs(self.service._upgrade(self.identity,BASE,{}),BASE)
        session.get.assert_not_called()
        for expected in ({"http":2,"hits":0},{"http":0,"hits":2}):
            with meter(True) as actual:
                upgraded = self.service._upgrade(self.identity,BASE,{})
            self.assertEqual(actual,expected)
            self.assertEqual(upgraded.plain,"One two")
            self.assertTrue(word_sync(upgraded))
        self.assertEqual(session.get.call_count,2)

    def test_manual_query_can_offer_secondary_result_for_confirmation(self):
        self.service.musicbrainz.lyric_recordings = Mock(return_value=[])
        self.service.lrclib.find = Mock(return_value=LyricsResult(IdentityStatus.NO_LYRICS))
        self.service.other_lyrics.find = Mock(return_value=enrich(BASE,TTML,"ttml"))
        with meter(True):
            result = self.service.search_lyrics(self.identity)
        self.assertEqual(result.status,IdentityStatus.AMBIGUOUS)
        self.assertTrue(word_sync(result.choices[0].lyrics))
        self.assertEqual(result.choices[0].artist,"Test band")

    def test_negative_cache_and_offline_reuse_of_word_payload(self):
        for first in (True, False):
            if not first:
                self.db.close()
                self.start()
            with meter(False) as totals:
                self.get.return_value = [RECORD]
                row = self.service.lrclib._get("search",{"q":"one"})[0]
                self.assertTrue(word_sync(self.service.lrclib._result(row,1)))
                self.get.return_value = []
                self.assertEqual(self.service.lrclib._get("search",{"q":"two"}),[])
            self.assertEqual(totals, {"http":2,"hits":0} if first else {"http":0,"hits":2})
        self.assertEqual(self.get.call_count,2)

    def test_full_picker_persists_before_restarting_service(self):
        self.service.musicbrainz.lyric_recordings = Mock(return_value=[])
        self.get.return_value = [{**RECORD,"duration":100}]
        player = LyricsPresentationService(self.service)
        self.addCleanup(player.close)
        snap = PlaybackSnapshot(PlaybackState.PLAYING, media=self.media, duration=235, position=.7)
        with patch("mariana.identity.MutagenFile",return_value=None):
            player.update_playback(snap)
            player.request(media_id=self.media.stable_id)
            self.assertTrue(player.wait_for_idle(2))
            choice = player.projection()
            self.assertEqual(len(choice["matches"]),1)
            player.request(media_id=self.media.stable_id,choice=1,ticket=choice["ticket"])
            self.assertTrue(player.wait_for_idle(2))
            self.assertTrue(player.projection()["word_timed"])
        player.close()
        self.db.close()
        self.start()
        second = LyricsPresentationService(self.service)
        self.addCleanup(second.close)
        second.update_playback(snap)
        second.request(media_id=self.media.stable_id)
        self.assertTrue(second.wait_for_idle(2))
        self.assertEqual(second.projection()["lookup"]["http"],0)
        self.assertEqual(second.projection()["lookup"]["source"],"Saved selection")
        self.assertEqual(second.projection()["active"]["text"],"टिम टिम")
        self.get.assert_called_once()

    def test_provider_cancel_and_backoff(self):
        session = self.service.other_lyrics.session = MagicMock()
        session.get.return_value.__enter__.return_value.status_code = 429
        session.get.return_value.__enter__.return_value.headers = {"Retry-After":"60"}
        with meter(True) as totals:
            for _ in range(2):
                self.assertIs(self.service._upgrade(self.identity,BASE,{}),BASE)
        self.assertEqual(totals["http"],1)
        with self.assertRaises(Superseded), lookup_scope(lambda:False):
            self.service.other_lyrics.find(self.identity,{})
        session.get.assert_called_once()


class PairedTests(TestCase):
    def test_only_active_approved_mirror(self):
        session = NativeSession(trusted=True,share_output=True)
        session.library = list
        session.playback = {"media_id":"a"}
        session.lyrics_projection = Mock(return_value={"media_id": "a", "visible": True, "plain": "Example",
                                            "word_lanes": [], "voice_slots": (1,), "query": ["Private"], "lookup": {"secret":True}})
        token = session.request("pair",session.invite,{"library":True},[])[1]["token"]
        def read(key=token, data=None):
            return session.request("state",key, data if data is not None else {"lyrics":True},[])[1]
        self.assertNotIn("lyrics",read("invalid"))
        self.assertNotIn("lyrics",read(data={}))
        session.lyrics_projection.assert_not_called()
        self.assertEqual(read()["lyrics"]["plain"],"Example")
        self.assertEqual(read()["lyrics"]["voice_slots"],(1,))
        self.assertNotIn("Private",str(read()))
        session.playback["media_id"] = "b"
        self.assertNotIn("lyrics",read())
        session.playback["media_id"] = "a"
        session.lyrics_projection.return_value.update(visible=False)
        self.assertNotIn("lyrics",read())
        session.lyrics_projection.return_value.update(visible=True)
        for name in ("share_output","share_library","trusted"):
            setattr(session,name,False)
            self.assertNotIn("lyrics",read())
            setattr(session,name,True)
        session.request("revoke",token,{},[])
        self.assertNotIn("lyrics",read())


class VoiceColorTests(TestCase):
    def test_unlabelled_overlap_keeps_its_slot_through_seek_and_release(self):
        timeline = timeline_from_result("duet",enrich(BASE,TTML,"ttml"))
        for at, slots in [(1.1,(0,)),(2.4,(0,1)),(3,(1,)),(4,()),(3.8,(1,)),(2.4,(0,1))]:
            self.assertEqual(timeline.cursor(at).active.voice_slots,slots)

    def test_inherited_agents_reverse_order_and_cached_voice_keys(self):
        doc = """<tt xmlns:ttm="http://www.w3.org/ns/ttml#metadata"><body>
        <div ttm:agent="#alice"><p begin="0s" end="2s">Lead</p></div>
        <div><p begin="1s" end="2s" ttm:agent="bob">Other</p>
        <p begin="3s" end="5s" ttm:agent="#bob">Back</p>
        <p begin="3s" end="5s" ttm:agent="alice">Again</p></div></body></tt>"""
        result = enrich(BASE,doc,"ttml")
        self.assertNotIn("alice",str(result.timing))
        for source in (result,enrich(BASE,result.timing,"cache")):
            timeline = timeline_from_result("duet",source)
            self.assertEqual(timeline.cursor(1.2).active.voice_slots,(0,1))
            self.assertEqual(timeline.cursor(3.2).active.voice_slots,(1,0))

    def test_anonymous_backing_part_leaves_named_colors_available(self):
        rows = [{"text": "Second", "start_ms": 3000, "end_ms": 4000, "singer": "B"},
                {"text": "Backing", "start_ms": 0, "end_ms": 5000},
                {"text": "First", "start_ms": 1000, "end_ms": 2000, "singer": "A"}]
        result = enrich(BASE, rows, "cache")
        for source in (result, enrich(BASE, result.timing, "cache")):
            timeline = timeline_from_result("duet", source)
            self.assertEqual(timeline.cursor(1.5).active.voice_slots, (2, 0))
            self.assertEqual(timeline.cursor(3.5).active.voice_slots, (2, 1))

    def test_concurrent_enhanced_lrc_and_solo(self):
        timeline = parse_lrc("[00:01]Left<00:02>\n[00:01]Right<00:02>\n[00:03]Solo",stable_id="song")
        self.assertEqual(timeline.cursor(1.1).active.voice_slots,(0,1))
        self.assertEqual(len(timeline.cursor(1.1).active.lanes),2)
        self.assertEqual(timeline.cursor(3.1).active.voice_slots,())

    def test_four_live_phrases_even_with_repeated_agent(self):
        rows = [{"start_ms": t, "end_ms": 5000, "text": "Part", "voice": "x"} for t in range(4)]
        timeline = timeline_from_result("four",enrich(BASE,rows,"cache"))
        self.assertEqual(timeline.cursor(1).active.voice_slots,(0,1,2,3))

    def test_projection_keeps_slots_private_on_hide(self):
        service = Mock()
        service.lyrics.return_value = enrich(BASE, TTML,"ttml")
        player = LyricsPresentationService(service)
        self.addCleanup(player.close)
        media = MediaRef(MediaSource.LOCAL, "duet.mp3", title="Two",duration=10)
        player.update_playback(PlaybackSnapshot(PlaybackState.PLAYING,media=media,position=2.4,duration=10))
        player.request(media_id=media.stable_id)
        self.assertTrue(player.wait_for_idle(2))
        self.assertEqual(player.projection()["voice_slots"],(0,1))
        self.assertEqual(player.hide()["voice_slots"],())
