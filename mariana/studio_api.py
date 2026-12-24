"""Versioned, read-only projections. No dynamic SDK execution or user paths."""

import math
from collections.abc import Callable
from copy import deepcopy

from . import studio_jobs
from .captions import MAX_CAPTION_TRACKS
from .models import MediaSource, PlaybackState, QueueStrategy

MAX_SEGMENTS = 500
BURST = 12
PERIOD = 1.0
PREFIX = "studio/v1/"
PLAYBACK_ROUTES = frozenset(PREFIX + name for name in ("transport", "chapters", "queue", "mixer", "advisories", "meters", "caption-summary"))
_ADVISORIES = {"explicit": ("explicit", "clean", "unknown"), "nsfw": ("flagged", "unflagged", "unknown"),
               "provenance": ("embedded-tag", "publisher-feed", "provider-metadata", "unknown")}
_REPEAT = ("off", "one", "all")
_BROADCAST = ("idle", "connecting", "live", "reconnecting", "failed", "stopping")
_CODECS = ("opus", "mp3")
_SLEEP = ("pause", "stop")
# The wire route is never forwarded to a plugin, shell or arbitrary host function.
_HOST_READS = {"broadcast": "broadcast", "sleep": "sleep", "crossfade": "crossfade", "meters": "fx",
               "listening-summary": "xp", "listening-periods": "xp", "mixxx-routing": "decks", "mixxx-levels": "decks"}
Reader = Callable[[str], dict]


def _object(**properties: dict) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _array(items: dict, **limits: int) -> dict:
    return {"type": "array", "items": items, **limits}


def _integer(low: int = 0, high: int = 2**53 - 1) -> dict:
    return {"type": ["integer", "null"], "minimum": low, "maximum": high}


_TEXT = {"type": "string"}
_BOOL = {"type": "boolean"}
_FLAG = {"type": ["boolean", "null"]}
_POSITIVE = {"type": "integer", "minimum": 1}
_SECONDS = {"type": "number", "minimum": 0, "maximum": 2**53}
_TIME = {**_SECONDS, "type": ["number", "null"]}


def _factory_curves(lane: str) -> dict:
    point = {"type": "array", "minItems": 3, "maxItems": 3, "prefixItems": [
        {"type": "number", "minimum": 0, "maximum": 1},
        {"type": "number", "minimum": 0, "maximum": 8 if lane == "time" else 1},
        {"enum": ["line", "hold", "in", "out", "smooth"]},
    ]}
    pad = _object(name=_TEXT, points=_array(point, minItems=2, maxItems=129))
    bank = _object(number=_POSITIVE, name=_TEXT, pads=_array(pad, minItems=36, maxItems=36))
    return {"lane": {"const": lane}, "banks": _array(bank, minItems=15, maxItems=15)}


