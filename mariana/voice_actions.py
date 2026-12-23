"""Exact phrases, preview, and one-use host confirmation. Never execute a transcript."""

import json
import math
import os
import sys
import tempfile
import threading
import time
from importlib.util import find_spec
from pathlib import Path

from . import transcription
from .captions import MAX_CAPTION_TRACKS
from .fx_presets import PRESET_GROUPS
from .speech_capture import RATE
from .studio_jobs import StudioJob

LISTEN_SECONDS = 7
LISTEN_ENGINES = ("vosk", "whisper", "canary")
CONFIRM_SECONDS = 30

PHRASES = {
    "pause": "pause", "pause music": "pause", "play pause": "p", "toggle playback": "p",
    "next": "next", "next song": "next", "previous": "prev", "previous song": "prev",
    "restart song": "restart", "show lyrics": "lyrics", "hide lyrics": "lyrics hide",
    "pulse on": "fx pulse on", "pulse off": "fx pulse off", "effects off": "fx off",
    "show effects": "fx status", "show my points": "streams xp", "show artists": "streams artists",
    "show decks": "dj mixxx jobs", "open video": "video open", "close video": "video close",
    "play next song": ".next", "play previous song": ".prev", "play random song": ".rand",
    "stop playback": "stop", "toggle mute": "m", "show queue": "queue list",
    "show my play queue": "queue list", "list upcoming songs": "queue list",
    "show the play queue": "queue list", "what songs are next": "queue list",
    "what is playing": "now", "show progress": "progress", "show playlists": "playlist list",
    "show recent songs": "recents", "show chapters": "chapters list",
    "next chapter": "chapters next", "previous chapter": "chapters prev",
    "restart chapter": "chapters restart", "repeat once": "loop once", "stop repeating": "loop off",
    "captions on": "captions on", "captions off": "captions off",
    "skip ten seconds": "seek +10s", "go back ten seconds": "seek -10s",
    "skip thirty seconds": "seek +30s", "go back thirty seconds": "seek -30s",
    "half speed": "speed 0.5", "normal speed": "speed 1", "double speed": "speed 2",
    "pause in fifteen minutes": "sleep 15m pause", "pause in thirty minutes": "sleep 30m pause",
    "pause in one hour": "sleep 1h pause", "cancel sleep timer": "sleep cancel",
    "check sleep timer": "sleep status", "show equalizer": "eq status",
    "show pulse banks": "fx pulse banks", "show effect presets": "fx presets",
    "show downloads": "download-ya status", "show stations": "station status",
    "check youtube sign in": "youtube auth status", "check youtube profile": "youtube auth status",
    "show video status": "video status", "show clip marks": "clip status",
    "check microphone ducking": "duck status", "enable microphone ducking": "duck on",
    "stop microphone ducking": "duck off", "find captions": "captions auto",
    "show subtitles": "captions on", "hide subtitles": "captions off",
    "what song is this": "now", "what is playing next": "queue list",
    "show my listening time": "streams xp", "show my top artists": "streams artists",
    "pause the music": "pause", "start over": "restart", "what chapter is this": "chapters current",
    "show current chapter": "chapters current", "first chapter": "chapters first", "last chapter": "chapters last",
    "show liked chapters": "chapters liked", "show caption tracks": "captions tracks",
    "show caption settings": "captions status", "show video timing": "avsync status",
    "repeat queue": "queue repeat all", "repeat current track": "queue repeat one",
    "stop repeating queue": "queue repeat off", "show repeat mode": "loop status", "show queue groups": "queue tree",
    "equalizer on": "eq on", "equalizer off": "eq off", "show auto advance": "autonext status",
    "auto advance on": "autonext on", "auto advance off": "autonext off",
    "show autoplay": "autoplay status", "show current theme": "theme current",
    "pause station": "station pause", "resume station": "station resume", "next station song": "station next",
    "show pulse settings": "fx pulse status", "show pulse meters": "fx pulse meters",
    "show effect meters": "fx meters", "show effect controls": "fx controls",
    "three quarter speed": "speed 0.75", "one and a quarter speed": "speed 1.25",
    "one and a half speed": "speed 1.5", "one and three quarter speed": "speed 1.75",
    "skip five seconds": "seek +5s", "go back five seconds": "seek -5s",
    "skip fifteen seconds": "seek +15s", "go back fifteen seconds": "seek -15s",
    "skip one minute": "seek +60s", "go back one minute": "seek -60s",
    "pause in five minutes": "sleep 5m pause", "pause in ten minutes": "sleep 10m pause",
    "pause in twenty minutes": "sleep 20m pause", "pause in forty five minutes": "sleep 45m pause",
}

