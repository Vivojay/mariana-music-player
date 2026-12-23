"""The listener bus owns its DSP state and publishes a minimal read-only projection."""
from __future__ import annotations

import math
import re
from pathlib import PureWindowsPath

import numpy as np

from .pulse import Pulse


def _label(value):
    if not isinstance(value, str) or not value.isprintable() or re.search(
        r"[/\\@]|(?:token|auth|key|secret|pair|password|signature)\s*[:=]|\w+://|www\.", value, re.I
    ):
        return ""
    return " ".join(value.split())[:160]


def _title(title, source, uri):
    if title:
        return _label(title)
    if source == "local" and uri and "://" not in uri:
        return _label(PureWindowsPath(uri).stem)
    return ""


def _seconds(value):
    return round(value, 1) if isinstance(value, (float, int)) and math.isfinite(value) and value > 0 else 0


def room_info(snapshot, database):
    media = snapshot.media
    if not media or snapshot.state in {"idle", "stopping", "failed"}:
        return {}
    data = {
        "title": _title(media.title, media.source, media.original_uri) or "Untitled track", "artist": _label(media.artist),
        "album": _label(media.album), "state": snapshot.state.value, "source": media.source.value,
        "position": _seconds(snapshot.position), "duration": _seconds(snapshot.duration or media.duration),
    }
    # Anchor to the playing occurrence. Duplicate tracks elsewhere in a queue
    # must never select a different pair of neighbours.
    rows = database.fetchall(
        "SELECT q.position-c.position AS delta,m.title,m.artist,m.album,m.source,m.original_uri FROM queue_state s "
        "JOIN queue_items c ON c.id=s.current_id AND c.stable_id=? "
        "JOIN queue_items q ON q.position BETWEEN c.position-1 AND c.position+1 "
        "JOIN media_items m ON q.stable_id=m.stable_id "
        "WHERE s.singleton=1 AND NOT EXISTS (SELECT 1 FROM blocked_media b WHERE b.stable_id=m.stable_id) "
        "AND NOT EXISTS (SELECT 1 FROM media_preferences p WHERE p.stable_id=m.stable_id AND p.state='blocked')",
        (media.stable_id,),
    )
    for row in rows:
        if row["delta"] == 0:
            if not _label(media.title) and _label(row["title"]):
                data["title"] = _label(row["title"])
            for field in ("artist", "album"):
                data[field] = data[field] or _label(row[field])
        elif title := _title(row["title"], row["source"], row["original_uri"]):
            key = "previous" if row["delta"] < 0 else "next"
            data[key] = " · ".join(filter(None, (title, _label(row["artist"]))))
    return data


class RoomRack:
    """Only the live encoder thread processes this chain. No input or monitor samples."""

    def __init__(self, source):
        self.source = source
        self.layers = None
        self.chain = None
        self.pulse = None
        self.plan = None
        self.warning = ""

    def process(self, payload, enabled):
        if not enabled or self.source is None:
            self.layers = None
            self.chain = None
            self.pulse = None
            self.plan = None
            self.warning = ""
            return payload
        try:
            layers, stamp, plan = self.source()
            if layers is not self.layers:
                from .effects import EffectChain

                self.chain = EffectChain(layers, 48000)
                self.layers = layers
            if plan is not self.plan:
                if plan is None:
                    self.pulse = None
                else:
                    if self.pulse is None:
                        self.pulse = Pulse()
                    self.pulse.control({"set": plan.values})
                self.plan = plan
            if not self.pulse and (self.chain is None or not self.chain.processors):
                self.warning = ""
                return payload
            block = np.frombuffer(payload, np.float32).reshape(-1, 2)
            wet = self.chain.render(block, stamp) if self.chain else block
            if self.pulse:
                wet = self.pulse.render(wet, stamp)
            if (self.chain and self.chain.fault) or (self.pulse and self.pulse.status()["fault"]):
                raise ValueError("Rack fault")
            self.warning = ""
            return np.clip(wet, -1, 1).astype(np.float32, copy=False).tobytes()
        except Exception:
            self.warning = "Room FX unavailable. Sending dry programme."
            return payload