# One table drives discovery, legacy field lists and nested JSON Schema contracts.
_PROPERTIES: dict[str, dict[str, dict]] = {
    "services": {"paths": _array(_TEXT), "method": {"const": "POST"}, "writes": {"const": False},
                 "requestsPerSecond": {"const": BURST}},
    "clip-formats": {"formats": _array(_TEXT)},
    "discovery-options": {"pageSize": _POSITIVE, "releaseTypes": _array(_TEXT)},
    "listening-summary": {"seconds": _integer(), "xp": _integer(), "plays": _integer(),
                          "artistCount": _integer(), "partial": {"type": ["boolean", "null"]}},
    "listening-periods": {"windows": _array(_object(days={"enum": [1, 7, 30]}, seconds=_integer(),
                                         xp=_integer(), plays=_integer(), partial=_FLAG), minItems=3, maxItems=3)},
    "caption-summary": {"picture": _BOOL, "available": _integer(0, MAX_CAPTION_TRACKS),
                        "selected": _integer(1, MAX_CAPTION_TRACKS), "enabled": _FLAG},
    "mixxx-levels": {"probing": _BOOL, "clipping": _FLAG,
                     "mainMeter": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                     "mainGain": {"type": ["number", "null"], "minimum": 0, "maximum": 5},
                     "headphoneGain": {"type": ["number", "null"], "minimum": 0, "maximum": 5}},
    "mixxx-routing": {"probing": _BOOL, "crossfader": {"type": ["number", "null"], "minimum": -1, "maximum": 1},
                      "headphoneMix": {"type": ["number", "null"], "minimum": -1, "maximum": 1},
                      "decks": _array(_object(deck={"type": "integer", "minimum": 1, "maximum": 4},
                                             playing=_FLAG, headphones=_FLAG, muted=_FLAG),
                                      maxItems=4)},
    "mixxx-controls": {"taps": _array(_TEXT), "switches": _array(_TEXT),
                       "ranges": _array(_object(id=_TEXT, minimum={"type": "number"},
                                               maximum={"type": ["number", "null"]}))},
    "speech-engines": {"hostOnly": {"const": True}, "engines": _array(_TEXT),
                       "listenSeconds": _POSITIVE, "confirmSeconds": _POSITIVE},
    "equalizer-bands": {"frequenciesHz": _array(_POSITIVE, minItems=1), "qualityFactor": _SECONDS,
                        "transitionSeconds": _SECONDS, "maxPresets": _POSITIVE},
    "replaygain": {"modes": _array(_TEXT), "targetLufs": {"type": "number"},
                   "defaultHeadroomDbtp": {"type": "number"}},
    "filters": {"filters": _array(_object(id=_TEXT, label=_TEXT, kind=_TEXT)), "threshold": {"const": [0, 100]}},
    "voice": {"hostOnly": {"const": True}, "phrases": _array(_TEXT)},
    "similarity": {"available": _BOOL, "modes": _array(_TEXT), "maxResults": _POSITIVE, "sampleRate": _POSITIVE,
                   "frame": _POSITIVE, "hop": _POSITIVE, "excerptSeconds": _POSITIVE},
    "transport": {"state": {"enum": [*PlaybackState, None]}, "source": {"enum": [*MediaSource, None]},
                  "positionSeconds": _TIME, "durationSeconds": _TIME, "bufferedSeconds": _TIME,
                  "rate": {"type": ["number", "null"], "minimum": .25, "maximum": 4}, "live": _BOOL,
                  "seekable": _BOOL, "controls": _BOOL, "picture": _BOOL},
    "chapters": {"segments": _array(_object(startSeconds=_SECONDS, endSeconds=_SECONDS), maxItems=MAX_SEGMENTS),
                 "truncated": _BOOL},
    "queue": {"position": _integer(), "count": _integer(), "order": {"enum": [*QueueStrategy, None]},
              "repeat": {"enum": [*_REPEAT, None]}},
    "mixer": {"volumePercent": _integer(0, 100), "muted": {"type": ["boolean", "null"]}},
    "advisories": {**{key: {"enum": list(options)} for key, options in _ADVISORIES.items()}, "minimumAge": _integer(1, 99)},
    "broadcast": {"state": {"enum": [*_BROADCAST, None]}, "codec": {"enum": [*_CODECS, None]},
                  "bitrateKbps": _integer(16, 320), "reconnects": _integer(), "droppedBlocks": _integer()},
    "sleep": {"active": {"type": ["boolean", "null"]}, "action": {"enum": [*_SLEEP, None]},
              "remainingSeconds": _TIME, "durationSeconds": _TIME, "fadeSeconds": _TIME,
              "gain": {"type": ["number", "null"], "minimum": 0, "maximum": 1}},
    "crossfade": {"enabled": {"type": ["boolean", "null"]}, "curve": {"enum": ["equal-power", None]},
                  "seconds": {"type": ["number", "null"], "minimum": 0, "maximum": 30}},
    "meters": {"layers": _array(_object(layer=_POSITIVE, inputPeak=_SECONDS, outputPeak=_SECONDS,
                                       reductionDb=_array(_SECONDS, maxItems=3)), maxItems=4)},
    "catalogue": {"entries": _array(_object(id=_TEXT, title=_TEXT, publisher=_TEXT, kind=_TEXT,
                                           language=_TEXT, category=_TEXT, native=_BOOL))},
    "podcast-aliases": {"aliases": _array(_TEXT)},
    "pulse-time-curves": _factory_curves("time"),
    "pulse-volume-curves": _factory_curves("volume"),
    "pulse-families": {"families": _array(_object(lane=_TEXT, name=_TEXT, count=_POSITIVE))},
    "pulse-pads": {"banks": _array(_object(number=_POSITIVE, name=_TEXT,
                                  time=_array(_TEXT, minItems=36, maxItems=36),
                                  volume=_array(_TEXT, minItems=36, maxItems=36)), maxItems=15)},
    "effect-controls": {"controls": _array(_object(id=_TEXT, unit=_TEXT, choices=_array(_TEXT),
                                  minimum={"type": "number"}, maximum={"type": "number"},
                                  default={"type": "number"}))},
    "pulse-banks": {"banks": _array(_object(number=_POSITIVE, name=_TEXT)),
                    "lanes": _array(_TEXT), "padsPerLane": _POSITIVE},
    "mixxx-job": {"state": {"enum": ["idle", "running", "waiting", "finished", "cancelled", "failed"]},
                  "phase": {"enum": [*studio_jobs.PHASES, None]}, "seconds": {"type": "integer", "minimum": 0},
                  "stopping": _BOOL},
    "effect-settings": {"recipes": _array(_object(group=_TEXT, name=_TEXT, parameters=_array(
        _object(id=_TEXT, value={"type": "number"}))))},
    "effect-recipes": {"groups": _array(_object(name=_TEXT, recipes=_array(_TEXT)))},
    "wavetables": {"families": _array(_object(name=_TEXT, instruments=_array(_TEXT))),
                   "frames": _POSITIVE, "frameSize": _POSITIVE, "partials": _POSITIVE},
    "scales": {"notes": _array(_TEXT), "scales": _array(_object(id=_TEXT, semitones=_array(
        {"type": "integer", "minimum": 0, "maximum": 11})))},
    "samples": {"format": _TEXT, "kinds": _array(_TEXT), "maxSampleBytes": _POSITIVE,
                "maxPackBytes": _POSITIVE, "maxSamples": _POSITIVE, "maxManifestBytes": _POSITIVE,
                "channels": _array(_POSITIVE), "sampleBits": _array(_POSITIVE),
                "minSampleRate": _POSITIVE, "maxSampleRate": _POSITIVE},
    "schema": {"request": {"type": "object"}, "responseFields": {"type": "object", "additionalProperties": _array(_TEXT)},
               "responses": {"type": "object", "additionalProperties": {"type": "object"}}, "errors": _array(_POSITIVE)},
}
ROUTES = frozenset(PREFIX + name for name in _PROPERTIES)


