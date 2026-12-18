"""Regression checks for a chaptered album, session isolation and a stale lyrics response."""
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from mariana.chapter_likes import ChapterLikes
from mariana.database import MarianaDatabase
from mariana.lyrics_presentation import LyricsPresentationService
from mariana.models import (
    IdentityStatus,
    LyricsResult,
    MediaChapter,
    MediaRef,
    MediaSource,
    PlaybackSnapshot,
    PlaybackState,
)
from mariana.playback_status import project_playback_status


def album():
    parts = [MediaChapter("04. Give Me a Kiss", 450, 665), MediaChapter("05. Blur", 665, 828)]
    media = MediaRef(MediaSource.YOUTUBE, "https://www.youtube.com/watch?v=example",
                     artist="Lolo Zouaï", title="Lolo Zouaï - PLAYGIRL (Full Album Stream)",
                     chapters=parts, duration=2310)
    return PlaybackSnapshot(PlaybackState.PLAYING, media=media, position=462, duration=2310,
                            current_chapter=parts[0], session_id="session-a")


class ArtworkChapterTests(unittest.TestCase):
    def test_hearts_stable_over_renumbering_and_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test.sqlite3"
            snapshot = album()
            status = project_playback_status(snapshot)
            db = MarianaDatabase(path)
            try:
                likes = ChapterLikes(db)
                self.assertFalse(likes.decorate(status).chapter_markers[0].liked)
                for _ in range(2):
                    likes.set(status, status.media_id, 450, True)
                for key, start, value in [(status.media_id, 450, 1), ("different", 450, True),
                                          (status.media_id, 460, True), (status.media_id, float("nan"), False)]:
                    with self.assertRaises(ValueError):
                        likes.set(status, key, start, value)
            finally:
                db.close()
            db = MarianaDatabase(path)
            try:
                likes = ChapterLikes(db)
                self.assertEqual([m.liked for m in likes.decorate(status).chapter_markers], [True, False])
                self.assertFalse(likes.decorate(replace(status, media_id="other")).chapter_markers[0].liked)
                snapshot.media.chapters.insert(0, MediaChapter("Intro", 0, 450))
                status = project_playback_status(snapshot)
                actual = likes.decorate(status)
                self.assertEqual([m["liked"] for m in actual.to_dict()["chapter_markers"]], [False, True, False])
                self.assertEqual(actual.favorite, status.favorite)
                likes.set(status,status.media_id,450,False)
                self.assertFalse(any(m.liked for m in likes.decorate(status).chapter_markers))
            finally:
                db.close()

    def test_late_lyrics_local_time_and_hide(self):
        old = threading.Event()
        release = threading.Event()
        calls = []
        def resolve(media, identity, refresh):
            calls.append((identity.title, identity.artist, identity.duration))
            if len(calls) == 1:
                old.set()
                release.wait(2)
            return LyricsResult(IdentityStatus.IDENTIFIED, synced="[00:01]Start\n[00:06]"+identity.title+"\n[00:20]End")
        resolver = Mock()
        resolver.lyrics.side_effect = resolve
        view = []
        service = LyricsPresentationService(resolver,on_change=view.append)
        try:
            first = album()
            next_song = replace(first, position=674, current_chapter=first.media.chapters[1])
            service.update_playback(first)
            self.assertFalse(calls)
            service.request(media_id=first.media.stable_id)
            self.assertTrue(old.wait(1))
            service.update_playback(next_song)
            release.set()
            self.assertTrue(service.wait_for_idle(2))
            self.assertEqual(calls, [("Give Me a Kiss", "Lolo Zouaï", 215),("Blur","Lolo Zouaï",163)])
            self.assertEqual(service.projection()["position_ms"],9000)
            self.assertEqual(service.projection()["active"]["text"], "Blur")
            self.assertFalse(any((s["active"] or {}).get("text")=="Give Me a Kiss" for s in view))
            service.update_playback(replace(next_song,position=675))
            service.hide()
            service.update_playback(first)
            self.assertEqual(len(calls),2)
        finally:
            release.set()
            service.close()

    def test_local_sidecar_keeps_absolute_position(self):
        first = album()
        first.media.source = MediaSource.LOCAL
        resolver = Mock()
        resolver.lyrics.return_value = LyricsResult(IdentityStatus.IDENTIFIED,plain="sidecar")
        service = LyricsPresentationService(resolver)
        try:
            service.update_playback(first)
            service.request(media_id=first.media.stable_id)
            self.assertTrue(service.wait_for_idle(1))
            self.assertEqual(service.projection()["position_ms"],462000)
            self.assertEqual(resolver.lyrics.call_args.args[1].duration,2310)
        finally:
            service.close()