# Extend the fixed phrase table from the shipped recipes only. Never use user
# rack labels or pass any part of a transcript through to the command.
for _recipes in PRESET_GROUPS.values():
    for _recipe in _recipes:
        PHRASES["replace effects with " + _recipe.replace("-", " ")] = "fx preset " + _recipe
        PHRASES["add effect " + _recipe.replace("-", " ")] = "fx add " + _recipe

# Recognizers may spell the same number as words or digits. Keep the picker
# readable and only accept aliases for the exact phrases listed above/below.
_NUMBERS = {
    "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
    "8": "eight", "9": "nine", "10": "ten", "11": "eleven", "12": "twelve", "13": "thirteen",
    "14": "fourteen", "15": "fifteen", "16": "sixteen", "17": "seventeen", "18": "eighteen",
    "19": "nineteen", "20": "twenty",
    "25": "twenty five", "30": "thirty", "40": "forty", "45": "forty five",
    "50": "fifty", "60": "sixty", "70": "seventy", "75": "seventy five", "80": "eighty",
}
for _level in ("10", "20", "25", "30", "40", "50", "60", "70", "75", "80"):
    PHRASES[f"volume {_NUMBERS[_level]} percent"] = f"volume {_level}"


for _chapter in range(1, 21):
    PHRASES[f"go to chapter {_NUMBERS[str(_chapter)]}"] = f"chapters goto {_chapter}"