def _contract(routes: frozenset[str]) -> dict:
    responses = {"/api/" + route: _object(version={"const": 1}, **_PROPERTIES[route.removeprefix(PREFIX)])
                 for route in sorted(routes)}
    return {"version": 1, "request": {"type": "object", "additionalProperties": False},
            "responseFields": {path: schema["required"] for path, schema in responses.items()},
            "responses": deepcopy(responses), "errors": [400, 403, 404, 409, 410, 413, 415, 429]}


def _bounded(value: object, low: int = 0, high: int = 2**53 - 1) -> int | None:
    return value if type(value) is int and low <= value <= high else None


def _seconds(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0 or value > 2**53 or not math.isfinite(value):
        return None
    return float(value)


def _chapters(playback: dict) -> dict[str, object]:
    markers = playback.get("chapter_markers")
    if not isinstance(markers, list):
        markers = []
    segments = []
    for marker in markers[:MAX_SEGMENTS]:
        if not isinstance(marker, dict):
            continue
        start = _seconds(marker.get("start_time"))
        end = _seconds(marker.get("end_time"))
        if start is not None and end is not None and start < end:
            segments.append({"startSeconds": start, "endSeconds": end})
    return {"version": 1, "segments": segments, "truncated": len(markers) > MAX_SEGMENTS}


def _meters(data: dict) -> dict:
    readings = data.get("meters")
    layers = []
    if isinstance(readings, dict):
        for number in range(1, 5):
            row = readings.get(str(number))
            if not isinstance(row, dict):
                continue
            before, after = _seconds(row.get("input")), _seconds(row.get("output"))
            if before is None or after is None:
                continue
            bands = row.get("reduction")
            reduction = []
            if isinstance(bands, list) and len(bands) == 3:
                values = [_seconds(v) for v in bands]
                if None not in values:
                    reduction = values
            layers.append({"layer": number, "inputPeak": before, "outputPeak": after, "reductionDb": reduction})
    return {"version": 1, "layers": layers}


def _monitor(name: str, reader: Reader | None) -> dict:
    raw = reader(_HOST_READS[name]) if reader else {}
    data = raw if isinstance(raw, dict) else {}
    if name == "listening-summary":
        return {"version": 1, "seconds": _bounded(data.get("seconds")), "xp": _bounded(data.get("xp")),
                "plays": _bounded(data.get("plays")), "artistCount": _bounded(data.get("artistCount")),
                "partial": data["partial"] if type(data.get("partial")) is bool else None}
    if name == "listening-periods":
        periods = data.get("periods")
        windows = []
        for days in (1, 7, 30):
            item = periods.get(f"{days}d") if isinstance(periods, dict) else None
            row = item if isinstance(item, dict) else {}
            windows.append({"days": days, "seconds": _bounded(row.get("seconds")), "plays": _bounded(row.get("plays")),
                            "xp": _bounded(row.get("xp")), "partial": row["partial"] if type(row.get("partial")) is bool else None})
        return {"version": 1, "windows": windows}
    if name == "mixxx-levels":
        mix = data.get("mixer")
        controls = mix if isinstance(mix, dict) else {}

        def level(key: str, high: int) -> int | float | None:
            value = controls.get(key)
            if (type(value) is int or type(value) is float) and 0 <= value <= high:
                return value
            return None

        clipped = controls.get("main_clipping")
        return {"version": 1, "probing": data.get("probing") is True, "mainMeter": level("main_meter", 1),
                "mainGain": level("main_gain", 5), "headphoneGain": level("headphone_gain", 5),
                "clipping": clipped if type(clipped) is bool else None}
    if name == "mixxx-routing":
        mixer = data.get("mixer")
        decks = data.get("decks")

        def position(key):
            value = mixer.get(key) if isinstance(mixer, dict) else None
            if (type(value) is int or type(value) is float) and -1 <= value <= 1:
                return value
            return None

        def flag(row, key):
            value = row.get(key)
            return value if type(value) is bool else None

        return {"version": 1, "probing": data.get("probing") is True,
                "crossfader": position("crossfader"), "headphoneMix": position("headphone_mix"),
                "decks": [{"deck": row["deck"], "playing": flag(row, "playing"),
                           "headphones": flag(row, "pfl"), "muted": flag(row, "mute")}
                          for row in (decks[:4] if isinstance(decks, list) else [])
                          if isinstance(row, dict) and _bounded(row.get("deck"), 1, 4) is not None]}
    if name == "meters":
        return _meters(data)
    if name == "broadcast":
        state, codec = data.get("state"), data.get("codec")
        return {"version": 1, "state": state if state in _BROADCAST else None,
                "codec": codec if codec in _CODECS else None, "bitrateKbps": _bounded(data.get("bitrate_kbps"), 16, 320),
                "reconnects": _bounded(data.get("reconnects")), "droppedBlocks": _bounded(data.get("dropped_blocks"))}
    if name == "sleep":
        active, action, gain = data.get("active"), data.get("action"), _seconds(data.get("gain"))
        return {"version": 1, "active": active if type(active) is bool else None,
                "action": action if action in _SLEEP else None, "gain": gain if gain is not None and gain <= 1 else None,
                "remainingSeconds": _seconds(data.get("remaining_seconds")),
                "durationSeconds": _seconds(data.get("duration_seconds")), "fadeSeconds": _seconds(data.get("fade_seconds"))}
    duration = _seconds(data.get("seconds"))
    valid = duration is not None and duration <= 30
    return {"version": 1, "enabled": None if duration is None or duration > 30 else duration > 0,
            "curve": "equal-power" if data.get("curve") == "equal-power" and valid else None,
            "seconds": duration if valid else None}


def describe(route: str, *, similarity: bool, playback: dict | None = None, picture: bool = False,
             captions: dict | None = None, controls: bool = False, routes: frozenset[str] = ROUTES, reader: Reader | None = None) -> dict[str, object]:
    playback = playback or {}
    routes = ROUTES & routes
    if route not in routes:
        raise ValueError("Unknown service.")
    key = route.removeprefix(PREFIX)
    if key in _HOST_READS:
        return _monitor(key, reader)
    if key == "caption-summary":
        status = captions if picture and isinstance(captions, dict) else {}
        tracks = status.get("tracks")
        selected = status.get("selected_id")
        items = tracks[:MAX_CAPTION_TRACKS] if isinstance(tracks, list) else []
        number = next((i for i, row in enumerate(items, 1) if isinstance(row, dict)
                       and selected is not None and row.get("id") == selected), None)
        return {"version": 1, "picture": picture, "available": len(items) if isinstance(tracks, list) else None,
                "selected": number, "enabled": status["enabled"] if type(status.get("enabled")) is bool else None}
    if key == "clip-formats":
        from .clips import FORMATS

        return {"version": 1, "formats": list(FORMATS)}
    if key == "discovery-options":
        from .explore import PAGE, TYPES

        return {"version": 1, "pageSize": PAGE, "releaseTypes": list(TYPES)}
    if key == "mixxx-controls":
        from .mixxx_deck_controls import control_reference

        return {"version": 1, **control_reference()}
    if key == "speech-engines":
        from .voice_actions import CONFIRM_SECONDS, LISTEN_ENGINES, LISTEN_SECONDS

        return {"version": 1, "hostOnly": True, "engines": list(LISTEN_ENGINES),
                "listenSeconds": LISTEN_SECONDS, "confirmSeconds": CONFIRM_SECONDS}
    if key == "equalizer-bands":
        from . import equalizer

        return {"version": 1, "frequenciesHz": list(equalizer.FREQUENCIES), "qualityFactor": equalizer.Q,
                "transitionSeconds": equalizer.TRANSITION_SECONDS, "maxPresets": equalizer.MAX_PRESETS}
    if key == "replaygain":
        from .loudness import DEFAULT_HEADROOM_DBTP, TARGET_LUFS, ReplayGainMode

        return {"version": 1, "modes": [mode.value for mode in ReplayGainMode],
                "targetLufs": TARGET_LUFS, "defaultHeadroomDbtp": DEFAULT_HEADROOM_DBTP}
    if key == "catalogue":
        from .entertainment_catalog import ENTRIES

        return {"version": 1, "entries": [
            {"id": item.id, "title": item.title, "publisher": item.publisher, "kind": item.kind,
             "language": item.language, "category": item.category, "native": item.native} for item in ENTRIES]}
    if key == "podcast-aliases":
        from beta.podcasts import BUILTIN_ALIASES

        return {"version": 1, "aliases": list(BUILTIN_ALIASES)}
    if key == "pulse-families":
        from .pulse_rack import LANES, library

        groups = library()["sections"]
        return {"version": 1, "families": [
            {"lane": lane, "name": group["name"], "count": len(group["slots"])}
            for lane in LANES for group in groups[lane]]}
    if key in ("pulse-time-curves", "pulse-volume-curves"):
        from .pulse_rack import factory_slots, library

        # Fixed factory metadata only. Rack edits and user presets never enter this snapshot.
        lane = "time" if key == "pulse-time-curves" else "volume"
        pads = [{"name": item["name"], "points": [point.copy() for point in item["points"]]}
                for _, _, item in factory_slots(lane)]
        return {"version": 1, "lane": lane, "banks": [
            {"number": i + 1, "name": name, "pads": pads[i * 36:(i + 1) * 36]}
            for i, name in enumerate(library()["banks"])]}
    if key == "pulse-pads":
        from .pulse_rack import LANES, factory_slots, library

        # Use the same iterator as assignment, including the six library-backed banks.
        lanes = {lane: [slot["name"] for _, _, slot in factory_slots(lane)] for lane in LANES}
        return {"version": 1, "banks": [
            {"number": i + 1, "name": name, **{lane: items[36 * i:36 * (i + 1)] for lane, items in lanes.items()}}
            for i, name in enumerate(library()["banks"])]}
    if key == "effect-controls":
        from .fx_presets import CHOICES, CONTROLS, UNITS

        return {"version": 1, "controls": [
            {"id": name, "minimum": low, "maximum": high, "default": default,
             "unit": "" if name in CHOICES else UNITS.get(name, "%"), "choices": list(CHOICES.get(name, ()))}
            for name, (low, high, default) in CONTROLS.items()]}
    if key == "pulse-banks":
        from .pulse_rack import LANES, library

        catalog = library()
        return {"version": 1, "banks": [{"number": i, "name": name} for i, name in enumerate(catalog["banks"], 1)],
                "lanes": list(LANES), "padsPerLane": len(catalog["layouts"][0]["time"])}
    if key == "mixxx-job":
        return {"version": 1, **studio_jobs.mixxx.public_status()}
    if key == "effect-settings":
        from .fx_presets import PRESET_GROUPS

        return {"version": 1, "recipes": [
            {"group": group, "name": name,
             "parameters": [{"id": k, "value": v} for k, v in values.items()]}
            for group, recipes in PRESET_GROUPS.items() for name, values in recipes.items()]}
    if key == "effect-recipes":
        from .fx_presets import PRESET_GROUPS

        return {"version": 1, "groups": [{"name": name, "recipes": list(items)}
                                         for name, items in PRESET_GROUPS.items()]}
    if key == "wavetables":
        from . import wavetables

        return {"version": 1, "families": [{"name": name, "instruments": list(wavetables.names(name))}
                                            for name in wavetables.FAMILIES],
                "frames": wavetables.FRAMES, "frameSize": wavetables.FRAME, "partials": wavetables.PARTIALS}
    if key == "scales":
        from .fx_presets import NOTES, SCALES

        return {"version": 1, "notes": list(NOTES),
                "scales": [{"id": name, "semitones": list(values)} for name, values in SCALES.items()]}
    if key == "samples":
        from . import studio_samples as samples

        return {"version": 1, "format": samples.PACK_FORMAT, "kinds": sorted(samples.KINDS),
                "maxSampleBytes": samples.MAX_SAMPLE_BYTES, "maxPackBytes": samples.MAX_PACK_BYTES,
                "maxSamples": samples.MAX_PACK_SAMPLES, "maxManifestBytes": samples.MAX_MANIFEST_BYTES,
                "channels": list(samples.CHANNEL_COUNTS), "sampleBits": [8 * v for v in samples.SAMPLE_WIDTHS],
                "minSampleRate": samples.MIN_RATE, "maxSampleRate": samples.MAX_RATE}
    if route == "studio/v1/schema":
        return _contract(routes)
    if route == "studio/v1/advisories":
        facts = playback.get("advisories")
        if not isinstance(facts, dict):
            facts = {}
        return {"version": 1, "minimumAge": _bounded(facts.get("minimum_age"), 1, 99),
                **{key: facts[key] if facts.get(key) in options else "unknown" for key, options in _ADVISORIES.items()}}
    if route == "studio/v1/mixer":
        muted = playback.get("muted")
        return {"version": 1, "volumePercent": _bounded(playback.get("volume"), 0, 100),
                "muted": muted if type(muted) is bool else None}
    if route == "studio/v1/queue":
        order, repeat = playback.get("queue_order"), playback.get("queue_repeat")
        return {"version": 1, "count": _bounded(playback.get("queue_count")),
                "position": _bounded(playback.get("queue_position")),
                "order": order if order in tuple(QueueStrategy) else None,
                "repeat": repeat if repeat in _REPEAT else None}
    if route == "studio/v1/transport":
        state, source = playback.get("state"), playback.get("source")
        rate = _seconds(playback.get("playback_rate"))
        live = playback.get("live") is True
        return {"version": 1, "state": state if state in tuple(PlaybackState) else None,
                "source": source if source in tuple(MediaSource) else None,
                "positionSeconds": _seconds(playback.get("position_seconds")),
                "durationSeconds": None if live else _seconds(playback.get("duration_seconds")),
                "bufferedSeconds": _seconds(playback.get("buffered_seconds")),
                "rate": rate if rate and 0.25 <= rate <= 4 else None, "live": live,
                "seekable": not live and playback.get("seekable") is True, "controls": controls,
                "picture": picture}
    if route == "studio/v1/chapters":
        return _chapters(playback)
    if route == "studio/v1/services":
        return {"version": 1, "paths": sorted("/api/" + name for name in routes),
                "method": "POST", "writes": False, "requestsPerSecond": BURST}
    if route == "studio/v1/filters":
        from .video_filters import PRESETS

        return {"version": 1, "filters": [{"id": key, "label": entry["label"], "kind": entry["kind"]}
                                         for key, entry in PRESETS.items()], "threshold": [0, 100]}
    if route == "studio/v1/voice":
        from .voice_actions import PHRASES

        return {"version": 1, "hostOnly": True, "phrases": sorted(PHRASES)}
    if route == "studio/v1/similarity":
        from .media_similarity import EXCERPT_SECONDS, FRAME_SIZE, HOP, MODES, RATE

        return {"version": 1, "available": similarity, "modes": list(MODES), "maxResults": 20,
                "sampleRate": RATE, "frame": FRAME_SIZE, "hop": HOP, "excerptSeconds": EXCERPT_SECONDS}
    raise ValueError("Unknown service.")
