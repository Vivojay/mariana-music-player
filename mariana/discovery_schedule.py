"""Profile-local discovery jobs. One worker per running host, SQLite leases across hosts."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from recommendation_engine.engine import Candidate, RecommendationEngine

from .models import MediaRef, MediaSource

MIXES = ("daily", "weekly", "trending")
JOBS = (*MIXES, "home")
_ENABLED = "discovery.schedule.enabled"
_PREFIX = "discovery.schedule."
_USAGE = "schedule on | off | status | run [daily|weekly|trending|home]"


def period(job, stamp):
    local = datetime.fromtimestamp(stamp)
    if job in ("daily", "weekly"):
        day = (local - timedelta(hours=6)).date()
        return (day - timedelta(days=day.weekday()) if job == "weekly" else day).isoformat()
    return f"{local.date()}-{local.hour // (6 if job == 'home' else 1)}"


class DiscoverySchedule:
    def __init__(self, database, engine, home, allowed, *, clock=time.time):
        self.db, self.engine, self.home = database, engine, home
        self.allowed, self.clock = allowed, clock
        self.lock = threading.Lock()
        self.wake, self.stop = threading.Event(), threading.Event()
        self.worker = None
        self.last_error = ""

    def enabled(self):
        return self.db.get_state(_ENABLED, False) is True

    def _lease(self, job, now, force):
        with self.db.transaction() as con:
            key = _PREFIX + job
            old = self.db.get_state(key, {})
            if old.get("busy", 0) > now:
                return False
            if not force and (old.get("period") == period(job, now) or old.get("retry", 0) > now):
                return False
            old["busy"] = now + 600
            con.execute("INSERT OR REPLACE INTO app_state(key,value_json,updated_at) VALUES(?,?,?)",
                        (key, json.dumps(old), now))
            return True

    def _make(self, job, now):
        if job == "home":
            if not self.home.snapshot(include_local=False)["online_enabled"]:
                return None, "online discovery off"
            if not self.home.refresh_async():
                return None, "refresh already running or unavailable"
            return [], "refresh requested"
        # Bound the pool before running the existing diversity ranker.
        window = 86400 if job == "trending" else (7 if job == "daily" else 30) * 86400
        sql = """
            SELECT l.library_id, l.canonical_path, l.metadata_json, coalesce(e.plays,0) AS plays,
                   e.last_play, p.rating, p.state AS preference
            FROM library_files l LEFT JOIN (
                SELECT stable_id, count(*) AS plays, max(created_at) AS last_play FROM interaction_events
                WHERE event_type='start' AND created_at BETWEEN ? AND ? GROUP BY stable_id
            ) e ON e.stable_id=l.library_id
            LEFT JOIN media_preferences p ON p.stable_id=l.library_id
            WHERE l.state='available' AND coalesce(p.state,'')!='blocked'
            AND NOT EXISTS (SELECT 1 FROM blocked_media b WHERE b.stable_id=l.library_id)
        """
        if job == "trending":
            rows = self.db.fetchall(sql + " AND e.plays>0 ORDER BY plays DESC,e.last_play DESC,l.path_key LIMIT 20",
                                    (now - window, now))
            return [r["library_id"] for r in rows], "last 24 hours"
        order = (" ORDER BY plays DESC,p.rating DESC,random()" if job == "daily"
                 else " ORDER BY plays ASC,random()")
        rows = self.db.fetchall(sql + order + " LIMIT 128", (now - window, now))
        candidates = []
        for row in rows:
            try:
                tags = json.loads(row["metadata_json"] or "{}")
            except ValueError:
                tags = {}
            if not isinstance(tags, dict):
                tags = {}
            media = MediaRef(MediaSource.LOCAL, row["canonical_path"], stable_id=row["library_id"],
                             title=str(tags.get("title") or Path(row["canonical_path"]).stem),
                             artist=str(tags.get("artist") or ""), album=str(tags.get("album") or ""))
            candidates.append(Candidate(media))
        model = RecommendationEngine(self.db, exploration=self.engine.exploration,
                                     mmr_lambda=self.engine.mmr_lambda, blocked=self.engine.blocked)
        ranked = model.recommend(candidates, limit=15 if job == "daily" else 30,
                                 recent=candidates[:3] if job == "daily" else (), preview=True)
        return [item.media.stable_id for item in ranked], "local mix"

    def run(self, jobs=JOBS, *, force=False):
        if not self.lock.acquire(blocking=False):
            return "Discovery refresh already running."
        result = []
        try:
            for job in jobs:
                if self.stop.is_set() or not self.allowed() or (not force and not self.enabled()):
                    break
                now = self.clock()
                if not self._lease(job, now, force):
                    continue
                key = _PREFIX + job
                record = self.db.get_state(key, {})
                try:
                    ids, detail = self._make(job, now)
                    if ids is None:
                        record.update(retry=now + 900, status=detail)
                    else:
                        record = {"period": period(job, now), "at": now, "ids": ids,
                                  "status": detail if job == "home" else f"{len(ids)} picks · {detail}"}
                except Exception as exc:
                    record.update(status=f"retry in 15 min ({type(exc).__name__})", retry=now + 900)
                record.pop("busy", None)
                self.db.set_state(key, record)
                result.append(f"{job} · {record['status']}")
        finally:
            self.lock.release()
        return "\n".join(result) or "No jobs due or discovery paused."

    def picks(self, job, paths):
        indexed = {p: i for i, p in enumerate(paths, 1)}
        entries = []
        for stable in self.db.get_state(_PREFIX + job, {}).get("ids", [])[:30]:
            if self.engine.blocked(stable):
                continue
            row = self.db.fetchone("SELECT canonical_path FROM library_files WHERE library_id=? AND state='available'",
                                   (stable,))
            if row and (number := indexed.get(row["canonical_path"])):
                entries.append((number, Path(row["canonical_path"]).stem))
        return entries

    def command(self, args, *, start_worker=True):
        words = [word.casefold() for word in args]
        if words in (["on"], ["off"]):
            self.db.set_state(_ENABLED, words == ["on"])
            if words == ["on"] and start_worker:
                self.start()
            self.wake.set()
            return "Schedule " + words[0] + ". Use schedule status."
        if words[:1] == ["run"] and (len(words) == 1 or (len(words) == 2 and words[1] in JOBS)):
            return self.run(words[1:] or JOBS, force=True)
        if words == ["help"]:
            return _USAGE
        if words and words != ["status"]:
            raise ValueError(_USAGE)
        lines = ["Schedule " + ("on" if self.enabled() else "off") + " · local time"]
        for job, cadence in zip(JOBS, ("06:00", "Mon 06:00", "hourly", "every 6h"), strict=True):
            row = self.db.get_state(_PREFIX + job, {})
            when = datetime.fromtimestamp(row["at"]).strftime("%b %d %H:%M") if row.get("at") else "no refresh yet"
            lines.append(f"{job} · {cadence} · {when} · {row.get('status', 'waiting')}")
        return "\n".join([*lines, self.last_error]).strip()

    def _loop(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                if self.enabled():
                    self.run()
                self.last_error = ""
            except Exception as exc:
                self.last_error = f"Schedule unavailable ({type(exc).__name__}). Retrying."
            self.wake.wait(60)

    def start(self):
        if self.worker is None and self.enabled():
            self.worker = threading.Thread(target=self._loop, daemon=True, name="mariana-discovery")
            self.worker.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.worker:
            self.worker.join(2)