for _n in range(21, 37):
    if _n % 10:
        _NUMBERS[str(_n)] = _NUMBERS[str(_n // 10 * 10)] + " " + _NUMBERS[str(_n % 10)]
for _n in range(1, 37):
    PHRASES[f"trigger pulse pair {_NUMBERS[str(_n)]}"] = f"fx pulse pair {_n} {_n}"
    for _lane in ("time", "volume"):
        PHRASES[f"trigger {_lane} pad {_NUMBERS[str(_n)]}"] = f"fx pulse {_lane} {_n}"
    if _n <= MAX_CAPTION_TRACKS:
        PHRASES[f"select caption track {_NUMBERS[str(_n)]}"] = f"captions select {_n}"
    if _n <= 15:
        PHRASES[f"load pulse bank {_NUMBERS[str(_n)]}"] = f"fx pulse bank {_n}"
        for _lane in ("time", "volume"):
            PHRASES[f"load {_lane} bank {_NUMBERS[str(_n)]}"] = f"fx pulse bank {_n} {_lane}"
# Only reviewed actions are expanded. Unrecognized words never become arguments.
for _i, _bank_name in enumerate((
    "default", "flanging", "juggling science", "momentary", "patterns", "pitch shifter", "repeater", "stutter",
    "turntablist", "essentials", "cut and scratch", "tape and rhythm", "breaks and echoes", "orbit", "after hours",
), 1):
    for _scope in ("pulse", "time", "volume"):
        _suffix = "" if _scope == "pulse" else " " + _scope
        PHRASES[f"load {_scope} bank {_bank_name}"] = f"fx pulse bank {_i}{_suffix}"
# Every time/volume pair resolves to fixed factory indices. Never interpolate a transcript.
for _time in range(1, 16):
    for _volume in range(1, 16):
        _phrase = f"combine time bank {_NUMBERS[str(_time)]} and volume bank {_NUMBERS[str(_volume)]}"
        PHRASES[_phrase] = f"fx pulse combine {_time} {_volume}"
PHRASES["undo pulse bank"] = "fx pulse undo-bank"
PHRASES["show daily listening"] = "streams xp 1d"
PHRASES["show daily artists"] = "streams artists 1d"
PHRASES["show monthly listening"] = "streams xp 30d"
PHRASES["show monthly artists"] = "streams artists 30d"
PHRASES["show weekly listening"] = "streams xp 7d"
PHRASES["show weekly artists"] = "streams artists 7d"
_HYPHENATED = {word.replace(" ", "-") for word in _NUMBERS.values() if " " in word}


def _spoken_word(word: str) -> str:
    if word.endswith("%") and word[:-1] in _NUMBERS:
        return _NUMBERS[word[:-1]] + " percent"
    if word in _HYPHENATED:
        return word.replace("-", " ")
    return _NUMBERS.get(word, word)


_WORKER = """
import json, sys
from pathlib import Path
from nemo.collections.speechlm2.models import SALM
import os
model = SALM.from_pretrained('nvidia/canary-qwen-2.5b')
if os.environ.get('MARIANA_REVIEW_CANARY') == '1':
    import torch
    if not torch.cuda.is_available():
        raise ValueError('No CUDA device')
    model = model.to(device='cuda', dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16)
model.eval()
prompt = {'role':'user', 'content':'Transcribe the following: ' + model.audio_locator_tag, 'audio':[sys.argv[1]]}
ids = model.generate(prompts=[[prompt]], max_new_tokens=64)
text = model.tokenizer.ids_to_text(ids[0].cpu())
Path(sys.argv[2]).write_text(json.dumps(text), encoding="utf-8")
"""


def _canary_python() -> str:
    configured = os.environ.get("MARIANA_CANARY_PYTHON", sys.executable)
    if not Path(configured).is_absolute():
        raise ValueError("Choose an absolute Canary Python path.")
    if not Path(configured).is_file() or not os.access(configured, os.X_OK):
        raise ValueError("Choose an installed Canary Python interpreter with MARIANA_CANARY_PYTHON.")
    if getattr(sys, "frozen", False) and Path(configured).resolve() == Path(sys.executable).resolve():
        raise ValueError("Packaged Mariana needs a separate interpreter in MARIANA_CANARY_PYTHON.")
    return configured


def models() -> dict[str, str]:
    """Report local configuration only. Never import models, open audio or expose paths."""
    status = {}
    setting = os.environ.get("MARIANA_VOSK_MODEL")
    try:
        if not setting or not Path(setting).expanduser().is_dir():
            status["Vosk"] = "Set MARIANA_VOSK_MODEL to the extracted model folder."
        elif find_spec("vosk") is None:
            status["Vosk"] = "Install the optional vosk package."
        else:
            status["Vosk"] = "Package and model folder found."
    except (OSError, ImportError, ValueError, RuntimeError):
        status["Vosk"] = "Check the Vosk installation and model folder."
    try:
        transcription._whisper_config()
        status["Whisper"] = "whisper-cli and model file found."
    except (OSError, ValueError, RuntimeError):
        status["Whisper"] = "Check MARIANA_WHISPER_CLI and MARIANA_WHISPER_MODEL."
    try:
        executable = _canary_python()
        if Path(executable).absolute() == Path(sys.executable).absolute() and find_spec("nemo") is None:
            status["Canary"] = "NeMo is missing. Select a separate local environment with MARIANA_CANARY_PYTHON."
        else:
            status["Canary"] = "Interpreter found. NeMo and cached weights are checked during recognition."
    except (OSError, ImportError, RuntimeError, ValueError):
        status["Canary"] = "Check the absolute MARIANA_CANARY_PYTHON path."
    return status


def canary(path, *, cancelled=lambda: False):
    configured = _canary_python()
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1")
    try:
        audio = Path(path).resolve()
        with tempfile.TemporaryDirectory(dir=audio.parent, prefix="voice-") as folder:
            output = Path(folder) / "canary.json"
            transcription._run([configured, "-I", "-c", _WORKER, str(audio), str(output)],
                               timeout=120, env=env, description="Canary recognition", cancelled=cancelled)
            with output.open("rb") as stream:
                encoded = stream.read(4097)
            if len(encoded) <= 4096:
                text = json.loads(encoded)
                if isinstance(text, str):
                    return text
    except (OSError, ValueError):
        if cancelled():
            raise ValueError("Transcription cancelled.") from None
    raise ValueError("Canary needs a local NeMo environment and cached weights. Try speech start with Vosk.")


def search_actions(query: str) -> str:
    term = query.strip().casefold()
    matches = [f"{phrase} → {command}" for phrase, command in PHRASES.items() if term in phrase or term in command]
    return "\n".join(matches) or "No matching voice action. Use speech actions to list all phrases."


class Assistant:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.pending = None
        self.lock = threading.Lock()
        self.job = StudioJob()
        self.revision = 0
        self.listening = None
        self.serial = 0
        self._local_heard = None
        self._model_snapshot = None

    def _engines(self, *, refresh=False):
        # Filesystem and PATH probes can be expensive on Windows. This only caches
        # diagnostic text. Recognition always validates the selected engine again.
        now = self.clock()
        settings = tuple(os.environ.get(name) for name in (
            "MARIANA_VOSK_MODEL", "MARIANA_WHISPER_CLI", "MARIANA_WHISPER_MODEL",
            "MARIANA_CANARY_PYTHON", "PATH", "PATHEXT", "HOME", "USERPROFILE",
        ))
        with self.lock:
            snapshot = self._model_snapshot
            if not refresh and snapshot and settings == snapshot[0] and 0 <= now - snapshot[1] < 2:
                return snapshot[2].copy()
        status = models()
        with self.lock:
            self._model_snapshot = settings, now, status.copy()
        return status

    def view(self, take, occurrence, *, youtube_configured=False):
        with self.lock:
            pending = self.pending
            serial = self.serial
        command = None
        remaining = pending[2] - self.clock() if pending and pending[1] == occurrence else 0
        if pending and remaining > 0:
            command = pending[0]
        ready = bool(take and take.done.is_set() and take.buffer is None and not take.error and 0 < take.frames <= RATE * 30)
        return {
            "recording": bool(take and not take.done.is_set()), "action": command, "model": self.job.status(),
            "canTranscribe": ready, "canSuggest": bool(ready and take.cues),
            "reviewSeconds": max(0, math.ceil(remaining)), "youtubeConfigured": bool(youtube_configured),
            "guidedSignin": sys.platform in ("win32", "linux", "darwin"),
            "guidedEdge": sys.platform == "win32" and not os.getenv("MARIANA_REVIEW_FIREFOX"),
            "engines": self._engines(), "phrases": PHRASES.copy(), "previewId": serial if command else None,
            "timing": pending[3] if pending and command else "",
        }

    def preview(self, text, occurrence, revision=None, *, timing=""):
        words = " ".join(_spoken_word(word) for word in text.casefold().strip(" .?!,\n").split())
        # Strip one optional address only. Interpreters never receive free text.
        for prefix in ("mariana", "jarvis", "hey mariana", "hey jarvis", "hey, mariana", "hey, jarvis"):
            if words.startswith((prefix + " ", prefix + ", ")):
                words = words[len(prefix):].removeprefix(",").lstrip()
                break
        command = PHRASES.get(words.removeprefix("please "))
        with self.lock:
            if revision is None and (self.listening is not None or self.job.active()):
                raise ValueError("Still recognizing speech.")
            if revision is not None and revision != self.revision:
                return "Voice action cancelled."
            self.pending = None
            self._local_heard = None
            if revision is not None and os.environ.get("MARIANA_REVIEW_SPEECH") == "1":
                # Only the local review command can see this bounded, expiring diagnostic.
                safe = " ".join("".join(x if x.isprintable() else " " for x in text).split())[:160]
                self._local_heard = (occurrence, self.clock() + CONFIRM_SECONDS, safe or "(silence)", timing)
            if not command:
                raise ValueError("No matching action. Try speech actions.")
            self.serial += 1
            self.pending = command, occurrence, self.clock() + CONFIRM_SECONDS, timing
        return f"Preview · {command} · speech confirm within {CONFIRM_SECONDS} seconds or speech cancel"

    def listen(self, capture, engine, occurrence, *, temporary=False):
        if engine not in LISTEN_ENGINES:
            raise ValueError("Use speech listen vosk, speech listen canary or speech listen whisper.")
        return self._recognize(engine, occurrence, capture=capture, temporary=temporary)

    def _recognize(self, engine, occurrence, *, capture=None, recorded=None, temporary=False):
        with self.lock:
            if self.job.active() or self.listening is not None:
                raise ValueError("Still recognizing speech.")
            self.pending = None
            self._local_heard = None
            self.revision += 1
            revision = self.revision
            cancelled = threading.Event()
            self.listening = cancelled

        def release():
            with self.lock:
                if self.listening is cancelled:
                    self.listening = None

        def recognize():
            started = time.perf_counter()
            take = recorded
            previous = None
            try:
                config = transcription._whisper_config() if engine == "whisper" else None
                if engine == "canary":
                    _canary_python()
                if capture is not None:
                    with capture.lock:
                        if cancelled.is_set():
                            return "Voice action cancelled."
                        previous = capture.take
                        capture.start(engine == "vosk", max_frames=RATE * LISTEN_SECONDS, cancelled=cancelled, commands=True,
                                      temporary=temporary)
                        take = capture.take
                    if not take.done.wait(LISTEN_SECONDS):
                        take.stop()
                    if cancelled.is_set():
                        return "Voice action cancelled."
                    if take.error or not 0 < take.frames <= RATE * LISTEN_SECONDS:
                        raise ValueError("Voice capture interrupted. Check speech status.")
                if cancelled.is_set() or take is None:
                    return "Voice action cancelled."

                captured = time.perf_counter()

                def transcribe(path):
                    if engine == "whisper":
                        return transcription.whisper_voice(path, take.frames, config, cancelled.is_set)
                    return canary(path, cancelled=cancelled.is_set)

                if engine == "vosk":
                    text = " ".join(cue[3] for cue in take.cues)
                elif temporary:
                    # File-only engines receive a bounded WAV scoped to this recognition.
                    with tempfile.TemporaryDirectory(dir=take.path.parent, prefix="voice-take-") as folder:
                        path = Path(folder) / "request.wav"
                        path.write_bytes(take.buffer.getvalue())
                        text = transcribe(path)
                else:
                    text = transcribe(take.path)
                ended = time.perf_counter()
                timing = (f"{engine.title()} · {take.frames / RATE:.1f}s audio · "
                          f"{(ended - started) * 1000:.0f} ms total")
                if capture is not None:
                    timing += f" · {(ended - captured) * 1000:.0f} ms after capture"
                return self.preview(text, occurrence, revision, timing=timing)
            except ValueError:
                if cancelled.is_set():
                    return "Voice action cancelled."
                raise
            except OSError as error:
                raise ValueError("Check the local speech folder and temporary files.") from error
            finally:
                # A hung driver must stay reachable by speech stop until its worker closes.
                if temporary and capture is not None and take is not None and take.done.is_set():
                    with capture.lock:
                        if capture.take is take:
                            capture.take = previous
                    if take.buffer is not None:
                        take.buffer.close()
                release()

        try:
            return self._start(recognize)
        except (RuntimeError, ValueError):
            release()
            raise

    def _start(self, work):
        if self.job.start(work, grace=0) == "Already running.":
            raise ValueError("Still recognizing speech.")
        return "Voice request started. Check speech review or use speech cancel."

    def handle(self, action, take, occurrence, execute, *, preview_id=None):
        if action == "models":
            return "\n".join(f"{name} · {status}" for name, status in self._engines(refresh=True).items())
        if action == "actions":
            return " · ".join(PHRASES)
        if action == "cancel":
            with self.lock:
                self.pending = None
                self._local_heard = None
                self.revision += 1
                if self.listening is not None:
                    self.listening.set()
            return "Voice action cleared."
        if action in {"confirm", "review"}:
            with self.lock:
                pending = self.pending
                heard = self._local_heard
                if action == "confirm" or (heard and (occurrence != heard[0] or self.clock() >= heard[1])):
                    heard = self._local_heard = None
                if action == "confirm":
                    if preview_id is not None and preview_id != str(self.serial):
                        raise ValueError("Voice action changed. Review the latest preview.")
                    self.pending = None
            if pending is None:
                if self.job.active():
                    return "Listening or recognizing speech."
                if heard and action == "review":
                    return f"No matching action. Heard {heard[2]!r}\n{heard[3]}"
                return self.job.status(private=True) if self.job.status() == "failed" else "No pending voice command."
            command, selected, expiry, timing = pending
            if selected != occurrence or self.clock() >= expiry:
                raise ValueError("Voice preview expired or playback changed.")
            if action == "review":
                message = f"Preview · {command} · speech confirm or speech cancel"
                if heard:
                    message += f"\nHeard {heard[2]!r}"
                return f"{message}\n{timing}" if timing else message
            execute(command)
            return f"Dispatched {command}."
        if action not in {"suggest", "canary", "whisper"}:
            raise ValueError("Unknown voice action. Try speech actions.")
        if not take or not take.done.is_set() or take.buffer is not None or take.error or not 0 < take.frames <= RATE * 30:
            raise ValueError("Stop a short, successful recording of at most 30 seconds first.")
        if action != "suggest":
            return self._recognize(action, occurrence, recorded=take)
        return self.preview(" ".join(cue[3] for cue in take.cues), occurrence)


assistant = Assistant()
